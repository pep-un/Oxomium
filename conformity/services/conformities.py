from django.db import models, transaction
from django.utils import timezone
from auditlog.models import LogEntry

from .audit import update_with_audit


def ensure_for_framework(organization, framework):
    """Create missing assessments without resetting assessments already entered."""
    from conformity.models import Conformity, Requirement

    requirement_ids = Requirement.objects.filter(framework=framework).values_list('pk', flat=True)
    with transaction.atomic():
        for requirement_id in requirement_ids:
            # Emit post_save only for genuinely new assessments.
            Conformity.objects.get_or_create(
                organization=organization, requirement_id=requirement_id,
            )


def remove_for_framework(organization, framework):
    from conformity.models import Conformity

    with transaction.atomic():
        Conformity.objects.filter(
            organization=organization, requirement__framework=framework
        ).delete()


def apply_framework(organization, framework):
    """Apply one framework and create only missing assessments."""
    from conformity.models import Framework, Organization

    framework_id = getattr(framework, 'pk', framework)
    through = Organization.applicable_frameworks.through
    with transaction.atomic():
        _, created = through.objects.get_or_create(
            organization_id=organization.pk, framework_id=framework_id
        )
        ensure_for_framework(organization, framework_id)
        if created:
            LogEntry.objects.log_m2m_changes(
                Framework.objects.filter(pk=framework_id), organization,
                'add', 'applicable_frameworks',
            )


def unapply_framework(organization, framework):
    """Remove a framework and its assessments as a single operation."""
    from conformity.models import Framework, Organization

    framework_id = getattr(framework, 'pk', framework)
    through = Organization.applicable_frameworks.through
    with transaction.atomic():
        removed, _ = through.objects.filter(
            organization_id=organization.pk, framework_id=framework_id
        ).delete()
        remove_for_framework(organization, framework_id)
        if removed:
            LogEntry.objects.log_m2m_changes(
                Framework.objects.filter(pk=framework_id), organization,
                'delete', 'applicable_frameworks',
            )


def set_frameworks(organization, frameworks):
    """Reconcile an organization's selection without resetting existing answers."""
    desired = {getattr(framework, 'pk', framework) for framework in frameworks}
    with transaction.atomic():
        current = set(
            organization.applicable_frameworks.values_list('pk', flat=True)
        )
        for framework_id in current - desired:
            unapply_framework(organization, framework_id)
        for framework_id in desired - current:
            apply_framework(organization, framework_id)
        # Repair missing assessments on pre-existing links, without overwriting answers.
        for framework_id in current & desired:
            ensure_for_framework(organization, framework_id)


def recompute_status(node, *, clear_empty=False):
    """Reuse the existing mean of applicable direct children."""
    from conformity.models import Conformity

    if not node.applicable or (clear_empty and node.requirement.is_leaf_node()):
        return
    mean = Conformity.objects.filter(
        organization_id=node.organization_id,
        requirement__parent_id=node.requirement_id,
        applicable=True,
        status__range=(0, 100),
    ).aggregate(mean=models.Avg('status'))['mean']
    if mean is None and not clear_empty:
        return
    if clear_empty and node.status == (int(mean) if mean is not None else None):
        return
    node.status = mean
    node.status_justification = Conformity.StatusJustification.CONFORMITY
    node.status_last_update = timezone.now()
    node.save(update_fields=['status', 'status_justification', 'status_last_update'])


def recompute_parent_chain(conformity):
    """Aggregate this node and its ancestors, one level at a time."""
    with transaction.atomic():
        current = conformity
        while current is not None:
            recompute_status(current)
            current = current.get_parent()


def applicability_relations(root):
    """Scope both directions to the same organization and requirement framework."""
    from conformity.models import Conformity, Requirement

    requirement = Requirement.objects.get(pk=root.requirement_id)
    scope = Conformity.objects.filter(
        organization_id=root.organization_id,
        requirement__framework_id=requirement.framework_id,
    )
    return (scope.filter(requirement__in=requirement.get_descendants()),
            scope.filter(requirement__in=requirement.get_ancestors()))


def propagate_applicable_and_comment(root, applicable, comment=None):
    """N/A excludes the subtree; Applicable restores subtree and ancestors."""
    from conformity.models import Conformity

    with transaction.atomic():
        descendants, ancestors = applicability_relations(root)
        selected = Conformity.objects.filter(pk=root.pk)
        update_with_audit(selected.exclude(applicable=applicable), applicable=applicable)
        root.applicable = applicable
        changes = {'applicable': applicable}
        if comment is not None:
            changes['comment'] = comment
        update_with_audit(descendants, **changes)
        if applicable:
            update_with_audit(ancestors.filter(applicable=False), applicable=True)
        affected = selected | ancestors
        if applicable:
            affected = affected | descendants
        for node in affected.filter(applicable=True).select_related('requirement').order_by(
                '-requirement__level', 'pk'):
            recompute_status(node, clear_empty=True)
        root.refresh_from_db(fields=['status', 'status_justification', 'status_last_update'])


def propagate_comment(root, comment):
    """Explicit comment-only propagation never changes applicability."""
    descendants, _ = applicability_relations(root)
    update_with_audit(descendants, comment=comment)


def propagate_responsible(root):
    """Assignment is strictly downward, regardless of applicability."""
    descendants, _ = applicability_relations(root)
    update_with_audit(descendants.exclude(responsible_id=root.responsible_id),
                      responsible=root.responsible)
