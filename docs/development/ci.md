# GitHub Actions validation and release strategy

Refs #260. Develop validates the product; main builds and publishes the official product. The exact selected commit is validated even if its VERSION has already been published.

## Workflow map

| File / displayed name | Trigger | Responsibility |
| --- | --- | --- |
| validate-push.yml / Validate Push | Working branch push, excluding main/develop/tags | Current Python, Django tests/migrations and Pylint |
| validate-pr.yml / Validate Pull Request | PR targeting main or develop | Compatibility matrices, DependencyCheck, SonarCloud, conditional Docker and OCI checks |
| validate-develop.yml / Validate Develop | develop push or manual dispatch on develop | Compatibility tests, current Pylint, Docker/Compose and deployment guard tests, one temporary OCI build, runtime test and blocking scan |
| release.yml / Release | main push or manual dispatch on main | All main gates; one OCI build, optional source archive/SBOMs/report/checksums; Docker Hub, GitHub Release and demo |
| deploy-demo.yml / Deploy Demo | workflow_call only | Restricted remote rebuild and external HTTPS/digest verification in the Release run |
| publish-dev-image.yml / Publish Development Image | Manual branch dispatch | Single Buildx build/push to dev-* and dev-sha-*; no stable aliases |

Run names identify the branch/commit, PR number/title, or release commit. The deploy workflow inherits the caller's run. Working push and PR runs cancel stale executions. Permanent-branch and manual development publication runs are serialized with queue: max and do not cancel running work. Wrong-ref dispatches skip before any publication or secret use. The standalone SSH connectivity probe was removed; deployment restrictions and guard tests remain.

## Python and required checks

The single policy file is .github/ci-python-versions.json: current 3.14, supported 3.11–3.14. Django/migrations run across all supported versions on PR/develop/main; Pylint does so on PRs and uses current Python elsewhere. Matrix fail-fast is false and max-parallel remains 4. Branch push uses current only.

Exact required Actions contexts after the approved ruleset migration:

- Django (Python 3.11), Django (Python 3.12), Django (Python 3.13), Django (Python 3.14)
- Pylint (Python 3.11), Pylint (Python 3.12), Pylint (Python 3.13), Pylint (Python 3.14)
- DependencyCheck

Do not merge the Python retirement until ruleset 24039669 removes ONLY the two 3.10 contexts. Preserve integration_id 15368, strict checks and the separate SonarCloud code-scanning/code-quality rules. Never bypass required checks. Keep tag rulesets 1653501/1653502 unchanged. Local composite actions in .github/actions share implementation, not check contexts. SonarCloud retains its blocking Quality Gate and existing coverage scope; missing token fails internal PRs, fork PRs explicitly explain the unavailable analysis. Develop does not run SonarCloud.

## CI dependency reproducibility

CI installs exact Linux Python 3.11–3.14 package versions from `.github/requirements-ci*.txt` (including transitive dependencies), using `--no-deps` and binary wheels only. The optional Pylint and coverage groups remain separate. The installer verifies `requirements.txt` offline and runs `pip check`; update the locks with application dependency changes. The initial versions were observed in successful matrix runs. Production requirements and the Dockerfile are unchanged. Version locking is not a package-hash verification scheme.

## PR validation and path decisions

Detect Changes compares exact base/head SHA with NUL-delimited paths, including deletions and both sides of renames. Docker and OCI scopes are independent. See scripts/ci/detect_changes.py and its tests for authoritative patterns. Docker covers Dockerfile, Compose, docker/, deploy/, fixtures, selected demo/settings/URL files and relevant workflows/shared infrastructure. OCI covers Dockerfile, .dockerignore, requirements, docker/, publication/PR workflows and shared infrastructure. Documentation-only and unrelated application changes do not run these jobs. Shared-action/helper changes conservatively enable both checks.

