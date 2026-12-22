# Changelog

Each version's changes that an application would notice. A breaking change is a new major version.

## 0.5.0

- `permissions-boundary`: a role under the boundary may delete or update a role, remove its policies, or change who can assume it, only when that role carries the boundary, as was already so for creating one or adding a policy. Before, a deploy role could rewrite the trust policy of a role without the boundary, such as the bootstrap's CloudFormation role. A plan shows the policy updated in place, applied by the bootstrap.
- **Breaking:** `permissions-boundary`: `protected_role_names` is required and cannot be empty. Without it a deploy role could rewrite its own trust policy. Name every role the bootstrap creates.
- `rotation-function`: `cloudformation_role_arn` is optional, so that an operator can install the function from the account bootstrap with their own credentials. The README describes what a pipeline that passes the CloudFormation role could do with it, and recommends the bootstrap. With the input set, nothing changes.
- `rds-postgres`: the parameter group sets `log_error_verbosity` to `terse`, so the database's log no longer holds an error's `DETAIL`, which quotes the row that failed and may hold personal data. `parameters` can no longer set it. A plan shows the parameter group updated in place; it needs no restart.
- `rds-postgres`: the module creates the log groups for the instance's logs, kept for the new input `log_retention_days`, 30 by default, and encrypted with the new input `log_kms_key_arn` where given. Before, RDS created them and they never expired. **An existing instance's log groups must be imported**, as the module's README shows, or the apply fails because they exist. Entries older than the retention period are then deleted. Destroying the database now also deletes its logs.
- `web-acl`: the requests AWS WAF blocks or counts are logged to a CloudWatch log group, `aws-waf-logs-{name}` in us-east-1, with the `Authorization`, `Cookie` and `X-CSRF-Token` headers redacted. The new input `log_retention_days` is how long it is kept, 30 days by default, `log_kms_key_arn` is an optional key to encrypt it with, and the new output `log_group_name` names it. Before, nothing recorded a blocked request beyond AWS WAF's own samples. A plan shows the log group and the logging configuration created. The identity that applies it needs the permissions the module's README lists.
- `web-acl`: the rate limit compares `rate_limited_path_prefix` with the path after decoding and normalising it. Before, a path such as `/%61pi/`, which the API reads as `/api/`, did not count towards the limit. A plan shows the web ACL updated in place.
- `ecs-task-definition`: the new input `read_only_root_filesystem` makes the container's root filesystem read-only, and `writable_paths` names the paths it may still write to, such as `/tmp`, each an empty volume. Both are off by default, and the container is then as it was. Use them with workflows 0.8.0 or later, whose `deploy-application` keeps a task definition's volumes. The module's README says what the image needs.

## 0.4.0

- `cdn-distribution`: the API's behaviour uses AWS's managed `CachingDisabled` cache policy instead of the module's own, so CloudFront neither caches an API response nor answers simultaneous requests with one response. `Authorization` now reaches the API through the origin request policy alone. A plan shows the distribution updated in place and the `{name}-api` cache policy destroyed. The identity that plans and applies needs `cloudfront:ListCachePolicies` and `cloudfront:GetCachePolicy`.
- `private-bucket`: the parts of an upload that never finished are deleted after 7 days in every bucket. Before, the rule was turned off in a bucket without `expire_after_days`. A plan shows the lifecycle configuration updated in place.
- `private-bucket`: the new input `expire_earlier_versions_after_days` deletes earlier versions for good, in a bucket with versioning. Without it they are kept, as before.

## 0.3.1

