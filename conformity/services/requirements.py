def requirement_natural_name(parent_name, code):
    return f'{parent_name}-{code}' if parent_name is not None else code


def compute_hierarchy_fields(instance):
    instance.name = requirement_natural_name(
        instance.parent.name if instance.parent else None,
        instance.code,
    )
