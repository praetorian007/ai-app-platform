# private-bucket

This module creates a private S3 bucket: encrypted, public access blocked, owner-enforced, reachable only over TLS, with an optional expiry for its objects. Access logging would need another bucket (AWS-0089), and a customer-managed key is optional (AWS-0132).


A write that brings its own encryption key (SSE-C) is refused. S3 has blocked it on new buckets by default since April 2026; the module states it, so a bucket made before then is covered too.

The parts of an upload that never finished are deleted after 7 days, whether or not objects expire.

## Usage

```hcl
module "private_bucket" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/private-bucket?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | Yes | The bucket's name, unique across AWS. |
| `kms_key_arn` | `string` | No | A customer-managed KMS key; null for S3-managed keys. |
| `versioning` | `bool` | No | Whether the bucket keeps earlier versions of objects. |
| `policy_documents` | `list(string)` | No | Further bucket policy documents, in JSON, merged with the TLS-only rule; for example a CloudFront read grant. |
| `expire_after_days` | `number` | No | Days after which objects are deleted; null to keep them. With versioning, the deleted object stays as an earlier version. |
| `expire_earlier_versions_after_days` | `number` | No | Days after which a replaced or deleted object's earlier version is deleted for good; null to keep them. Only a bucket that has had versioning has any. |

## Outputs

| Name | Description |
|---|---|
| `name` | The bucket's name. |
| `regional_domain_name` | The bucket's regional domain name, which a CloudFront origin names. |
| `arn` | The bucket's ARN. |
