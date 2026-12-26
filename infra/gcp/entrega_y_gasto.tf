# --- GitHub Actions entra con su identidad (OIDC): no existe ninguna clave guardada ---
resource "google_iam_workload_identity_pool" "github" { workload_identity_pool_id = "github" }

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "actions"
  attribute_mapping                  = { "google.subject" = "assertion.sub", "attribute.repository" = "assertion.repository" }
  attribute_condition                = "assertion.repository_owner_id == '${var.github.dueno_id}' && assertion.ref == 'refs/heads/main'"
  oidc { issuer_uri = "https://token.actions.githubusercontent.com" }
}

resource "google_service_account" "despliegue" { account_id = "despliegue" }

resource "google_service_account_iam_member" "github" {
  for_each           = toset(var.github.repos)
  service_account_id = google_service_account.despliegue.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${each.value}"
}

resource "google_project_iam_member" "despliegue" {
  project = var.proyecto
  role    = "roles/run.developer"
  member  = google_service_account.despliegue.member
}

resource "google_artifact_registry_repository_iam_member" "despliegue" {
  repository = google_artifact_registry_repository.apps.name
  location   = var.region
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.despliegue.member
}

resource "google_service_account_iam_member" "actua_como" {
  for_each           = merge({ tienda = google_service_account.tienda.name, simple = google_service_account.simple.name }, { for k, s in google_service_account.con_base : k => s.name })
  service_account_id = each.value
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.despliegue.member
}

# --- Freno de gasto: al llegar al tope se desconecta la facturacion del proyecto ---
resource "google_pubsub_topic" "gasto" { name = "gasto" }

resource "google_billing_budget" "tope" {
  billing_account = var.cuenta_facturacion
  display_name    = "${var.proyecto} tope"
  budget_filter {
    projects               = ["projects/${data.google_project.p.number}"]
    credit_types_treatment = "INCLUDE_ALL_CREDITS" # la capa gratuita llega como credito
  }
  amount {
    specified_amount { units = var.tope_soles } # moneda de la cuenta
  }
  dynamic "threshold_rules" {
    for_each = [0.2, 0.5, 1.0]
    content { threshold_percent = threshold_rules.value }
  }
  all_updates_rule { pubsub_topic = google_pubsub_topic.gasto.id }
}

resource "google_service_account" "freno" { account_id = "freno-de-gasto" }

resource "google_project_iam_member" "freno" {
  project = var.proyecto
  role    = "roles/billing.projectManager" # solo puede desvincular ESTE proyecto
  member  = google_service_account.freno.member
}

resource "google_storage_bucket" "codigo" {
  name                        = "${var.proyecto}-codigo"
  location                    = "US-CENTRAL1"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
}

data "archive_file" "freno" {
  type        = "zip"
  source_dir  = "${path.module}/freno"
  excludes    = ["test_freno.py", "__pycache__"]
  output_path = "${path.module}/.terraform/freno.zip"
}

resource "google_storage_bucket_object" "freno" {
  name   = "freno-${data.archive_file.freno.output_md5}.zip"
  bucket = google_storage_bucket.codigo.name
  source = data.archive_file.freno.output_path
}

resource "google_cloudfunctions2_function" "freno" {
  name     = "freno-de-gasto"
  location = var.region
  build_config {
    runtime     = "python312"
    entry_point = "frenar"
    source {
      storage_source {
        bucket = google_storage_bucket.codigo.name
        object = google_storage_bucket_object.freno.name
      }
    }
  }
  service_config {
    service_account_email = google_service_account.freno.email
    max_instance_count    = 1
    available_memory      = "256M"
    ingress_settings      = "ALLOW_INTERNAL_ONLY"
    environment_variables = { PROYECTO = var.proyecto }
  }
  depends_on = [google_project_iam_member.construccion]
  event_trigger {
    event_type            = "google.cloud.pubsub.topic.v1.messagePublished"
    pubsub_topic          = google_pubsub_topic.gasto.id
    service_account_email = google_service_account.freno.email
    retry_policy          = "RETRY_POLICY_RETRY"
  }
}

resource "google_cloud_run_service_iam_member" "freno" {
  service  = google_cloudfunctions2_function.freno.name
  location = var.region
  role     = "roles/run.invoker"
  member   = google_service_account.freno.member
}
