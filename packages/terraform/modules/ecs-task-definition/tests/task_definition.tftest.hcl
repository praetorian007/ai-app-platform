# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {}

variables {
  family             = "app-dev-api"
  container_name     = "api"
  image              = "111122223333.dkr.ecr.ap-southeast-2.amazonaws.com/app-dev-api:initial"
  cpu                = 256
  memory             = 512
  container_port     = 8000
  environment        = { APP_ENVIRONMENT = "dev" }
  secrets            = { DATABASE_CREDENTIALS = "arn:aws:secretsmanager:ap-southeast-2:111122223333:secret:app-dev-runtime" }
  execution_role_arn = "arn:aws:iam::111122223333:role/app-dev-ecs-execution"
  task_role_arn      = "arn:aws:iam::111122223333:role/app-dev-api"
  log_group_name     = "/ecs/app-dev/api"
  region             = "ap-southeast-2"
}

run "one_fargate_container" {
  command = plan

  assert {
    condition     = aws_ecs_task_definition.this.network_mode == "awsvpc" && contains(aws_ecs_task_definition.this.requires_compatibilities, "FARGATE")
    error_message = "The task must run on Fargate."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.this.container_definitions)[0].environment == [{ name = "APP_ENVIRONMENT", value = "dev" }]
    error_message = "Settings must be passed as the container's environment."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.this.container_definitions)[0].secrets[0].valueFrom == "arn:aws:secretsmanager:ap-southeast-2:111122223333:secret:app-dev-runtime"
    error_message = "Secrets must be passed by ARN, never by value."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.this.container_definitions)[0].logConfiguration.logDriver == "awslogs"
    error_message = "The container must log to CloudWatch."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.this.container_definitions)[0].readonlyRootFilesystem == false && !can(jsondecode(aws_ecs_task_definition.this.container_definitions)[0].mountPoints) && length(aws_ecs_task_definition.this.volume) == 0
    error_message = "Without the new inputs, the container must be as it was."
  }
}

run "a_read_only_root_with_writable_paths" {
  command = plan

  variables {
    read_only_root_filesystem = true
    writable_paths            = ["/tmp", "/var/cache/app"]
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.this.container_definitions)[0].readonlyRootFilesystem
    error_message = "The root filesystem must be read-only."
  }

  assert {
    condition = jsonencode(jsondecode(aws_ecs_task_definition.this.container_definitions)[0].mountPoints) == jsonencode([
      { containerPath = "/tmp", readOnly = false, sourceVolume = "tmp" },
      { containerPath = "/var/cache/app", readOnly = false, sourceVolume = "var-cache-app" },
    ])
    error_message = "Each writable path must be mounted from a volume of its own, and be writable."
  }

  assert {
    condition     = toset([for volume in aws_ecs_task_definition.this.volume : volume.name]) == toset(["tmp", "var-cache-app"])
    error_message = "The task must have the volumes its mount points name."
  }
}

run "the_whole_root_cannot_be_writable" {
  command = plan

  variables {
    writable_paths = ["/"]
  }

  expect_failures = [var.writable_paths]
}

run "a_relative_path_is_refused" {
  command = plan

  variables {
    writable_paths = ["tmp"]
  }

  expect_failures = [var.writable_paths]
}
