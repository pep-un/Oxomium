# Conformity review row loading (#171)

The review table loads descendant conformities, their requirements and owners, controls, and active actions in batches. Row assembly uses the existing requirement parent IDs and tree ordering, so descendants below a missing conformity are still omitted. Codes retain their complete ancestor paths when drilling down.

The regression test compares database query counts and row contents with a traversal using the original model helpers, using a hierarchy with 12 leaves, a shared control, active and inactive actions, and a missing parent conformity. The row loader has a budget of five queries independent of the number of visible rows. This is a row-loading measurement, not an end-to-end page or latency benchmark.

The summary calculation and other pages are intentionally unchanged; summary queries, dashboard and exports remain candidates for separate profiling.
