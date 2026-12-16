# GitHub Actions

Open [Actions](https://github.com/pep-un/Oxomium/actions) and select the run by PR title or commit. Expand **Validate** on permanent branches to see the same read-only checks defined in `validate-pr.yml`. The caller's event and ref determine the checks. Only Release can write an official release.

| Workflow | Trigger | Work |
| --- | --- | --- |
| Validate Push | Working branch push | Django and Pylint on current Python, even if a PR exists |
| Validate Pull Request | PR to develop or main | Full Python matrix, DependencyCheck, SonarCloud and path-selected Docker checks |
| Validate Develop | develop push or dispatch | Shared validation, full image tests and scan, no publication |
| Release | main push or dispatch | Shared validation with SonarCloud, version check, packaging and automatic publication on eligible pushes |
| Deploy Demo | Called by Release | Protected SSH deployment and HTTPS verification |
| Publish Development Image | Manual branch dispatch | Docker Hub development tags only |

## Shared validation

The Python matrix reads [the version policy](../../.github/ci-python-versions.json). Keep all nine PR contexts required: Django and Pylint for 3.11 through 3.14 and DependencyCheck. Remove only the two retired 3.10 requirements from branch rules. Retain the separate Sonar rules. Permanent branches run all four Django jobs and current Pylint. See [dependency locks](python-locks.md).

Django uses two workers except on Python 3.14, where Django 5.2 cannot clone SQLite with forkserver. PRs and main collect coverage in the current Python job, including deployment tests. SonarCloud consumes coverage.xml after the matrix succeeds. Fork PRs skip SonarCloud because secrets are unavailable.

On PRs, inspect **Detect Changes** for exact head/base path decisions. Docker changes run Dockerfile and Compose checks plus deployment guard tests in one job. Either filter triggers one OCI build. Docker paths run the image and bundled framework tests. OCI paths run the corrupt-layer rejection test, Trivy (critical findings block) and Syft. Documentation alone skips both. Permanent branches always run Docker checks, image tests and blocking scans.

Build Image records the revision, VERSION and manifest digest. The immutable OCI artifact expires after one day on PRs and 14 days on permanent branches. Consumers check the run, artifact ID, expiry, archive digest and source, then copy into a fresh OCI layout with Skopeo to verify all blobs and the expected digest. Missing artifacts fail closed.

Test Image compares the imported configuration and layers. Permanent branches also verify Compose uses that exact image without rebuilding, check the login redirect, login form and static asset, and clean up volumes. Failed Compose logs and vulnerability reports expire after 30 days. Scan Image blocks high and critical vulnerabilities and all secret findings. Raw secret reports stay on the runner.

## Measured PR costs (#260)

GitHub jobs API, one run per revision. Runner seconds sum non-skipped job durations. Elapsed time spans the first job start through the last completion. These samples differ in scope and runner load.

| Run | Jobs run | Runner seconds | Elapsed seconds |
| --- | ---: | ---: | ---: |
| [#262 baseline](https://github.com/pep-un/Oxomium/actions/runs/49372753056) | 17 | 1039 | 195 |
| [#268 before optimization](https://github.com/pep-un/Oxomium/actions/runs/49648285661) | 16 | 920 | 205 |
| [#268 c74bb8e](https://github.com/pep-un/Oxomium/actions/runs/49900581759) | 17 | 737 | 202 |

The last sample used 29% fewer runner seconds than #262 and finished 7 seconds later. Sonar waits for Django. The 42,890,915-byte OCI artifact took 8 and 5 seconds to download and validate in the two consumers. In the [failed run](https://github.com/pep-un/Oxomium/actions/runs/49899150071), open Build Image to see the Docker Hub 429 annotation. A failed build blocks both consumers. For path-based skips, inspect Detect Changes instead.

## Release and recovery

A push to the tip of `main` with a new `VERSION` publishes automatically after every mandatory job passes. No approval step is added. An existing Git tag skips packaging, publication and deployment. Manual dispatch validates and can package an untagged version without publishing it. Branches and PRs never publish official releases.

**Package source, SBOMs and checksums** prepares one asset bundle on a read-only runner. **Verify and Publish Release** groups the remote writes into one retryable job. It alone gets `contents: write` to see drafts and publish releases. It retrieves both artifacts by their immutable IDs, checks run, expiry, SHA, OCI digest, exact filenames and checksums, and verifies the main tip. GitHub retains the candidate and packaged assets for 14 days.

1. Reserve a draft for the exact tag, commit and repository. Only a workflow-created draft with the matching marker and bot author may be replaced. Refuse ambiguous drafts and existing version images without a matching draft.
2. On retry remove all files from that draft, regenerate release notes and upload the source tarball, two CycloneDX SBOMs, versioned Trivy report and SHA256SUMS. Check all five uploaded digests.
3. Copy the verified OCI layout to Docker Hub with digest preservation and verify each remote manifest. A prerelease gets only its version tag. A stable version also updates major.minor, major and latest. Refuse a lower stable series. Recheck main before each copy.
4. Publish the draft, check the tag SHA and pass the published timestamp, source SHA and digest to Deploy Demo. The protected demo job checks main again, rebuilds disposable data and verifies HTTPS and the running digest.

## Retry and recovery

Open the failed Release run in Actions and select **Re-run failed jobs**. The first publication is automatic. Skopeo retries transient transfers. There is no unbounded retry of remote writes.

| Failure | Expected behavior |
| --- | --- |
| Interrupted draft upload or Docker push | The publication job repeats from the original artifacts. It replaces the draft files and rewrites all intended Docker tags. No second image build. |
| GitHub publication failed | The draft stays private. Docker tags may already be visible. Retry the failed job to converge the two services. There is no atomic commit across registries. |
| GitHub accepted publication but its response was lost | The failed job verifies the existing release, uploaded files, tags and digest before continuing. It does not delete a public release. |
| Demo or HTTPS check failed | Retry failed jobs to run the protected deployment again with the same published identity. No release changes are needed. See [demo recovery](../demo-deployment.md). |
| Expired or damaged artifact, advanced main, foreign draft, mismatched SHA or conflicting tag | Stop for maintainer reconciliation. Check the original job summary and registry digests. Never substitute another run's files or force-move a public Git tag. |

Avoid **Re-run all jobs** for recovery. It can rebuild a candidate for an unpublished version. A fresh run skips an already tagged version. To correct a completed release, increment VERSION and ship the corrected code. Do not write to the registry or edit drafts manually while a release is running.
