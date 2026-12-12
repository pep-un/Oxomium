# Form presentation conventions

- Create pages use `Create <object type>`; edit pages use `Edit <object name>`. Keep the existing object-specific display name (including requirement and organization for conformity).
- Use `includes/form_header.html` for the title and accessible back link. Preserve the existing return destination and requirement hierarchy.
- Standard forms and their attachment panels use `col-12 col-lg-8 col-xl-6` within a centered row. The conformity assessment keeps two equal columns from the large breakpoint, stacking on smaller screens. Requirement context, associated actions and associated controls remain visible.
- Use `includes/form_toolbar.html` for Save, Save & Stay, Cancel, and Save & Next where applicable. Keep the existing form IDs and submit actions, including multipart forms with external attachment panels.
- Use django-bootstrap5 field rendering and its non-field error display. Specialized forms that render fields individually explicitly render non-field errors. Action workflow sections containing invalid fields open on the returned form, without changing validation or workflow rules.
- Preserve model-specific fields, associations, attachment management and business validation. Do not introduce a separate form framework.

The existing form tests cover the shared toolbar and workflows, with additional tests for create/edit titles, responsive grid classes and visibility of the invalid Action section. Verify layout and navigation in a desktop and narrow mobile browser before merging.

## Detail pages

Use `includes/detail_header.html` for the title, back link and optional primary Edit action. The button stays on the right and is vertically centered alongside the title area, even when the title wraps onto several lines. Reserve its width and allow the title and optional classification badge to wrap within the remaining space. Keep contextual badges and row-level actions. Framework and conformity overview pages have no global edit form; archived Findings retain their existing read-only presentation. Avoid duplicate Edit buttons at the bottom of pages.

