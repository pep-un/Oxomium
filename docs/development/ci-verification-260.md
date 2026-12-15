# Issue #260 — engineering verification record

Status: draft; maintainer acceptance and independent review pending. No actual publication, release, demo deployment, merge or ruleset bypass was performed for this issue.

## Baselines (2026-12-14)

| Run | Expanded jobs | Elapsed from first start to final completion | Summed active job seconds |
| --- | ---: | ---: | ---: |
| [Branch push](https://github.com/pep-un/Oxomium/actions/runs/49372734632) | 3 | 89 s | 125 s |
| [PR #262](https://github.com/pep-un/Oxomium/actions/runs/49372753056) | 18 (17 successful, 1 skipped) | 195 s | 1039 s |
| [Release beta.3 and demo](https://github.com/pep-un/Oxomium/actions/runs/49087264408) | 13 | 706 s | 1093 s |

The sum is not billing minutes. [Failed PR baseline](https://github.com/pep-un/Oxomium/actions/runs/49371079315) has failures in all five Django matrices and Sonar coverage; UI click counts still need manual verification.

## Observed implementation evidence (2026-12-15)

- [#264 branch push](https://github.com/pep-un/Oxomium/actions/runs/49539312434): success.
- [#264 PR run](https://github.com/pep-un/Oxomium/actions/runs/49539344452): nine target required Actions contexts succeeded, Docker Lint/Build Image/Test Deployment Scripts/Check OCI succeeded; SonarCloud Quality Gate failed (new-code security rating C, required A). [Sonar details](https://sonarcloud.io/dashboard?id=pep-un_Oxomium&pullRequest=264). Do not weaken the gate. Detailed annotations were not available through the connector.
- [#265 branch push](https://github.com/pep-un/Oxomium/actions/runs/49539726702): success. Stacked PR targets a temporary branch, so the permanent PR trigger does not run until retargeted.
- [#266 first branch push](https://github.com/pep-un/Oxomium/actions/runs/49541480114): success, including helper tests. [First PR run](https://github.com/pep-un/Oxomium/actions/runs/49541493188): nine target required contexts succeeded; Docker/guard checks succeeded. OCI transfer and Skopeo digest-preserving copy succeeded. Runtime import check failed on Docker ID/config digest equivalence; the follow-up commit 0e2ab42c80b2b3d9127f3389abd45a9379a3c0eb verifies actual exported configuration instead. Do not mark runtime acceptance until a rerun passes.
- [OCI prototype artifact](https://github.com/pep-un/Oxomium/actions/runs/49541493188/artifacts/16879358662): 41,667,169 bytes (~39.7 MiB), 14-day retention. Upload action ~2.2 s, download action 2.65 s; measured in the same runner PR harness, not cross-runner release performance. Manifest raw SHA-256 remained identical across local OCI copy. Split-run transfer/total runner cost still to measure.

## Security correction checkpoint

- [Successful non-publishing OCI run](https://github.com/pep-un/Oxomium/actions/runs/49542648169/job/152535711943): all OCI transfer/copy, runtime/HTTP, Trivy and Syft validation steps passed.
- [Verification branch push](https://github.com/pep-un/Oxomium/actions/runs/49542678406): all jobs passed after correcting the shell syntax error.
- [SonarCloud review on #266](https://github.com/pep-un/Oxomium/pull/266#pullrequestreview-6351231921): 14 high findings related to arbitrary CLI paths and Docker arguments, one medium finding related to unlocked Python dependencies. The CLI now accepts fixed operation names and validated candidate identifiers only. Workflow-owned directories, the fixed local image, regular-file and symlink checks, strict archive entry allowlisting and exclusive output creation reduce the attack surface. CI installs version-locked packages from the successful matrix resolution and checks application requirements offline. Production dependency declarations remain unchanged.
- Corrections are synchronized through the four branches; the new SonarCloud analysis and matrix checks must confirm the fix. No alert suppression, security threshold change, or release/deployment.

## Test matrix

| AC | Evidence required | Current status |
| --- | --- | --- |
| 01 | Actual Actions navigation to known failed PR/matrix/step and click counts | Manual pending |
| 02 | Six workflow YAMLs, trigger contracts, actual PR run, wrong-ref isolation | Contract tests; develop/main paths not run |
| 03 | Independent filter cases, fork/internal missing-token and Quality Gate | Filter tests; fork/missing-token scenarios pending |
| 04 | Composite actions and exact matrix contexts | #265 push, #266 initial PR; review pending |
| 05 | Nine required contexts, ruleset before/after and Sonar rules | Contexts observed; ruleset migration blocked on administrative operation |
| 06 | Develop no publication, main existing version validates, new candidate one build | Static and mocked checks; isolated full graph pending |
| 07 | OCI transfer, digest-preserving copy, runtime/scan/SBOM, tampering and asset checks | Transfer/copy, runtime/HTTP, Trivy and image SBOM passed on 9616d9e; security correction retest pending |
| 08 | Wrong ref/draft, partial publication, expiry, retry/stale runs, GitHub/demo failure | Helper tests and mocks; remaining scenario coverage pending |
| 09 | Docker/guard/bundled fixtures, HTTP/static, demo initialization and external verify | PR checks and runtime HTTP passed; actual demo deployment not run |
| 10 | Comparable elapsed/runner/transfer and navigation | Baseline and first transfer measured; target full graph pending |
| 11 | Documentation, independent reviews and human acceptance | Draft pending |

## Reproduce

Run python -m unittest discover -s scripts/ci/tests (includes workflow contracts, path detection, OCI integrity, registry API response and publication policy mocks). Run Django tests and migration checks and Pylint as documented. Contract tests use PyYAML already present in requirements; they are not a full actionlint replacement. Use a current actionlint version for queue: max support and ShellCheck for shell review. Inspect the non-publishing PR OCI job for transfer, import, Compose, Trivy and Syft evidence. No real Docker Hub push or demo deployment is needed for these tests.

Before merge: remove ONLY Django (Python 3.10) and Pylint (Python 3.10) in ruleset [24039669](https://github.com/pep-un/Oxomium/rules/24039669), retain strict/integration/Sonar rules, and record before/after. Resolve Sonar Quality Gate findings without exemptions or threshold changes. Retarget/rebase stacked PRs to develop after each approved squash merge. Independent DevOps, architecture, QA and AppSec review and human acceptance required.

The environment used to prepare these changes had no Docker, actionlint, gh CLI or direct network access to clone the repository. GitHub Actions provides actual execution evidence; no local runtime or independent review is claimed.