- Docker Lint: Hadolint and all four Compose configurations.
- Test Deployment Scripts: shell syntax, unit tests and real disposable Docker guard tests.
- Build Image: candidate system checks and bundled reference framework/tag tests.
- Check OCI: local OCI build, immutable artifact roundtrip, manifest/digest-preserving copy, runtime import and Compose checks, Trivy and Syft output compatibility. This PR job does not block on HIGH/CRITICAL scan findings and never publishes. Its additional isolated handoff/runtime check is the non-publishing prototype for #260; measure its overhead and review the scope before final acceptance.

## Permanent-branch job graph

Validate Develop: Python Versions → Django matrix and Pylint; Docker Lint and Test Deployment Scripts are independent; Build Image → Test Image and Scan Image. The OCI is temporary only. No release assets, registry publication or deployment.

Release adds SonarCloud and Check Release Version. Check Release Version → Build Image (so a known incomplete remote publication cannot trigger a fresh candidate); Build Image → Test Image, Scan Image and Generate Image SBOM. Check Release Version → Build Tarball → Generate Source SBOM. Generate Checksums requires the tarball, both SBOMs and successful scan. Publish Image needs every mandatory validation, eligibility and checksums; Publish Release needs successful image publication and verified assets; Deploy Demo follows a successful new publication. Deploy Demo → Verify Deployment. Existing Git tag means no new release: application, configuration, OCI build, runtime and blocking scan still execute; release-only steps skip with the eligibility reason.

No mandatory gate uses always() to permit publication. Diagnostics/cleanup may use always() or failure(). All actions are pinned to full commit SHAs.

## OCI integrity and distribution

Buildx exports a single-platform OCI layout with OCI media types, provenance and automatic SBOM disabled (existing contract). scripts/ci/oci_candidate.py verifies the index, manifest/config media types, sizes and SHA-256 of every referenced blob. The uncompressed OCI tar and metadata are uploaded with compression-level 0 and retention of 14 days. The artifact name contains run ID, attempt and job; consumers use the immutable artifact ID and producer checksum, digest, version, SHA and attempt, not the latest similarly named artifact. A producer from an earlier attempt of the same run is allowed only with its original expected outputs. No cross-run or fork-to-release artifact reuse. Safe archive extraction rejects path traversal, duplicate entries and links. CLI commands accept only operation names and validated candidate identifiers; filesystem paths and the Docker runtime image are fixed by the workflow. Directory symlinks and non-regular input files are rejected. Missing, stale, malformed or tampered artifacts fail closed.

Test Image imports the verified OCI layout to Docker, checks exact configuration content and uncompressed layer identities (not equality of Docker ID and OCI manifest digest). If Docker reports a different image ID, a runtime-only local export verifies the imported configuration without changing the publication artifact, and the runtime container is checked against the actual Docker image ID, runs Django system checks, starts Compose with --no-build and no implicit pull of the web image, verifies expected root redirect/login/static HTTP status, logs failures and removes temporary volumes. The nginx base image is pulled as in the previous Compose path. Scan Image uses Trivy on the exact OCI layout and rejects malformed/empty reports and HIGH/CRITICAL vulnerabilities or reported secrets. Only a sanitized vulnerability report is uploaded; raw secret matches/configuration are not included. Generate Image SBOM uses Syft on the same OCI layout. Source SBOM derives from git archive of the exact selected SHA.

The OCI layout is the authoritative publication artifact. Only Docker Hub distributes images; GitHub artifacts are public-repository temporary exchanges, not release downloads. Additional registries can be implemented as independent jobs consuming and verifying the same OCI artifact; no rebuild is required. Publish Development Image retains the native one-job Buildx build/push path to avoid a pointless transfer.

Stable release tags: full semantic version, major.minor, major, latest. Prerelease: full prerelease version only. The existing metadata action generates tags; the publication helper validates the exact set, writes immutable version first and verifies each remote raw manifest digest with Skopeo --preserve-digests. Never overwrite a conflicting immutable version tag.