The individual Conformity detail page is a read-only consultation of the current numeric result, recorded justification, metadata and related objects. Requirement titles in the framework review open the detail page; the existing edit button still opens the assessment form. The reviewed root has a separate View conformity link. The detail page uses the shared header and links to the existing filtered audit log. Its related-object lists are restricted to the same organization. Associated findings use the existing links through Actions; this is a consultation feature, not a new direct model relation or evaluation rule. Existing authentication and editing rules remain in force until the organization authorization and Evidence engine changes (#174, #150, #220).

The individual Conformity detail uses a full-content two-column layout from the large breakpoint: requirement and assessment occupy eight grid columns, related objects occupy four. On smaller screens the columns stack. The three green registration buttons in the related-object sidebar use compact icon controls; contextual indicator creation preselects and locks the organization and conformity, like contextual action/control creation.

The Conformity detail body includes a clickable requirement hierarchy (codes and titles), Previous/Next sibling navigation, Parent and first available Child navigation, and a list of immediate child nodes/leaves with their current status. All navigation is scoped to the same organization and framework; missing Conformity ancestors are displayed without links; only existing assessments appear in the child tree. Unavailable navigation actions are disabled. The hierarchy is content-specific and does not replace the header back link.

## Responsive indicator and control views

Indicator cards use one, two, three or four columns at the base, md, xl and xxl breakpoints. Control inventory stacks above the frequency cards below xl; frequency cards use two, three or six columns at the base, md and xxl breakpoints. Control history uses the full content width with Bootstrap's responsive table wrapper, preserving all columns and row actions.

## UI accessibility and responsive conventions

- Use links for navigation and downloads, buttons for submit actions and dropdown toggles. Never nest interactive controls. Preserve the existing visual distinction between active and disabled Requirement codes.
- Give icon-only actions an accessible name using visible text, visually hidden text or an aria-label. Hide decorative icons from assistive technology. Keep Bootstrap focus indicators.
- Use wrapping flex layouts for toolbars and pagination, responsive grid classes for panels and table-responsive wrappers for wide tables. Keep every data column and action available on small screens.
- Use non-interactive spans for pagination labels, ellipses and the current page; mark the current page with aria-current.

### Manual browser checks

Check at 375, 768 and 1024 pixels and at normal desktop width. Verify that only wide table containers scroll horizontally, that long titles and toolbar actions wrap, and that dropdowns remain usable. At 200% zoom, check that controls and form errors remain visible. Use Tab and Shift+Tab to check visible focus and navigation order, Enter for links, Enter/Space for buttons, and Escape for dropdowns. Exercise create/edit, save/stay/next, filters, exports, requirement hierarchy, attachment actions and periodic measurements. Automated rendering tests complement but do not replace these manual checks.

## Visual roles and placement

- Detail headers contain the back link, object title, optional compact classification pill (CVSS or Action priority) beside, not inside, the title heading, and primary Edit action only.
- Place metadata and summary badges below the header divider in the page body. Use plain Bootstrap badges, compact equal-width groups, gap-2 spacing and wrapping text. Keep summary colors and labels. Do not stretch badge groups to fill the page.
- Reserve rounded pills for emphasized table classifications, inline title classifications and Action workflow status (neutral bordered pill with colored hexagon). Table classification widths are consistent within each column, not across unrelated columns.
- Use small outline-secondary buttons for attachment references; the conformity tree's nonzero association counters are primary. Keep primary actions, Requirement navigation and disabled Requirement codes, and existing hexagon status conventions unchanged.

## Contextual actions and row navigation

- Keep the existing back chevron; do not add generic breadcrumbs or duplicate Return buttons. The requirement hierarchy in the Conformity detail body is a domain-specific exception.
- Keep the main object Edit action in the detail header. Place related-object creation next to its section heading, using a green plus-circle button. Keep Export beside the summary in the body.
- In tables, use the primary object name as the detail link when available; do not add a redundant blue eye button. When row-level viewing is needed and the name does not already provide it, use a small blue eye button (btn-primary, bi-eye). Use a small yellow pencil-square button (btn-warning) for row editing. Place these in one final Actions column, never separate View and Edit columns.
- Preserve the existing indicator card eye/pencil button group: its title is not a navigation link. Preserve existing point workflow restrictions and archived Finding restrictions. Do not invent a read-only IndicatorPoint route or expose new historical editing actions.
- Keep icon-only controls accessible with a descriptive label. Navigation uses styled anchors, not nested buttons. Retain the existing Requirement hierarchy controls.
- Use h2 with h4 visual styling for detail sections; retain the semantic hierarchy of Requirement headings. Keep metadata badges in the body, not in the page header.

- A section heading, its contextual actions and its content share the same responsive container width; align creation buttons with the right edge of that section, not necessarily the page.

- Home separates assigned work and pending evaluations from generic Quick links. Use a responsive two-column work grid at xl and a three-column quick-link grid at lg, stacked below those breakpoints. Keep previews and totals, and use a common compact 10rem width for all seven card counter buttons and for status pills where space permits.


Conformity detail uses completeness and conformity indicators, with the terminal requirement count next to the Child conformities heading. The associated-object sidebar offers current-node or whole-subtree scope for non-leaves, unique same-organization results, five-row previews and links to matching filtered lists. Register actions always target the current node. Findings remain indirectly associated through actions. Canonical detail is the internal entry point for root, node and leaf; see #237.

Conformity detail uses a full-width Requirement section (including its breadcrumb), compact summary and four directional navigation buttons, three-column assessment metadata and a full-width Child conformities tree. Only existing assessments appear in the tree; first relative level is visible initially, deeper levels can be expanded individually or together. The visibility toolbar shows all relative-level buttons up to the framework's maximum depth on every page with a child tree. Unavailable levels stay visible but disabled. The exact current level preset is primary (aria-pressed); mixed manual expansion selects no preset. Expand all and Collapse all are disabled whenever they would not change the visible rows. If a parent assessment is missing, descendants remain reachable under the nearest available ancestor. Leaf coverage is computed bottom-up from a single descendant query. The legacy review remains accessible by its old URL only during the transition; internal entry points use canonical Conformity detail.

Associated objects use one Bootstrap list group with four independently collapsible list-group items and flush preview lists. Compact icon-only list/register controls remain visible in each heading, including when collapsed; findings have a list link and a disabled registration button. Assessment uses status tiles, relative timestamp and a link to audit history. Author is shown only when a matching status timestamp change is found in the audit log; responsible is not used as a substitute. Evaluate opens the existing leaf assessment form; non-leaves retain Update assessment because their status is derived. Tree rows include small buttons for direct same-organization association counts, disabled at zero, and comment icons with full text on hover. Completeness is omitted on tree leaves and non-applicable nodes; both completeness and status use equal-width rounded pills.

## Conformity detail refinements

- Organization, framework and directional navigation share a wrapping toolbar. The requirement has its own full-width card. The terminal requirement count is grouped with the Child conformities heading on the left. Assessment metadata uses three equal tiles in the order Applicability, Completeness, Responsible, stacked on narrow screens. Completeness is Completed or Not completed on applicable leaves (a non-null result, including zero, is completed), and shows evaluated on total completed for nodes, counting only applicable terminal conformity records once from the existing tree rows. Non-applicable or empty coverage shows N/A. Conformity uses the same standard card header and body as Comment, with its established shield icon. The progress bar retains centered percentages (including 0%) and its recorded result source as secondary text below. The audit timestamp is right-aligned. Applicability and responsible tiles use their established contextual icons without redundant visible labels; never reuse unrelated workflow icons.
- Association list controls are primary and disabled when empty. Registration stays green; findings registration is unavailable. Both association sections follow menu order: Controls, Indicators, Findings, Actions. Sidebar headings omit the redundant Associated prefix. Tree counter links are primary when nonzero and disabled outline-secondary buttons at zero; they use the exact direct node scope, irrespective of the sidebar scope. Counter and list icons use plain-text Bootstrap tooltips with a count and one name per line (including objects outside the five-item preview); empty counters and disabled registration also expose their meaning on hover/focus. Names and counts are loaded in batches, scoped to the same organization, and findings are deduplicated.
- Detail and Update share `conformity/includes/requirement_card.html`: a neutral header with ancestor breadcrumb, full requirement code and title; the description uses the standard card body. Ancestor links remain active in Detail and plain text in Update to avoid accidental loss of unsaved form changes. No change to assessment submission or propagation rules; Save returns to canonical detail.
- See [icon semantics](icon-semantics.md) before introducing new icons.


## Canonical conformity navigation (#237)

- The conformity index already lists root assessments. The root's Conformity primary key (not the Requirement ID) is the direct detail link. Organization framework links resolve a unique root; missing or ambiguous roots are not linked. Control associations link directly to the associated assessment. Detail Back returns to the conformity index; form Back/Cancel and normal Save return to the current detail. Save & Stay and Save & Next retain their existing semantics.
- Child conformities has a final Actions column with a blue View and yellow Edit icon group; this is an explicit exception to the usual no-redundant-View rule. The title link remains. No Responsible column is added.
- Export in the detail toolbar supports Entire framework and Current subtree, CSV and XLSX, with the current node included. The subtree option is disabled at the root because it is equivalent. Exports ignore the visibility level and associated-object scope. Entire framework requires one structural root and its corresponding organizational assessment; missing or ambiguous roots return 404 rather than choosing an arbitrary one. Rows are in tree order and organization/framework scoped. Existing ConformityResource columns are unchanged; associated actions and controls are filtered to the same organization.
- No redirect is introduced for old review URLs; they remain callable for compatibility but the migrated internal links no longer use them. Global organization permissions remain #174/#235. Manual verification of navigation, exports and responsiveness remains required.
