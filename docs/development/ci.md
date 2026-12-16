# GitHub Actions strategy

Oxomium validates integration on `develop` and prepares release candidates on `main`. Start in the repository [Actions tab](https://github.com/pep-un/Oxomium/actions), select the workflow and the run named after its branch, PR or release commit. The graph identifies the failed job; expand the named step for diagnostics. Job summaries and filter logs identify the revision, Python matrix, filter decisions, or image digest. The run's Artifacts section contains available diagnostic reports.

## Workflow map

| File / displayed name | Trigger | Jobs and purpose |
| --- | --- | --- |
| validate-push.yml / Validate Push | Working-branch push, excluding main/develop and tags | Python Versions → Django Tests and Pylint (current) unless already covered by PR validation |
| validate-pr.yml / Validate Pull Request | PR to main/develop | Python Versions → Django and Pylint matrices, SonarCloud; independent DependencyCheck and Detect Changes → conditional Docker Lint, Test Deployment Scripts and Build Image → Test Image / Check OCI |
| validate-develop.yml / Validate Develop | develop push or dispatch on develop | Python Versions → Django matrix, Pylint current; Docker Lint, Test Deployment Scripts, Build Image → Test Image and Scan Image. No publication or SonarCloud |
| release.yml / Release | main push or dispatch on main | Full validation, Check Release Version, Build Image → Test Image, Scan Image and Generate Image SBOM; Build Tarball → Generate Source SBOM; Generate Checksums → Verify Release Candidate (temporary assets only; no publication) |
| deploy-demo.yml / Deploy Demo | Callable only; no caller while official publication is blocked | Restricted SSH reconstruction and external HTTPS/digest verification in the demo environment |
| publish-dev-image.yml / Publish Development Image | Manual dispatch on a branch | Buildx builds/pushes once; `dev-` and `dev-sha-` tags only, never latest |

Wrong-ref dispatches skip before any publishing credentials are used. Working-branch and PR runs cancel stale runs. Permanent-branch and development publication workflows serialize with the native concurrency queue; up to 100 pending runs are supported. The called demo workflow uses its separate deployment group. External verification stays in the same deployment job to preserve a single protected environment operation and avoid another environment approval.

## Python policy and required checks

`.github/ci-python-versions.json` is the authoritative policy: current Python 3.14; supported 3.11–3.14. Sonar's compatibility configuration matches it. PRs run Django tests/migrations and Pylint on every supported version with fail-fast disabled and at most four simultaneous instances. Permanent branches run the full Django matrix and current Pylint; Sonar (current Python plus coverage and blocking Quality Gate) runs on PRs and main only.

The exact required PR contexts are Django (Python 3.11), Django (Python 3.12), Django (Python 3.13), Django (Python 3.14), Pylint (Python 3.11), Pylint (Python 3.12), Pylint (Python 3.13), Pylint (Python 3.14), and DependencyCheck. The separate SonarCloud code-scanning and code-quality rules remain. The maintainer must remove only the retired 3.10 contexts before merging, verify the remaining contexts and keep all other rules enforced.

Local composite actions share setup, pip cache/dependency installation, Django/Pylint, Sonar coverage, Docker/Compose lint and deployment tests without changing required job names. PRs never receive publication credentials. Internal PRs without SONAR_TOKEN fail; forks without secrets get an explicit notice.

Django jobs use two workers on Python 3.11–3.13. Python 3.14 runs serially because Django 5.2 cannot clone SQLite databases with forkserver. On PRs and main the current Python job runs the suite once under coverage in a single process, appends the deployment tests and uploads coverage.xml. Sonar waits for the Django matrix and consumes the report from the same run. This saves one suite execution but can increase elapsed time. Compare runner minutes and wall time separately.

Working-branch pushes check for queued, running or successful Validate Pull Request runs on the same SHA and branch. API failure, a race before the PR run appears or no match keeps push checks enabled. The four Pylint checks on PRs remain required.

## Conditional checks

Detect Changes compares exact PR base/head SHAs, treating renames as deletion plus addition. It reports independent Docker and OCI decisions. Docker paths include requirements.lock, Dockerfile, .dockerignore, Compose, .env.example, docker/, deploy/, demo commands, fixtures, settings/URLs and relevant workflows. OCI paths include requirements.lock, Dockerfile, .dockerignore, requirements.txt, docker/ and relevant workflows. The SHA-pinned [paths-filter action](https://github.com/dorny/paths-filter/tree/ceb8a2b8f2d89434be7ff52d3de7ec3738c5cc9d) compares checked-out PR head to the event base SHA using Git (`token: ''`), with no rename detection and no extra token scope. Shared actions trigger both checks. The action logs the matched paths (or none) for each filter. An ordinary docs-only PR skips both. The glob policy is in `validate-pr.yml`; recursive extglobs also match Git filenames containing line breaks.

On PRs either filter triggers one Build Image job. Its immutable OCI candidate expires after one day. Test Image checks the imported layers, configuration, Django and bundled fixtures when the Docker filter matches. Check OCI runs Trivy and Syft when the OCI filter matches. Any critical vulnerability fails this check, including existing findings. Permanent branches also block high findings and scan secrets. BuildKit uses separate GitHub cache scopes for PRs, integration and release. A cache export failure is non-blocking. Docker Lint checks all four Compose configurations. Test Deployment Scripts keeps the existing syntax, unit and disposable Docker guard tests. No PR contacts the demo server.

## Image transfer and validation

Buildx builds the OCI layout once on each permanent-branch run. The Build Image job records its exact revision, VERSION and manifest digest, and uses Skopeo's digest-preserving copy into a new local layout to check every referenced blob. It uploads the layout as an immutable, uncompressed Actions artifact (14 days); native Buildx records also expire after 14 days. Consumers download the specific artifact ID from their direct dependency using download-artifact v8, which fails on archive digest mismatch. Consumers repeat the source comparison and Skopeo verification before using it; the fresh destination prevents skipping previously present blobs. Missing or expired artifacts fail; never use another run's artifact. The native Actions upload/download logs report sizes and transfer times.

Test Image imports via Skopeo into the daemon, verifies root filesystem layer IDs and image configuration (using a temporary Docker export; the engine ID is not necessarily the config digest), runs Django system checks and starts Compose with `--no-build --pull never`. It verifies the actual running image ID, exact root redirect to login, and HTTP 200 on login/static assets. The runtime export is never published. Compose logs are retained on failure (30 days); temporary volumes are always removed. Scan Image uses Trivy's native failure status for HIGH/CRITICAL vulnerabilities and a separate all-severity secret scan. Only the vulnerability-only JSON report is retained (30 days); the secret report stays on the ephemeral runner, never in an artifact or summary. JSON format checks remain blocking. The OCI manifest digest is not the Docker config digest.

## Measured PR costs (#260)

GitHub jobs API, one run per revision. Runner seconds sum non-skipped job durations. Elapsed time spans the first job start through the last completion. These samples differ in scope and runner load.

| Run | Jobs run | Runner seconds | Elapsed seconds |
| --- | ---: | ---: | ---: |
| [#262 baseline](https://github.com/pep-un/Oxomium/actions/runs/49372753056) | 17 | 1039 | 195 |
| [#268 before optimization](https://github.com/pep-un/Oxomium/actions/runs/49648285661) | 16 | 920 | 205 |
| [#268 c74bb8e](https://github.com/pep-un/Oxomium/actions/runs/49900581759) | 17 | 737 | 202 |

The last sample used 29% fewer runner seconds than #262 and finished 7 seconds later. Sonar waits for Django. The 42,890,915-byte OCI artifact took 8 and 5 seconds to download and validate in the two consumers. In the [failed run](https://github.com/pep-un/Oxomium/actions/runs/49899150071), open Build Image to see the Docker Hub 429 annotation. A failed build blocks both consumers. For path-based skips, inspect Detect Changes instead.

## Release and recovery

**Maintainer decision: automatic official publication is disabled pending an approved read-only draft-check solution.** Release has only read permissions and no registry credentials, publication jobs, or demo call. GitHub only guarantees draft visibility with push access; a read-only response cannot prove absence of a draft. Do not restore automatic publication without explicit approval. The manual development workflow is unaffected.

Check Release Version validates VERSION/tag and exact SHA. A previously tagged version still runs all validation but skips release-only packaging. New versions produce temporary validation assets, not official or resumable release candidates. Draft/registry conflict detection and partial-publication recovery must be solved and independently verified before restoring official publication.

For new versions Git archives the source commit, Syft generates both CycloneDX SBOMs, and SHA256SUMS covers the source tarball, source and image SBOMs, and versioned vulnerability report. These temporary assets expire after 14 days. The source and image SBOMs and report are checked before hashing. Never publish these temporary artifacts as official releases.

Verify Release Candidate waits for the full validation graph. It checks the artifact IDs against the current run, expiry and expected names, downloads by ID with digest enforcement, verifies the OCI image again, checks the four exact files against SHA256SUMS and compares the embedded tar commit with the checkout. The main tip must still match. Record the IDs and digest from the job summary. The PR Check OCI job also checks metadata and requires Skopeo to reject a damaged layer in a separate copy.

| Situation | Operator response |
| --- | --- |
| Failed verification before any publication | Retry failed jobs in the same run with the original artifacts. A full rerun creates new identities. |
| Missing artifact, expired ID, checksum failure or advanced main | Stop. Investigate the original run. Never substitute assets from another run. |
| Existing tag, incompatible draft or partial registry publication | Keep publication disabled. Reconcile the tag, draft target, original SHA, registry digest and asset hashes with the maintainer. Never overwrite the version. |
| Publication succeeded but demo failed | Retain the published release. Use the protected demo recovery procedure only after confirming the latest release and digest. Never rebuild to retry deployment. |

Retry failed jobs in the original validation run. Missing/expired artifacts fail rather than falling back to another run. Before any future publication cutover, verify no prior publishing run is active and obtain approval of the read-only preflight and immutable recovery design.

## Why commands remain

No new repository scripts in Bash, Python, or another language. Use existing tools and native action settings instead of maintaining orchestration code. The following command groups remain within YAML; most are existing checks extracted from the original workflows.

| Command group | Reason |
| --- | --- |
| Python version policy (`jq`, output/summary) | Keep the existing single version file, validate current membership, populate native matrices. |
| pip, Django, Pylint, coverage, Sonar | Existing dependency, application, migration, lint and quality-gate checks; no new application code. |
| Docker Compose config, shell syntax and existing unittest | Validate the actual Compose files and existing deployment guard tests. |
| Git, cmp, Skopeo, jq | Bind the one candidate to its exact source/version, validate OCI manifest media types and native digest-preserving copy. No home-grown blob hashing code. |
| Docker save/inspect, jq, tar, cmp | Verify the imported config and rootfs, including Docker manifest-ID/config-ID distinction, and actual running image. |
| Docker Compose, curl, grep | Preserve no-rebuild runtime, exact HTTP/redirect/static checks and named native failure/cleanup steps. |
| Trivy, jq | Native scanner thresholds and failure status; check report structure without exposing secret matches. |
| Git tag check, existing tag validator, git archive, jq, sha256sum | Existing tag eligibility and exact source archive; validate release asset formats and calculate their SHA-256 manifest. |
| Missing token notices, artifact/digest guard, summaries | Explicit fail-closed conditions or diagnostic messages; never grant a write token. |
| Existing constrained deploy commands | Preserve existing input validation, pinned SSH host key, restricted trigger and HTTPS/digest guard. Callable only, no automatic deployment. |

## Local checks and security

Use the commands in [CONTRIBUTING.md](../../CONTRIBUTING.md). All automatic validation uses read-only tokens; Docker Hub credentials are restricted to the existing manual development workflow. Actions are SHA-pinned, job timeouts bounded, and shared checkouts do not persist credentials. No `pull_request_target`, tag-push triggers, production credentials in artifacts or standalone SSH probe.

References: [workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax), [composite actions](https://docs.github.com/en/actions/tutorials/creating-a-composite-action), [artifacts](https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts), [concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency), [secure use](https://docs.github.com/en/actions/reference/security/secure-use).

## Python locks (#269)

Use CPython 3.11–3.14. Docker installs the runtime lock only. Lint and coverage add the CI lock. Both require wheels and verified hashes. The universal locks include platform markers and transitive dependencies (27,808 bytes combined initially). Use uv 0.13.9 and repeat the compile commands in their headers after editing requirements.txt or requirements-ci.in. For security updates append --upgrade-package NAME to the relevant command. Review version and hash changes, run the four Python jobs and rebuild Alpine before accepting updates. Install locally with:

```sh
python -m pip install --only-binary=:all: --require-hashes -r requirements.lock -r requirements-ci.lock
python -m pip check
```
