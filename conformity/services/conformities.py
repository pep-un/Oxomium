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


def lock_applicability_scope(conformity, using):
    """Serialize applicability writes within one organization (framework for unowned rows)."""
    from conformity.models import Framework, Organization, Requirement
    requirement = Requirement.objects.using(using).get(pk=conformity.requirement_id)
    if conformity.organization_id is not None:
        Organization.objects.using(using).select_for_update().get(pk=conformity.organization_id)
    else:
        Framework.objects.using(using).select_for_update().get(pk=requirement.framework_id)
    # Never use cached MPTT coordinates after the requirement tree has changed.
    conformity.requirement = Requirement.objects.using(using).get(pk=conformity.requirement_id)


def subtree_queryset(conformity, using, *, ancestors=False):
    from conformity.models import Conformity, Requirement
    req = Requirement.objects.using(using).get(pk=conformity.requirement_id)
    bounds = ({'requirement__lft__lt': req.lft, 'requirement__rght__gt': req.rght}
              if ancestors else {'requirement__lft__gt': req.lft, 'requirement__rght__lt': req.rght})
    return Conformity.objects.using(using).filter(
        organization_id=conformity.organization_id, requirement__framework_id=req.framework_id,
        requirement__tree_id=req.tree_id, **bounds,
    )


def has_non_applicable_ancestor(conformity, using=None):
    if not conformity.requirement_id:
        return False
    return subtree_queryset(conformity, using or conformity._state.db or 'default',
                            ancestors=True).filter(applicable=False).exists()


def exclude_descendants(root, using):
    """Audit the actual N/A transitions only, never touch comments or scores."""
    return update_with_audit(
        subtree_queryset(root, using).filter(applicable=True),
        _validated_applicability=True, applicable=False,
    )


def recompute_parent_chain(conformity, *, applicability_changed=False, using=None):
    """Aggregate applicable children; clear stale derived results on applicability changes."""
    from conformity.models import Conformity

    using = using or conformity._state.db or 'default'
    with transaction.atomic(using=using):
        ancestors = subtree_queryset(conformity, using, ancestors=True).select_related(
            'requirement',
        ).order_by('-requirement__level')
        for current in [conformity, *ancestors]:
            if not current.applicable or current.requirement.is_leaf_node():
                continue
            mean = Conformity.objects.using(using).filter(
                organization_id=current.organization_id,
                requirement__parent_id=current.requirement_id,
                applicable=True,
                status__range=(0, 100),
            ).aggregate(mean=models.Avg('status'))['mean']
            if mean is None and not applicability_changed:
                continue
            if applicability_changed and current.status == (int(mean) if mean is not None else None):
                continue
            current.status = mean
            current.status_justification = Conformity.StatusJustification.CONFORMITY
            current.status_last_update = timezone.now()
            current.save(using=using, update_fields=['status', 'status_justification', 'status_last_update'])
            if mean is not None:
                current.status = int(mean)


def propagate_applicable_and_comment(root, applicable, comment=None):
    """Persist explicit root applicability and optionally copy comments, never reactivate children."""
    using = root._state.db or 'default'
    with transaction.atomic(using=using):
        root.applicable = applicable
        root.save(using=using, update_fields=['applicable'])
        if comment is not None:
            update_with_audit(subtree_queryset(root, using), comment=comment)
