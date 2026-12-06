from datetime import date

from django.db import transaction
from django.utils import timezone

from .periods import calendar_periods, reconcile_periods


def generate_indicatorpoints(indicator, today=None, *, resize_current=True):
    """Resize the current period and preserve historical and populated points."""
    from conformity.models import Indicator, IndicatorPoint

    today = today or timezone.localdate()
    status = IndicatorPoint.Status
    with transaction.atomic():
        indicator = Indicator.objects.select_for_update().get(pk=indicator.pk)
        desired = set(calendar_periods(today.year, indicator.frequency))
        points = list(IndicatorPoint.objects.filter(
            indicator=indicator, period_start_date__lte=date(today.year, 12, 31),
            period_end_date__gte=date(today.year, 1, 1),
        ).prefetch_related('attachment').order_by('period_start_date', 'pk'))

        def can_remove(point):
            return (
                point.period_start_date.year == today.year and point.period_end_date.year == today.year
                and point.period_start_date > today
                and point.status in (status.SCHEDULED, status.TOBEEVALUATED)
                and point.value is None and point.control_date is None
                and point.control_user_id is None
                and not point.comment and not point.attachment.all()
            )

        def create(start, end):
            initial_status = status.MISSED if end < today else (
                status.TOBEEVALUATED if start <= today else status.SCHEDULED
            )
            IndicatorPoint.objects.create(indicator=indicator, period_start_date=start,
                                          period_end_date=end, status=initial_status)

        reconcile_periods(points, desired, today, can_remove, create, resize_current=resize_current)
