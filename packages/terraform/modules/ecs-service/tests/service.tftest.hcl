# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {}

variables {
  name                = "app-dev-api"
  cluster_arn         = "arn:aws:ecs:ap-southeast-2:111122223333:cluster/app-dev"
  task_definition_arn = "arn:aws:ecs:ap-southeast-2:111122223333:task-definition/app-dev-api:1"
  desired_count       = 2
  subnet_ids          = ["subnet-0123456789abcdef0", "subnet-0123456789abcdef1"]
  security_group_ids  = ["sg-0123456789abcdef0"]
  target_group_arn    = "arn:aws:elasticloadbalancing:ap-southeast-2:111122223333:targetgroup/app-dev-api/0123456789abcdef"
  container_name      = "api"
  container_port      = 8000
}

run "private_and_rolled_back_on_failure" {
  command = plan

  assert {
    condition     = !aws_ecs_service.this.network_configuration[0].assign_public_ip
    error_message = "Tasks must have no public IP address."
  }

  assert {
    condition     = aws_ecs_service.this.deployment_circuit_breaker[0].enable && aws_ecs_service.this.deployment_circuit_breaker[0].rollback
    error_message = "A failed deployment must be rolled back by the circuit breaker."
  }

  assert {
    condition     = !aws_ecs_service.this.enable_execute_command
    error_message = "No one may open a shell in the tasks."
  }
}

run "behind_the_load_balancer_with_a_grace_period" {
  command = plan

  assert {
    condition     = length(aws_ecs_service.this.load_balancer) == 1 && aws_ecs_service.this.health_check_grace_period_seconds == 60
    error_message = "A service with a target group must register in it, with a health-check grace period."
  }
}

run "a_worker_has_no_load_balancer" {
  command = plan

  variables {
    name             = "app-dev-worker"
    target_group_arn = null
    container_name   = null
    container_port   = null
  }

  assert {
    condition     = length(aws_ecs_service.this.load_balancer) == 0
    error_message = "A worker must not register in any target group."
  }

  assert {
    condition     = aws_ecs_service.this.health_check_grace_period_seconds == null
    error_message = "A worker has no load balancer health check to wait for."
  }

  assert {
    condition     = !aws_ecs_service.this.network_configuration[0].assign_public_ip && aws_ecs_service.this.deployment_circuit_breaker[0].rollback
    error_message = "A worker must be private and rolled back on failure, like any service."
  }
}

run "a_target_group_needs_its_container" {
  command = plan

  variables {
    container_name = null
  }

  expect_failures = [var.container_name]
}

run "a_container_port_needs_a_target_group" {
  command = plan

  variables {
    target_group_arn = null
    container_name   = null
  }

  expect_failures = [var.container_port]
}
