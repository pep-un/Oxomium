# Indicator periods

Controls and Indicators share the month-aligned calendar calculation in
`conformity/services/periods.py`. Annual, semiannual, quarterly, bimonthly
and monthly periods cover January 1 through December 31 inclusively,
including leap years.

Saving an Indicator reconciles its current year's periods in a transaction.
Matching points retain their identifiers and data. Only incompatible,
current or future Scheduled/To evaluate points without a value, evaluation
date/user, comment or attachment may be removed. Past periods, evaluated
or missed points, and points outside the current year are preserved.

When a retained period overlaps a candidate period after a frequency
change, the retained period takes precedence; no overlapping replacement
is generated. The new frequency applies to remaining non-overlapping
calendar periods. Existing overlapping historical records are not rewritten.
A newly created point is Missed if past, To evaluate if current, or
Scheduled if future. Existing statuses are not recalculated by generation.

Fixture deserialization does not trigger generation. Existing installations
require no schema migration or automatic historical rewrite; saving an
Indicator reconciles its current-year schedule. Annual generation still
uses the existing save-triggered workflow; automated year rollover is
outside this change.
