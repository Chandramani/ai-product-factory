import unittest
from app import health


class HealthTests(unittest.TestCase):
    def test_health(self):
        self.assertEqual(health(), {"status": "ok"})
