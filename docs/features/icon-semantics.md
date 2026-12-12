# Oxomium UI icon semantics

Initial registry of verified Bootstrap Icons used by the navigation, conformity detail and shared UI conventions. Extend this registry when auditing additional views; it is not an exhaustive inventory of every template.

| Icon | Reserved meaning |
| --- | --- |
| `bi-card-checklist` | Framework |
| `bi-building` | Organization |
| `bi-shield-shaded` | Conformity |
| `bi-clipboard2-check` | Control |
| `bi-speedometer` | Indicator |
| `bi-ui-checks-grid` | Audit |
| `bi-exclamation-diamond` | Finding |
| `bi-arrow-repeat` | Corrective action |
| `bi-paperclip` | Attachment |
| `bi-chat-left-text` | Comment or note |
| `bi-clipboard-check` | Evaluate |
| `bi-clock-history` | History / last update |
| `bi-hexagon-fill` | Existing colored status conventions |
| `bi-eye` | View when no primary name link exists |
| `bi-pencil-square` | Edit |
| `bi-plus-circle` | Register or add |
| `bi-list-ul` | View matching list |
| `bi-chevron-left` | Back |
| `bi-chevron-down`, `bi-chevron-right` | Expand/collapse tree or section |
| `bi-arrow-left`, `bi-arrow-up`, `bi-arrow-down`, `bi-arrow-right` | Requirement previous, parent, child, next |
| `bi-person-fill` | User account |
| `bi-person-circle` | Responsible person in assessment metadata |
| `bi-list-check` | Completeness of assessment (evaluated requirements) |
| `bi-check-circle`, `bi-dash-circle` | Applicable / not applicable in the assessment context |
| `bi-house-door` | Home |
| `bi-envelope-fill` | Email |
| `bi-power` | Logout |
| `bi-gear-fill` | Django backend |
| `bi-journal-text` | Documentation / logs (follow existing navigation context) |
| `bi-info-circle` | Information |
| `bi-github` | GitHub |

Use the established object icon consistently in navigation and counts. Do not reuse status, object or action icons as decorative assessment-tile illustrations. Prefer explicit text for ambiguous values. Give icon-only controls an accessible name; hide decorative glyphs from assistive technology. Use actual disabled buttons for unavailable actions, not clickable zero counters. Conformity tree rows do not show attachment icons because direct conformity attachments are not modeled.
