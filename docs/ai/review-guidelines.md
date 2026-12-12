# Review and functional acceptance

## Technical review
Check correctness, code clarity, tests, permissions, data handling, migrations, dependencies, observability and regression risks. Report findings with severity, location, reproduction/evidence and actionable recommendation.

## Functional acceptance
For each issue acceptance criterion, record **Pass / Fail / Not tested / Not applicable**, evidence and the test environment. Include nominal, boundary, unauthorized and failure scenarios where relevant. Distinguish automated test evidence from manual observation.

The reviewer must not infer successful tests from a PR description. The designated human makes the final business acceptance decision. If acceptance fails, record precise repro steps and reopen work; do not quietly weaken criteria.

## Local Definition of Done
Change reviewed, required checks successful or exceptions explicitly accepted, documentation/migrations updated, acceptance evidence attached, human acceptance recorded, PR merged, issue closed by authorized workflow.

References: https://scrumguides.org/scrum-guide.html ; https://istqb.org/certifications/certified-tester-acceptance-testing/

## Acceptance record
Use one row per criterion: ID | environment and revision | steps and test data | expected | observed | result | evidence. Record the human decision, date, and any explicitly accepted exception. A failed or untested mandatory criterion blocks acceptance. If testing requires a merged deployment, the maintainer may authorize merge first; keep the issue open until acceptance. Do not use closing keywords in PRs when acceptance is pending. The shared closure policy is defined in CONTRIBUTING.md.