- `service-alarms`: whether the service is behind a load balancer, and so has the server-error and response-time alarms, is decided by `response_time_seconds`, a value known when the plan is made. In 0.3.0 it was decided by `load_balancer_arn_suffix`, which is not known until the load balancer exists, so a root that created the load balancer and the alarms in the same plan could not plan ("Invalid count argument"): every new environment, and every `terraform test` with a mocked provider (#98). Inputs and alarm addresses are unchanged, so a plan from 0.3.0 changes nothing. `response_time_seconds` is given as a value, never one taken from a resource.

## 0.3.0

Support for a worker, an ECS service that serves no requests, as the template's pattern for asynchronous work describes. Nothing changes for a service behind a load balancer.

- `ecs-service`: `target_group_arn`, `container_name` and `container_port` are optional, given together or not at all. Without them the service registers in no target group and has no health-check grace period.
- `service-security-groups`: with the new input `worker = true`, a worker's group with no ingress, out to the database and HTTPS only, which the database admits on its port. Its ID is the new output `worker_id`, null otherwise.
- `service-alarms`: `load_balancer_arn_suffix`, `target_group_arn_suffix` and `response_time_seconds` are optional, given together or not at all. Without them only the running-task, CPU and memory alarms are created, and `alarm_names` names those three. The server-error and response-time alarms are now counted. Terraform moves an existing service's two alarms to their new addresses itself, so a plan replaces neither.

## 0.2.0

- `ecr-repository`: the new input `pull_role_arns` names IAM roles, such as other accounts' deploy roles, that may pull the repository's images. The repository's policy grants them `ecr:BatchCheckLayerAvailability`, `ecr:BatchGetImage` and `ecr:GetDownloadUrlForLayer` and nothing else; each role still needs `ecr:GetAuthorizationToken` in its own policy. Without any, the repository has no policy, as before.
- `cdn-distribution`: the `/assets/*` behaviour and its cache policy are removed. The built files go through the default behaviour, whose cache policy keeps each file for the `max-age` it was uploaded with, up to a year, so they are cached as before, and a page under `/assets/` now reaches the web interface rather than the bucket's 403. A plan shows the distribution updated in place and the `{name}-assets` cache policy destroyed.
- `rds-postgres`: the new input `parameters` adds PostgreSQL parameters to the parameter group, each with its apply method, `immediate` (the default) or `pending-reboot` for a static parameter such as `shared_preload_libraries`. The module's own four cannot be given. Without any, the parameter group is unchanged.
- `terraform-state-bucket`: the new input `policy_documents` merges further statements into the bucket's policy with its TLS-only rule, as `private-bucket` already does. The new input `deny_other_encryption_keys`, with `kms_key_arn`, adds AWS's documented statements refusing a write under any encryption but the bucket's key; the S3 backend must then set `kms_key_id`.
- `terraform-state-bucket` and `private-bucket`: the encryption rule blocks SSE-C (`blocked_encryption_types = ["SSE-C"]`), which S3 has done on new buckets by default since April 2026. A plan shows the encryption configuration updated in place.
- `terraform-state-bucket` has tests, run with `terraform test` against mocked providers.

## 0.1.0

The first release: the modules the first application built, moved here unchanged apart from their documentation (the standard's work plan, Feature F03.3), with these changes:

- `rds-postgres`: `deletion_protection` defaults to `true`, so an instance is protected unless the application turns it off. Applications that set it are unaffected.
- `cdn-distribution`: the viewer security policy is the new input `minimum_tls_policy`, used when `certificate_arn` is set. It defaults to `TLSv1.2_2021`, as before, and also accepts `TLSv1.2_2025` and `TLSv1.3_2025` (TLS 1.3 only), which need an AWS provider that knows them (6.73 does).
- `internal-load-balancer`: the HTTPS listener uses `ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09`, AWS's recommended policy, instead of `ELBSecurityPolicy-TLS13-1-2-2021-06`. It drops TLS 1.2's CBC ciphers and adds quantum-safe key exchange for TLS 1.3. CloudFront still connects, over TLS 1.2 with ECDHE and AES-GCM. A plan shows the listener updated in place.
- `rds-postgres`: the parameter group sets `ssl_min_protocol_version` to `TLSv1.2`, so the minimum no longer depends on RDS's default. A plan shows the parameter group updated in place; the instance applies it without a restart.
