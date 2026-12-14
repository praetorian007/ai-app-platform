variable "name" {
  description = "The prefix for the alarms' names."
  type        = string
}

variable "cluster_name" {
  description = "The service's ECS cluster."
  type        = string
}

variable "service_name" {
  description = "The ECS service."
  type        = string
}

variable "desired_count" {
  description = "The number of tasks the service should run."
  type        = number
}

variable "load_balancer_arn_suffix" {
  description = "The load balancer's ARN suffix, as CloudWatch names it; null, with target_group_arn_suffix and response_time_seconds, for a worker that serves no requests."
  type        = string
  default     = null
}

variable "target_group_arn_suffix" {
  description = "The service's target group ARN suffix, as CloudWatch names it; null without a load balancer."
  type        = string
  default     = null

  validation {
    condition     = (var.target_group_arn_suffix == null) == (var.load_balancer_arn_suffix == null)
    error_message = "target_group_arn_suffix is given with load_balancer_arn_suffix, and only then."
  }
}

variable "alarm_topic_arn" {
  description = "The SNS topic the alarms notify, when they fire and when they clear."
  type        = string
}

variable "utilisation_percent" {
  description = "CPU and memory use, as a percentage, that raises an alarm after 15 minutes."
  type        = number
  default     = 80
}

variable "server_errors" {
  description = "Responses with a 5xx status from the service in 5 minutes that raise an alarm."
  type        = number
  default     = 10
}

variable "response_time_seconds" {
  description = "The p95 response time, in seconds, that raises an alarm after 15 minutes; null without a load balancer. Whether it is given decides whether the load balancer's alarms are made, so it is a value known when the plan is made, never one taken from a resource."
  type        = number
  default     = null

  validation {
    condition     = (var.response_time_seconds == null) == (var.load_balancer_arn_suffix == null)
    error_message = "response_time_seconds is given with load_balancer_arn_suffix, and only then."
  }
}
