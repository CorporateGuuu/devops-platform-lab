variable "name" {
  description = "Name prefix for every VPC resource."
  type        = string
}

variable "cidr" {
  description = "VPC CIDR block. Split into 16 subnets: public use the first, private start at index 8."
  type        = string
  default     = "10.40.0.0/16"
}

variable "az_count" {
  description = "Number of availability zones to spread subnets across."
  type        = number
  default     = 3

  validation {
    condition     = var.az_count >= 2 && var.az_count <= 4
    error_message = "Use 2 to 4 availability zones."
  }
}

variable "flow_log_retention_days" {
  description = "How long to keep VPC flow logs."
  type        = number
  default     = 90
}
