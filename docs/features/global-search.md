# Global metadata search (#34)

The initial search is an authenticated GET page accessible from the sidebar. It searches names, titles and identifiers in frameworks, organizations, conformities, controls, indicators, audits, active findings and open actions. Results are grouped by type, sorted deterministically and capped at ten per type, with links to existing pages. Terms must contain 2–100 characters. No full-text index, file-content search, audit-log search, or periodic measurement search is introduced.

The implementation reuses the existing authenticated consultation querysets and retains the default exclusions for archived/closed work. It does not introduce organization authorization; #174 must enforce the same policy for search and its source views before deployment to mutually untrusted organizations. It is an initial metadata-search increment, not completion of #34.
