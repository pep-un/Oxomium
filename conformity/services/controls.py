from datetime import date

from django.db import transaction

from .periods import calendar_periods, reconcile_periods


def generate_controlpoints(control, year=None, today=None, *, resize_current=True):
    """Resize the current period and preserve historical and populated points."""
    from conformity.models import Control, ControlPoint

    today = today or date.today()
    year = year or today.year
    with transaction.atomic():
        control = Control.objects.select_for_update().get(pk=control.pk)
        desired = set(calendar_periods(year, control.frequency))
        points = list(ControlPoint.objects.filter(
            control=control, period_start_date__lte=date(year, 12, 31),
            period_end_date__gte=date(year, 1, 1),
        ).prefetch_related('attachment').order_by('period_start_date', 'pk'))

        def can_remove(point):
            return (
                point.period_start_date.year == year and point.period_end_date.year == year
                and point.period_start_date > today
                and point.status in (ControlPoint.Status.SCHEDULED, ControlPoint.Status.TOBEEVALUATED)
                and not point.comment and not point.attachment.all()
                and point.control_date is None and point.control_user_id is None
                and not point.actions.exists()
            )

        def create(start, end):
            ControlPoint.objects.create(control=control, period_start_date=start, period_end_date=end)

        reconcile_periods(points, desired, today, can_remove, create, resize_current=resize_current)
