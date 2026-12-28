terraform {
  required_version = ">= 1.9"

  required_providers {
    kubernetes = { source = "hashicorp/kubernetes", version = "~> 3.6" }
    random     = { source = "hashicorp/random", version = "~> 3.9" }
  }
}

provider "kubernetes" {
  config_path    = "~/.kube/config"
  config_context = "k3d-cameraview"
}

variable "notify_url" {
  description = "Where short messages about motion and lost cameras go, for example https://ntfy.sh/<secret name>. Empty sends nothing."
  type        = string
  default     = ""
  sensitive   = true
}

resource "kubernetes_namespace_v1" "app" {
  metadata { name = "cameraview" }
}

resource "random_password" "db" {
  length = 24
  # The backend puts this password into a database URL without escaping it.
  special = false
}

resource "random_password" "media" {
  length  = 32
  special = false
}

resource "random_password" "jwt" { length = 48 }
resource "random_password" "admin" { length = 20 }
resource "random_password" "grafana" { length = 20 }
resource "random_id" "fernet" { byte_length = 32 }

resource "kubernetes_secret_v1" "backend" {
  metadata {
    name      = "backend"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
  data = {
    POSTGRES_PASSWORD  = random_password.db.result
    SECRET_KEY         = random_password.jwt.result
    DEFAULT_PASSWORD   = random_password.admin.result
    MEDIA_API_PASSWORD = random_password.media.result
    # Fernet needs padded base64, and b64_url leaves the padding out.
    ONVIF_CREDENTIAL_KEY = "${random_id.fernet.b64_url}="
    NOTIFY_URL           = var.notify_url
  }
}

resource "kubernetes_secret_v1" "grafana" {
  metadata {
    name      = "grafana"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
  data = {
    ADMIN_PASSWORD = random_password.grafana.result
  }
}
