# Status and badge conventions

Use Bootstrap colors with visible labels. Color alone must not convey status.
Workflow state, result, severity and priority are distinct concepts; do not infer one from another.

## Domain mappings

| Domain | Values and colors |
| --- | --- |
| Action workflow | Analysing: info; Planning: primary; Implementing: warning; Controlling: success; Closed: secondary; Frozen: info outline; Canceled: danger outline |
| ControlPoint | Scheduled: secondary outline; To evaluate: info; Compliant: success; Non-compliant: danger; Missed: danger outline |
| IndicatorPoint | Scheduled: secondary outline; To evaluate: info; Compliant: success; Warning: warning; Critical: danger; Missed: danger outline |
| Action priority | 1: dark; 2: danger; 3: warning; 4: secondary; 5: info; undefined: light with border. Each priority has a distinct color. |
| Conformity | 80–100%: success; 50–79%: warning; 0–49%: danger; not evaluated: light; not applicable: secondary |
| Finding severity / CVSS | Critical: dark; Major: danger; Minor: warning; Opportunity: info; Other: light with border; Positive: success. Existing labels, thresholds and score formatting remain unchanged. |
| Audit log operations | Create: success; Update: primary; Delete: danger; Access: secondary |

Dark denotes the highest severity or priority where appropriate (critical Findings/CVSS and Action priority 1). Ordinary adverse results use red, warnings use amber, favorable results use green. Blue/cyan indicate workflow or information rather than a favorable result.

## Presentation and inventory

- Actions: rich tables, home dashboard, Finding detail and associated actions in Conformity and ControlPoint forms use the shared action status include, which renders a neutral bordered rounded pill containing the existing colored hexagon and visible workflow label. Action priorities use the separate priority pill.
- Control and Indicator points: rich tables, Control detail, home dashboard, Indicator cards and detail use the shared point status include, with the same neutral bordered pill as Action workflow status. Table pills fill their status column; indicator cards use a compact common width. Indicator measurement values use the same color mapping as their status.
- Conformity: dashboard and detail summary use a compact badge; requirement rows retain progress bars with the same thresholds and visible values. Non-applicable and unevaluated results are explicitly labeled.
- Conformity completeness is independent of the conformity score: evaluated applicable leaf requirements divided by all applicable leaf requirements, rounded to the nearest whole percent. A result of zero counts as evaluated; non-applicable leaves and aggregate parent scores are excluded. A terminal requirement counts itself. With no applicable leaves, display `N/A` rather than 0%; 0% means applicable leaves exist but none have been evaluated.
- Findings: rich tables and Finding detail keep the existing CVSS/severity include. Audit detail retains its corresponding severity groups.
- Metadata: attachment association links, control levels and counts, attachment counts, framework information and organization identifiers use neutral badges. Icons and labels identify object types. Filter counters and navigation retain their functional styles.
- Audit log: operation labels and before/after change badges retain their CRUD-specific conventions. They are not risk assessments.

Reuse the domain includes in `conformity/templates/conformity/includes/` and the two color filters in `ui_tags.py`. Do not add a generic badge framework. These are presentation conventions only; domain rules, thresholds, choices and database models are unchanged.

Home dashboard status pills (Actions, Conformities, Controls and pending IndicatorPoints) share a compact 10rem width, constrained on narrow screens. Pending indicator measurements are selected by TOBE status, ordered by period end and primary key, limited by HOME_ITEMS_LIMIT and counted before slicing. The card links to each measurement and to the filtered Indicators index. When a measurement status filter is active, each indicator card displays its earliest matching measurement (with its period dates), rather than an unrelated current-period result.
