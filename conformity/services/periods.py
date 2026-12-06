from calendar import monthrange
from datetime import date


def calendar_periods(year, frequency):
    """Return exact month-aligned periods, including leap-year February."""
    count = int(frequency)
    if count not in (1, 2, 4, 6, 12):
        raise ValueError(f'Unsupported frequency: {frequency}')
    months_per_period = 12 // count
    for month in range(1, 13, months_per_period):
        end_month = month + months_per_period - 1
        yield date(year, month, 1), date(year, end_month, monthrange(year, end_month)[1])



def reconcile_periods(points, desired, today, can_remove, create):
    """Keep the current identity and history; reconcile the remaining calendar."""
    from .audit import update_with_audit

    current = next((p for p in points if p.period_start_date <= today <= p.period_end_date), None)
    target = next(((start, end) for start, end in desired if start <= today <= end), None)
    if current is not None and target is not None:
        # Never move the start across preserved history when increasing frequency.
        start, end = target
        earlier = [p.period_end_date for p in points if p.pk != current.pk and p.period_end_date < today]
        if earlier:
            from datetime import timedelta
            start = max(start, max(earlier) + timedelta(days=1))
        if (current.period_start_date, current.period_end_date) != (start, end):
            update_with_audit(type(current).objects.filter(pk=current.pk),
                              period_start_date=start, period_end_date=end)
            current.period_start_date, current.period_end_date = start, end

    retained = []
    for point in points:
        pair = (point.period_start_date, point.period_end_date)
        if point is not current and pair not in desired and can_remove(point):
            point.delete()
        else:
            retained.append(pair)

    # Fill uncovered calendar segments without overlapping retained points.
    from datetime import timedelta
    for start, end in sorted(desired):
        gaps = [(start, end)]
        for old_start, old_end in sorted(retained):
            remaining = []
            for left, right in gaps:
                if right < old_start or left > old_end:
                    remaining.append((left, right))
                else:
                    if left < old_start:
                        remaining.append((left, old_start - timedelta(days=1)))
                    if right > old_end:
                        remaining.append((old_end + timedelta(days=1), right))
            gaps = remaining
        for left, right in gaps:
            create(left, right)
