data "google_project" "p" {}

# --- Red: la base no tiene IP publica; solo entra la subred de Cloud Run ---
resource "google_compute_network" "red" {
  name                    = "tienda"
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "sub" {
  name                     = "tienda"
  network                  = google_compute_network.red.id
  region                   = var.region
  ip_cidr_range            = "10.10.0.0/24"
  private_ip_google_access = true # baja la imagen y lee secretos sin salir a internet
}

resource "google_compute_firewall" "postgres" {
  name          = "postgres-desde-cloud-run"
  network       = google_compute_network.red.id
  source_ranges = [google_compute_subnetwork.sub.ip_cidr_range]
  target_tags   = ["postgres"]
  allow {
    protocol = "tcp"
    ports    = ["5432"]
  }
}

resource "google_compute_firewall" "iap" {
  name          = "ssh-solo-por-iap"
  network       = google_compute_network.red.id
  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["postgres"]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

# --- Imagenes ---
resource "google_artifact_registry_repository" "apps" {
  repository_id = "apps"
  format        = "DOCKER"
  location      = var.region
  cleanup_policies {
    id     = "borrar"
    action = "DELETE"
    condition { tag_state = "ANY" }
  }
  cleanup_policies {
    id     = "conservar-3" # la actual y dos para volver atras
    action = "KEEP"
    most_recent_versions { keep_count = 3 }
  }
}

# Copia de Docker Hub: la maquina de la base no tiene salida a internet.
resource "google_artifact_registry_repository" "dockerhub" {
  repository_id = "dockerhub"
  format        = "DOCKER"
  location      = var.region
  mode          = "REMOTE_REPOSITORY"
  remote_repository_config {
    docker_repository { public_repository = "DOCKER_HUB" }
  }
}

# --- Claves: las genera Terraform y viven en Secret Manager ---
resource "random_password" "bd" {
  for_each = toset(local.usuarios)
  length   = 32
  special  = false
}

locals {
  ip_bd    = "10.10.0.10"
  usuarios = concat(["pedidos", "asistente"], keys(var.con_base)) # una base y un usuario por servicio
  secretos = merge({ for u in local.usuarios : "pg-${u}" => random_password.bd[u].result }, {
    pedidos-bd   = "Host=${local.ip_bd};Database=pedidos;Username=pedidos;Password=${random_password.bd["pedidos"].result};Maximum Pool Size=15"
    asistente-bd = "postgresql://asistente:${random_password.bd["asistente"].result}@${local.ip_bd}/asistente"
  }, { for u in keys(var.con_base) : "${u}-firma" => random_password.firma[u].result })
  # cada identidad lee solo sus secretos
  lectores = merge(
    { for u in local.usuarios : "pg-${u}" => google_service_account.base.member },
    { for s in ["pedidos-bd", "asistente-bd"] : s => google_service_account.tienda.member },
    { for u in keys(var.con_base) : "${u}-firma" => google_service_account.con_base[u].member },
  )
}

resource "google_secret_manager_secret" "s" {
  for_each  = toset(keys(nonsensitive(local.secretos)))
  secret_id = each.key
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "s" {
  for_each    = google_secret_manager_secret.s
  secret      = each.value.id
  secret_data = local.secretos[each.key]
}

resource "google_secret_manager_secret_iam_member" "s" {
  for_each  = google_secret_manager_secret.s
  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = local.lectores[each.key]
}

# la clave de la base la leen la maquina de PostgreSQL y su servicio: un secreto menos (6 gratis en total)
resource "google_secret_manager_secret_iam_member" "con_base" {
  for_each  = var.con_base
  secret_id = google_secret_manager_secret.s["pg-${each.key}"].id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.con_base[each.key].member
}

resource "random_password" "firma" {
  for_each = var.con_base
  length   = 48
  special  = false
}

resource "google_service_account" "con_base" {
  for_each   = var.con_base
  account_id = "${each.key}-run"
}

resource "google_service_account" "base" { account_id = "postgres-vm" }
resource "google_service_account" "tienda" { account_id = "tienda-run" }
resource "google_service_account" "simple" { account_id = "servicios-run" } # sin ningun permiso

resource "google_artifact_registry_repository_iam_member" "base" {
  repository = google_artifact_registry_repository.dockerhub.name
  location   = var.region
  role       = "roles/artifactregistry.reader"
  member     = google_service_account.base.member
}

resource "google_project_iam_member" "registros" {
  project = var.proyecto
  role    = "roles/logging.logWriter"
  member  = google_service_account.base.member
}

# --- PostgreSQL en la e2-micro de la capa gratuita, con disco de datos aparte y copia diaria ---
resource "google_compute_disk" "datos" {
  name = "postgres-datos"
  type = "pd-standard"
  size = 10
  zone = "${var.region}-a"
  lifecycle { prevent_destroy = true }
}

resource "google_compute_resource_policy" "copias" {
  name = "copia-diaria"
  snapshot_schedule_policy {
    schedule {
      daily_schedule {
        days_in_cycle = 1
        start_time    = "08:00"
      }
    }
    retention_policy { max_retention_days = 7 }
  }
}

resource "google_compute_disk_resource_policy_attachment" "copias" {
  name = google_compute_resource_policy.copias.name
  disk = google_compute_disk.datos.name
  zone = google_compute_disk.datos.zone
}

resource "google_compute_instance" "postgres" {
  name                      = "postgres"
  machine_type              = "e2-micro"
  zone                      = "${var.region}-a"
  tags                      = ["postgres"]
  allow_stopping_for_update = true

  boot_disk {
    initialize_params {
      image = "cos-cloud/cos-stable"
      size  = 10
      type  = "pd-standard"
    }
  }
  attached_disk {
    source      = google_compute_disk.datos.id
    device_name = "datos"
  }
  network_interface {
    subnetwork = google_compute_subnetwork.sub.id
    network_ip = local.ip_bd # sin access_config: sin IP publica
  }
  shielded_instance_config { enable_secure_boot = true }
  service_account {
    email  = google_service_account.base.email
    scopes = ["cloud-platform"]
  }
  metadata = {
    enable-oslogin         = "TRUE"
    google-logging-enabled = "true" # los registros de PostgreSQL van a Cloud Logging
    user-data              = templatefile("${path.module}/postgres.yaml.tftpl", { proyecto = var.proyecto, region = var.region, usuarios = join(" ", local.usuarios) })
  }
  lifecycle { ignore_changes = [boot_disk[0].initialize_params[0].image] }
  depends_on = [google_secret_manager_secret_version.s, google_secret_manager_secret_iam_member.s, google_artifact_registry_repository_iam_member.base]
}

# Cloud Build (imagenes y funcion de freno) usa la cuenta de Compute, que en organizaciones nuevas nace sin permisos.
resource "google_project_iam_member" "construccion" {
  project = var.proyecto
  role    = "roles/cloudbuild.builds.builder"
  member  = "serviceAccount:${data.google_project.p.number}-compute@developer.gserviceaccount.com"
}
