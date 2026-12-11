# Business analysis / AMOA — issue specification

## Required structure for a feature
1. **Problem and value:** affected users, context, outcome and why it matters.
2. **User story / objective:** describe behavior, not an implementation mandate.
3. **Scope:** included, excluded and dependencies.
4. **Business rules and user experience:** nominal flow, permissions, empty/error states, edge cases.
5. **Non-functional requirements:** security, privacy, performance, accessibility, observability when relevant.
6. **Acceptance criteria:** numbered, independently verifiable statements; use Given/When/Then when it improves clarity.
7. **Verification plan:** automated checks expected from developer vs manual business acceptance scenarios.
8. **Open questions / assumptions / risks:** explicitly separate confirmed decisions from proposals.

## Definition of Ready (lightweight)
An issue is ready when its objective, boundaries and observable acceptance criteria are clear, blocking questions resolved, and key dependencies identified. This is a local working agreement, not a mandatory Scrum artifact.

## Bug issues
Provide actual vs expected behavior, reproducible steps, environment/version, impact, evidence (redacted), regression test and acceptance criteria.

Do not invent technical details from repository code; verify or mark as assumptions. Do not prescribe implementation when an outcome-based requirement is sufficient.

References: https://scrumguides.org/scrum-guide.html ; https://agilemanifesto.org/principles.html ; https://cucumber.io/docs/gherkin/reference/

## Authoring and handoff
Read the current issue templates before creating an issue through an API or chat connector; these tools may not apply templates automatically. Use stable IDs (AC-01, AC-02) and separate automated verification from human acceptance. For manual scenarios include prerequisites, test data, steps and expected results. Keep non-applicable sections short. Ask about material ambiguity before marking Ready; do not mark your own assumptions as approved. For security-sensitive reports use the private reporting route in CONTRIBUTING.md.

## Intake and triage
The GitHub forms are deliberately short intake forms, not the Definition of Ready. Before Ready, the business analyst enriches the issue using the full specification above, including automated verification and manual acceptance scenarios. Agents creating issues through an API should produce the full specification when the information is available and apply the same existing repository labels explicitly: `bug` for defects, `enhancement` for feature requests; add `Major feature` for new capabilities, `UX` for user experience, `CI/CD` for pipeline work, or `security` for appropriate non-sensitive security work. Dropdown and checkbox answers are issue-body data, not automatic label rules; the maintainer or authorized agent applies additional labels during triage. Do not invent labels or publish vulnerability details. Keep optional fields optional at intake.

## Technical impact and complexity labels
Apply one label for every confirmed technical impact selected in either issue form. Reuse existing labels where possible; the following new labels are proposed for maintainer approval before provisioning:

| Form selection | GitHub label | Status |
| --- | --- | --- |
| Data model / schema / migration | Data model | Proposed |
| Security / permissions | security | Existing |
| Architecture / cross-component changes | Architecture | Proposed |
| API / integrations | API / integrations | Proposed |
| Performance / scalability | Performance | Proposed |
| UX / accessibility | UX | Existing |
| CI/CD / deployment | CI/CD | Existing |

Use at most one complexity label: `complexity: low` (localized change with known implementation), `complexity: medium` (multiple components or meaningful migration/integration work), or `complexity: high` (cross-cutting changes, significant uncertainty or difficult rollout). These three labels are proposed. Unknown means no complexity label yet. Complexity is not business priority or defect severity. Confirm or revise estimates during technical triage.

The bug form's additional information checkboxes map to proposed labels `regression` and `reproduced` respectively; a suspected regression must be confirmed or clearly marked as suspected in the issue. GitHub Issue Forms do not dynamically assign labels from checkbox or dropdown values. Until a separately reviewed automation is enabled, an authorized agent or maintainer must apply the mapping during triage. Do not silently create missing labels; report them for provisioning. Do not remove unrelated labels.
