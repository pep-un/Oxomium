from django.db.models.signals import m2m_changed, pre_save, post_save
from django.dispatch import receiver
from .models import Requirement, Control, ControlPoint, Action, Finding, Conformity, \
    Indicator, IndicatorPoint, Evidence


def _controlpoint_evidence_status(instance):
    return {
        ControlPoint.Status.COMPLIANT: Evidence.Status.COMPLIANT,
        ControlPoint.Status.NONCOMPLIANT: Evidence.Status.NONCOMPLIANT,
    }.get(instance.status, Evidence.Status.PENDING)


def _action_evidence_status(instance):
    if instance.is_in_progress():
        return Evidence.Status.NONCOMPLIANT
    if instance.is_completed():
        return Evidence.Status.COMPLIANT
    return Evidence.Status.PENDING


def _finding_evidence_status(instance):
    if instance.severity == Finding.Severity.POSITIVE:
        return Evidence.Status.COMPLIANT
    if instance.severity in (
        Finding.Severity.CRITICAL,
        Finding.Severity.MAJOR,
        Finding.Severity.MINOR,
    ):
        return Evidence.Status.NONCOMPLIANT
    return Evidence.Status.PENDING


def _indicatorpoint_evidence_status(instance):
    if instance.status == IndicatorPoint.Status.COMPLIANT:
        return Evidence.Status.COMPLIANT
    if instance.status in (
        IndicatorPoint.Status.WARNING,
        IndicatorPoint.Status.CRITICAL,
        IndicatorPoint.Status.MISSED,
    ):
        return Evidence.Status.NONCOMPLIANT
    return Evidence.Status.PENDING


@receiver(post_save, sender=Control)
def control_post_save_bootstrap(instance: Control, **kwargs):
    if kwargs.get('raw'):
        return
    Control.controlpoint_bootstrap(instance)

@receiver(pre_save, sender=ControlPoint)
def controlpoint_pre_save_status(sender, instance: ControlPoint, **kwargs):
    ControlPoint.update_status(instance)

@receiver(pre_save, sender=Requirement)
def requirement_pre_save_naming(instance, raw=False, using='default', **kwargs):
    """This function keep hierarchy of the Requirement working on each Requirement instantiation"""
    from .services.requirements import compute_hierarchy_fields
    compute_hierarchy_fields(instance)
    if not raw:
        return

    manager = Requirement._base_manager.using(using)
    if instance.pk:
        existing_tree = manager.filter(pk=instance.pk).values(
            'level', 'lft', 'rght', 'tree_id',
        ).first()
        if existing_tree:
            incoming_rght = instance.rght
            for field, value in existing_tree.items():
                setattr(instance, field, value)
            instance.rght = max(instance.rght, incoming_rght)
            return

    if instance.parent_id:
        parent = manager.get(pk=instance.parent_id)
        instance.level = parent.level + 1
        instance.tree_id = parent.tree_id
    else:
        instance.level = 0
        instance.tree_id = (
            manager.order_by('-tree_id').values_list('tree_id', flat=True).first() or 0
        ) + 1

@receiver(post_save, sender=Action)
def action_post_save_sync_findings(instance: Action, **kwargs):
    """
    When an Action is saved (status/active may have changed),
    re-evaluate the archive state of all linked Findings.
    """
    for f in instance.associated_findings.all():
        f.update_archived()

@receiver(m2m_changed, sender=Action.associated_findings.through)
def action_finding_sync_on_m2m(instance, action, reverse, pk_set, **kwargs):
    """
    Keep Finding.archived consistent when Action<->Finding links change.

    - reverse=False: `instance` is an Action; `pk_set` are Finding IDs added/removed.
    - reverse=True:  `instance` is a Finding; re-evaluate that single Finding.
    """
    if action not in {'post_add', 'post_remove', 'post_clear'}:
        return

    if reverse:
        findings = [instance]
    else:
        findings = Finding.objects.filter(pk__in=pk_set) if pk_set else instance.associated_findings.all()

    for f in findings:
        f.update_archived()

