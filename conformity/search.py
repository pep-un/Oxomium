"""Bounded metadata search over the application's existing consultation querysets."""
from django import forms
from django.db.models import Q
from django.urls import reverse


class SearchForm(forms.Form):
    q = forms.CharField(label='Search', min_length=2, max_length=100, strip=True)


RESULT_LIMIT = 10


def search_groups(term, sources):
    """Return bounded result groups; never load full descriptions or attachments."""
    groups = []
    for label, queryset, route, fields, title_fields, context_fields in sources:
        predicate = Q()
        for field in fields:
            predicate |= Q(**{f'{field}__icontains': term})
        # Select only the metadata that is displayed; avoid model __str__ queries.
        values = list(queryset.filter(predicate).order_by(
            title_fields[0], 'pk',
        ).values_list('pk', *title_fields, *context_fields).distinct()[:RESULT_LIMIT + 1])
        results = []
        for pk, *parts in values[:RESULT_LIMIT]:
            title = ' — '.join(str(value) for value in parts[:len(title_fields)] if value)
            context = ' / '.join(str(value) for value in parts[len(title_fields):] if value)
            results.append({
                'title': title or label,
                'context': context,
                'url': reverse(f'conformity:{route}', args=[pk]),
            })
        if results:
            groups.append({'label': label, 'results': results, 'truncated': len(values) > RESULT_LIMIT})
    return groups
