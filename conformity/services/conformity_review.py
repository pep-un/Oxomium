"""Batch-load the rows of the existing conformity review without changing the model."""
from collections import defaultdict

from django.db.models import Prefetch

from conformity.models import Action


def build_review_rows(root):
    """Preserve the visible subtree, order, and active action filtering."""
    descendants = root.get_descendants().select_related(
        'requirement', 'organization', 'responsible',
    ).prefetch_related(
        'controls',
        Prefetch('actions', queryset=Action.objects.filter(active=True), to_attr='review_actions'),
    )
    by_parent = defaultdict(list)
    for conformity in descendants:
        by_parent[conformity.requirement.parent_id].append(conformity)

    rows = []
    root_path = root.requirement.full_path
    stack = [
        (child, root_path, 'primary')
        for child in reversed(by_parent[root.requirement_id])
    ]
    while stack:
        conformity, parent_path, style = stack.pop()
        requirement = conformity.requirement
        full_path = '-'.join(part for part in (parent_path, requirement.code) if part)
        rows.append({
            'conformity': conformity,
            'full_path': full_path,
            'style': style,
            'controls': list(conformity.controls.all()),
            'actions': conformity.review_actions,
        })
        for child in reversed(by_parent[requirement.pk]):
            child_style = {1: 'primary', 2: 'info'}.get(child.requirement.level, 'secondary')
            stack.append((child, full_path, child_style))
    return rows
