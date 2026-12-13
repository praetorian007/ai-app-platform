# terraform-state-bucket

This module creates the bucket holding Terraform state, with S3's native state locking (no DynamoDB table): versioned, encrypted, private and reachable only over TLS (the template's 12-aws-deployment.md#account-bootstrap). Access logging would need a second bucket (AWS-0089); CloudTrail records who changes state.


The bucket has one policy, which the module writes: its TLS-only rule, with any statements given in `policy_documents`. A write that brings its own encryption key (SSE-C) is refused.

The bucket's default encryption applies only to a write that names none; one naming S3's own keys or another KMS key is honoured. With `kms_key_arn` set, `deny_other_encryption_keys` adds the statements AWS documents to refuse such a write. Every writer must then name the bucket's key: the S3 backend sets `kms_key_id` to it, since `encrypt = true` alone names S3's own keys.

## Usage

```hcl
module "terraform_state_bucket" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/terraform-state-bucket?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | Yes | The bucket's name, unique across AWS. |
| `kms_key_arn` | `string` | No | A customer-managed KMS key to encrypt state with; null for S3-managed keys. |
| `noncurrent_version_days` | `number` | No | Days an earlier version of a state file is kept, so a bad change can be undone. |
| `policy_documents` | `list(string)` | No | Further IAM policy documents (JSON) merged into the bucket's policy with its TLS-only rule, such as statements denying the deploy roles a change of the bucket's encryption or policy. |
| `deny_other_encryption_keys` | `bool` | No | Refuse a write that names any encryption but the bucket's own KMS key, as AWS documents. Needs kms_key_arn, and the S3 backend must name the same key (kms_key_id). |

## Outputs

| Name | Description |
|---|---|
| `name` | The bucket's name, given to terraform init as the backend's bucket. |
| `arn` | The bucket's ARN. |
