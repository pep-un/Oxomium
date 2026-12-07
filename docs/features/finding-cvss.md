# Finding CVSS assessment

CVSS is optional. A Finding can have a vector, a manual score, or a manually selected severity without a score.

## Using the assessment

- Paste a CVSS vector or open **CVSS Vector Detail** and choose a version and metric values. Versions 2.0, 3.0, 3.1 and 4.0 are supported.
- The vector, score, severity and badge update together. A partial vector cannot be saved as a valid assessment.
- Clear the vector to return to manual entry. Clear the score to select a severity manually.
- Positive findings do not have CVSS data; Other comments have a score of zero.
- The detail page uses the same component in read-only mode. Opening the panel does not change the stored vector.

## Where to make changes

| File | Responsibility |
| --- | --- |
| `conformity/services/finding_assessment.py` | Authoritative validation, calculation and severity thresholds |
| `conformity/models.py` | Apply assessment rules on normal Finding saves |
| `conformity/forms.py` | Handle disabled inputs and form validation |
| `conformity/views.py`, `conformity/urls.py` | Authenticated, CSRF-protected live calculation endpoint |
| `conformity/templatetags/cvss_tags.py` | Metric definitions and shared badge presentation |
| `conformity/static/conformity/finding_assessment.js` | Input modes, live request, badge and field locking |
| `conformity/static/conformity/cvss_vector_detail.js` | Parse, serialize, display and edit the vector |
| `conformity/templates/conformity/includes/cvss_vector_detail.html` | Shared editor/detail markup |

The server uses the pinned [Red Hat CVSS library](https://github.com/RedHatProductSecurity/cvss) (`cvss==3.6`). Do not implement the scoring algorithms in JavaScript. The browser uses Django's JSON script tags for the shared metric definitions, thresholds and badge styles. All requests stay within Oxomium. The interface uses the project's existing Bootstrap classes; no new custom CSS is needed.

Editor changes dispatch the vector field's native input event, just like typing or pasting. The assessment script debounces requests and ignores stale responses. The server validates again on save. A regular technical archive update does not reassess historical data; queryset updates and bulk operations bypass model save and must not be used to write assessments without explicit validation.

## Tests and verification

Run the existing Django suite and migration check:

```sh
python manage.py test conformity.tests.audits.test_finding_cvss
python manage.py test
python manage.py makemigrations --check --dry-run
```

With Node.js available, check the syntax of the browser scripts (no npm packages required):

```sh
node --check conformity/static/conformity/finding_assessment.js
node --check conformity/static/conformity/cvss_vector_detail.js
```

Browser regression checklist:

1. Create a Finding without CVSS; select a manual severity.
2. Enter a manual score of 7.0; check that Major is displayed and severity is locked.
3. Paste `CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H`; check that the score is 9.8 and the badge is Critical.
4. Open the editor; change a metric and check that the vector, score and badge update. Reset an optional metric and check that it is omitted.
5. Switch version, first cancel and then confirm. Check that incomplete assessments are rejected.
6. Clear the vector, enter and clear a manual score, and check Positive and Other behavior.
7. Save a valid vector, reopen the detail page and verify that it is unchanged and that metric values cannot be edited there.
8. Check an archived Finding and keyboard navigation.

Reference: [FIRST CVSS specifications](https://www.first.org/cvss/).
