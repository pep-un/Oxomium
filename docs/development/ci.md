# Continuous Integration and Delivery Strategy

This document defines how Oxomium uses GitHub Actions and the responsibility of each workflow.

The design goal is to make the trigger and purpose of every workflow obvious from its filename while keeping pull-request checks compatible with the main branch ruleset.

## Python version source of truth

Python versions are defined once in `.github/ci-python-versions.json`:

- `current` is the Python version used for normal branch CI, Pylint/Sonar on `main`, and Sonar coverage;
- `supported` is the Django compatibility matrix enforced on pull requests and revalidated on `main`.

Each workflow starts with a small `Python version configuration` job that reads and validates this file. The current version must also be present in the supported list.

To adopt or retire a Python version, update this file first. Pull-request job names are generated from the supported matrix, so changing that list may require a coordinated update of the `main` ruleset required status checks.

## CI dependency reproducibility

CI installs exact Linux Python 3.11–3.14 package versions from `.github/requirements-ci*.txt` (including transitive dependencies), using `--no-deps` and binary wheels only. The optional Pylint and coverage groups remain separate. The installer verifies `requirements.txt` offline and runs `pip check`; update the locks with application dependency changes. The initial versions were observed in successful matrix runs. Production requirements and the Dockerfile are unchanged. Version locking is not a package-hash verification scheme.

## Workflow map

| Workflow | Trigger | Purpose | Python policy | Docker policy |
| --- | --- | --- | --- | --- |
| `.github/workflows/validate-push.yml` | Push to any branch except main and develop | Fast developer feedback | Current only | None |
| `.github/workflows/validate-pr.yml` | Pull request targeting main or develop | Compatibility and merge gate | All supported versions | Lint/config, demo guard tests and candidate build when Docker files change |
| `.github/workflows/ci-main.yml` | Push to main or develop; manual retry | Canonical post-merge integration validation | Django/migrations on all supported versions; Pylint/Sonar on current | Full build, security scan and smoke test |
| `.github/workflows/publish-dev-image.yml` | Manual `workflow_dispatch` | Explicit Docker Hub publication outside the release flow | N/A | Build and publish |
| `.github/workflows/release.yml` | Called by successful main integration CI | Build, scan, push image, attach artifacts to draft, publish immutable release, then call demo CD | N/A | Release build and publication |
| `.github/workflows/deploy-demo.yml` | `workflow_call` after successful release publication | Rebuild isolated demo with the published registry digest | N/A | Pull only; no build |

CI workflows are intentionally separated by event. A contributor should be able to infer when a workflow runs without first reading its YAML.

## Branch push CI

`validate-push.yml` runs on every push to a branch other than `main` or `develop`. Its purpose is fast feedback before or outside a pull request.

It runs Django tests, the migration consistency check and Pylint using the `current` Python version from `.github/ci-python-versions.json`.

Older runs for the same branch are cancelled when a newer commit is pushed, avoiding runner time on stale revisions.

## Pull-request CI

`validate-pr.yml` runs for pull requests targeting `main` or `develop` and is the merge gate.

It runs:

- Django tests and migration checks on every Python version in `supported`;
- Pylint on every Python version in `supported`;
- GitHub dependency review;
- SonarQube/SonarCloud analysis using the current Python version;
- Docker lint/config validation, demo guard tests and candidate build when Docker-related files changed.

The compatibility matrices use `fail-fast: false` so one incompatible version does not hide results from other supported versions.

### Required status checks

The target permanent-branch ruleset requires the following checks after the approved removal of the two Python 3.10 contexts. Do not merge this change before that administrative migration is verified:

- Django (Python 3.11)
- Django (Python 3.12)
- Django (Python 3.13)
- Django (Python 3.14)
- Pylint (Python 3.11)
- Pylint (Python 3.12)
- Pylint (Python 3.13)
- Pylint (Python 3.14)
- DependencyCheck

The ruleset also requires the SonarCloud code-analysis check produced by the SonarCloud integration.

These names must not be changed casually. When `supported` changes, update the ruleset together with the workflow matrix.

### Docker checks on pull requests

Pull requests with Docker-related changes build one candidate image for Django system checks. No image is published to an external registry, and no deployment environment or deployment credential is used.

A lightweight `Detect Docker-file changes` job enables `Docker Lint` only when the pull request changes:

- `Dockerfile`
- `.dockerignore`
- `compose.yaml`
- `docker/**`
- `deploy/**`
- `.env.example`
- demo initialization, readiness, fixture, settings and related CI/release workflow changes

The pull-request Docker job runs:

1. Hadolint on `Dockerfile`;
2. copy `.env.example` to the temporary CI `.env`;
3. validate the root `compose.yaml`;
4. validate both deployment Compose files under `deploy/docker/`;
5. validate the demo Compose definition, shell syntax and isolated demo regression tests (including real disposable volumes);
6. build one candidate image and run Django system checks.

OCI publication validation runs for relevant image and workflow changes. Full demo deployment is verified on the real server after publication; PRs do not contact that server.

Application-only changes and dependency-only changes do not run Docker checks in the pull request unless the change detector explicitly identifies a demo runtime dependency. The existing required check names are preserved.

## Main push CI

