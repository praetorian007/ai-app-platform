# A Fargate service, spread across Availability Zones, with no public IP addresses, and rolled back by
# the circuit breaker if a deployment fails: behind a load balancer, or with none for a worker that
# serves no requests (the template's 10-architecture.md, Background processing). The pipeline owns the
# running task definition, so Terraform ignores later changes to it (the template's 12-aws-deployment.md#compute).
locals {
  behind_load_balancer = var.target_group_arn != null
}

resource "aws_ecs_service" "this" {
  name                              = var.name
  cluster                           = var.cluster_arn
  task_definition                   = var.task_definition_arn
  desired_count                     = var.desired_count
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = local.behind_load_balancer ? 60 : null
  enable_execute_command            = false
  propagate_tags                    = "SERVICE"

  network_configuration {
    subnets          = var.subnet_ids
    security_groups  = var.security_group_ids
    assign_public_ip = false
  }

  dynamic "load_balancer" {
    for_each = local.behind_load_balancer ? [1] : []
    content {
      target_group_arn = var.target_group_arn
      container_name   = var.container_name
      container_port   = var.container_port
    }
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [task_definition]
  }
}
