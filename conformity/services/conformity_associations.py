"""Shared association scope for conformity detail and filtered lists."""
from conformity.models import Action, Conformity, Control, Finding, Indicator


def associated_queryset(queryset, conformity, subtree=False):
    """Match unique objects in the same organization as the selected node."""
    if conformity.organization_id is None:
        return queryset.none()
    nodes = Conformity.objects.filter(pk=conformity.pk)
    if subtree:
        nodes = Conformity.objects.filter(
            organization_id=conformity.organization_id,
            requirement__framework_id=conformity.requirement.framework_id,
            requirement__tree_id=conformity.requirement.tree_id,
            requirement__lft__gte=conformity.requirement.lft,
            requirement__rght__lte=conformity.requirement.rght,
        )
    org = conformity.organization_id
    if queryset.model == Action:
        return queryset.filter(organization_id=org, associated_conformity__in=nodes).distinct()
    if queryset.model in (Control, Indicator):
        return queryset.filter(organization_id=org, conformity__in=nodes).distinct()
    if queryset.model == Finding:
        actions = Action.objects.filter(organization_id=org, associated_conformity__in=nodes)
        return queryset.filter(audit__organization_id=org, actions__in=actions).distinct()
    raise ValueError("Unsupported conformity association model")


def association_tooltip(category, names):
    """Plain-text tooltip with a count followed by one object name per line."""
    singular = {'controls': 'control', 'indicators': 'indicator',
                'findings': 'finding', 'actions': 'action'}[category]
    if not names:
        return f'No associated {category}'
    label = singular if len(names) == 1 else category
    return '\n'.join([f'{len(names)} associated {label}', *(
        ' '.join(str(name).split()) for name in names
    )])
