import unittest
from datetime import date
from app import gregorian_to_ethiopian, ethiopian_to_gregorian

class EthiopianCalendarTests(unittest.TestCase):
    def test_new_year_boundaries(self):
        self.assertEqual(gregorian_to_ethiopian(date(2026, 9, 11)), (2019, 1, 1))
        self.assertEqual(gregorian_to_ethiopian(date(2025, 9, 11)), (2018, 1, 1))
        self.assertEqual(gregorian_to_ethiopian(date(2023, 9, 12)), (2016, 1, 1))

    def test_round_trip(self):
        for g in (date(2026, 12, 3), date(2025, 1, 1), date(2024, 9, 11), date(2023, 9, 12)):
            y,m,d=gregorian_to_ethiopian(g)
            self.assertEqual(ethiopian_to_gregorian(y,m,d), g)

if __name__ == '__main__':
    unittest.main()
