variable "name" {
  description = "The bucket's name, unique across AWS."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.name))
    error_message = "name must be a valid S3 bucket name."
  }
}

variable "kms_key_arn" {
  description = "A customer-managed KMS key to encrypt state with; null for S3-managed keys."
  type        = string
  default     = null
}

variable "noncurrent_version_days" {
  description = "Days an earlier version of a state file is kept, so a bad change can be undone."
  type        = number
  default     = 90

  validation {
    condition     = var.noncurrent_version_days >= 1
    error_message = "noncurrent_version_days must be at least 1."
  }
}

variable "policy_documents" {
  description = "Further IAM policy documents (JSON) merged into the bucket's policy with its TLS-only rule, such as statements denying the deploy roles a change of the bucket's encryption or policy."
  type        = list(string)
  default     = []
}

variable "deny_other_encryption_keys" {
  description = "Refuse a write that names any encryption but the bucket's own KMS key, as AWS documents. Needs kms_key_arn, and the S3 backend must name the same key (kms_key_id)."
  type        = bool
  default     = false

  validation {
    condition     = !var.deny_other_encryption_keys || var.kms_key_arn != null
    error_message = "deny_other_encryption_keys needs kms_key_arn."
  }
}
