# Form presentation conventions

- Create pages use `Create <object type>`; edit pages use `Edit <object name>`. Keep the existing object-specific display name (including requirement and organization for conformity).
- Use `includes/form_header.html` for the title and accessible back link. Preserve the existing return destination and requirement hierarchy.
- Standard forms and their attachment panels use `col-12 col-lg-8 col-xl-6` within a centered row. The conformity assessment keeps two equal columns from the large breakpoint, stacking on smaller screens. Requirement context, associated actions and associated controls remain visible.
- Use `includes/form_toolbar.html` for Save, Save & Stay, Cancel, and Save & Next where applicable. Keep the existing form IDs and submit actions, including multipart forms with external attachment panels.
- Use django-bootstrap5 field rendering and its non-field error display. Specialized forms that render fields individually explicitly render non-field errors. Action workflow sections containing invalid fields open on the returned form, without changing validation or workflow rules.
- Preserve model-specific fields, associations, attachment management and business validation. Do not introduce a separate form framework.

The existing form tests cover the shared toolbar and workflows, with additional tests for create/edit titles, responsive grid classes and visibility of the invalid Action section. Verify layout and navigation in a desktop and narrow mobile browser before merging.

## Detail pages

Use `includes/detail_header.html` for the title, back link and optional primary Edit action. The button sits on the right and wraps below the title when space is limited. Keep contextual badges and row-level actions. Framework and conformity overview pages have no global edit form; archived Findings retain their existing read-only presentation. Avoid duplicate Edit buttons at the bottom of pages.
