# La tienda es UN servicio con 4 contenedores: solo nginx recibe trafico; los demas escuchan en localhost.
locals {
  contenedores = {
    web       = { puerto = 8080, cpu = "0.5", memoria = "128Mi", ruta = "/health", espera = 10, env = { BUSCADOR_HOST = "localhost:8081", PEDIDOS_HOST = "localhost:8082", ASISTENTE_HOST = "localhost:8083" }, secreto = {}, args = null }
    buscador  = { puerto = 8081, cpu = "0.5", memoria = "128Mi", ruta = "/health", espera = 10, env = { PUERTO = "8081" }, secreto = {}, args = null }
    pedidos   = { puerto = 8082, cpu = "0.5", memoria = "384Mi", ruta = "/health", espera = 30, env = { ASPNETCORE_HTTP_PORTS = "8082" }, secreto = { BD = "pedidos-bd" }, args = null }
    asistente = { puerto = 8083, cpu = "1", memoria = "1Gi", ruta = "/health", espera = 60, env = { BUSCADOR_URL = "http://localhost:8081", PEDIDOS_URL = "http://localhost:8082" }, secreto = { ASISTENTE_BD = "asistente-bd" }, args = ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8083"] }
  }
}

resource "google_cloud_run_v2_service" "tienda" {
  name                 = "tienda"
  location             = var.region
  deletion_protection  = false
  invoker_iam_disabled = true # demo publica
  template {
    service_account                  = google_service_account.tienda.email
    max_instance_request_concurrency = 40
    timeout                          = "60s"
    scaling {
      min_instance_count = 0 # sin visitas no hay costo; la primera espera el arranque
      max_instance_count = 1 # acota el gasto
    }
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = google_compute_network.red.id
        subnetwork = google_compute_subnetwork.sub.id
      }
    }
    dynamic "containers" {
      for_each = local.contenedores
      content {
        name  = containers.key
        image = var.imagenes[containers.key]
        args  = containers.value.args
        dynamic "ports" {
          for_each = containers.key == "web" ? [1] : []
          content { container_port = 8080 }
        }
        resources {
          limits            = { cpu = containers.value.cpu, memory = containers.value.memoria }
          cpu_idle          = true
          startup_cpu_boost = true
        }
        dynamic "env" {
          for_each = containers.value.env
          content {
            name  = env.key
            value = env.value
          }
        }
        dynamic "env" {
          for_each = containers.value.secreto
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }
        startup_probe {
          period_seconds    = 3
          failure_threshold = containers.value.espera
          http_get {
            path = containers.value.ruta
            port = containers.value.puerto
          }
        }
      }
    }
  }
  lifecycle { ignore_changes = [template, traffic, client, client_version] } # las versiones las publica el pipeline (scripts/nube.sh)
  depends_on = [google_secret_manager_secret_iam_member.s, google_compute_instance.postgres]
}

resource "google_cloud_run_v2_service" "simple" {
  for_each             = var.servicios
  name                 = each.key
  location             = var.region
  deletion_protection  = false
  invoker_iam_disabled = true
  template {
    service_account                  = google_service_account.simple.email
    max_instance_request_concurrency = 10
    timeout                          = "60s"
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }
    containers {
      image = each.value.imagen
      ports { container_port = 8080 }
      resources {
        limits            = { cpu = "1", memory = each.value.memoria }
        cpu_idle          = true
        startup_cpu_boost = true
      }
      startup_probe {
        period_seconds    = 3
        failure_threshold = 40
        http_get { path = "/health" }
      }
    }
  }
  lifecycle { ignore_changes = [template, traffic, client, client_version] }
}

resource "google_cloud_run_v2_service" "con_base" {
  for_each             = var.con_base
  name                 = each.key
  location             = var.region
  deletion_protection  = false
  invoker_iam_disabled = true # la propia API exige token
  template {
    service_account                  = google_service_account.con_base[each.key].email
    max_instance_request_concurrency = 20
    timeout                          = "60s"
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = google_compute_network.red.id
        subnetwork = google_compute_subnetwork.sub.id
      }
    }
    containers {
      image = each.value.imagen
      ports { container_port = each.value.puerto }
      resources {
        limits            = { cpu = "1", memory = each.value.memoria }
        cpu_idle          = true
        startup_cpu_boost = true
      }
      env {
        name  = "DATABASE_URL"
        value = "postgresql://${each.key}@${local.ip_bd}/${each.key}" # la clave llega en PGPASSWORD
      }
      dynamic "env" {
        for_each = { PGPASSWORD = "pg-${each.key}", (each.value.env_firma) = "${each.key}-firma" }
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }
      startup_probe {
        period_seconds    = 3
        failure_threshold = 60
        http_get { path = each.value.salud }
      }
    }
  }
  lifecycle { ignore_changes = [template, traffic, client, client_version] }
  depends_on = [google_secret_manager_secret_iam_member.s, google_secret_manager_secret_iam_member.con_base, google_secret_manager_secret_version.s, google_compute_instance.postgres]
}

output "urls" {
  value = merge({ for k, s in google_cloud_run_v2_service.con_base : k => s.uri }, { tienda = google_cloud_run_v2_service.tienda.uri }, { for k, s in google_cloud_run_v2_service.simple : k => s.uri })
}

# Visita cada 10 minutos desde 3 regiones: avisa si algo cae y evita que un visitante espere el arranque (hasta 45 s en la tienda).
# Costo cero: 52 mil visitas al mes de 1 millon gratis, y Cloud Run no cobra la instancia mientras no atiende.
resource "google_monitoring_uptime_check_config" "servicio" {
  for_each = merge(
    { tienda = [google_cloud_run_v2_service.tienda.uri, "/health"] },
    { for k, s in google_cloud_run_v2_service.simple : k => [s.uri, "/health"] },
    { for k, s in google_cloud_run_v2_service.con_base : k => [s.uri, var.con_base[k].salud] },
  )
  display_name     = each.key
  period           = "600s"
  timeout          = "60s"
  selected_regions = ["USA_IOWA", "USA_OREGON", "USA_VIRGINIA"]
  http_check {
    path         = each.value[1]
    port         = 443
    use_ssl      = true
    validate_ssl = true
  }
  monitored_resource {
    type   = "uptime_url"
    labels = { project_id = var.proyecto, host = trimprefix(each.value[0], "https://") }
  }
}
