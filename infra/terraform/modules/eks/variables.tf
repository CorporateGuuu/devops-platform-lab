variable "cluster_name" {
  type = string
}

variable "kubernetes_version" {
  description = "EKS control plane version. Upgrade one minor version at a time."
  type        = string
  default     = "1.31"
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "public_endpoint" {
  description = "Expose the API server publicly. Keep false for anything beyond a personal lab."
  type        = bool
  default     = false
}

variable "public_access_cidrs" {
  description = "CIDRs allowed to reach a public API endpoint."
  type        = list(string)
  default     = []
}

variable "node_instance_types" {
  type    = list(string)
  default = ["m6i.large"]
}

variable "node_min_size" {
  type    = number
  default = 2
}

variable "node_max_size" {
  type    = number
  default = 6
}

variable "log_retention_days" {
  type    = number
  default = 90
}
