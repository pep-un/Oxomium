"""Build the conformity subtree and leaf coverage in one descendant query."""
from conformity.models import Action, Conformity, Control, Indicator
from .conformity_associations import association_tooltip


def build_conformity_tree(root, *, include_associations=False):
    requirement = root.requirement
    descendants = list(Conformity.objects.filter(
        organization_id=root.organization_id,
        requirement__framework_id=requirement.framework_id,
        requirement__tree_id=requirement.tree_id,
        requirement__lft__gt=requirement.lft,
        requirement__rght__lt=requirement.rght,
    ).select_related('requirement').order_by('requirement__lft', 'pk'))
    rows = []
    stack = []
    # Each frame accumulates actual applicable leaf records, including zero scores.
    for node in descendants:
        req = node.requirement
        while stack and stack[-1]['conformity'].requirement.rght < req.lft:
            stack.pop()
        parent = stack[-1] if stack else None
        row = {
            'conformity': node,
            'parent_id': parent['conformity'].pk if parent else None,
            'depth': parent['depth'] + 1 if parent else 1,
            'has_children': False,
            'total': 0,
            'evaluated': 0,
        }
        if parent:
            parent['has_children'] = True
        if req.is_leaf_node() and node.applicable:
            row['total'] = 1
            row['evaluated'] = int(node.status is not None)
        rows.append(row)
        stack.append(row)

    by_id = {row['conformity'].pk: row for row in rows}
    for row in reversed(rows):
        total = row['total']
        row['completeness'] = round(row['evaluated'] / total * 100) if total else None
        if row['parent_id'] is not None:
            parent = by_id[row['parent_id']]
            parent['total'] += total
            parent['evaluated'] += row['evaluated']
    if include_associations and rows:
        add_association_counts(rows, root.organization_id)
    return rows, range(1, max((row['depth'] for row in rows), default=0) + 1)


def add_association_counts(rows, organization_id):
    """Fetch unique direct association names and counts in four scoped queries."""
    ids = [row['conformity'].pk for row in rows]
    sources = (
        ('controls', Control.objects.filter(organization_id=organization_id),
         'conformity', 'pk', 'title'),
        ('indicators', Indicator.objects.filter(organization_id=organization_id),
         'conformity', 'pk', 'name'),
        ('findings', Action.objects.filter(organization_id=organization_id,
            associated_findings__audit__organization_id=organization_id,
         ), 'associated_conformity', 'associated_findings__pk', 'associated_findings__short_description'),
        ('actions', Action.objects.filter(organization_id=organization_id),
         'associated_conformity', 'pk', 'title'),
    )
    for key, queryset, relation, object_id, name_field in sources:
        names_by_node = {pk: {} for pk in ids}
        associations = queryset.filter(**{relation + '__in': ids}).order_by().values_list(
            relation, object_id, name_field,
        ).distinct()
        for node_id, pk, name in associations:
            if node_id in names_by_node and pk is not None:
                names_by_node[node_id][pk] = name
        for row in rows:
            names = sorted(names_by_node[row['conformity'].pk].values(), key=str.casefold)
            row[key] = len(names)
            row[key + '_tooltip'] = association_tooltip(key, names)
