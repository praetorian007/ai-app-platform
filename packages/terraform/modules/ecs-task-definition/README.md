# ecs-task-definition

This module creates a Fargate task definition with one container, logging to CloudWatch. The deployment pipeline registers later revisions with each build's image digest and the application's settings, so the revision Terraform creates is only the first (the template's 12-aws-deployment.md#compute).

## Usage

```hcl
module "ecs_task_definition" {
  source = "git::https://github.com/{platform-owner}/ai-app-platform.git//packages/terraform/modules/ecs-task-definition?ref={commit SHA}" # terraform-v{version}

  # The required inputs below
}
```

The commit is the one a release tag names, taken as [Using a module](../../README.md#using-a-module) describes.

Its tests, in `tests/`, run with `terraform test` against mocked providers.

## A read-only root filesystem

With `read_only_root_filesystem = true`, someone who gains control of the application cannot change its code or leave a program behind in the image's folders. It is off by default, because a container that writes to its root filesystem then fails.

An API that takes file uploads needs `/tmp`: FastAPI holds an upload of more than 1 MB in a temporary file, and answers 400 if it cannot. Give the path here:

```hcl
  read_only_root_filesystem = true
  writable_paths            = ["/tmp"]
```

Declare it in the image too, so the volume takes the folder's own permissions. AWS gives any other volume to root with mode `0755` ([Bind mounts](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/bind-mounts.html)):

```dockerfile
VOLUME ["/tmp"]
```

The deployment pipeline must keep the volumes when it registers a revision. `deploy-application` does from the first release after `workflows-v0.7.0`; an earlier one drops them, and the registration fails.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| `family` | `string` | Yes | The task definition's family. |
| `container_name` | `string` | No | The container's name. |
| `image` | `string` | Yes | The image the first revision runs. Later revisions are registered by the deployment pipeline with each build's digest. |
| `cpu` | `number` | Yes | CPU units for the task. |
| `memory` | `number` | Yes | Memory in MiB for the task. |
| `command` | `list(string)` | No | The command to run instead of the image's default; null for the default. |
| `container_port` | `number` | No | The port the container listens on; null for a task that serves nothing. |
| `health_check_command` | `list(string)` | No | The container health check's command, run in the container; null for none. |
| `environment` | `map(string)` | No | Settings given to the container, by name. None may be secret. |
| `secrets` | `map(string)` | No | Settings read from Secrets Manager at start-up, by name: each value is a secret's ARN, optionally with a JSON key (arn:...:key::). |
| `read_only_root_filesystem` | `bool` | No | Whether the container's root filesystem is read-only, so nothing can change the code it runs. The container can then write only to writable_paths, and ECS Exec does not work. |
| `writable_paths` | `list(string)` | No | Absolute paths the container may write to, each an empty volume that lasts as long as the task, such as /tmp. The image must declare each as a VOLUME; otherwise the volume belongs to root, and a non-root user cannot write to it. |
| `execution_role_arn` | `string` | Yes | The role ECS uses to pull the image, write logs and read the secrets. |
| `task_role_arn` | `string` | Yes | The role the application runs as. |
| `log_group_name` | `string` | Yes | The CloudWatch log group the container writes to. |
| `region` | `string` | Yes | The log group's region. |

## Outputs

| Name | Description |
|---|---|
| `arn` | The revision's ARN. |
| `family` | The task definition's family, which the pipeline registers new revisions in. |
| `container_name` | The container's name. |
