# Planned with a mocked provider: no credentials and nothing created.
mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

variables {
  name              = "app-dev-uploads-111122223333"
  expire_after_days = 30
}

run "private_and_expiring" {
  command = plan

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.this.block_public_acls,
      aws_s3_bucket_public_access_block.this.block_public_policy,
      aws_s3_bucket_public_access_block.this.ignore_public_acls,
      aws_s3_bucket_public_access_block.this.restrict_public_buckets,
    ])
    error_message = "All public access must be blocked."
  }

  assert {
    condition     = [for rule in aws_s3_bucket_lifecycle_configuration.this.rule : rule.expiration[0].days if rule.status == "Enabled" && length(rule.expiration) > 0] == [30]
    error_message = "Objects must be deleted after expire_after_days."
  }
}

run "unfinished_uploads_are_deleted_even_when_objects_are_kept" {
  command = plan

  variables {
    expire_after_days = null
  }

  assert {
    condition     = [for rule in aws_s3_bucket_lifecycle_configuration.this.rule : rule.abort_incomplete_multipart_upload[0].days_after_initiation if rule.status == "Enabled" && length(rule.abort_incomplete_multipart_upload) > 0] == [7]
    error_message = "An unfinished upload must be deleted after 7 days."
  }

  assert {
    condition     = alltrue([for rule in aws_s3_bucket_lifecycle_configuration.this.rule : length(rule.expiration) == 0 && length(rule.noncurrent_version_expiration) == 0])
    error_message = "Objects and their earlier versions must be kept unless an expiry is given."
  }
}

run "earlier_versions_expire_when_asked" {
  command = plan

  variables {
    versioning                         = true
    expire_earlier_versions_after_days = 90
  }

  assert {
    condition     = [for rule in aws_s3_bucket_lifecycle_configuration.this.rule : rule.noncurrent_version_expiration[0].noncurrent_days if rule.status == "Enabled" && length(rule.noncurrent_version_expiration) > 0] == [90]
    error_message = "Earlier versions must be deleted after expire_earlier_versions_after_days."
  }
}

run "a_write_with_its_own_key_is_refused" {
  command = plan

  assert {
    condition     = toset(one(aws_s3_bucket_server_side_encryption_configuration.this.rule).blocked_encryption_types) == toset(["SSE-C"])
    error_message = "SSE-C must be blocked."
  }
}
