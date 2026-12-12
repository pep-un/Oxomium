from calendar import monthrange
from datetime import date, timedelta

from django.test import SimpleTestCase

from conformity.services.periods import calendar_periods


class CalendarPeriodsTests(SimpleTestCase):
    def test_all_frequencies_cover_calendar_year(self):
        for year in (2027, 2028, 2100):
            for frequency in (1, 2, 4, 6, 12):
                with self.subTest(year=year, frequency=frequency):
                    periods = list(calendar_periods(year, frequency))
                    self.assertEqual(len(periods), frequency)
                    self.assertEqual(periods[0][0], date(year, 1, 1))
                    self.assertEqual(periods[-1][1], date(year, 12, 31))
                    for index, (start, end) in enumerate(periods):
                        self.assertEqual(start, date(year, 1 + index * (12 // frequency), 1))
                        month = (index + 1) * (12 // frequency)
                        self.assertEqual(end, date(year, month, monthrange(year, month)[1]))
                        if index:
                            self.assertEqual(start, periods[index - 1][1] + timedelta(days=1))

    def test_february_and_year_boundaries(self):
        self.assertEqual(list(calendar_periods(2027, 12))[1][1], date(2027, 2, 28))
        self.assertEqual(list(calendar_periods(2028, 12))[1][1], date(2028, 2, 29))
        self.assertEqual(list(calendar_periods(2100, 12))[1][1], date(2100, 2, 28))
        self.assertEqual(list(calendar_periods(2028, 6))[0][1], date(2028, 2, 29))

    def test_unsupported_frequency(self):
        with self.assertRaises(ValueError):
            list(calendar_periods(2028, 3))
