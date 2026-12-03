import json
import tempfile
import unittest
from pathlib import Path

from app.services.dependency_analyzer import analyze_dependencies


class DependencyAnalyzerTests(unittest.TestCase):
    def test_requirements_preserve_duplicates_and_source_declarations(self):
        result = analyze_dependencies({
            "requirements.txt": (
                "FastAPI>=0.100\n"
                "fastapi>=0.100  # declared again\n"
                "requests[socks]>=2.0; python_version < '3.12'\n"
            ),
            "requirements-dev.txt": "pytest>=8.0\n",
        })

        self.assertEqual(len(result["runtime"]), 3)
        self.assertEqual(len(result["development"]), 1)
        self.assertEqual(
            [item["source_path"] for item in result["runtime"][:2]],
            ["requirements.txt", "requirements.txt"],
        )
        self.assertEqual(
            result["runtime"][1]["declaration"],
            "fastapi>=0.100  # declared again",
        )
        self.assertEqual(result["runtime"][2]["extras"], ["socks"])
        self.assertIsNotNone(result["runtime"][2]["markers"])

    def test_pyproject_classifies_runtime_optional_and_development(self):
        result = analyze_dependencies({
            "pyproject.toml": (
                "[project]\n"
                'dependencies = ["fastapi>=0.100"]\n'
                "[project.optional-dependencies]\n"
                'docs = ["sphinx>=7"]\n'
                "[dependency-groups]\n"
                'dev = ["pytest>=8"]\n'
            )
        })

        self.assertEqual(result["runtime"][0]["name"], "fastapi")
        self.assertEqual(result["optional"]["docs"][0]["name"], "sphinx")
        self.assertEqual(result["development"][0]["name"], "pytest")
        self.assertEqual(result["runtime"][0]["source_path"], "pyproject.toml")

    def test_pipfile_lock_and_malformed_files_are_isolated(self):
        result = analyze_dependencies({
            "Pipfile.lock": json.dumps({
                "default": {"requests": {"version": "==2.32.0"}},
                "develop": {"pytest": {"version": "==8.0.0"}},
            }),
            "pyproject.toml": "[project\n",
            "broken/Pipfile.lock": "{not json",
        })

        self.assertEqual(len(result["locked"]), 2)
        self.assertEqual(
            {item["source_path"] for item in result["locked"]},
            {"Pipfile.lock"},
        )
        self.assertEqual(result["files_processed"], 1)
        self.assertEqual(
            {error["path"] for error in result["errors"]},
            {"pyproject.toml", "broken/Pipfile.lock"},
        )

    def test_setup_py_is_not_executed_and_static_dependencies_are_read(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "executed"
            setup_content = (
                "from setuptools import setup\n"
                "from pathlib import Path\n"
                f"Path({str(marker)!r}).touch()\n"
                "setup(install_requires=['sample>=1'], "
                "extras_require={'dev': ['pytest>=8']})\n"
                "setup(install_requires=get_dynamic_requirements())\n"
                "def unrelated():\n"
                "    setup(install_requires=['not-a-project-dependency'])\n"
            )
            result = analyze_dependencies({"setup.py": setup_content})

            self.assertFalse(marker.exists())
            self.assertEqual(result["runtime"][0]["name"], "sample")
            self.assertEqual(result["development"][0]["name"], "pytest")
            self.assertEqual(result["runtime"][0]["source_path"], "setup.py")

    def test_requirements_includes_resolve_relative_paths_and_constraints(self):
        result = analyze_dependencies({
            "requirements.txt": (
                "-r requirements/base.txt\n"
                "-c constraints.txt\n"
            ),
            "requirements/base.txt": (
                "fastapi>=0.100\n"
                "-r ../shared/http.txt\n"
            ),
            "shared/http.txt": "httpx>=0.25\n",
            "constraints.txt": "requests<3\n",
        })

        self.assertEqual(
            {item["name"] for item in result["runtime"]},
            {"fastapi", "httpx"},
        )
        self.assertEqual(
            {item["source_path"] for item in result["runtime"]},
            {"requirements/base.txt", "shared/http.txt"},
        )
        self.assertEqual(result["constraints"][0]["name"], "requests")
        self.assertEqual(
            result["constraints"][0]["source_path"],
            "constraints.txt",
        )
        self.assertEqual(result["files_processed"], 4)
        self.assertEqual(result["errors"], [])

    def test_requirements_reject_external_and_escaping_includes(self):
        result = analyze_dependencies({
            "requirements.txt": (
                "-r https://example.invalid/requirements.txt\n"
                "-r ../../outside.txt\n"
            ),
        })

        self.assertEqual(result["runtime"], [])
        self.assertEqual(len(result["errors"]), 2)

    def test_requirements_detect_cycles_and_enforce_include_depth(self):
        cyclic_files = {
            "requirements.txt": "-r requirements/base.txt\n",
            "requirements/base.txt": "-r ../requirements.txt\n",
        }
        cyclic_result = analyze_dependencies(cyclic_files)
        self.assertTrue(any(
            "Circular" in error["error"]
            for error in cyclic_result["errors"]
        ))

        deep_files = {"requirements.txt": "-r nested/1.txt\n"}
        for level in range(1, 12):
            path = f"nested/{level}.txt"
            deep_files[path] = (
                f"-r {level + 1}.txt\n"
                if level < 11
                else "deep-package>=1\n"
            )
        deep_result = analyze_dependencies(deep_files)
        self.assertTrue(any(
            "depth limit" in error["error"]
            for error in deep_result["errors"]
        ))

    def test_setup_cfg_and_pipfile_are_supported(self):
        result = analyze_dependencies({
            "setup.cfg": (
                "[options]\n"
                "install_requires =\n"
                "    requests>=2\n"
                "[options.extras_require]\n"
                "test =\n"
                "    pytest>=8\n"
                "docs =\n"
                "    sphinx>=7\n"
            ),
            "Pipfile": (
                "[packages]\n"
                'fastapi = ">=0.100"\n'
                'sourcepkg = { git = "https://example.invalid/repo.git", '
                'ref = "v1", editable = true }\n'
                'localpkg = { path = "../localpkg", editable = true }\n'
                "[dev-packages]\n"
                'pytest = "*"\n'
            ),
        })

        self.assertEqual(
            {item["name"] for item in result["runtime"]},
            {"requests", "fastapi", "sourcepkg", "localpkg"},
        )
        pipfile_dependencies = {
            item["name"]: item for item in result["runtime"]
        }
        self.assertEqual(
            pipfile_dependencies["fastapi"]["version_specifier"],
            ">=0.100",
        )
        self.assertEqual(
            pipfile_dependencies["sourcepkg"]["source_type"],
            "git",
        )
        self.assertIsNone(
            pipfile_dependencies["sourcepkg"]["version_specifier"]
        )
        self.assertEqual(
            pipfile_dependencies["localpkg"]["source_type"],
            "path",
        )
        self.assertTrue(pipfile_dependencies["localpkg"]["editable"])
        self.assertEqual(
            {item["name"] for item in result["development"]},
            {"pytest"},
        )
        self.assertEqual(result["optional"]["docs"][0]["name"], "sphinx")
        self.assertEqual(result["files_processed"], 2)

    def test_common_non_python_manifests_are_supported(self):
        result = analyze_dependencies({
            "package.json": json.dumps({
                "dependencies": {"react": "^18.0.0"},
                "devDependencies": {"vite": "^5.0.0"},
                "optionalDependencies": {"fsevents": "^2.3.0"},
            }),
            "Cargo.toml": (
                '[dependencies]\nserde = "1.0"\n'
                '[dev-dependencies]\ntempfile = "3.0"\n'
            ),
            "go.mod": (
                "module example.com/app\n"
                "require (\n"
                "\tgithub.com/example/core v1.2.3\n"
                ")\n"
            ),
            "composer.json": json.dumps({
                "require": {"monolog/monolog": "^3.0"},
                "require-dev": {"phpunit/phpunit": "^10.0"},
            }),
            "Gemfile": (
                "gem 'rails', '~> 7.0'\n"
                "group :development, :test do\n"
                "  gem 'rspec', '~> 3.0'\n"
                "end\n"
            ),
            "build.gradle": (
                "dependencies {\n"
                "  implementation 'org.example:core:1.2.0'\n"
                "  testImplementation(\"org.example:testlib:3.0\")\n"
                "}\n"
            ),
            "pom.xml": (
                "<project><dependencies>"
                "<dependency><groupId>org.example</groupId>"
                "<artifactId>app</artifactId><version>1.0</version>"
                "</dependency>"
                "<dependency><groupId>org.test</groupId>"
                "<artifactId>test-lib</artifactId><scope>test</scope>"
                "</dependency>"
                "</dependencies></project>"
            ),
            "src/App.csproj": (
                "<Project><ItemGroup>"
                '<PackageReference Include="Newtonsoft.Json" '
                'Version="13.0.1" />'
                '<PackageReference Include="Test.Package" '
                'Version="2.0" PrivateAssets="all" />'
                "</ItemGroup></Project>"
            ),
            "pubspec.yaml": (
                "dependencies:\n"
                "  http: ^1.2.0\n"
                "  flutter:\n"
                "    sdk: flutter\n"
                "dev_dependencies:\n"
                "  build_runner: ^2.4.0\n"
            ),
        })

        self.assertEqual(result["files_processed"], 9)
        self.assertEqual(
            {item["name"] for item in result["runtime"]},
            {
                "react",
                "serde",
                "github.com/example/core",
                "monolog/monolog",
                "rails",
                "org.example:core",
                "org.example:app",
                "Newtonsoft.Json",
                "Test.Package",
                "http",
                "flutter",
            },
        )
        self.assertEqual(
            {item["name"] for item in result["development"]},
            {
                "vite",
                "tempfile",
                "phpunit/phpunit",
                "rspec",
                "org.example:testlib",
                "org.test:test-lib",
                "build_runner",
            },
        )
        self.assertEqual(
            result["optional"]["optional"][0]["name"],
            "fsevents",
        )


if __name__ == "__main__":
    unittest.main()
