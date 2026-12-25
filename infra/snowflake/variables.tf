variable "cuota_creditos" {
  description = "Creditos mensuales maximos del resource monitor (el warehouse se suspende al llegar)."
  type        = number
  default     = 5

  validation {
    condition     = var.cuota_creditos > 0 && var.cuota_creditos <= 20
    error_message = "Mantener la cuota baja (1 a 20 creditos) en la cuenta de prueba."
  }
}
