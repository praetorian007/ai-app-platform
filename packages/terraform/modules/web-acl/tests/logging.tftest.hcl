# Applied against a mocked provider, so the log group and web ACL have ARNs to compare; nothing is
# created in AWS.
mock_provider "aws" {
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:us-east-1:111122223333:log-group:aws-waf-logs-app-dev" }
  }
  mock_resource "aws_wafv2_web_acl" {
    defaults = { arn = "arn:aws:wafv2:us-east-1:111122223333:global/webacl/app-dev/00000000-0000-4000-8000-000000000001" }
  }
}

variables {
  name = "app-dev"
}

run "blocked_requests_are_logged_and_expire" {
  command = apply

  assert {
    condition     = aws_wafv2_web_acl_logging_configuration.this.resource_arn == aws_wafv2_web_acl.this.arn && toset(aws_wafv2_web_acl_logging_configuration.this.log_destination_configs) == toset([aws_cloudwatch_log_group.waf.arn])
    error_message = "The web ACL must log to its log group."
  }

  assert {
    condition     = startswith(aws_cloudwatch_log_group.waf.name, "aws-waf-logs-") && aws_cloudwatch_log_group.waf.retention_in_days == 30
    error_message = "AWS WAF writes only to a group whose name starts with aws-waf-logs-, and it must have a retention period."
  }

  assert {
    condition = alltrue([
      for filter in flatten([for logging in aws_wafv2_web_acl_logging_configuration.this.logging_filter : tolist(logging.filter)]) :
      filter.behavior == "KEEP" && filter.requirement == "MEETS_ANY" && toset(flatten([for condition in filter.condition : [for match in condition.action_condition : match.action]])) == toset(["BLOCK", "COUNT"])
    ]) && aws_wafv2_web_acl_logging_configuration.this.logging_filter[0].default_behavior == "DROP"
    error_message = "Only the requests AWS WAF blocks or counts must be logged."
  }
}

run "credentials_are_not_logged" {
  command = apply

  assert {
    condition = toset(flatten([
      for field in aws_wafv2_web_acl_logging_configuration.this.redacted_fields : [for header in field.single_header : header.name]
    ])) == toset(["authorization", "cookie", "x-csrf-token"])
    error_message = "The headers that carry a session or a token must be redacted."
  }
}

run "the_log_is_kept_as_long_as_asked" {
  command = apply

  variables {
    log_retention_days = 90
  }

  assert {
    condition     = aws_cloudwatch_log_group.waf.retention_in_days == 90
    error_message = "The retention period given must be used."
  }
}

run "the_logs_use_the_key_given" {
  command = apply

  variables {
    log_kms_key_arn = "arn:aws:kms:us-east-1:111122223333:key/00000000-0000-4000-8000-000000000001"
  }

  assert {
    condition     = aws_cloudwatch_log_group.waf.kms_key_id == var.log_kms_key_arn
    error_message = "The key given must encrypt the logs."
  }
}
