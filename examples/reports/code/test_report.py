import unittest
from report import download, handle


class ReportTests(unittest.TestCase):
    def test_download(self):
        self.assertEqual(download("draft", "v1"), {"id": "week-7", "state": "draft",
                                                   "version": "v1", "download": "available"})

    def test_unavailable(self):
        self.assertRaises(ValueError, download, "void", "v1")

    def test_invalid_operation(self):
        self.assertRaises(ValueError, handle, {"op": "delete"})

    def test_version(self):
        self.assertEqual(download("published", "v2")["version"], "v2")
