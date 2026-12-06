# Control and indicator periods

Controls and Indicators share the month-aligned calendar calculation in
`conformity/services/periods.py`. Annual, semiannual, quarterly, bimonthly
and monthly periods cover January 1 through December 31 inclusively,
including leap years.

Saving a definition reconciles its current year's periods in a transaction.
On a frequency change, the period containing today keeps its identity, result, comment, evidence,
evaluation author and timestamp, regardless of its status. Its end date
is adjusted to the new calendar. Its start retains elapsed coverage and
must not overlap earlier completed periods. Past points are unchanged.
If a protected future point would overlap an extended current period,
its start limits the extension. Subsequent periods are reconciled on the
new calendar, filling uncovered segments without rewriting history.

Ordinary definition edits do not resize the current point.
Future points with comments, attachments, evaluation data, or (for Controls)
associated actions are preserved. Empty obsolete future points may be
removed; matching points retain their identifiers. New points receive
the temporal status appropriate to their period. Existing historical
overlaps are not automatically repaired.

Fixture deserialization does not trigger generation. Existing installations
require no schema migration or automatic historical rewrite; saving the
definition reconciles its current-year schedule. Annual generation still
uses the existing save-triggered workflow; automated year rollover is
outside this change.

## Measurement lifecycle

An IndicatorPoint can be evaluated once through the application. Saving
the measurement records its author and date. A filled measurement (including
zero) is read-only, with downloads available but no further edits, uploads
or removals. Exceptional corrections are reserved for the Django backend.
New threshold values apply only to new or explicitly corrected measurements;
changing an Indicator or saving an unrelated field does not recalculate its
historical classifications. Historical threshold values are not separately
snapshotted by this change.
