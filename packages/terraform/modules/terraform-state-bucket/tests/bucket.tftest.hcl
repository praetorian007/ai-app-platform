# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

variables {
  name = "app-terraform-state-111122223333"
}

run "versioned_private_and_tls_only" {
  command = plan

  assert {
    condition     = aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled"
    error_message = "State must be versioned, so a bad change can be undone."
  }

  assert {
    condition     = aws_s3_bucket_public_access_block.state.block_public_policy && aws_s3_bucket_public_access_block.state.restrict_public_buckets
    error_message = "The state bucket must never be public."
  }

  assert {
    condition     = [for statement in data.aws_iam_policy_document.tls_only.statement : statement.sid] == ["DenyInsecureTransport"]
    error_message = "Without further inputs the policy must hold the TLS-only rule alone."
  }
}

run "a_write_with_its_own_key_is_refused" {
  command = plan

  assert {
    condition     = toset(one(aws_s3_bucket_server_side_encryption_configuration.state.rule).blocked_encryption_types) == toset(["SSE-C"])
    error_message = "SSE-C must be blocked."
  }
}

run "further_statements_are_merged_with_the_tls_rule" {
  command = plan

  variables {
    policy_documents = ["{\"Version\":\"2012-10-17\",\"Statement\":[{\"Sid\":\"DenyPolicyChanges\",\"Effect\":\"Deny\",\"Principal\":{\"AWS\":\"arn:aws:iam::111122223333:role/app-dev-deploy\"},\"Action\":\"s3:PutBucketPolicy\",\"Resource\":\"arn:aws:s3:::app-terraform-state-111122223333\"}]}"]
  }

  assert {
    condition     = data.aws_iam_policy_document.tls_only.source_policy_documents == var.policy_documents
    error_message = "The given documents must be merged into the bucket's policy."
  }

  assert {
    condition     = contains([for statement in data.aws_iam_policy_document.tls_only.statement : statement.sid], "DenyInsecureTransport")
    error_message = "The TLS-only rule must stay."
  }
}

run "writes_under_another_key_can_be_refused" {
  command = plan

  variables {
    kms_key_arn                = "arn:aws:kms:ap-southeast-2:111122223333:key/0f0e0d0c-0b0a-0908-0706-050403020100"
    deny_other_encryption_keys = true
  }

  assert {
    condition = anytrue([for statement in data.aws_iam_policy_document.tls_only.statement :
      statement.sid == "DenyWritesNotUnderTheBucketKey" && statement.effect == "Deny" && toset(statement.actions) == toset(["s3:PutObject"])
      && one(statement.condition).test == "StringNotEqualsIfExists" && toset(one(statement.condition).values) == toset(["aws:kms"])
    ])
    error_message = "A write naming any encryption but KMS must be refused."
  }

  assert {
    condition = anytrue([for statement in data.aws_iam_policy_document.tls_only.statement :
      statement.sid == "DenyWritesUnderAnotherKmsKey" && statement.effect == "Deny"
      && one(statement.condition).test == "ArnNotEqualsIfExists" && toset(one(statement.condition).values) == toset([var.kms_key_arn])
    ])
    error_message = "A write naming another KMS key must be refused."
  }
}

run "refusing_other_keys_needs_a_key" {
  command = plan

  variables {
    deny_other_encryption_keys = true
  }

  expect_failures = [var.deny_other_encryption_keys]
}
