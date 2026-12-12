# Contextual audit history (#239)

The common layout invokes one template tag after detail content. A registered, explicitly eligible business model shown by a Django DetailView gets a compact Bootstrap card and chronological list. No point evaluations (ControlPoint / IndicatorPoint), forms, or arbitrary model histories. Their existing logging remains intact. No new dependency or CSS. JavaScript fetches server-rendered fragments, updates filters, and appends the next batch; filters and long-value disclosure use Bootstrap and native HTML.

## Authorization boundary

This initial draft is deliberately limited to active superusers (including direct timeline endpoint calls and the timeline-scoped full Audit Log link). This is a conservative temporary gate, **not** organization-scoped authorization. #174 must define and enforce current/historical object visibility, deleted objects, related names, sensitive fields and audit exports consistently before ordinary-user rollout. Existing global Audit Log access and its export policy are not changed by this increment. Do not treat this draft as satisfying AC-10 or merge it for multi-organization use until the policy is agreed and implemented. Timeline changes exclude common secret field names, but arbitrary user-entered values may still be sensitive; do not rely on field-name filtering alone.

## Events and correlation

One LogEntry may already contain many field changes. The middleware assigns a fresh server-generated UUID with an Oxomium-specific prefix for each application CreateView/UpdateView POST; it is reset at request exit. No client-supplied CID or timestamp proximity is trusted. For that operation, the timeline groups entries with the same trusted CID for the same object and actor. The earliest lifecycle action (Creation before Update) determines the type; all scalar and M2M deltas are displayed in recorded chronological order. Grouping is not attempted for older/external CIDs, admin operations, CLI jobs or unrelated requests. The existing LogEntry records are not rewritten. If a business action spans requests or requires additional correlation semantics, explicitly instrument it rather than guess. The full log remains a technical-entry view, but a timeline-derived filter selects all entries of the matching logical events.

## Loading and filters

Constance's global AUDIT_TIMELINE_PAGE_SIZE defaults to 10; invalid or non-positive values use 10. The initial fetch captures a high-water primary key and uses signed, object/filter-bound cursors over descending maximum timestamp and primary key of each logical event. Filtering happens in the database before pagination; new insertions do not appear in an existing traversal. No date cutoff. Changing filters starts a new snapshot. Missing filter selection means all; explicit empty selection means no events. Author choices are distinct actors of this object's history, with an Unknown author choice for null actors. The existing audit log accepts repeated action/actor URL parameters; the timeline-specific flag preserves logical-event selection and temporary admin restriction.

## Verification

Run the audit timeline regression tests and full CI. Manual browser review: two distinct detail pages; long and escaped values; keyboard navigation and author search; multi-filter combinations; append/end/empty/error states; mobile widths; full history links and immutable-object exclusion. Profile database query counts and response time for large histories under #171. No end-to-end browser or production benchmark is implied.
