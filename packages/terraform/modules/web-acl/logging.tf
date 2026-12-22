# A log of the requests AWS WAF blocks or counts. They never reach the API, whose own log holds every
# request it receives, so without this nothing records who was refused, for what, or when. Requests
# AWS WAF allows are left out: the API's are logged there, and an ordinary sign-in's address holds an
# authorisation code.
#
# AWS WAF writes only to a log group whose name starts with aws-waf-logs-, in the web ACL's own region.
# A customer-managed key is optional (AWS-0017); without one, CloudWatch encrypts it with its own key.
#trivy:ignore:AWS-0017
resource "aws_cloudwatch_log_group" "waf" {
  name              = "aws-waf-logs-${var.name}"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.log_kms_key_arn
}

resource "aws_wafv2_web_acl_logging_configuration" "this" {
  resource_arn            = aws_wafv2_web_acl.this.arn
  log_destination_configs = [aws_cloudwatch_log_group.waf.arn]

  logging_filter {
    default_behavior = "DROP"

    filter {
      behavior    = "KEEP"
      requirement = "MEETS_ANY"

      condition {
        action_condition {
          action = "BLOCK"
        }
      }

      condition {
        action_condition {
          action = "COUNT"
        }
      }
    }
  }

  # A blocked request can still carry a live session or token.
  dynamic "redacted_fields" {
    for_each = ["authorization", "cookie", "x-csrf-token"]

    content {
      single_header {
        name = redacted_fields.value
      }
    }
  }
}
