# service-alarms

This module creates the alarms for a service on ECS (the template's 12-aws-deployment.md#monitoring), from AWS's recommended set: fewer running tasks than wanted and sustained CPU or memory use, and, for a service behind a load balancer, server errors and slow responses. A worker that serves no requests gives none of `load_balancer_arn_suffix`, `target_group_arn_suffix` and `response_time_seconds`, and has the first three alarms alone. `response_time_seconds` decides which, because the load balancer's ARN suffix is not known until the load balancer exists, and the alarms are often planned before then. Each notifies the topic when it fires and when it clears.

## Usage

```hcl
module "service_alarms" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/service-alarms?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | Yes | The prefix for the alarms' names. |
| `cluster_name` | `string` | Yes | The service's ECS cluster. |
| `service_name` | `string` | Yes | The ECS service. |
| `desired_count` | `number` | Yes | The number of tasks the service should run. |
| `load_balancer_arn_suffix` | `string` | No | The load balancer's ARN suffix, as CloudWatch names it; null, with target_group_arn_suffix and response_time_seconds, for a worker that serves no requests. |
| `target_group_arn_suffix` | `string` | No | The service's target group ARN suffix, as CloudWatch names it; null without a load balancer. |
| `alarm_topic_arn` | `string` | Yes | The SNS topic the alarms notify, when they fire and when they clear. |
| `utilisation_percent` | `number` | No | CPU and memory use, as a percentage, that raises an alarm after 15 minutes. |
| `server_errors` | `number` | No | Responses with a 5xx status from the service in 5 minutes that raise an alarm. |
| `response_time_seconds` | `number` | No | The p95 response time, in seconds, that raises an alarm after 15 minutes; null without a load balancer. Whether it is given decides whether the load balancer's alarms are made, so it is a value known when the plan is made, never one taken from a resource. |

## Outputs

| Name | Description |
|---|---|
| `alarm_names` | The service's alarms, by what they watch: `running_tasks`, `cpu` and `memory`, and `server_errors` and `response_time` behind a load balancer. |
