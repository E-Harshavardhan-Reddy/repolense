import base64
import unittest
from unittest.mock import patch

import httpx

from app.services import github_service
from app.config import settings


class _FakeBlobResponse:
    def __init__(self, content):
        self.content = content
        self.status_code = 200
        self.headers = {}

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "encoding": "base64",
            "content": base64.b64encode(
                self.content.encode("utf-8")
            ).decode("ascii"),
        }


class _FakeBlobClient:
    contents = {
        "root-sha": (
            "-r custom/base.txt\n"
            "-r https://example.invalid/requirements.txt\n"
            "-r ../../outside.txt\n"
        ),
        "nested-sha": "fastapi>=0.100\n",
    }

    def __init__(self, **_kwargs):
        self.requested_shas = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, url):
        sha = url.rsplit("/", 1)[-1]
        self.requested_shas.append(sha)
        return _FakeBlobResponse(self.contents[sha])


class _FakeSourceResponse:
    def __init__(self, status_code, content=b"", headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self.request = httpx.Request(
            "GET",
            "https://api.github.com/repos/owner/repo/git/blobs",
        )
        self.content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "GitHub API error",
                request=self.request,
                response=httpx.Response(
                    self.status_code,
                    request=self.request,
                    headers=self.headers,
                ),
            )

    def json(self):
        return {
            "encoding": "base64",
            "content": base64.b64encode(self.content).decode("ascii"),
        }


class _FakeSourceClient:
    responses = {}

    def __init__(self, **_kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, url):
        sha = url.rsplit("/", 1)[-1]
        return self.responses[sha]


class _FakeStatusBlobResponse:
    def __init__(self, status_code, message="", headers=None):
        self.status_code = status_code
        self.request = httpx.Request(
            "GET",
            "https://api.github.com/repos/owner/repo/git/blobs",
        )
        self.headers = headers or {}
        self.message = message

    def raise_for_status(self):
        if self.status_code >= 400:
            response = httpx.Response(
                self.status_code,
                json={"message": self.message},
                headers=self.headers,
                request=self.request,
            )
            response.raise_for_status()

    def json(self):
        return {"message": self.message}


class _FakeStatusBlobClient:
    status_code = 404
    message = "Not found"
    headers = {}

    def __init__(self, **_kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, _url):
        return _FakeStatusBlobResponse(
            self.status_code,
            self.message,
            self.headers,
        )


