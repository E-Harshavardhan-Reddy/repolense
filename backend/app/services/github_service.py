import base64
import binascii
import re
import shlex
from urllib.parse import urlparse, urlsplit, quote

import httpx

from app.config import settings


class GitHubRateLimitError(httpx.HTTPStatusError):
    """Raised when GitHub explicitly reports an API rate limit."""


class RepositoryRequestError(ValueError):
    """Raised for repository URLs or repository requests the API rejects."""


def raise_for_github_response(response):
    status = response.status_code
    message = ""
    if status in {403, 429}:
        try:
            response_data = response.json()
        except ValueError:
            response_data = {}
        if isinstance(response_data, dict):
            message = str(response_data.get("message", ""))

    rate_limit_remaining = response.headers.get("X-RateLimit-Remaining")
    rate_limited = (
        status == 429
        or (
            status == 403
            and (
                rate_limit_remaining == "0"
                or "rate limit" in message.lower()
                or "abuse detection" in message.lower()
            )
        )
    )
    if rate_limited:
        details = message or "GitHub API rate limit exceeded."
        reset_time = response.headers.get("X-RateLimit-Reset")
        if reset_time:
            details += f" Rate limit reset time: {reset_time}."
        raise GitHubRateLimitError(
            details,
            request=response.request,
            response=response,
        )

    response.raise_for_status()


# -------------------------------------------------
# 1. Validate and extract GitHub repository details
# -------------------------------------------------

def parse_github_url(repo_url: str):
    try:
        parsed = urlparse(repo_url.strip())
        port = parsed.port
    except ValueError as error:
        raise RepositoryRequestError("Invalid GitHub URL.") from error

    if parsed.scheme != "https":
        raise RepositoryRequestError(
            "Please provide a valid GitHub HTTPS URL."
        )

    if parsed.query or parsed.fragment:
        raise RepositoryRequestError(
            "URL must not contain query parameters or fragments."
        )

    if parsed.netloc.lower() != "github.com":
        raise RepositoryRequestError(
            "Only github.com repositories are supported."
        )

    if parsed.username or parsed.password or port:
        raise RepositoryRequestError("Invalid GitHub URL.")

    parts = parsed.path.strip("/").split("/")

    if len(parts) != 2:
        raise RepositoryRequestError(
            "URL must have the format: https://github.com/owner/repository"
        )

    owner, repo = parts

    if repo.endswith(".git"):
        repo = repo[:-4]

    pattern = r"^[A-Za-z0-9_.-]+$"

    if not re.fullmatch(pattern, owner):
        raise RepositoryRequestError("Invalid GitHub owner name.")

    if not re.fullmatch(pattern, repo):
        raise RepositoryRequestError("Invalid repository name.")

    if owner in {".", ".."} or repo in {".", ".."}:
        raise RepositoryRequestError("Invalid repository URL.")

    return owner, repo


# -------------------------------------------------
# 2. Create GitHub API headers
# -------------------------------------------------

def get_headers():
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    if settings.GITHUB_TOKEN:
        headers["Authorization"] = (
            f"Bearer {settings.GITHUB_TOKEN}"
        )

    return headers


# -------------------------------------------------
# 3. Fetch data from GitHub
# -------------------------------------------------

def fetch_github_data(owner: str, repo: str):

    base_url = (
        f"{settings.GITHUB_API_URL}/repos/{owner}/{repo}"
    )

    with httpx.Client(
        headers=get_headers(),
        timeout=20.0,
        follow_redirects=False
    ) as client:

        # Fetch repository metadata
        repo_response = client.get(base_url)

        if repo_response.status_code == 404:
            raise RepositoryRequestError(
                "Repository not found or it is private."
            )

        raise_for_github_response(repo_response)

        repo_data = repo_response.json()

        if repo_data.get("private"):
            raise RepositoryRequestError(
                "Private repositories are not supported yet."
            )

        default_branch = repo_data["default_branch"]

        # Fetch language statistics
        languages_response = client.get(
            f"{base_url}/languages"
        )
        raise_for_github_response(languages_response)

        languages = languages_response.json()

        # Fetch repository tree recursively
        tree_response = client.get(
            f"{base_url}/git/trees/{quote(default_branch, safe='')}",
            params={"recursive": "1"}
        )

        raise_for_github_response(tree_response)

        tree_data = tree_response.json()

    return repo_data, languages, tree_data


