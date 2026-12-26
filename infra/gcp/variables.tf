variable "proyecto" { type = string }

variable "cuenta_facturacion" {
  type        = string
  description = "XXXXXX-XXXXXX-XXXXXX"
}

variable "region" {
  type    = string
  default = "us-central1" # capa gratuita de e2-micro y Cloud Run
}

variable "tope_soles" {
  type    = number
  default = 5
}

variable "github" {
  type        = object({ dueno_id = string, repos = list(string) })
  description = "ID numerico del dueno (no se puede suplantar con un repo del mismo nombre) y repos que pueden desplegar."
}

variable "imagenes" {
  type        = map(string)
  description = "Imagen inicial de web, buscador, pedidos y asistente. Despues las cambia el pipeline."
}

variable "servicios" {
  type        = map(object({ imagen = string, memoria = string }))
  default     = {}
  description = "Otros servicios sin estado, de un contenedor en el puerto 8080."
}

variable "con_base" {
  type        = map(object({ imagen = string, memoria = string, puerto = number, salud = string, env_firma = string }))
  default     = {}
  description = "Servicios con su propia base en el PostgreSQL compartido y una clave para firmar tokens."
}