@receiver(post_save, sender=ControlPoint)
def controlpoint_post_save_sync(instance: ControlPoint, **kwargs):
    """
    Transactional rule:
      - NONCOMPLIANT (current period) -> conformity = 0 (CTRL)
      - COMPLIANT    (current period) -> try conformity = 100 (CTRL) if no negatives remain
    """
    if kwargs.get('raw'):
        return
    if instance.is_current_period() and instance.is_final_status():
        for conf in instance.control.conformity.all():
            if instance.status == ControlPoint.Status.NONCOMPLIANT:
                conf.set_status_from(0, Conformity.StatusJustification.CONTROL)
            elif instance.status == ControlPoint.Status.COMPLIANT:
                conf.set_status_from(100, Conformity.StatusJustification.CONTROL)
    if instance.control_id:
        Evidence.sync_source(
            instance,
            evidence_type=Evidence.Type.CONTROL,
            status=_controlpoint_evidence_status(instance),
            title=str(instance.control),
            organization=instance.control.organization,
            conformity=list(instance.control.conformity.all()),
            date=instance.control_date.date() if instance.control_date else instance.period_end_date,
        )

@receiver(post_save, sender=Action)
def action_post_save_sync(instance: Action, **kwargs):
    """
    Transactional rule:
      - in progress -> conformity = 0 (ACT)
      - ended       -> try conformity = 100 (ACT) if no negatives remain
    """
    for conf in instance.associated_conformity.all():
        if instance.is_in_progress():
            conf.set_status_from(0, Conformity.StatusJustification.ACTION)
        elif instance.is_completed():
            conf.set_status_from(100, Conformity.StatusJustification.ACTION)
    Evidence.sync_source(
        instance,
        evidence_type=Evidence.Type.ACTION,
        status=_action_evidence_status(instance),
        title=instance.title,
        organization=instance.organization,
        conformity=list(instance.associated_conformity.all()),
        date=instance.update_date,
    )

@receiver(post_save, sender=Finding)
def finding_post_save_sync(instance: Finding, **kwargs):
    conformities = []
    for action in instance.actions.all():
        conformities.extend(action.associated_conformity.all())
    Evidence.sync_source(
        instance,
        evidence_type=Evidence.Type.FINDING,
        status=_finding_evidence_status(instance),
        title=instance.short_description,
        organization=instance.audit.organization,
        conformity=conformities,
        date=instance.audit.end_date,
    )

@receiver(post_save, sender=Indicator)
def indicator_post_save_bootstrap(instance: Indicator, **kwargs):
    instance.indicator_point_init()

@receiver(post_save, sender=IndicatorPoint)
def indicatorpoint_post_save_sync(instance: IndicatorPoint, **kwargs):
    if instance.indicator_id:
        Evidence.sync_source(
            instance,
            evidence_type=Evidence.Type.INDICATOR,
            status=_indicatorpoint_evidence_status(instance),
            title=str(instance.indicator),
            organization=instance.indicator.organization,
            conformity=list(instance.indicator.conformity.all()),
            date=instance.period_end_date,
        )

@receiver(post_save, sender=Evidence)
def evidence_post_save_evaluate(instance: Evidence, **kwargs):
    instance.evaluate()

@receiver(m2m_changed, sender=Evidence.conformity.through)
def evidence_conformity_changed(instance, action, reverse, pk_set, **kwargs):
    if action == 'pre_clear':
        if reverse:
            instance._evidence_cleared_conformities = [instance]
        else:
            instance._evidence_cleared_conformities = list(instance.conformity.all())
        return
    if action not in {'post_add', 'post_remove', 'post_clear'}:
        return
    if action == 'post_clear':
        conformities = getattr(instance, '_evidence_cleared_conformities', [instance] if reverse else [])
        if hasattr(instance, '_evidence_cleared_conformities'):
            del instance._evidence_cleared_conformities
    elif reverse:
        conformities = [instance]
    else:
        conformities = [instance] if isinstance(instance, Conformity) else instance.conformity.all()
    for conformity in conformities:
        from .services.conformities import evaluate_evidence_for_conformity
        evaluate_evidence_for_conformity(conformity)

@receiver(pre_save, sender=IndicatorPoint)
def indicatorpoint_pre_save_ctrl(instance: IndicatorPoint, **kwargs):
    instance.status_update()
