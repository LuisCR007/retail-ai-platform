# La misma tienda en Kubernetes administrado (EKS), con RDS PostgreSQL y Valkey (compatible con Redis).
# Es un ambiente de ensayo: se crea, probar.sh lo mide y se destruye. Encendido cuesta cerca de US$0,35 por hora; apagado, nada.
terraform {
  required_version = ">= 1.9"
  backend "s3" {} # -backend-config=bucket=<bucket privado> -backend-config=key=tienda-eks.tfstate -backend-config=region=us-east-2
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.74.0" # publicada el 2026-11-23
    }
  }
}

variable "region" {
  type    = string
  default = "us-east-2"
}

variable "mi_ip" {
  description = "Unica direccion que puede hablar con la API de Kubernetes, p. ej. 203.0.113.7/32"
  type        = string
}

provider "aws" {
  region = var.region
  default_tags { tags = { proyecto = "tienda-eks" } }
}

# shortcut: red por defecto de la cuenta y nodos en subredes publicas, sin puertos abiertos hacia afuera; con datos reales, subredes privadas con NAT.
data "aws_vpc" "red" { default = true }
data "aws_subnets" "red" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.red.id]
  }
}

locals { servicios = toset(["buscador", "pedidos", "web", "asistente"]) }

resource "aws_ecr_repository" "imagen" {
  for_each             = local.servicios
  name                 = "tienda-${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
  image_scanning_configuration { scan_on_push = true }
}

# ---- Cluster ----
resource "aws_iam_role" "cluster" {
  name = "tienda-eks-cluster"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "eks.amazonaws.com" }
  }] })
}

resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_eks_cluster" "tienda" {
  name     = "tienda"
  version  = "1.36"
  role_arn = aws_iam_role.cluster.arn
  access_config {
    authentication_mode                         = "API"
    bootstrap_cluster_creator_admin_permissions = true
  }
  vpc_config {
    subnet_ids              = data.aws_subnets.red.ids
    endpoint_private_access = true
    public_access_cidrs     = [var.mi_ip]
  }
  depends_on = [aws_iam_role_policy_attachment.cluster]
}

resource "aws_iam_role" "nodo" {
  name = "tienda-eks-nodo"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ec2.amazonaws.com" }
  }] })
}

resource "aws_iam_role_policy_attachment" "nodo" {
  for_each   = toset(["AmazonEKSWorkerNodePolicy", "AmazonEKS_CNI_Policy", "AmazonEC2ContainerRegistryReadOnly"])
  role       = aws_iam_role.nodo.name
  policy_arn = "arn:aws:iam::aws:policy/${each.key}"
}

resource "aws_eks_node_group" "nodos" {
  cluster_name    = aws_eks_cluster.tienda.name
  node_group_name = "generales"
  node_role_arn   = aws_iam_role.nodo.arn
  subnet_ids      = data.aws_subnets.red.ids
  instance_types  = ["c7i-flex.large"]
  ami_type        = "AL2023_x86_64_STANDARD"
  scaling_config {
    min_size     = 2
    desired_size = 3
    max_size     = 4
  }
  depends_on = [aws_iam_role_policy_attachment.nodo, aws_eks_addon.red]
}

resource "aws_eks_addon" "red" {
  for_each     = toset(["vpc-cni", "kube-proxy"])
  cluster_name = aws_eks_cluster.tienda.name
  addon_name   = each.key
}

resource "aws_eks_addon" "extra" {
  for_each     = toset(["coredns", "metrics-server"])
  cluster_name = aws_eks_cluster.tienda.name
  addon_name   = each.key
  depends_on   = [aws_eks_node_group.nodos]
}

# ---- Datos: solo el cluster puede entrar ----
resource "aws_security_group" "datos" {
  name        = "tienda-datos"
  description = "PostgreSQL y Valkey, solo desde los nodos"
  vpc_id      = data.aws_vpc.red.id
}

resource "aws_vpc_security_group_ingress_rule" "datos" {
  for_each                     = { postgresql = 5432, valkey = 6379 }
  security_group_id            = aws_security_group.datos.id
  referenced_security_group_id = aws_eks_cluster.tienda.vpc_config[0].cluster_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = each.value
  to_port                      = each.value
}

# RDS y no Aurora: el plan gratuito de AWS no deja crear Aurora con esta configuracion. La aplicacion no cambia: es PostgreSQL.
resource "aws_db_instance" "bd" {
  identifier                  = "tienda"
  engine                      = "postgres"
  engine_version              = "17"
  instance_class              = "db.t4g.micro"
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  db_name                     = "tienda"
  username                    = "tienda"
  manage_master_user_password = true # la clave nace y vive en Secrets Manager
  vpc_security_group_ids      = [aws_security_group.datos.id]
  skip_final_snapshot         = true # ensayo con datos sinteticos
}

# Un nodo y no "serverless": el script de CacheStock toca dos claves a la vez y el modo cluster exige que vivan en la misma particion.
resource "aws_elasticache_replication_group" "cache" {
  replication_group_id       = "tienda"
  description                = "Cache de stock"
  engine                     = "valkey"
  node_type                  = "cache.t4g.micro"
  num_cache_clusters         = 1
  automatic_failover_enabled = false
  transit_encryption_enabled = true
  at_rest_encryption_enabled = true
  security_group_ids         = [aws_security_group.datos.id]
}

output "registro" { value = split("/", aws_ecr_repository.imagen["web"].repository_url)[0] }
output "bd" { value = aws_db_instance.bd.address }
output "secreto_bd" { value = aws_db_instance.bd.master_user_secret[0].secret_arn }
output "cache" { value = aws_elasticache_replication_group.cache.primary_endpoint_address }