`ci-main.yml` runs on every push to `main` or `develop`, and can be dispatched manually. Sonar post-merge analysis remains on `main`; PR analysis covers both targets.

Django tests and migration checks run again on every Python version in `supported`, validating the exact integrated state of `main`. Pylint and Sonar use only the configured `current` Python version to avoid repeating low-value static-analysis work across the whole matrix.

Docker validation always runs on both permanent branches, regardless of which files changed. This validates the exact canonical commit after integration.

## Docker validation on main

The full Docker job proves that the repository can produce and run a deployable container without known HIGH or CRITICAL vulnerabilities.

Its stages are:

1. lint `Dockerfile` with Hadolint;
2. create the temporary CI `.env` from `.env.example`;
3. validate `compose.yaml` and the deployment Compose files, including demo, and check reconstruction script syntax;
4. build the Compose web image once;
4. run `python manage.py check` inside that image;
5. scan the validated image with Trivy;
6. fail on HIGH or CRITICAL findings;
7. start the already-built Compose stack with `--no-build`;
8. smoke-test the application root and an admin static asset;
9. tear the Compose stack down.

The Compose image is built once and reused for Django checks, Trivy and the regular smoke test.

## Security and reliability rules

All CI workflows follow these rules:

- `GITHUB_TOKEN` defaults to `contents: read`;
- third-party actions remain pinned to full commit SHAs;
- repository secrets are not exposed to fork pull requests;
- Sonar explicitly handles the absence of `SONAR_TOKEN` on forks; both scanner jobs wait for the Quality Gate and fail on a rejected or timed-out result. Django and host test directories are correctly classified as tests; coverage thresholds and existing production-source scope are unchanged;
- jobs have explicit timeouts;
- Python dependency caching uses `actions/setup-python` with `cache: pip`;
- stale branch and pull-request runs are cancelled with `concurrency`;
- no CI workflow uses `pull_request_target` to execute pull-request code.

## Why common jobs are not reusable workflows yet

GitHub recommends reusable workflows when workflows share the same implementation.

Oxomium currently protects `main` using exact status-check names. Moving Django or Pylint matrices behind reusable workflow calls can change the displayed check context and would require a coordinated ruleset migration.

For this refactor, preserving merge-gate compatibility is more important than eliminating YAML duplication. Shared Python policy is centralized in `.github/ci-python-versions.json`. Local composite actions share setup, Django, Docker/Compose and deployment test steps without changing required job contexts. PR change detection is implemented in `scripts/ci/detect_changes.py` and reports independently matched Docker/OCI paths.

## Maintaining the workflows

When adding a check, classify it first:

- every branch commit: `validate-push.yml`, only for cheap immediate feedback;
- before merge: `validate-pr.yml`;
- canonical integration verification: `ci-main.yml`;
- release/publication: `release.yml` or `publish-dev-image.yml`.

When changing Python support:

1. update `.github/ci-python-versions.json`;
2. validate the generated PR job names;
3. update the `main` ruleset required checks if the supported matrix changed;
4. merge only after the ruleset and matrix agree.

When adding a new required status check:

1. add and validate the job;
2. verify its exact check name in a pull request;
3. update the `main` ruleset;
4. only then remove or rename an old required check.

## Local equivalents

Before opening a pull request, use the current Python version from `.github/ci-python-versions.json`:

~~~bash
python manage.py test
python manage.py makemigrations --check --dry-run
pylint -E --load-plugins pylint_django \
  --django-settings-module=oxomium \
  --ignore-paths='.*/migrations/' \
  --ignore=__init__.py,manage.py \
  $(git ls-files '*.py')
~~~

For Docker-file changes:

~~~bash
cp .env.example .env
docker compose config --quiet
docker compose --project-directory . -f deploy/docker/system-nginx.yaml config --quiet
docker compose --project-directory . -f deploy/docker/integrated-nginx.yaml config --quiet
hadolint Dockerfile
~~~

The full Docker build, vulnerability scan and runtime smoke test are performed on `main`. The actual demo deployment is checked after release publication using HTTPS health and the expected image digest. The standalone SSH connectivity probe has been removed; deployment restrictions and guard tests remain.

## Publication and recovery

`VERSION` contains the intended version without the `v` prefix. A new version on `main` invokes the reusable release workflow only after all integration jobs pass. Existing Git tags are skipped, including the historical beta.2 migration baseline. Prereleases never update stable Docker aliases. Manual Docker builds use `dev-` tags.

Retry failed jobs from the original integration run. A draft for the same commit may be reused and its assets replaced before publication; published releases are never edited. A failed demo job can be retried separately. Docker and GitHub publication are not atomic; inspect registry and draft state before retrying a partially completed publication. Do not retry an obsolete version after a newer publication.

## References

- Workflow syntax and filtering: https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax
- Workflow trigger events: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
- Job conditions and skipped jobs: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions
- Required status check troubleshooting: https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks
- Reusable workflows: https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows
- Secure use of Actions: https://docs.github.com/en/actions/reference/security/secure-use
- Python caching: https://docs.github.com/en/actions/tutorials/build-and-test-code/python
- Dependency review: https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/reviewing-dependency-changes-in-a-pull-request
