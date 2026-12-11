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
