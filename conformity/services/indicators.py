from django.db import transaction
from django.utils import timezone

from .periods import calendar_periods


def generate_indicatorpoints(indicator, today=None):
    """Reconcile the current calendar year without rewriting measurement history."""
    from conformity.models import Indicator, IndicatorPoint

    today = today or timezone.localdate()
    status = IndicatorPoint.Status
    with transaction.atomic():
        indicator = Indicator.objects.select_for_update().get(pk=indicator.pk)
        desired = set(calendar_periods(today.year, indicator.frequency))
        points = list(IndicatorPoint.objects.filter(
            indicator=indicator,
            period_start_date__lte=max(end for _, end in desired),
            period_end_date__gte=min(start for start, _ in desired),
        ).prefetch_related('attachment'))
        retained = []
        for point in points:
            pair = (point.period_start_date, point.period_end_date)
            replaceable = (
                point.period_start_date.year == today.year
                and point.period_end_date.year == today.year
                and point.period_end_date >= today
                and point.status in (status.SCHEDULED, status.TOBEEVALUATED)
                and point.value is None
                and point.control_date is None
                and point.control_user_id is None
                and not point.comment
                and not point.attachment.all()
            )
            if pair not in desired and replaceable:
                point.delete()
            else:
                retained.append(pair)

        for start, end in sorted(desired):
            # Preserve historical/protected periods, even if a new frequency
            # would generate overlapping intervals.
            if any(start <= old_end and end >= old_start
                   for old_start, old_end in retained):
                continue
            if end < today:
                initial_status = status.MISSED
            elif start <= today:
                initial_status = status.TOBEEVALUATED
            else:
                initial_status = status.SCHEDULED
            IndicatorPoint.objects.create(
                indicator=indicator, period_start_date=start,
                period_end_date=end, status=initial_status,
            )
