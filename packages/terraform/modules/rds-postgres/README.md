# rds-postgres

This module creates an RDS for PostgreSQL database (the template's 12-aws-deployment.md#database): private, encrypted at rest, TLS required, and with a master password RDS creates, keeps in Secrets Manager and rotates itself, so no password passes through Terraform or its state.


The parameter group sets `rds.force_ssl`, `ssl_min_protocol_version`, `log_connections`, `log_disconnections` and `log_error_verbosity`, which cannot be changed. `parameters` adds the application's own. For example, pgAudit is loaded through a static parameter, which takes effect at the instance's next restart:

```hcl
parameters = [
  { name = "shared_preload_libraries", value = "pgaudit", apply_method = "pending-reboot" },
  { name = "pgaudit.log", value = "ddl,role" },
]
```

## Logs

The PostgreSQL and upgrade logs go to CloudWatch, in log groups the module creates and keeps for `log_retention_days`.

PostgreSQL's `DETAIL` line quotes the row a failed statement was writing, which may hold personal data, so `log_error_verbosity` is `terse`: the log holds the message and the statement, but no `DETAIL`, `HINT`, `QUERY` or `CONTEXT`. The statement is logged as the client sent it. Values passed as parameters are not in it, but a value written into the SQL is, so a password is never written into a `CREATE ROLE` or `ALTER ROLE` statement in clear: send its SCRAM verifier, which `libpq` makes (`pgconn.encrypt_password` in psycopg).

An instance that already exists has log groups RDS created, and creating them again fails. Import them in the root, in the change that upgrades to this version:

```hcl
import {
  for_each = toset(["postgresql", "upgrade"])
  to       = module.database.aws_cloudwatch_log_group.this[each.key]
  id       = "/aws/rds/instance/{identifier}/${each.key}"
}
```

RDS creates a log group only when it first has something to write, so leave out one that does not exist.

## Usage

```hcl
module "rds_postgres" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/rds-postgres?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `identifier` | `string` | Yes | The database instance's identifier. |
| `database_name` | `string` | Yes | The database created in the instance. |
| `engine_version` | `string` | No | The PostgreSQL major version (Standard configuration default C-02). |
| `instance_class` | `string` | Yes | The instance class. |
| `allocated_storage` | `number` | Yes | Storage in GiB. |
| `multi_az` | `bool` | No | Whether the instance has a standby in another Availability Zone. |
| `subnet_ids` | `list(string)` | Yes | Private subnets in at least two Availability Zones. |
| `security_group_ids` | `list(string)` | Yes | The database's security groups. |
| `backup_retention_days` | `number` | Yes | Days of automated backups. |
| `deletion_protection` | `bool` | No | Whether the instance is protected from deletion; a final snapshot is also kept when true. Set it to false only for an environment whose data may be lost. |
| `kms_key_arn` | `string` | No | A customer-managed KMS key for storage, Performance Insights and the master password; null for AWS-managed keys. |
| `master_username` | `string` | No | The master user, used only to create the application's users. |
| `log_kms_key_arn` | `string` | No | A customer-managed KMS key for the logs, whose key policy lets CloudWatch Logs use it; null for CloudWatch's own encryption. |
| `log_retention_days` | `number` | No | Days the database's logs are kept in CloudWatch (Standard configuration default C-09). |
| `parameters` | `list(object({ name = string, value = string, apply_method = optional(string, "immediate") }))` | No | Further PostgreSQL parameters for the parameter group, each with its apply method: immediate, or pending-reboot for a static parameter such as shared_preload_libraries, which takes effect at the instance's next restart. The module's own (rds.force_ssl, ssl_min_protocol_version, log_connections, log_disconnections and log_error_verbosity) cannot be given. |

## Outputs

| Name | Description |
|---|---|
| `address` | The instance's host name, the API's DATABASE_HOST. |
| `port` | The instance's port. |
| `database_name` | The database's name, the API's DATABASE_NAME. |
| `identifier` | The instance's identifier, which CloudWatch metrics name. |
| `master_user_secret_arn` | The secret RDS keeps the master user's credentials in, which only the database initialisation task reads. |