GitHub Release assets (VERSION without v):
- oxomium-VERSION.tar.gz
- oxomium-VERSION.sbom.cdx.json
- oxomium-VERSION-docker.sbom.cdx.json
- oxomium-VERSION-trivy.json
- SHA256SUMS (all four files)

The release notes bind source SHA, OCI digest, run ID and checksum file digest. The GitHub draft must match this identity. Existing uploaded assets are verified by API SHA-256; only missing assets are uploaded. An unexpected, incomplete or different asset blocks publication. No OCI image is a GitHub Release asset. Official reports/SBOMs remain with the release; temporary OCI/asset metadata expire after 14 days, diagnostic reports/logs after 30 days.

## Recovery and operational limitations

Use native failed-job retries on the original run. No custom state database. A fresh candidate is permitted before remote mutation. If the immutable version exists remotely without a matching Git tag, a fresh full run blocks before building; retry the original failed jobs with their original artifact IDs. The publish job checks a same-digest partial image and can resume the missing tag/aliases without rebuilding. A conflicting digest, missing artifact, unknown API state, conflicting draft or assets stops for maintainer-authorized recovery; no automated delete, clobber or overwrite. A full rerun after publication skips the release phases. A failed GitHub publish can be resumed from the matching original candidate; if the API mutation succeeded but the job lost its response, the same-run published release may be verified and its timestamp recovered without republishing. Draft listing visibility with a read-only token must be verified in the non-publishing harness; the write-scoped Publish Release job always rechecks the draft before any GitHub mutation. Docker and GitHub are not atomic.

As a conservative freshness rule, new publication and demo deployment require the selected SHA still be the main head. A newer main commit during a partial release blocks further mutations, even if VERSION is unchanged. Review the registry, draft, release, artifacts and run evidence before authorized manual recovery; do not retry an obsolete run. Demo verification may be retried alone; server-side restricted SSH, timestamp ordering, digest check, initialization and recovery remain unchanged. No deployment triggers on tags or release events. No automatic rollback or unrestricted deploy action.

A rollback of the workflow code requires reverting the applicable PR on develop and a separately authorized main rollout. Coordinate any Python/ruleset rollback, never bypass checks. Do not remove published releases or immutable version tags as part of workflow rollback.

## Permissions and diagnostics

Default contents: read; checkout credentials are not persisted. Only Publish Release has contents: write. Docker Hub credentials are used only for official image publication or the existing manual development publication. The deploy environment remains protected; external verification has no SSH key. PRs never publish or deploy. Job summaries contain trigger, ref, SHA, job result and Python version, matched paths/skip reason, OCI digest/size, report links and official release links where safe. Use Actions → workflow → named run → failed job → failed step/logs; artifacts are on the run summary.

## Local verification and acceptance

Run the existing Django, migration, Pylint, Hadolint and Compose checks described in CONTRIBUTING.md. CI helper tests: python -m unittest discover -s scripts/ci/tests. Validate YAML/action contracts with actionlint or equivalent (queue: max requires a current tool). Shell scripts: bash -n and ShellCheck. Use the PR Check OCI path for an isolated non-publishing OCI roundtrip; test mocked publication failures and registry conflicts. Do not trigger an actual release or demo solely to test #260.

Acceptance remains pending until actual PR required contexts, ruleset migration, isolated OCI/runtime/scan/SBOM and publication mock scenarios, measurements and independent QA/DevOps/architecture/AppSec reviews are recorded. See issue #260 for AC-01–AC-11 and baseline run links. Measure wall time, summed runner time and transfer size/time; no performance gain is claimed before measurement.

## References

- https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax
- https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency
- https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts
- https://docs.github.com/en/actions/tutorials/creating-a-composite-action
- https://docs.github.com/en/actions/reference/security/secure-use
- https://github.com/pep-un/Oxomium/rules/24039669
