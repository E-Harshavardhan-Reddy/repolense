import unittest

from app.services.architecture_analyzer import analyze_repository_architecture


class ArchitectureAnalyzerTests(unittest.TestCase):
    def test_typescript_imports_resolve_to_repository_files(self):
        result = analyze_repository_architecture({
            "src/index.ts": "import { run } from './run';\nrun();\n",
            "src/run.ts": "export function run() {}\n",
            ".github/workflows/main.yml": "name: build\n",
        })

        self.assertEqual(
            result["entry_points"][0]["path"],
            "src/index.ts",
        )
        self.assertEqual(result["entry_points"][0]["language"], "TypeScript")
        self.assertNotIn(
            ".github/workflows/main.yml",
            {file_info["path"] for file_info in result["files"]},
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"])
                for edge in result["internal_imports"]
            ],
            [("src/index.ts", "src/run.ts")],
        )

    def test_go_imports_resolve_by_module_and_report_main(self):
        result = analyze_repository_architecture({
            "go.mod": "module example.com/project\n",
            "cmd/server/main.go": (
                "package main\n"
                "import \"example.com/project/internal/api\"\n"
                "func main() {}\n"
            ),
            "internal/api/handler.go": "package api\n",
        })

        self.assertEqual(
            result["entry_points"][0]["path"],
            "cmd/server/main.go",
        )
        self.assertEqual(result["entry_points"][0]["language"], "Go")
        self.assertEqual(
            result["internal_imports"][0]["target"],
            "internal/api/handler.go",
        )

    def test_rust_module_declarations_resolve_to_module_files(self):
        result = analyze_repository_architecture({
            "src/main.rs": "mod cli;\nfn main() {}\n",
            "src/cli.rs": "pub fn run() {}\n",
        })

        self.assertEqual(result["entry_points"][0]["language"], "Rust")
        self.assertEqual(
            (result["internal_imports"][0]["source"],
             result["internal_imports"][0]["target"]),
            ("src/main.rs", "src/cli.rs"),
        )

    def test_java_imports_resolve_using_declared_packages_and_classes(self):
        result = analyze_repository_architecture({
            "src/example/Main.java": (
                "package example;\n"
                "import example.Helper;\n"
                "public class Main {\n"
                "  public static void main(String[] args) {}\n"
                "}\n"
            ),
            "src/example/Helper.java": (
                "package example;\n"
                "public class Helper {}\n"
            ),
        })

        self.assertEqual(result["entry_points"][0]["language"], "Java")
        self.assertEqual(
            result["internal_imports"][0]["target"],
            "src/example/Helper.java",
        )

    def test_html_local_assets_link_across_languages(self):
        result = analyze_repository_architecture({
            "index.html": '<script src="assets/app.js"></script>\n',
            "assets/app.js": "console.log('ready');\n",
        })

        self.assertEqual(
            (result["internal_imports"][0]["source"],
             result["internal_imports"][0]["target"]),
            ("index.html", "assets/app.js"),
        )
        self.assertEqual(result["internal_imports"][0]["language"], "HTML")

    def test_native_includes_and_language_module_imports_resolve(self):
        result = analyze_repository_architecture({
            "c/main.c": '#include "common.h"\n',
            "c/common.h": "#define VALUE 1\n",
            "php/Main.php": (
                "<?php\nnamespace App;\nuse App\\Helper;\n"
            ),
            "php/Helper.php": (
                "<?php\nnamespace App;\nclass Helper {}\n"
            ),
            "ruby/main.rb": "require_relative 'helper'\n",
            "ruby/helper.rb": "def helper; end\n",
        })

        self.assertEqual(
            {
                (edge["source"], edge["target"])
                for edge in result["internal_imports"]
            },
            {
                ("c/main.c", "c/common.h"),
                ("php/Main.php", "php/Helper.php"),
                ("ruby/main.rb", "ruby/helper.rb"),
            },
        )

    def test_python_import_analysis_remains_available(self):
        result = analyze_repository_architecture({
            "app.py": "from helper import run\n",
            "helper.py": "def run():\n    return None\n",
        })

        self.assertEqual(result["internal_imports"][0]["language"], "Python")
        self.assertEqual(
            (result["internal_imports"][0]["source"],
             result["internal_imports"][0]["target"]),
            ("app.py", "helper.py"),
        )

    def test_ambiguous_imports_are_ignored(self):
        result = analyze_repository_architecture({
            "src/index.ts": "import { run } from './run';\n",
            "src/run.ts": "export function run() {}\n",
            "src/run.js": "export function run() {}\n",
        })

        self.assertEqual(result["internal_imports"], [])


if __name__ == "__main__":
    unittest.main()
