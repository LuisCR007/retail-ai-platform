terraform {
  required_version = ">= 1.9"
  backend "gcs" {} # terraform init -backend-config="bucket=<proyecto>-tfstate"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "= 8.12.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }
}

provider "google" {
  project               = var.proyecto
  region                = var.region
  user_project_override = true
  billing_project       = var.proyecto
}
