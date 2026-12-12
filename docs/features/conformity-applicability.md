# Hierarchical conformity applicability (#242)

N/A is a deliberate business decision. Excluding a conformity excludes all its existing descendants, including intermediate nodes and leaves, in the same organization and requirement tree. Missing intermediate assessments do not break propagation. Newly provisioned descendants of an excluded ancestor inherit N/A. Attempts to reactivate an existing descendant below an excluded ancestor are rejected. Reactivate from the top down; reactivating a parent never implicitly reactivates children. The optional form checkbox copies comments only. Automatic Control/Action evaluation cannot reactivate N/A assessments.

Applicability changes preserve stored leaf scores, comments, responsible users, associations and evidence; N/A scores are not displayed in business exports. Applicable ancestor scores are recomputed from applicable direct children using the existing numerical aggregation; if none have a result, the previous derived score is cleared. Completeness excludes N/A leaves. Propagation and its audit records share the write transaction.

The model save and literal applicability queryset update paths enforce the invariant. Bulk creation and bulk applicability/identity updates are rejected; use individual saves. Existing conformity identities are stable. Raw SQL, raw fixture loading and changes to the requirement tree itself are not covered by the conformity write guard; run the audit command after such operations. Organization row locking serializes normal applicability changes on databases supporting SELECT FOR UPDATE; SQLite uses its database write locking. No schema migration.

## Existing data

Before rollout, back up the database and run:

    python manage.py audit_conformity_applicability

It reports IDs of applicable descendants of N/A ancestors, without modifying data. Review the report with the owner. During a maintenance window, explicitly apply the repair:

    python manage.py audit_conformity_applicability --apply

The repair uses the same audited save logic, changes only inconsistent subtrees and recomputes affected ancestor aggregates. Re-run the dry run to confirm zero remaining inconsistencies. No automatic data repair at deployment, because applicability is a business decision. Existing exclusions and audit history are not deleted. A repair can be reverted only by explicit top-down applicability decisions or database restore; no silent automatic reactivation.

## Verification

Run the regression tests for model, form, audit, exports and legacy remediation, then full CI. Manual browser review: exclude a branch without the checkbox, examine root and leaf pages, attempt to reactivate a descendant, reactivate ancestors in order, verify comments, scores and CSV/XLSX. Validate repair on a representative backup before production use.
