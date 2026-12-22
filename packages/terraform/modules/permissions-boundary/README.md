# permissions-boundary

This module creates a permissions boundary for every role an application's pipelines create or use. It allows the listed services, and IAM only to manage the application's own roles, each of which must carry this same boundary; nothing under it can remove or change the boundary, or change the protected roles. The policy document is also the deploy role's own permissions (see outputs).

## Usage

```hcl
module "permissions_boundary" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/permissions-boundary?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## What it stops, and what it does not

- A role under the boundary can create, change or delete only roles that carry the boundary, and none of the protected roles, including their trust policies.
- It can still pass any role whose name starts with `role_name_prefix`: IAM has no permissions boundary condition for `iam:PassRole`. A role without the boundary and with that prefix can therefore be given to a service in `allowed_services`. Give a role without the boundary a name outside the prefix unless a pipeline must pass it ([`rotation-function`](../rotation-function/README.md#where-it-is-installed) has the one such case).
- It does not separate environments or applications in the same account: `allowed_services` are allowed on every resource.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | Yes | The boundary policy's name. |
| `allowed_services` | `list(string)` | Yes | The AWS service prefixes roles under the boundary may use, such as ecs or s3. |
| `role_name_prefix` | `string` | Yes | Roles may create, change, pass and delete only roles whose names start with this, and only with this boundary. |
| `protected_role_names` | `list(string)` | Yes | Every role the account bootstrap creates, by name: the Terraform and deploy roles, and any role for CloudFormation. No role under the boundary may change them. |

## Outputs

| Name | Description |
|---|---|
| `arn` | The boundary policy's ARN, set as permissions_boundary_arn on every role. |
| `document` | The boundary's policy document, in JSON: the most a role under it can do, and so the deploy role's own permissions. |