def is_dependency_config_file(path: str) -> bool:
    filename = path.split("/")[-1].lower()

    if filename in {
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "pipfile",
        "pipfile.lock",
        "package.json",
        "cargo.toml",
        "go.mod",
        "pom.xml",
        "composer.json",
        "gemfile",
        "build.gradle",
        "build.gradle.kts",
        "pubspec.yaml",
    }:
        return True

    if filename.endswith((".csproj", ".fsproj", ".vbproj")):
        return True

    if filename.endswith(".txt") and (
        filename.startswith("requirements")
        or filename.endswith("-requirements.txt")
        or filename.endswith("_requirements.txt")
        or filename.startswith("constraints")
    ):
        return True

    return (
        path.lower().startswith(("requirements/", "constraints/"))
        and filename.endswith(".txt")
    )


# -------------------------------------------------
# 4. Filter unnecessary files
# -------------------------------------------------

def filter_repository_files(tree_data):
    eligible_files = []
    python_files = []
    important_files = []
    repository_files = []
    oversized_python_files = 0
    oversized_config_files = 0

    for item in tree_data.get("tree", []):
        if item.get("type") != "blob":
            continue

        path = item["path"]
        parts = path.split("/")

        # Ignore unnecessary directories
        if any(
            part in settings.IGNORED_DIRECTORIES
            for part in parts
        ):
            continue

        filename = parts[-1]

        if filename in settings.IGNORED_FILES:
            continue

        file_size = item.get("size", 0)
        file_info = {
            "path": path,
            "size": file_size,
            "sha": item.get("sha"),
        }
        repository_files.append(file_info)

        if filename.endswith(".py"):
            python_files.append(file_info)

        is_dependency_config = is_dependency_config_file(path)
        is_important = filename.lower() in {
            "readme.md",
            "dockerfile",
            ".gitignore",
        } or is_dependency_config
        if is_important:
            important_files.append(file_info)

        if file_size > settings.MAX_FILE_SIZE:
            if filename.endswith(".py"):
                oversized_python_files += 1
            if is_dependency_config:
                oversized_config_files += 1
            continue

        eligible_files.append(file_info)

    priority_files = [
        file_info
        for file_info in important_files
        if is_dependency_config_file(file_info["path"])
    ]
    priority_files.extend(python_files)
    priority_files.extend(
        file_info
        for file_info in important_files
        if not is_dependency_config_file(file_info["path"])
    )
    priority_files.extend(eligible_files)

    files = []
    selected_paths = set()
    for file_info in priority_files:
        path = file_info["path"]
        if path in selected_paths or file_info["size"] > settings.MAX_FILE_SIZE:
            continue
        if len(files) >= settings.MAX_FILES:
            break
        files.append(file_info)
        selected_paths.add(path)

    file_selection = {
        "files_discovered": len(eligible_files),
        "python_files_discovered": len(python_files),
        "important_files_discovered": len(important_files),
        "file_limit_reached": len(eligible_files) > settings.MAX_FILES,
        "oversized_python_files": oversized_python_files,
        "oversized_config_files": oversized_config_files,
    }

    return (
        files,
        python_files,
        important_files,
        repository_files,
        file_selection,
    )


