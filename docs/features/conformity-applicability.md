# Conformity applicability (#242)

Two rules apply when the user explicitly changes applicability:

- Not applicable: mark the selected requirement and every descendant N/A.
- Applicable: mark the selected requirement, every descendant and every ancestor Applicable. Other branches remain unchanged.

A leaf has no descendants, so the same rules work at all depths. The form's optional checkbox only copies comments; a comment-only edit does not alter applicability. The browser asks for confirmation before submitting a change expected to affect other assessments. The server applies the rules regardless of JavaScript. No new dependency or CSS.

The existing audited propagation service scopes writes to the selected organization and requirement framework. It retains leaf scores, comments, responsibilities and relationships unless explicitly edited. Applicable ancestor and reactivated subtree aggregates are recomputed from applicable direct children; an empty aggregate is cleared. Completeness excludes N/A leaves, and business exports omit N/A numeric scores. Automatic Control/Action status updates do not reactivate excluded assessments.

## Responsible assignment

Changing or clearing the responsible on an applicable requirement copies that assignment to all descendants, including N/A descendants. Ancestors and other branches are never changed. Assigning a leaf only affects that leaf. An applicability or comment-only change does not copy assignments. The existing disabled responsible field on N/A forms is preserved. Changes affecting descendants use the same confirmation prompt as applicability, combined when both fields change. Writes use the existing audited service and the same organization/framework boundary.

No schema migration, model-save override, queryset restriction or bulk data repair. This change targets the application conformity edit workflow and the existing explicit applicability service. Direct ORM writes, admin/import and legacy data are not globally normalized by this change; no existing data is rewritten at deployment. Review pre-existing inconsistent branches separately.

Regression tests cover both directions, leaf and node changes, unrelated branches, organization/framework isolation, optional comments, aggregate recalculation, historical values, audit entries, missing intermediate assessments and confirmation metadata. Manual browser review is needed for cancellation/confirmation on Save, Save & Stay and Save & Next.
