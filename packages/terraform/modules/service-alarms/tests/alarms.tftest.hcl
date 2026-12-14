# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {}

variables {
  name                     = "app-dev-api"
  cluster_name             = "app-dev"
  service_name             = "app-dev-api"
  desired_count            = 2
  load_balancer_arn_suffix = "app/app-dev-api/0123456789abcdef"
  target_group_arn_suffix  = "targetgroup/app-dev-api/0123456789abcdef"
  alarm_topic_arn          = "arn:aws:sns:ap-southeast-2:111122223333:alarms"
  response_time_seconds    = 0.5
}

run "every_alarm_notifies_the_topic" {
  command = plan

  assert {
    condition = alltrue([
      for alarm in [
        aws_cloudwatch_metric_alarm.running_tasks,
        aws_cloudwatch_metric_alarm.cpu,
        aws_cloudwatch_metric_alarm.memory,
        aws_cloudwatch_metric_alarm.server_errors[0],
        aws_cloudwatch_metric_alarm.response_time[0],
      ] : alarm.alarm_actions == toset([var.alarm_topic_arn]) && alarm.ok_actions == toset([var.alarm_topic_arn])
    ])
    error_message = "Every alarm must notify the topic when it fires and when it clears."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.running_tasks.threshold == 2 && aws_cloudwatch_metric_alarm.running_tasks.comparison_operator == "LessThanThreshold"
    error_message = "Fewer running tasks than wanted must raise the alarm."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.running_tasks.treat_missing_data == "breaching"
    error_message = "No running-task data at all, as when every task has stopped, must raise the alarm."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.response_time[0].extended_statistic == "p95" && aws_cloudwatch_metric_alarm.response_time[0].threshold == 0.5
    error_message = "The response-time alarm must watch p95 against the target."
  }
}

run "a_worker_is_watched_for_tasks_cpu_and_memory" {
  command = plan

  variables {
    name                     = "app-dev-worker"
    service_name             = "app-dev-worker"
    desired_count            = 1
    load_balancer_arn_suffix = null
    target_group_arn_suffix  = null
    response_time_seconds    = null
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.server_errors) == 0 && length(aws_cloudwatch_metric_alarm.response_time) == 0
    error_message = "A worker has no load balancer to alarm on."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.running_tasks.threshold == 1 && aws_cloudwatch_metric_alarm.running_tasks.treat_missing_data == "breaching"
    error_message = "A worker with fewer running tasks than wanted, or none, must raise the alarm."
  }

  assert {
    condition = alltrue([
      for alarm in [aws_cloudwatch_metric_alarm.running_tasks, aws_cloudwatch_metric_alarm.cpu, aws_cloudwatch_metric_alarm.memory] :
      alarm.alarm_actions == toset([var.alarm_topic_arn]) && alarm.dimensions.ServiceName == "app-dev-worker"
    ])
    error_message = "The worker's alarms must watch the worker and notify the topic."
  }

  assert {
    condition     = keys(output.alarm_names) == ["cpu", "memory", "running_tasks"]
    error_message = "The output must name the worker's three alarms."
  }
}

run "the_load_balancer_inputs_go_together" {
  command = plan

  variables {
    target_group_arn_suffix = null
  }

  expect_failures = [var.target_group_arn_suffix]
}

run "a_response_time_needs_a_load_balancer" {
  command = plan

  variables {
    load_balancer_arn_suffix = null
    target_group_arn_suffix  = null
  }

  expect_failures = [var.response_time_seconds]
}

run "the_alarms_plan_while_the_load_balancer_is_being_created" {
  command = plan

  module {
    source = "./tests/unknown-load-balancer"
  }

  providers = {
    aws = aws
  }

  assert {
    condition     = keys(output.alarm_names) == ["cpu", "memory", "response_time", "running_tasks", "server_errors"]
    error_message = "A service whose load balancer is not yet created must still plan all five alarms."
  }
}
