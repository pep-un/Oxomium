from django.db.models.signals import m2m_changed, pre_save, post_save
from django.dispatch import receiver
from .models import Requirement, Control, ControlPoint, Action, Finding, Conformity, \
    Indicator


@receiver(pre_save, sender=Control)
@receiver(pre_save, sender=Indicator)
def remember_frequency(sender, instance, raw=False, using='default', update_fields=None, **kwargs):
    if raw or instance._state.adding:
        instance._frequency_changed = False
        return
    if update_fields is not None and 'frequency' not in update_fields:
        instance._frequency_changed = False
        return
    previous = sender.objects.using(using).filter(pk=instance.pk).values_list('frequency', flat=True).first()
    instance._frequency_changed = previous != instance.frequency


@receiver(post_save, sender=Control)
def control_post_save_bootstrap(instance: Control, **kwargs):
    if kwargs.get('raw'):
        return
    Control.controlpoint_bootstrap(instance, resize_current=getattr(instance, '_frequency_changed', False))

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

@receiver(post_save, sender=Indicator)
def indicator_post_save_bootstrap(instance: Indicator, **kwargs):
    if kwargs.get('raw'):
        return
    instance.indicator_point_init(resize_current=getattr(instance, '_frequency_changed', False))
