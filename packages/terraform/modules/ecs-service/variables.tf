variable "name" {
  description = "The service's name."
  type        = string
}

variable "cluster_arn" {
  description = "The cluster the service runs in."
  type        = string
}

variable "task_definition_arn" {
  description = "The first task definition revision. Later ones are set by the deployment pipeline, and Terraform leaves them be."
  type        = string
}

variable "desired_count" {
  description = "The number of tasks."
  type        = number
}

variable "subnet_ids" {
  description = "Private subnets for the tasks, in at least two Availability Zones."
  type        = list(string)
}

variable "security_group_ids" {
  description = "The tasks' security groups."
  type        = list(string)
}

variable "target_group_arn" {
  description = "The load balancer target group the tasks register in; null, with container_name and container_port, for a worker that serves no requests."
  type        = string
  default     = null
}

variable "container_name" {
  description = "The container the load balancer forwards to; null without a target group."
  type        = string
  default     = null

  validation {
    condition     = (var.container_name == null) == (var.target_group_arn == null)
    error_message = "container_name is given with target_group_arn, and only then."
  }
}

variable "container_port" {
  description = "The port the load balancer forwards to; null without a target group."
  type        = number
  default     = null

  validation {
    condition     = (var.container_port == null) == (var.target_group_arn == null)
    error_message = "container_port is given with target_group_arn, and only then."
  }
}
