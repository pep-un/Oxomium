"""Read-only, query-efficient presentation of a framework's requirement tree."""

from conformity.models import Requirement


def build_framework_explorer(framework):
    """Group a preorder traversal into sections without per-node database queries."""
    nodes = list(Requirement.objects.for_framework(framework).in_tree_order())
    paths = {}
    sections_by_node = {}
    sections = []
    root_notes = []
    identifier = None
    terminal_count = 0

    for node in nodes:
        parent_path = paths.get(node.parent_id, ())
        path = (*parent_path, node.code) if node.code else parent_path
        paths[node.pk] = path
        code = '-'.join(path) or node.name
        leaf = node.is_leaf_node()
        terminal_count += int(leaf)
        if node.parent_id is None:
            if identifier is None:
                identifier = node.code
            if not leaf:
                if node.description:
                    root_notes.append({'title': node.title or code, 'description': node.description})
                continue

        section = sections_by_node.get(node.parent_id)
        row = {
            'pk': node.pk, 'code': code, 'title': node.title,
            'description': node.description, 'parent_id': node.parent_id,
        }
        if section is None:
            section = {**row, 'level': node.level, 'rows': [], 'terminal_count': 0}
            sections.append(section)
        else:
            row['depth'] = min(max(node.level - section['level'] - 1, 0), 5)
            section['rows'].append(row)
        sections_by_node[node.pk] = section
        section['terminal_count'] += int(leaf)

    # Reuse the identifier convention from the framework cards.
    framework.short_code = identifier
    return {
        'explorer_sections': sections,
        'explorer_terminal_count': terminal_count,
        'explorer_section_count': len(sections),
        'explorer_root_notes': root_notes,
    }
