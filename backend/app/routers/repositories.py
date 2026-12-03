from pathlib import PurePosixPath

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, HttpUrl

import httpx

from app.services.github_service import (
    GitHubRateLimitError,
    RepositoryRequestError,
    analyze_repository,
    fetch_config_files,
    fetch_python_source_files,
    fetch_source_files,
    parse_github_url,
)
from app.services.language_analyzer import (
    analyze_source_inventory,
    language_for_path,
)
from app.services.architecture_analyzer import analyze_repository_architecture
from app.services.database_analyzer import (
    analyze_database_architecture,
    redact_config_file_contents,
)
from app.services.dependency_analyzer import analyze_dependencies
from app.services.python_analyzer import analyze_python_code


router = APIRouter(
    prefix="/api/repositories",
    tags=["Repositories"]
)


class RepositoryRequest(BaseModel):
    repo_url: HttpUrl


def github_http_exception(error):
    status = error.response.status_code
    if isinstance(error, GitHubRateLimitError):
        reset_time = error.response.headers.get("X-RateLimit-Reset")
        detail = "GitHub API rate limit exceeded. Try again later."
        if reset_time:
            detail += f" Rate limit resets at Unix timestamp {reset_time}."
        return HTTPException(status_code=503, detail=detail)
    if status == 403:
        return HTTPException(
            status_code=403,
            detail="GitHub denied access. Check repository access or token permissions.",
        )
    if status == 401:
        return HTTPException(
            status_code=502,
            detail="GitHub rejected the configured credentials.",
        )
    if status == 429:
        return HTTPException(
            status_code=503,
            detail="GitHub API rate limit exceeded. Try again later.",
        )
    return HTTPException(
        status_code=502,
        detail=f"GitHub API returned HTTP {status}.",
    )


@router.post("/analyze")
def analyze_github_repository(request: RepositoryRequest):

    try:
        result = analyze_repository(str(request.repo_url))
        public_result = {
            key: value
            for key, value in result.items()
            if key != "repository_files"
        }
        selected_paths = {
            file_info["path"] for file_info in result["files"]
        }
        for key in ("python_files", "important_files"):
            public_result[key] = [
                file_info
                for file_info in result[key]
                if file_info["path"] in selected_paths
            ]
        public_result["source_analysis"] = analyze_source_inventory(
            result.get("repository_files", [])
        )

        return {
            "success": True,
            "data": public_result
        }

    except RepositoryRequestError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except httpx.HTTPStatusError as error:
        raise github_http_exception(error)

    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to GitHub."
        )


@router.post("/analyze/code")
def analyze_repository_code(request: RepositoryRequest):

    try:
        repo_url = str(request.repo_url)

        # Step 1: Retrieve repository information
        repository_data = analyze_repository(repo_url)

        # Step 2: Extract repository owner and name
        owner, repo = parse_github_url(repo_url)
        source_analysis = analyze_source_inventory(
            repository_data.get("repository_files", [])
        )

        # Step 3: Fetch dependency configuration file contents
        config_files, config_fetch_errors = fetch_config_files(
            owner,
            repo,
            repository_data["important_files"],
            repository_data["repository_files"],
        )
        dependency_analysis = analyze_dependencies(config_files)

        # Step 4: Fetch actual Python source files
        (
            source_files,
            source_fetch_errors,
            source_fetch_summary,
        ) = fetch_python_source_files(
            owner,
            repo,
            repository_data["python_files"]
        )
        database_analysis = analyze_database_architecture(
            source_files,
            dependency_analysis,
            config_files,
        )

        # Step 5: Analyze every downloaded Python file
        analyzed_files = {}
        for path, source_code in source_files.items():
            analysis = analyze_python_code(source_code)
            analyzed_files[path] = analysis

        architecture_file_infos = [
            file_info
            for file_info in repository_data.get("repository_files", [])
            if language_for_path(file_info["path"])
            and language_for_path(file_info["path"])
            not in {"Python", "YAML"}
        ]
        architecture_file_infos.sort(
            key=lambda file_info: (
                PurePosixPath(file_info["path"]).stem.lower()
                not in {
                    "app",
                    "cli",
                    "index",
                    "main",
                    "program",
                    "run",
                    "server",
                    "start",
                },
                file_info["path"],
            )
        )
        architecture_source_files, architecture_fetch_errors, architecture_fetch_summary = (
            fetch_source_files(
                owner,
                repo,
                architecture_file_infos,
                source_label="Source",
            )
        )
        architecture_sources = {
            **source_files,
            **architecture_source_files,
            **config_files,
        }
        architecture = analyze_repository_architecture(architecture_sources)
        partial_reasons = list(
            repository_data["file_summary"]["partial_reasons"]
        )
        if source_fetch_summary["is_partial"]:
            partial_reasons.append(
                "Some Python source files were skipped or a source limit was reached."
            )
        if architecture_fetch_summary["is_partial"]:
            partial_reasons.append(
                "Some non-Python source files were skipped or a source limit was reached."
            )
        if config_fetch_errors:
            partial_reasons.append(
                "Some dependency configuration files could not be fetched."
            )
        if dependency_analysis["errors"]:
            partial_reasons.append(
                "Some dependency configuration files could not be parsed."
            )
        if architecture["summary"]["files_with_syntax_errors"]:
            partial_reasons.append(
                "Some Python source files could not be parsed."
            )
        if source_analysis["summary"]["is_truncated"]:
            partial_reasons.append(
                "The source-file inventory was limited to the first "
                "1,000 files."
            )

        # Step 6: Return combined results
        return {
            "success": True,
            "repository": repository_data["repository"],
            "file_summary": repository_data["file_summary"],
            "languages": repository_data["languages"],
            "source_analysis": source_analysis,
            "python_analysis": analyzed_files,
            "files_analyzed": len(analyzed_files),
            "architecture": architecture,
            "config_files": redact_config_file_contents(config_files),
            "config_fetch_errors": config_fetch_errors,
            "dependency_analysis": dependency_analysis,
            "database_analysis": database_analysis,
            "source_fetch_errors": source_fetch_errors,
            "source_fetch_summary": source_fetch_summary,
            "architecture_fetch_errors": architecture_fetch_errors,
            "architecture_fetch_summary": architecture_fetch_summary,
            "analysis_completeness": {
                "is_partial": bool(partial_reasons),
                "reasons": partial_reasons,
            },
        }

    except RepositoryRequestError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except httpx.HTTPStatusError as error:
        raise github_http_exception(error)

    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to GitHub."
        )
