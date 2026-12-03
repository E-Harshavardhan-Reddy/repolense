import unittest
from unittest.mock import patch

import httpx

from app.routers import repositories
from app.services.github_service import (
    GitHubRateLimitError,
    RepositoryRequestError,
)


class RepositoryRouterTests(unittest.TestCase):
    def test_code_endpoint_returns_non_python_source_inventory(self):
        repository_data = {
            "repository": {"full_name": "owner/frontend"},
            "file_summary": {"partial_reasons": []},
            "languages": {"TypeScript": 80, "JavaScript": 20},
            "python_files": [],
            "important_files": [],
            "repository_files": [
                {"path": "src/index.ts", "size": 240},
                {"path": "src/helper.ts", "size": 120},
                {"path": "src/main.js", "size": 80},
                {"path": "README.md", "size": 80},
            ],
        }
        source_summary = {
            "is_partial": False,
            "files_fetched": 0,
        }
        architecture_source_summary = {
            "is_partial": False,
            "files_fetched": 3,
        }
        with (
            patch.object(
                repositories,
                "analyze_repository",
                return_value=repository_data,
            ),
            patch.object(
                repositories,
                "parse_github_url",
                return_value=("owner", "frontend"),
            ),
            patch.object(
                repositories,
                "fetch_config_files",
                return_value=({}, []),
            ),
            patch.object(
                repositories,
                "fetch_python_source_files",
                return_value=({}, [], source_summary),
            ),
            patch.object(
                repositories,
                "fetch_source_files",
                return_value=({
                    "src/index.ts": "import './helper';\n",
                    "src/helper.ts": "export const helper = true;\n",
                    "src/main.js": "console.log('main');\n",
                }, [], architecture_source_summary),
            ),
        ):
            result = repositories.analyze_repository_code(
                repositories.RepositoryRequest(
                    repo_url="https://github.com/owner/frontend"
                )
            )

        self.assertEqual(
            result["source_analysis"]["summary"]["files_by_language"],
            {"JavaScript": 1, "TypeScript": 2},
        )
        self.assertEqual(
            {item["path"] for item in result["source_analysis"]["files"]},
            {"src/index.ts", "src/helper.ts", "src/main.js"},
        )
        self.assertEqual(result["files_analyzed"], 0)
        self.assertEqual(result["python_analysis"], {})
        self.assertEqual(
            result["architecture"]["internal_imports"][0]["target"],
            "src/helper.ts",
        )
        self.assertEqual(
            result["architecture"]["entry_points"][0]["path"],
            "src/index.ts",
        )

    def test_code_endpoint_reports_partial_analysis_metadata(self):
        repository_data = {
            "repository": {"full_name": "owner/repo"},
            "file_summary": {
                "partial_reasons": ["Repository file limit reached."],
            },
            "languages": {},
            "python_files": [],
            "important_files": [],
            "repository_files": [],
        }
        source_summary = {
            "is_partial": False,
            "files_fetched": 0,
        }
        with (
            patch.object(
                repositories,
                "analyze_repository",
                return_value=repository_data,
            ),
            patch.object(
                repositories,
                "parse_github_url",
                return_value=("owner", "repo"),
            ),
            patch.object(
                repositories,
                "fetch_config_files",
                return_value=({
                    ".env.example": (
                        "DATABASE_URL="
                        "postgresql://alice:supersecret@db.example/app\n"
                        "PGPASSWORD=anothersecret\n"
                    ),
                }, []),
            ),
            patch.object(
                repositories,
                "analyze_dependencies",
                return_value={"errors": []},
            ),
            patch.object(
                repositories,
                "fetch_python_source_files",
                return_value=({}, [], source_summary),
            ),
        ):
            result = repositories.analyze_repository_code(
                repositories.RepositoryRequest(
                    repo_url="https://github.com/owner/repo"
                )
            )

        self.assertTrue(result["analysis_completeness"]["is_partial"])
        self.assertEqual(
            result["analysis_completeness"]["reasons"],
            ["Repository file limit reached."],
        )
        self.assertEqual(result["source_fetch_summary"], source_summary)
        self.assertNotIn("supersecret", str(result))
        self.assertNotIn("anothersecret", str(result))
        self.assertTrue(
            result["config_files"][".env.example"].startswith(
                "[REDACTED:"
            )
        )
        self.assertIn("database_analysis", result)
        self.assertEqual(
            result["database_analysis"]["database_technologies"][0]["name"],
            "PostgreSQL",
        )

    def test_http_error_mapping_distinguishes_rate_limits_and_forbidden(self):
        request = httpx.Request("GET", "https://api.github.com")
        rate_response = httpx.Response(
            429,
            headers={"X-RateLimit-Reset": "123"},
            request=request,
        )
        rate_error = GitHubRateLimitError(
            "rate limited",
            request=request,
            response=rate_response,
        )
        self.assertEqual(
            repositories.github_http_exception(rate_error).status_code,
            503,
        )

        forbidden_response = httpx.Response(403, request=request)
        forbidden_error = httpx.HTTPStatusError(
            "forbidden",
            request=request,
            response=forbidden_response,
        )
        self.assertEqual(
            repositories.github_http_exception(forbidden_error).status_code,
            403,
        )

    def test_internal_value_error_is_not_mapped_to_bad_request(self):
        request = repositories.RepositoryRequest(
            repo_url="https://github.com/owner/repo"
        )
        for endpoint in (
            repositories.analyze_github_repository,
            repositories.analyze_repository_code,
        ):
            with self.subTest(endpoint=endpoint.__name__), patch.object(
                repositories,
                "analyze_repository",
                side_effect=ValueError("unexpected analyzer failure"),
            ), self.assertRaisesRegex(
                ValueError,
                "unexpected analyzer failure",
            ):
                endpoint(request)

    def test_repository_request_errors_remain_bad_requests(self):
        request = repositories.RepositoryRequest(
            repo_url="https://github.com/owner/repo"
        )
        for endpoint in (
            repositories.analyze_github_repository,
            repositories.analyze_repository_code,
        ):
            with self.subTest(endpoint=endpoint.__name__), patch.object(
                repositories,
                "analyze_repository",
                side_effect=RepositoryRequestError("Repository not found."),
            ), self.assertRaises(repositories.HTTPException) as raised:
                endpoint(request)

            self.assertEqual(raised.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
