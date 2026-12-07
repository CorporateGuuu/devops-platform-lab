output "cluster_name" {
  value = module.eks.cluster_name
}

output "kubeconfig_command" {
  value = "aws eks update-kubeconfig --region ${var.region} --name ${module.eks.cluster_name}"
}

output "db_endpoint" {
  value = module.rds.endpoint
}

output "db_secret_arn" {
  value = module.rds.master_user_secret_arn
}
