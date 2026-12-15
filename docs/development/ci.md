# GitHub Actions strategy

Oxomium validates integration on `develop` and manufactures the official product on `main`. Start in the repository [Actions tab](https://github.com/pep-un/Oxomium/actions), select the workflow and the run named after its branch, PR or release commit. The graph identifies the failed job; expand the named step for diagnostics. Job summaries record the revision, Python matrix, filter decisions, or image digest. The run's Artifacts section contains available diagnostic reports.

## Workflow map

| File / displayed name | Trigger | Jobs and purpose |
| --- | --- | --- |
| validate-push.yml / Validate Push | Working-branch push, excluding main/develop and tags | Python Versions → Django Tests and Pylint (current) |
| validate-pr.yml / Validate Pull Request | PR to main/develop | Python Versions → Django and Pylint matrices, SonarCloud; independent DependencyCheck and Detect Changes → conditional Docker Lint, Build Image, Test Deployment Scripts, Check OCI |
| validate-develop.yml / Validate Develop | develop push or dispatch on develop | Python Versions → Django matrix, Pylint current; Docker Lint, Test Deployment Scripts, Build Image → Test Image and Scan Image. No publication or SonarCloud |
| release.yml / Release | main push or dispatch on main | Full validation, Check Release Version, Build Image → Test Image, Scan Image and Generate Image SBOM; Build Tarball → Generate Source SBOM; Generate Checksums → Publish Image → Publish Release → Deploy Demo |
| deploy-demo.yml / Deploy Demo | Called by Release after successful publication | Restricted SSH reconstruction and external HTTPS/digest verification in the demo environment |
| publish-dev-image.yml / Publish Development Image | Manual dispatch on a branch | Buildx builds/pushes once; `dev-` and `dev-sha-` tags only, never latest |

Wrong-ref dispatches skip before any publishing credentials are used. Working-branch and PR runs cancel stale runs. Permanent-branch and publication workflows serialize with the native concurrency queue; up to 100 pending runs are supported. The called demo workflow uses its separate deployment group. External verification stays in the same deployment job to preserve a single protected environment operation and avoid another environment approval.

## Python policy and required checks

`.github/ci-python-versions.json` is the authoritative policy: current Python 3.14; supported 3.11–3.14. Sonar's compatibility configuration matches it. PRs run Django tests/migrations and Pylint on every supported version with fail-fast disabled and at most four simultaneous instances. Permanent branches run the full Django matrix and current Pylint; Sonar (current Python plus coverage and blocking Quality Gate) runs on PRs and main only.

The exact required PR contexts are Django (Python 3.11), Django (Python 3.12), Django (Python 3.13), Django (Python 3.14), Pylint (Python 3.11), Pylint (Python 3.12), Pylint (Python 3.13), Pylint (Python 3.14), and DependencyCheck. The separate SonarCloud code-scanning and code-quality rules remain. The maintainer must remove only the retired 3.10 contexts before merging, verify the remaining contexts and keep all other rules enforced.

Local composite actions share setup, pip cache/dependency installation, Django/Pylint, Sonar coverage, Docker/Compose lint and deployment tests without changing required job names. PRs never receive publication credentials. Internal PRs without SONAR_TOKEN fail; forks without secrets get an explicit notice.

## Conditional checks

Detect Changes compares exact PR base/head SHAs, treating renames as deletion plus addition. It reports independent Docker and OCI decisions. Docker paths include Dockerfile, .dockerignore, Compose, .env.example, docker/, deploy/, demo commands, fixtures, settings/URLs and relevant workflows. OCI paths include Dockerfile, .dockerignore, requirements.txt, docker/ and relevant workflows. Changes to shared actions and validation/publication scripts trigger the relevant checks. See `scripts/detect-validation-changes.sh` for the precise filters. An ordinary docs-only PR skips both.

Build Image on PRs tests Django system checks and bundled reference fixtures/tags; Check OCI independently validates the OCI manifest, digest-preserving copy, Trivy and Syft output compatibility (not the blocking release scan). Docker Lint checks all four Compose configurations. Test Deployment Scripts keeps the existing syntax, unit and disposable Docker guard tests. No PR contacts the demo server.

## Image transfer and validation

Buildx builds the OCI layout once on each permanent-branch run. The Build Image job records its exact revision, VERSION and manifest digest, and checks all referenced blob hashes. It uploads the layout as an immutable, uncompressed Actions artifact (14 days); native Buildx records also expire after 14 days. Consumers download the specific artifact ID from their direct dependency using download-artifact v8, which fails on archive digest mismatch. They check the revision, VERSION, manifest and config/layer SHA-256 digests again before using it. Missing or expired artifacts fail; never use another run's artifact. The native Actions upload/download logs report sizes and transfer times.

Test Image imports via Skopeo into the daemon, verifies root filesystem layer IDs and image configuration (using a temporary Docker export if the engine ID is not the config digest), runs Django system checks and starts Compose with `--no-build --pull never`. It verifies the actual running image ID, exact root redirect to login, and HTTP 200 on login/static assets. The runtime export is never published. Compose logs are retained on failure (30 days); temporary volumes are always removed. Scan Image scans the same OCI layout, rejects invalid reports and HIGH/CRITICAL vulnerabilities or secrets; only sanitized JSON is retained (30 days). The OCI manifest digest is not the Docker config digest.

## Release and recovery

**Maintainer decision: automatic official publication is disabled pending an approved read-only draft-check solution.** Check Release Version retains read-only permissions. GitHub only guarantees draft visibility with push access; its read response is not proof of no draft. The explicit `publication_allowed=false` output prevents Publish Image, Publish Release and Deploy Demo from running. All validation and eligible release packaging still run. Do not remove this gate without explicit maintainer approval. Manual development image publication is unaffected.

Check Release Version validates VERSION/tag and exact SHA. A previously tagged version still runs all validation but skips release-only packaging/publication. A conflicting draft, registry lookup error or already partially published version fails closed; the original failed run must be retried. The main Build Image job waits for this eligibility check to avoid manufacturing a new candidate after partial publication.

For new versions the source tarball is generated by git archive from the selected commit. Syft generates separate CycloneDX SBOMs from that tarball and the final OCI layout. Generate Checksums verifies the report formats and creates SHA256SUMS for all four assets:

- oxomium-VERSION.tar.gz
- oxomium-VERSION.sbom.cdx.json
- oxomium-VERSION-docker.sbom.cdx.json
- oxomium-VERSION-trivy.json

Once explicitly authorized, Publish Image requires every applicable quality, container, scan and asset gate to succeed. Docker Hub is the only official registry. Docker metadata-action computes the immutable version tag and moving stable aliases; prereleases never update stable aliases. Skopeo copies the exact OCI candidate with preserve-digests and verifies the remote manifest digest for every tag. No release image is rebuilt or exported from the daemon.

Publish Release is the only job with GitHub contents write permission. It downloads the validated assets by ID, checks SHA256SUMS, creates a draft with the exact source SHA and OCI digest, verifies any existing assets byte-for-byte, uploads only missing assets and verifies the exact asset set and remote bytes before publishing. It checks the resulting tag and publication timestamp. Deploy Demo receives the exact digest, SHA and timestamp, runs the existing constrained SSH operation and verifies HTTPS 200 with the expected digest; see [demo deployment](../demo-deployment.md).

- Retry **failed jobs** in the original run first; previously successful artifact-producing jobs retain their outputs. An existing immutable version tag must match the original candidate digest, not a new build.
- Do not use **rerun all jobs** or a new dispatch to recover a partially published release. If a candidate or report has expired, metadata conflicts, or main advanced, stop and request maintainer-authorized manual recovery. Never overwrite an immutable version or regress aliases.
- If the GitHub release was published but the job lost its response, retry only the failed publication job with its original artifacts; it verifies the release identity and remote bytes. If demo failed, retry the failed demo job only while the release SHA remains current on main. The server independently guards stale deployment and provides the authorized recovery procedure.
- Before a workflow cutover, ensure no prior publishing run is active. Roll back workflow changes by reverting the reviewed PR on develop and coordinating required-check policy with the maintainer; never deploy or merge as a test.

## Local checks and security

Use the commands in [CONTRIBUTING.md](../../CONTRIBUTING.md). Publication uses read-only tokens except Publish Release; Docker Hub credentials are restricted to official image publication and the existing manual development workflow. Actions are SHA-pinned, job timeouts bounded, and shared checkouts do not persist credentials. No `pull_request_target`, tag-push triggers, production credentials in artifacts or standalone SSH probe.

References: [workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax), [composite actions](https://docs.github.com/en/actions/tutorials/creating-a-composite-action), [artifacts](https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts), [concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency), [secure use](https://docs.github.com/en/actions/reference/security/secure-use).
