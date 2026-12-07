module "vpc" {
  source = "../../modules/vpc"

  name     = "platform-lab-${var.environment}"
  cidr     = "10.40.0.0/16"
  az_count = 3
}

module "eks" {
  source = "../../modules/eks"

  cluster_name        = "platform-lab-${var.environment}"
  kubernetes_version  = "1.31"
  private_subnet_ids  = module.vpc.private_subnet_ids
  node_instance_types = ["t3.large"]
  node_min_size       = 2
  node_max_size       = 4
}

module "rds" {
  source = "../../modules/rds"

  name                      = "platform-lab-${var.environment}"
  vpc_id                    = module.vpc.vpc_id
  private_subnet_ids        = module.vpc.private_subnet_ids
  allowed_security_group_id = module.eks.cluster_security_group_id
  multi_az                  = false
  deletion_protection       = false
}
