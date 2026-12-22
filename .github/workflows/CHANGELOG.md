# Changelog

Each version's changes to the reusable workflows that an application would notice. A breaking change is a new major version.

## Unreleased

- `deploy-application` checks the run named in `build-run-id` before it downloads the build, and before it has any AWS credentials. The run must have succeeded, have been started by a push or by hand, and be of a commit on the default branch. Before, the `release` artifact of any run in the repository was deployed, including a pull request's. **A build whose run failed later, such as at the deployment to `dev`, is refused** until its failed jobs are rerun and pass. What the caller grants is unchanged.
- `deploy-application` stops unless the release's `image.txt` names an image in ECR by its digest. Before, it logged in to whichever registry the file named.
- `terraform-apply` takes the optional input `plan-role-arn`, a read-only role. With it, a job outside the GitHub Environment shows the plan in the run's summary before the environment asks for approval, and the apply stops if its own plan reads differently. Before, the plan was made only after the approval. The role must trust the branch the workflow runs on. Without the input, the workflow applies as it did, and shows a skipped "Plan" job.
- `deploy-application` keeps a task definition's volumes when it registers a new revision. Before, it left them out, so a revision whose container mounts one was refused.

## 0.7.0

- `deploy-application` labels a release with the commit it was built from. With `build-run-id`, `APP_VERSION` and the tag of an image copied to another account's repository named the deploying run's commit, so after a promotion or a rollback the health endpoint could name a commit that was not running. It is read from the build's run, so it is right for releases already built.
- `deploy-application` does not push an image whose digest is already in the environment's repository, where the immutable tag would refuse it.
- `deploy-application` stops where a task definition cannot be registered, and says why when a one-off task does not start. Before, it carried on and failed later.
- `build-application` builds the web interface in a job of its own, "Web build", without the `id-token` permission and before any AWS credentials exist. Before, the install and build scripts of its dependencies ran where the deploy role's credentials were set. The run gains a second artifact, `web-build`, kept for a day; `release` is unchanged, as are the inputs, the output and what the caller grants.

## 0.6.0

- `deploy-application` takes the optional input `further-services`: a JSON array of objects naming the Terraform outputs that hold each further service's name and task definition family, such as a worker's. Each family gets a new revision with the application's settings, and after the migrations every service, the API first, is updated before any is waited on. The deployment fails unless each rollout completes, and names each service that did not. A `further-services` that is not such an array, or names an output the root does not have, fails the deployment before anything is registered. Without it, only the API's service is updated, as before.

## 0.5.1

- `image-checks` keeps Trivy's vulnerability database in the GitHub Actions cache, by day, and fetches it in a step of its own, limited to 15 minutes, before the scan. The scan then uses that copy and has its own 15 minutes. Before, a slow download from Trivy's mirror used up the five minutes Trivy gives a whole run by default, and the scan failed with "context deadline exceeded" on an image with no findings. Inputs are unchanged.

## 0.5.0

- `python-checks` also sets `TEST_RUNTIME_DATABASE_URL` when `postgres-image` is set: the same test database as `TEST_DATABASE_URL`, as `{database-prefix}_runtime`. An application's tests run through it with the API's privileges. A caller whose tests do not read it is unchanged.

## 0.4.0

- `security-checks` takes a new optional input, `api-directory`. When it is set, the Code job installs the API from its lock file and runs the API platform package's Semgrep rules (`ai_app_platform.semgrep`, API 0.4.0) alongside `semgrep-config`, so every application gets the rules at the version it pins. A caller that does not set it is unchanged.

## 0.3.2

- `terraform-checks` leaves the modules Terraform downloaded into `.terraform` out of Trivy's misconfiguration scan (`--tf-exclude-downloaded-modules`). An application's modules are this repository's, scanned in its own checks; through a downloaded git source Trivy ignored their `#trivy:ignore` comments and failed on the reviewed exceptions in `permissions-boundary`. The scan still covers the application's own Terraform.

## 0.3.1

- `terraform-checks` reuses the provider it downloaded first for every configuration, including modules without a lock file, instead of downloading it again for each one. A root configuration's committed lock file is still checked.

## 0.3.0

- `traceability-check` is new: it runs the API platform package's traceability module (API package 0.2.0 or later) and fails on a cited ID that is not a requirement, a test that names none, or a trace report that is not current.

## 0.2.0

- `terraform-plan`, `terraform-apply`, `build-application` and `deploy-application` take the optional `github-environment` input, the GitHub Environment their job runs in, for its protection rules and the role's OIDC trust ([GitHub Environments](README.md#github-environments)). It defaults to empty, no environment, as before, so a caller that does not set it is unaffected.

## 0.1.0

The first release: the workflows the first application built, moved here unchanged apart from their header comments (the standard's work plan, Feature F03.3), with these differences from the first application's copies:

- `security-checks`: `lockfiles` is optional, and the dependency scan is skipped when it is empty.
- `web-checks`, `contract-check` and `build-application`: the `github-packages-scope` input reads that npm scope from GitHub Packages with the run's own token, so their jobs request `packages: read`, which the calling job grants.
- `workflow-checks` is new: actionlint, with shellcheck, from its image pinned by digest.
