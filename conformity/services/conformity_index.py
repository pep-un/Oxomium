"""Page-sized SQL aggregation for the conformity index."""
from django.db.models import Count, F, Q

from conformity.models import Conformity


def populate_index_counts(roots):
    """Populate leaf counts and coverage for the displayed roots in one query."""
    roots = list(roots)
    pairs = {(root.organization_id, root.requirement.tree_id) for root in roots}
    if not pairs:
        return
    scope = Q(pk__in=[])
    for organization_id, tree_id in pairs:
        scope |= Q(organization_id=organization_id, requirement__tree_id=tree_id)
    totals = Conformity.objects.filter(
        scope, requirement__level__gt=0, requirement__rght=F('requirement__lft') + 1,
    ).order_by().values('organization_id', 'requirement__tree_id').annotate(
        leaf_count=Count('pk'),
        applicable_count=Count('pk', filter=Q(applicable=True)),
        evaluated_count=Count('pk', filter=Q(applicable=True, status__isnull=False)),
    )
    by_tree = {(row['organization_id'], row['requirement__tree_id']): row for row in totals}
    for root in roots:
        counts = by_tree.get((root.organization_id, root.requirement.tree_id), {})
        root.index_leaf_count = counts.get('leaf_count', 0)
        applicable = counts.get('applicable_count', 0)
        evaluated = counts.get('evaluated_count', 0)
        if root.requirement.is_leaf_node():
            applicable = 1
            evaluated = int(root.status is not None)
        root.index_completeness = (
            round(evaluated / applicable * 100) if root.applicable and applicable else None
        )
