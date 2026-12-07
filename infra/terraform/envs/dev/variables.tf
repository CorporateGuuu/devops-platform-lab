variable "region" {
  type    = string
  default = "us-east-1"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "owner" {
  description = "Team or person responsible, stamped on every resource by default_tags."
  type        = string
  default     = "platform-automation"
}