def _parse_config_includes(content):
    for line in content.splitlines():
        declaration = re.split(r"\s+#", line, maxsplit=1)[0].strip()
        match = re.match(
            r"^(--requirement|--constraint|-r|-c)(?:\s+|=\s*)(.+)$",
            declaration,
            flags=re.IGNORECASE,
        )
        if not match:
            match = re.match(
                r"^(-r|-c)(\S+)$",
                declaration,
                flags=re.IGNORECASE,
            )
        if not match:
            continue

        try:
            paths = shlex.split(match.group(2))
        except ValueError:
            paths = []
        yield paths[0] if len(paths) == 1 else None


def _resolve_config_include_path(current_path, include_path):
    if not include_path or "\\" in include_path or include_path.startswith("/"):
        return None
    try:
        if urlsplit(include_path).scheme:
            return None
    except ValueError:
        return None

    parent_parts = current_path.split("/")[:-1]
    if any(part in {"", ".", ".."} for part in parent_parts):
        return None
    resolved_parts = parent_parts
    for part in include_path.split("/"):
        if part in {"", "."}:
            continue
        if part == "..":
            if not resolved_parts:
                return None
            resolved_parts.pop()
        else:
            resolved_parts.append(part)
    return "/".join(resolved_parts) or None


def _is_requirements_config_path(path):
    filename = path.split("/")[-1].lower()
    return (
        filename.startswith("requirements")
        or filename.endswith("-requirements.txt")
        or filename.endswith("_requirements.txt")
        or filename.startswith("constraints")
        or path.lower().startswith(("requirements/", "constraints/"))
    ) and filename.endswith(".txt")


def fetch_config_files(
    owner: str,
    repo: str,
    important_files: list,
    repository_files=None,
):
    """Fetch config files and repository-local requirements includes."""
    config_files = {}
    fetch_errors = []
    base_url = (
        f"{settings.GITHUB_API_URL}/repos/{owner}/{repo}/git/blobs"
    )
    selected_files = [
        file_info
        for file_info in important_files
        if is_dependency_config_file(file_info["path"])
    ]
    files_by_path = {
        file_info["path"]: file_info
        for file_info in (repository_files or []) + important_files
    }
    pending_files = [
        (file_info, 0, False)
        for file_info in selected_files
    ]
    queued_paths = {file_info["path"] for file_info in selected_files}
    processed_paths = set()
    include_count = 0
    max_include_depth = 10
    max_include_count = 100

    with httpx.Client(
        headers=get_headers(),
        timeout=20.0,
        follow_redirects=False
    ) as client:
        while pending_files:
            file_info, depth, is_include = pending_files.pop(0)
            path = file_info["path"]
            if path in processed_paths:
                continue
            processed_paths.add(path)
            sha = file_info.get("sha")

            if not sha:
                fetch_errors.append({
                    "path": path,
                    "error": "Missing Git blob SHA.",
                })
                continue

            if file_info.get("size", 0) > settings.MAX_FILE_SIZE:
                fetch_errors.append({
                    "path": path,
                    "error": "Configuration file exceeds maximum size.",
                })
                continue

            try:
                response = client.get(f"{base_url}/{sha}")
                if response.status_code == 404:
                    fetch_errors.append({
                        "path": path,
                        "error": "GitHub blob not found (HTTP 404).",
                    })
                    continue
                raise_for_github_response(response)
                blob_data = response.json()

                if not isinstance(blob_data, dict):
                    raise ValueError("Invalid GitHub blob response.")
                if blob_data.get("encoding") != "base64":
                    raise ValueError("Unsupported Git blob encoding.")

                encoded_content = blob_data.get("content", "")
                if not isinstance(encoded_content, str):
                    raise ValueError("Invalid Base64 content.")
                encoded_content = re.sub(r"\s+", "", encoded_content)
                decoded_content = base64.b64decode(
                    encoded_content,
                    validate=True,
                )

                if len(decoded_content) > settings.MAX_FILE_SIZE:
                    raise ValueError(
                        "Configuration file exceeds maximum size."
                    )

                content = decoded_content.decode("utf-8-sig")
                config_files[path] = content

                if not (is_include or _is_requirements_config_path(path)):
                    continue
                for include_path in _parse_config_includes(content):
                    include_count += 1
                    if include_count > max_include_count:
                        fetch_errors.append({
                            "path": path,
                            "error": (
                                "Requirements include count limit exceeded; "
                                "already queued files will still be processed."
                            ),
                        })
                        break
                    if depth >= max_include_depth:
                        fetch_errors.append({
                            "path": path,
                            "error": "Requirements include depth limit exceeded.",
                        })
                        continue

                    target_path = _resolve_config_include_path(
                        path,
                        include_path,
                    )
                    if not target_path:
                        fetch_errors.append({
                            "path": path,
                            "error": (
                                "Requirements includes must be "
                                "repository-relative paths."
                            ),
                        })
                        continue
                    target_file = files_by_path.get(target_path)
                    if not target_file:
                        fetch_errors.append({
                            "path": path,
                            "error": (
                                "Included file is not present in the "
                                "filtered repository inventory: "
                                f"{target_path}"
                            ),
                        })
                        continue
                    if target_path not in queued_paths:
                        pending_files.append((
                            target_file,
                            depth + 1,
                            True,
                        ))
                        queued_paths.add(target_path)
            except (
                ValueError,
                UnicodeDecodeError,
                binascii.Error,
            ) as error:
                fetch_errors.append({
                    "path": path,
                    "error": str(error),
                })

    return config_files, fetch_errors


