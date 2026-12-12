"""Resolve requirement paths in bulk for the visible control rows."""
from django.db.models import Exists, OuterRef

from conformity.models import Requirement


def populate_control_paths(controls):
    """Use MPTT intervals to load only the associated requirements and ancestors."""
    requirements = [conformity.requirement for control in controls
                    for conformity in control.conformity.all()]
    ids = {requirement.pk for requirement in requirements}
    if not ids:
        return
    descendants = Requirement.objects.filter(
        pk__in=ids, tree_id=OuterRef('tree_id'),
        lft__gte=OuterRef('lft'), rght__lte=OuterRef('rght'),
    )
    paths = {}
    ancestors = Requirement.objects.filter(Exists(descendants)).order_by(
        'tree_id', 'lft',
    ).values_list('pk', 'tree_id', 'lft', 'rght', 'code')
    stack = []
    previous_tree = None
    for pk, tree_id, left, right, code in ancestors:
        if tree_id != previous_tree:
            stack.clear()
            previous_tree = tree_id
        while stack and stack[-1][0] < left:
            stack.pop()
        stack.append((right, code))
        if pk in ids:
            paths[pk] = '-'.join(part for _, part in stack if part)
    for requirement in requirements:
        requirement.control_index_path = paths[requirement.pk]
