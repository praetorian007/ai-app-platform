# A caller whose load balancer is created in the same plan, as an application's root is in a new
# environment: the load balancer's ARN suffix is not known until it exists. Planned only, with the
# test's mocked provider.
resource "aws_lb" "this" {
  name                       = "app-dev-api"
  internal                   = true
  subnets                    = ["subnet-0123456789abcdef0", "subnet-0123456789abcdef1"]
  drop_invalid_header_fields = true
}

module "alarms" {
  source = "../.."

  name                     = "app-dev-api"
  cluster_name             = "app-dev"
  service_name             = "app-dev-api"
  desired_count            = 2
  load_balancer_arn_suffix = aws_lb.this.arn_suffix
  target_group_arn_suffix  = "targetgroup/app-dev-api/0123456789abcdef"
  alarm_topic_arn          = "arn:aws:sns:ap-southeast-2:111122223333:alarms"
  response_time_seconds    = 0.5
}

output "alarm_names" {
  description = "The alarms the module plans."
  value       = module.alarms.alarm_names
}
