# ecr-repository

This module creates an image repository: tags are immutable, so a tag always names the same build; every image is scanned when pushed; old images expire (the template's 12-aws-deployment.md#compute). A customer-managed key is optional (AWS-0033); without one, ECR encrypts with an AWS-managed key.

An environment in another account copies each release from `dev`'s repository into its own (the template's 13-delivery-pipeline.md). `pull_role_arns` names the roles that do it, such as each environment's deploy role: the repository's policy lets them read images (`ecr:BatchCheckLayerAvailability`, `ecr:BatchGetImage` and `ecr:GetDownloadUrlForLayer`) and nothing else. Without any, the repository has no policy.

## Usage

```hcl
module "ecr_repository" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/ecr-repository?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | Yes | The repository's name. |
| `keep_images` | `number` | No | How many of the most recent images to keep; older ones are expired. |
| `kms_key_arn` | `string` | No | A customer-managed KMS key; null for AWS-managed encryption. |
| `pull_role_arns` | `list(string)` | No | IAM roles, usually other accounts' deploy roles, that may pull this repository's images and do nothing else. Each role still needs ecr:GetAuthorizationToken in its own policy. |

## Outputs

| Name | Description |
|---|---|
| `url` | The repository's URL, to tag and push images to. |
| `arn` | The repository's ARN. |
| `name` | The repository's name. |
