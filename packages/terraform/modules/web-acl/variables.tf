variable "name" {
  description = "The web ACL's name."
  type        = string
}

variable "log_kms_key_arn" {
  description = "A customer-managed KMS key in us-east-1 for the log, whose key policy lets CloudWatch Logs use it; null for CloudWatch's own encryption."
  type        = string
  default     = null
}

variable "log_retention_days" {
  description = "Days the log of blocked and counted requests is kept (Standard configuration default C-09)."
  type        = number
  default     = 30
}

variable "rate_limit" {
  description = "Requests per client IP in any 5 minutes to rate_limited_path_prefix before the client is blocked."
  type        = number
  default     = 2000

  validation {
    condition     = var.rate_limit >= 10
    error_message = "rate_limit must be at least 10."
  }
}

variable "rate_limited_path_prefix" {
  description = "The path prefix the rate limit applies to, compared after the path is URL-decoded and normalised."
  type        = string
  default     = "/api/"
}