# -------------------------------------------------
# 5. Main repository analysis entry point
# -------------------------------------------------

def analyze_repository(repo_url: str):

    owner, repo = parse_github_url(repo_url)

    repo_data, languages, tree_data = fetch_github_data(
        owner,
        repo
    )

    (
        files,
        python_files,
        important_files,
        repository_files,
        file_selection,
    ) = filter_repository_files(tree_data)

    total_bytes = sum(languages.values())

    language_percentages = {}

    if total_bytes:
        language_percentages = {
            language: round(
                (size / total_bytes) * 100, 2
            )
            for language, size in languages.items()
        }

    tree_truncated = tree_data.get("truncated", False)
    partial_reasons = []
    if tree_truncated:
        partial_reasons.append("GitHub truncated the repository tree.")
    if file_selection["file_limit_reached"]:
        partial_reasons.append("Repository file limit reached.")
    if (
        file_selection["oversized_python_files"]
        or file_selection["oversized_config_files"]
    ):
        partial_reasons.append(
            "Some Python or dependency configuration files exceed the size limit."
        )
    selected_paths = {file_info["path"] for file_info in files}
    selected_python_files = [
        file_info
        for file_info in python_files
        if (
            file_info["path"] in selected_paths
            and file_info["size"] <= settings.MAX_FILE_SIZE
        )
    ]
    selected_important_files = [
        file_info
        for file_info in important_files
        if (
            file_info["path"] in selected_paths
            and file_info["size"] <= settings.MAX_FILE_SIZE
        )
    ]

    return {
        "repository": {
            "name": repo_data["name"],
            "full_name": repo_data["full_name"],
            "description": repo_data.get("description"),
            "url": repo_data["html_url"],
            "stars": repo_data["stargazers_count"],
            "forks": repo_data["forks_count"],
            "default_branch": repo_data["default_branch"],
            "license": (
                repo_data.get("license") or {}
            ).get("spdx_id"),
        },

        "languages": language_percentages,

        "file_summary": {
            "files_returned": len(files),
            "python_files": len(selected_python_files),
            "important_files": len(selected_important_files),
            "python_files_discovered": (
                file_selection["python_files_discovered"]
            ),
            "important_files_discovered": (
                file_selection["important_files_discovered"]
            ),
            "files_discovered": file_selection["files_discovered"],
            "tree_truncated_by_github": tree_truncated,
            "file_limit_reached": file_selection["file_limit_reached"],
            "oversized_python_files": (
                file_selection["oversized_python_files"]
            ),
            "oversized_config_files": (
                file_selection["oversized_config_files"]
            ),
            "is_partial": bool(partial_reasons),
            "partial_reasons": partial_reasons,
        },

        "files": files,
        "python_files": python_files,
        "important_files": important_files,
        "repository_files": repository_files,
    }


