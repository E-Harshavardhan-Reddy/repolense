import unittest

from app.services.language_analyzer import analyze_source_inventory


class LanguageAnalyzerTests(unittest.TestCase):
    def test_inventory_classifies_common_source_extensions(self):
        result = analyze_source_inventory([
            {"path": "src/App.tsx", "size": 120},
            {"path": "src/main.go", "size": 80},
            {"path": "src/main.py", "size": 60},
            {"path": "README.md", "size": 40},
        ])

        self.assertEqual(result["summary"]["files_discovered"], 3)
        self.assertEqual(
            result["summary"]["files_by_language"],
            {"Go": 1, "Python": 1, "TypeScript": 1},
        )
        self.assertEqual(
            {item["path"] for item in result["files"]},
            {"src/App.tsx", "src/main.go", "src/main.py"},
        )

    def test_inventory_is_bounded_and_reports_truncation(self):
        result = analyze_source_inventory([
            {"path": f"src/file_{index}.rs", "size": 10}
            for index in range(1001)
        ])

        self.assertEqual(result["summary"]["files_discovered"], 1001)
        self.assertEqual(result["summary"]["files_returned"], 1000)
        self.assertTrue(result["summary"]["is_truncated"])


if __name__ == "__main__":
    unittest.main()
