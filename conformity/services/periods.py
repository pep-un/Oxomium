from calendar import monthrange
from datetime import date, timedelta


def calendar_periods(year, frequency):
    """Return exact month-aligned periods, including leap-year February."""
    count = int(frequency)
    if count not in (1, 2, 4, 6, 12):
        raise ValueError(f'Unsupported frequency: {frequency}')
    months_per_period = 12 // count
    for month in range(1, 13, months_per_period):
        end_month = month + months_per_period - 1
        yield date(year, month, 1), date(year, end_month, monthrange(year, end_month)[1])


def _uncovered_periods(desired, retained, first_day):
    """Return calendar segments not covered by retained intervals."""
    for start, end in sorted(desired):
        if end < first_day:
            continue
        gaps = [(max(start, first_day), end)]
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
        yield from gaps


def reconcile_periods(points, desired, today, can_remove, create):
    """Resize the current period in place, then reconcile future periods."""
    from .audit import update_with_audit

    mutable = [point for point in points if can_remove(point)]
    protected = [point for point in points if point not in mutable]
    current = next((p for p in protected if p.period_start_date <= today <= p.period_end_date), None)
    target = next(((start, end) for start, end in desired if start <= today <= end), None)

    if current is not None and target is not None:
        # Keep the elapsed portion of this period, and never overlap history.
        start = min(current.period_start_date, target[0])
        earlier = [p.period_end_date for p in protected if p.period_end_date < today]
        if earlier:
            start = max(start, max(earlier) + timedelta(days=1))
        end = target[1]
        # Future points with business data take precedence over a longer period.
        future = [p.period_start_date for p in protected if p.period_start_date > today]
        if future:
            end = min(end, min(future) - timedelta(days=1))
        if (current.period_start_date, current.period_end_date) != (start, end):
            update_with_audit(type(current).objects.filter(pk=current.pk),
                              period_start_date=start, period_end_date=end)
            current.period_start_date, current.period_end_date = start, end
        first_day = end + timedelta(days=1)
    elif points and target is not None:
        # Existing schedules are not backfilled with new historical points.
        first_day = target[0]
    else:
        first_day = min(start for start, _ in desired)

    retained = [(p.period_start_date, p.period_end_date) for p in protected]
    needed = set(_uncovered_periods(desired, retained, first_day))
    for point in mutable:
        pair = (point.period_start_date, point.period_end_date)
        if pair in needed:
            needed.remove(pair)
        elif pair in desired and pair[1] < first_day:
            # Relevant only when the current date is outside the requested year.
            continue
        else:
            point.delete()

    for start, end in sorted(needed):
        create(start, end)
