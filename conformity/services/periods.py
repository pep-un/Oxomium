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

