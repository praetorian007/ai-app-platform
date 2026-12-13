# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {}

variables {
  name = "app-dev-api"
}

run "immutable_and_scanned" {
  command = plan

  assert {
    condition     = aws_ecr_repository.this.image_tag_mutability == "IMMUTABLE"
    error_message = "Tags must be immutable, so a tag always names the same build."
  }

  assert {
    condition     = aws_ecr_repository.this.image_scanning_configuration[0].scan_on_push
    error_message = "Every image must be scanned when pushed."
  }
}

run "no_policy_without_pull_roles" {
  command = plan

  assert {
    condition     = length(aws_ecr_repository_policy.pull) == 0
    error_message = "Without pull roles the repository must have no policy."
  }
}

run "named_roles_may_only_pull" {
  command = plan

  variables {
    pull_role_arns = ["arn:aws:iam::111122223333:role/app-test-deploy", "arn:aws:iam::444455556666:role/app-prod-deploy"]
  }

  assert {
    condition     = length(jsondecode(aws_ecr_repository_policy.pull[0].policy).Statement) == 1
    error_message = "The policy must hold one statement."
  }

  assert {
    condition = jsondecode(aws_ecr_repository_policy.pull[0].policy).Statement[0].Principal.AWS == [
      "arn:aws:iam::111122223333:role/app-test-deploy", "arn:aws:iam::444455556666:role/app-prod-deploy"
    ]
    error_message = "The statement must name exactly the given roles."
  }

  assert {
    condition = jsondecode(aws_ecr_repository_policy.pull[0].policy).Statement[0].Action == [
      "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"
    ]
    error_message = "The named roles must be granted image reads and nothing else."
  }

  assert {
    condition     = jsondecode(aws_ecr_repository_policy.pull[0].policy).Statement[0].Effect == "Allow"
    error_message = "The statement must allow."
  }
}

run "pull_roles_must_be_role_arns" {
  command = plan

  variables {
    pull_role_arns = ["arn:aws:iam::111122223333:root"]
  }

  expect_failures = [var.pull_role_arns]
}
