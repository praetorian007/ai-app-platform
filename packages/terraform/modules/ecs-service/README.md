# ecs-service

This module creates a Fargate service, behind a load balancer or, for a worker that serves no requests, with none (the template's 10-architecture.md, Background processing), spread across Availability Zones, with no public IP addresses, and rolled back by the circuit breaker if a deployment fails. The pipeline owns the running task definition, so Terraform ignores later changes to it (the template's 12-aws-deployment.md#compute).


A service behind a load balancer gives `target_group_arn`, `container_name` and `container_port` together, and waits 60 seconds for its health check after each task starts. A worker gives none of them: it registers in no target group and has no health-check grace period. Give a worker its own security group, such as `service-security-groups`' `worker_id`, not the tasks' group, which admits the load balancer.

## Usage

```hcl
module "ecs_service" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/ecs-service?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | Yes | The service's name. |
| `cluster_arn` | `string` | Yes | The cluster the service runs in. |
| `task_definition_arn` | `string` | Yes | The first task definition revision. Later ones are set by the deployment pipeline, and Terraform leaves them be. |
| `desired_count` | `number` | Yes | The number of tasks. |
| `subnet_ids` | `list(string)` | Yes | Private subnets for the tasks, in at least two Availability Zones. |
| `security_group_ids` | `list(string)` | Yes | The tasks' security groups. |
| `target_group_arn` | `string` | No | The load balancer target group the tasks register in; null, with container_name and container_port, for a worker that serves no requests. |
| `container_name` | `string` | No | The container the load balancer forwards to; null without a target group. |
| `container_port` | `number` | No | The port the load balancer forwards to; null without a target group. |

## Outputs

| Name | Description |
|---|---|
| `name` | The service's name. |
