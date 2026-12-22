# web-acl

This module creates an AWS WAF web ACL for a CloudFront distribution (the template's 12-aws-deployment.md#edge): AWS's managed core rule set, known bad inputs and IP reputation list, and a rate limit per client IP on the API. A CloudFront web ACL lives in us-east-1, so the caller passes a provider for that region.

## Logs

The requests AWS WAF blocks or counts are logged to the CloudWatch log group `aws-waf-logs-{name}`, in us-east-1 with the web ACL, and kept for `log_retention_days`. They never reach the API, so its log does not have them. Requests AWS WAF allows are not logged here: the API logs its own, with a correlation ID.

The `Authorization`, `Cookie` and `X-CSRF-Token` headers are redacted. The rest of a blocked request is logged as sent, including the client's IP address, the path and the query string.

The identity that applies this needs `wafv2:PutLoggingConfiguration`, `logs:CreateLogDelivery`, `logs:PutResourcePolicy` and the others [AWS lists](https://docs.aws.amazon.com/waf/latest/developerguide/logging-cw-logs.html), which `wafv2` and `logs` in the permissions boundary's `allowed_services` include.

## Usage

```hcl
module "web_acl" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/web-acl?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | Yes | The web ACL's name. |
| `log_kms_key_arn` | `string` | No | A customer-managed KMS key in us-east-1 for the log, whose key policy lets CloudWatch Logs use it; null for CloudWatch's own encryption. |
| `log_retention_days` | `number` | No | Days the log of blocked and counted requests is kept (Standard configuration default C-09). |
| `rate_limit` | `number` | No | Requests per client IP in any 5 minutes to rate_limited_path_prefix before the client is blocked. |
| `rate_limited_path_prefix` | `string` | No | The path prefix the rate limit applies to, compared after the path is URL-decoded and normalised. |

## Outputs

| Name | Description |
|---|---|
| `arn` | The web ACL's ARN, which the distribution names. |
| `log_group_name` | The log group, in us-east-1, holding the requests AWS WAF blocked or counted. |
