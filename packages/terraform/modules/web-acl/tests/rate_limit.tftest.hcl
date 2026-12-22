# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {}

variables {
  name = "app-dev"
}

run "an_encoded_path_counts_towards_the_rate_limit" {
  command = plan

  assert {
    condition = jsonencode([
      for transformation in flatten([
        for rule in aws_wafv2_web_acl.this.rule : [
          for match in rule.statement[0].rate_based_statement[0].scope_down_statement[0].byte_match_statement : tolist(match.text_transformation)
        ] if rule.name == "RateLimitPerClient"
      ]) : "${transformation.priority} ${transformation.type}"
    ]) == jsonencode(["0 URL_DECODE", "1 NORMALIZE_PATH"])
    error_message = "The path must be decoded, then normalised, before it is compared with the prefix."
  }
}