class GitHubServiceTests(unittest.TestCase):
    def test_dependency_filter_includes_common_requirement_files(self):
        paths = [
            "requirements-dev.txt",
            "requirements/base.txt",
            "constraints.txt",
            "dev-requirements.txt",
            "pyproject.toml",
            "package.json",
            "go.mod",
            "Cargo.toml",
            "pom.xml",
            "composer.json",
            "Gemfile",
            "build.gradle.kts",
            "src/Library.csproj",
        ]
        _, _, important_files, _, _ = github_service.filter_repository_files({
            "tree": [
                {
                    "type": "blob",
                    "path": path,
                    "size": 20,
                    "sha": path,
                }
                for path in paths
            ],
        })

        self.assertEqual(
            {item["path"] for item in important_files},
            set(paths),
        )

    def test_config_fetcher_follows_only_repository_local_includes(self):
        root = {
            "path": "requirements.txt",
            "size": 100,
            "sha": "root-sha",
        }
        nested = {
            "path": "custom/base.txt",
            "size": 20,
            "sha": "nested-sha",
        }
        with patch.object(
            github_service.httpx,
            "Client",
            _FakeBlobClient,
        ):
            config_files, errors = github_service.fetch_config_files(
                "owner",
                "repo",
                [root],
                [root, nested],
            )

        self.assertEqual(
            config_files,
            {
                "requirements.txt": (
                    "-r custom/base.txt\n"
                    "-r https://example.invalid/requirements.txt\n"
                    "-r ../../outside.txt\n"
                ),
                "custom/base.txt": "fastapi>=0.100\n",
            },
        )
        self.assertEqual(len(errors), 2)
        self.assertTrue(all(error["path"] == "requirements.txt" for error in errors))

    def test_parse_github_url_rejects_bad_ports_queries_and_fragments(self):
        for url in (
            "https://github.com:bad/owner/repo",
            "https://github.com/owner/repo?branch=main",
            "https://github.com/owner/repo#readme",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                github_service.parse_github_url(url)

    def test_rate_limit_classifier_distinguishes_forbidden_responses(self):
        request = httpx.Request("GET", "https://api.github.com")
        rate_response = httpx.Response(
            403,
            json={"message": "API rate limit exceeded"},
            headers={"X-RateLimit-Remaining": "0"},
            request=request,
        )
        with self.assertRaises(github_service.GitHubRateLimitError):
            github_service.raise_for_github_response(rate_response)

        forbidden_response = httpx.Response(
            403,
            json={"message": "Resource not accessible by integration"},
            headers={"X-RateLimit-Remaining": "42"},
            request=request,
        )
        with self.assertRaises(httpx.HTTPStatusError) as raised:
            github_service.raise_for_github_response(forbidden_response)
        self.assertNotIsInstance(
            raised.exception,
            github_service.GitHubRateLimitError,
        )

    def test_config_fetch_keeps_404_local_but_propagates_api_failures(self):
        config_metadata = [{
            "path": "pyproject.toml",
            "sha": "blob",
            "size": 20,
        }]
        _FakeStatusBlobClient.status_code = 404
        _FakeStatusBlobClient.message = "Not found"
        _FakeStatusBlobClient.headers = {}
        with patch.object(
            github_service.httpx,
            "Client",
            _FakeStatusBlobClient,
        ):
            _, errors = github_service.fetch_config_files(
                "owner",
                "repo",
                config_metadata,
            )
        self.assertIn("404", errors[0]["error"])

        failure_cases = [
            (
                403,
                "Resource not accessible by integration",
                {"X-RateLimit-Remaining": "42"},
                httpx.HTTPStatusError,
            ),
            (
                429,
                "Too many requests",
                {},
                github_service.GitHubRateLimitError,
            ),
            (
                500,
                "Internal server error",
                {},
                httpx.HTTPStatusError,
            ),
        ]
        for status, message, headers, error_type in failure_cases:
            _FakeStatusBlobClient.status_code = status
            _FakeStatusBlobClient.message = message
            _FakeStatusBlobClient.headers = headers
            with (
                self.subTest(status=status),
                patch.object(
                    github_service.httpx,
                    "Client",
                    _FakeStatusBlobClient,
                ),
                self.assertRaises(error_type),
            ):
                github_service.fetch_config_files(
                    "owner",
                    "repo",
                    config_metadata,
                )

    def test_python_fetch_reports_skips_limits_and_decodes_bom(self):
        _FakeSourceClient.responses = {
            "good": _FakeSourceResponse(
                200,
                b"\xef\xbb\xbfprint('ok')\n",
            ),
            "missing": _FakeSourceResponse(404),
        }
        source_metadata = [
            {"path": "src/good.py", "sha": "good", "size": 20},
            {"path": "src/no-sha.py", "size": 10},
            {
                "path": "src/too-large.py",
                "sha": "large",
                "size": settings.MAX_FILE_SIZE + 1,
            },
            {"path": "src/missing.py", "sha": "missing", "size": 10},
        ]
        with patch.object(
            github_service.httpx,
            "Client",
            _FakeSourceClient,
        ):
            source_files, errors, summary = (
                github_service.fetch_python_source_files(
                    "owner",
                    "repo",
                    source_metadata,
                )
            )

        self.assertEqual(source_files, {"src/good.py": "print('ok')\n"})
        self.assertEqual({error["path"] for error in errors}, {
            "src/no-sha.py",
            "src/too-large.py",
            "src/missing.py",
        })
        self.assertEqual(summary["files_fetched"], 1)
        self.assertTrue(summary["is_partial"])

    def test_python_fetch_reports_source_count_limit(self):
        _FakeSourceClient.responses = {
            f"sha-{index}": _FakeSourceResponse(200, b"x")
            for index in range(50)
        }
        source_metadata = [
            {
                "path": f"src/{index}.py",
                "sha": f"sha-{index}",
                "size": 1,
            }
            for index in range(51)
        ]
        with patch.object(
            github_service.httpx,
            "Client",
            _FakeSourceClient,
        ):
            source_files, errors, summary = (
                github_service.fetch_python_source_files(
                    "owner",
                    "repo",
                    source_metadata,
                )
            )

        self.assertEqual(len(source_files), 50)
        self.assertEqual(len(errors), 1)
        self.assertEqual(summary["files_available"], 51)
        self.assertEqual(summary["files_omitted_by_source_limit"], 1)
        self.assertTrue(summary["is_partial"])

    def test_python_fetch_propagates_rate_limits(self):
        _FakeSourceClient.responses = {
            "rate": _FakeSourceResponse(429),
        }
        with patch.object(
            github_service.httpx,
            "Client",
            _FakeSourceClient,
        ), self.assertRaises(github_service.GitHubRateLimitError):
            github_service.fetch_python_source_files(
                "owner",
                "repo",
                [{"path": "src/main.py", "sha": "rate", "size": 1}],
            )

    def test_file_filter_prioritizes_configs_and_reports_limit(self):
        tree = {
            "tree": [
                {"type": "blob", "path": f"misc/{i}.txt", "size": 5}
                for i in range(3)
            ] + [
                {"type": "blob", "path": "src/main.py", "size": 5},
                {"type": "blob", "path": "pyproject.toml", "size": 5},
            ],
        }
        with patch.object(settings, "MAX_FILES", 2):
            files, python_files, important_files, _, summary = (
                github_service.filter_repository_files(tree)
            )

        returned_paths = {item["path"] for item in files}
        self.assertIn("pyproject.toml", returned_paths)
        self.assertIn("src/main.py", returned_paths)
        self.assertEqual(len(python_files), 1)
        self.assertEqual(len(important_files), 1)
        self.assertTrue(summary["file_limit_reached"])

    def test_analysis_marks_truncated_and_limited_inventories_partial(self):
        repository_data = {
            "name": "repo",
            "full_name": "owner/repo",
            "html_url": "https://github.com/owner/repo",
            "stargazers_count": 0,
            "forks_count": 0,
            "default_branch": "main",
            "license": None,
        }
        tree_data = {
            "truncated": True,
            "tree": [
                {"type": "blob", "path": "misc/file.txt", "size": 1},
                {"type": "blob", "path": "pyproject.toml", "size": 1},
            ],
        }
        with patch.object(settings, "MAX_FILES", 1), patch.object(
            github_service,
            "fetch_github_data",
            return_value=(repository_data, {}, tree_data),
        ):
            result = github_service.analyze_repository(
                "https://github.com/owner/repo"
            )

        self.assertTrue(result["file_summary"]["is_partial"])
        self.assertTrue(result["file_summary"]["tree_truncated_by_github"])
        self.assertTrue(result["file_summary"]["file_limit_reached"])
        self.assertEqual(
            [file_info["path"] for file_info in result["files"]],
            ["pyproject.toml"],
        )
        self.assertEqual(len(result["repository_files"]), 2)


if __name__ == "__main__":
    unittest.main()
