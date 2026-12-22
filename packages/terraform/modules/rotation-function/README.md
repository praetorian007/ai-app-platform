# rotation-function

This module installs AWS's Secrets Manager single-user rotation function for PostgreSQL from the Serverless Application Repository through CloudFormation. The function's role cannot carry the permissions boundary, which decides where the module is used ([Where it is installed](#where-it-is-installed)).

## Usage

```hcl
module "rotation_function" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/rotation-function?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | Yes | The prefix for the stack and function names; the stack and the function are {name}-rotation, and the function's role {name}-rotation-*. |
| `application_id` | `string` | No | The Serverless Application Repository application holding AWS's rotation function. |
| `application_version` | `string` | No | The application's semantic version; null for the latest, which should then be pinned. |
| `cloudformation_role_arn` | `string` | No | The role CloudFormation uses to install the function, when an application's pipeline installs it; null when an operator installs it from the bootstrap. See [Where it is installed](#where-it-is-installed). |
| `region` | `string` | Yes | The region, for the Secrets Manager endpoint the function calls. |
| `subnet_ids` | `list(string)` | Yes | The private subnets the function runs in, to reach the database. |
| `security_group_ids` | `list(string)` | Yes | The function's security groups: allowed to the database, and to HTTPS for Secrets Manager. |
| `kms_key_arn` | `string` | No | The customer-managed key the secrets use, if any, so the function can decrypt them. |

## Outputs

| Name | Description |
|---|---|
| `function_arn` | The rotation function, which each rotated secret names. |
| `application_version` | The version of AWS's application installed; pin it in application_version. |

## Where it is installed

AWS publishes the Secrets Manager single-user rotation function for PostgreSQL as a Serverless Application Repository application, installed by CloudFormation, and its template creates the function's IAM role without a permissions boundary. An application's deploy role can create roles only with the boundary (the template's `12-aws-deployment.md`, account bootstrap), so it cannot install the function itself. There are two ways round that.

**From the account bootstrap (preferred).** An operator installs it with their own credentials, leaving `cloudformation_role_arn` unset. The environment's configuration takes the function's ARN as an input. No role without the boundary is then within a pipeline's reach. The function's security group is created before the function, so the bootstrap creates it too, and a new `application_version` is an operator's change.

**From the application's pipeline, through a CloudFormation role.** The bootstrap creates a role without the boundary, which only CloudFormation acting for the account can assume, and the pipeline passes it in as `cloudformation_role_arn`. The role should be able to create and change only the rotation function's role and function, named for the application, and read the application from the Serverless Application Repository.

The second way leaves a gap that naming the resources does not close. The deploy role must be able to pass the CloudFormation role, and can then give CloudFormation any template, not only AWS's. If the role may write inline policies to the function's role (`iam:PutRolePolicy`), such a template can create a role named `{name}-rotation-…` with any permissions, and a function that uses them. Whoever can run the deploy pipeline is then trusted with the account. Allowing the CloudFormation role only `iam:AttachRolePolicy`, limited to AWS's managed Lambda execution policies with the `iam:PolicyARN` condition, prevents that, but only works while AWS's template attaches managed policies and writes no inline ones.

Either way, the function's role is a departure from the rule that every role carries the boundary. An application using this module records the departure in an ADR of its own.