def fetch_source_files(
    owner,
    repo,
    source_file_infos,
    max_source_files=50,
    max_total_bytes=2_000_000,
    source_label="source",
):
    """Fetch bounded source blobs and report skipped files and limits."""
    source_files = {}
    fetch_errors = []
    total_bytes = 0
    selected_files = source_file_infos[:max_source_files]
    omitted_files = source_file_infos[max_source_files:]
    for file_info in omitted_files:
        fetch_errors.append({
            "path": file_info["path"],
            "error": "Source file limit reached; file was not fetched.",
        })

    with httpx.Client(
        headers=get_headers(),
        timeout=20.0,
        follow_redirects=False
    ) as client:
        for index, file_info in enumerate(selected_files):
            path = file_info["path"]
            sha = file_info.get("sha")
            size = file_info.get("size", 0)
            if not sha:
                fetch_errors.append({
                    "path": path,
                    "error": "Missing Git blob SHA.",
                })
                continue
            if size > settings.MAX_FILE_SIZE:
                fetch_errors.append({
                    "path": path,
                    "error": f"{source_label} file exceeds maximum size.",
                })
                continue
            if total_bytes + size > max_total_bytes:
                for skipped_file in selected_files[index:]:
                    fetch_errors.append({
                        "path": skipped_file["path"],
                        "error": "Total source byte limit reached; file was not fetched.",
                    })
                break
            blob_url = (
                f"{settings.GITHUB_API_URL}/repos/"
                f"{owner}/{repo}/git/blobs/{sha}"
            )
            response = client.get(blob_url)
            if response.status_code == 404:
                fetch_errors.append({
                    "path": path,
                    "error": "GitHub blob not found (HTTP 404).",
                })
                continue
            raise_for_github_response(response)

            try:
                blob_data = response.json()
                if not isinstance(blob_data, dict):
                    raise ValueError("Invalid GitHub blob response.")
                if blob_data.get("encoding") != "base64":
                    raise ValueError("Unsupported Git blob encoding.")
                encoded_content = blob_data.get("content", "")
                if not isinstance(encoded_content, str):
                    raise ValueError("Invalid Base64 content.")
                content = base64.b64decode(
                    re.sub(r"\s+", "", encoded_content),
                    validate=True,
                )
                if len(content) > settings.MAX_FILE_SIZE:
                    raise ValueError(
                        f"{source_label} file exceeds maximum size."
                    )
                if total_bytes + len(content) > max_total_bytes:
                    for skipped_file in selected_files[index:]:
                        fetch_errors.append({
                            "path": skipped_file["path"],
                            "error": (
                                "Total source byte limit reached; "
                                "file was not fetched."
                            ),
                        })
                    break
                source_files[path] = content.decode("utf-8-sig")
                total_bytes += len(content)
            except (
                ValueError,
                UnicodeDecodeError,
                binascii.Error,
            ) as error:
                fetch_errors.append({
                    "path": path,
                    "error": str(error),
                })

    summary = {
        "files_available": len(source_file_infos),
        "files_selected": len(selected_files),
        "files_fetched": len(source_files),
        "files_skipped": len(fetch_errors),
        "files_omitted_by_source_limit": len(omitted_files),
        "bytes_fetched": total_bytes,
        "max_source_files": max_source_files,
        "max_total_bytes": max_total_bytes,
        "is_partial": bool(fetch_errors),
    }
    return source_files, fetch_errors, summary


def fetch_python_source_files(owner, repo, python_files):
    """Fetch Python blobs and report skipped files and analysis limits."""
    return fetch_source_files(
        owner,
        repo,
        python_files,
        source_label="Python source",
    )