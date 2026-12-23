import unittest
from pathlib import Path
from scanner import scan_calls


class TestScanCalls(unittest.TestCase):
    def test_extracts_call_from_source(self):
        fixture = Path(__file__).parent / "fixtures" / "scan_sample.py"
        actual = scan_calls(fixture)
        expected = [{
            "file": str(fixture),
            "line": 2,
            "expression": 'root.glob("*.txt")',
            "api": None
        }]
        self.assertEqual(actual, expected)