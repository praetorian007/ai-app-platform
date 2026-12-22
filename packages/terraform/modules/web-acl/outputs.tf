output "arn" {
  description = "The web ACL's ARN, which the distribution names."
  value       = aws_wafv2_web_acl.this.arn
}

output "log_group_name" {
  description = "The log group, in us-east-1, holding the requests AWS WAF blocked or counted."
  value       = aws_cloudwatch_log_group.waf.name
}
