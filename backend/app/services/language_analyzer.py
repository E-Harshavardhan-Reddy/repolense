SOURCE_LANGUAGE_BY_EXTENSION = {
    ".adb": "Ada",
    ".ads": "Ada",
    ".as": "ActionScript",
    ".asm": "Assembly",
    ".astro": "Astro",
    ".bash": "Shell",
    ".c": "C",
    ".cc": "C++",
    ".clj": "Clojure",
    ".cljs": "Clojure",
    ".cljc": "Clojure",
    ".coffee": "CoffeeScript",
    ".cjs": "JavaScript",
    ".cpp": "C++",
    ".cs": "C#",
    ".csx": "C#",
    ".cxx": "C++",
    ".dart": "Dart",
    ".el": "Emacs Lisp",
    ".elm": "Elm",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".f": "Fortran",
    ".f03": "Fortran",
    ".f90": "Fortran",
    ".fs": "F#",
    ".fsi": "F#",
    ".fsx": "F#",
    ".go": "Go",
    ".groovy": "Groovy",
    ".h": "C",
    ".haml": "Haml",
    ".hh": "C++",
    ".hpp": "C++",
    ".hxx": "C++",
    ".hs": "Haskell",
    ".htm": "HTML",
    ".html": "HTML",
    ".java": "Java",
    ".jl": "Julia",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".lua": "Lua",
    ".m": "Objective-C",
    ".mm": "Objective-C++",
    ".ml": "OCaml",
    ".mli": "OCaml",
    ".php": "PHP",
    ".pl": "Perl",
    ".pm": "Perl",
    ".ps1": "PowerShell",
    ".psd1": "PowerShell",
    ".psm1": "PowerShell",
    ".py": "Python",
    ".pyi": "Python",
    ".r": "R",
    ".rb": "Ruby",
    ".rake": "Ruby",
    ".rs": "Rust",
    ".sass": "Sass",
    ".scala": "Scala",
    ".sc": "Scala",
    ".scss": "SCSS",
    ".sh": "Shell",
    ".sol": "Solidity",
    ".sql": "SQL",
    ".swift": "Swift",
    ".t": "Perl",
    ".ts": "TypeScript",
    ".cts": "TypeScript",
    ".mts": "TypeScript",
    ".tsx": "TypeScript",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".v": "Verilog",
    ".vhd": "VHDL",
    ".vhdl": "VHDL",
    ".y": "Yacc",
    ".yaml": "YAML",
    ".yml": "YAML",
}

_MAX_SOURCE_FILES_IN_RESPONSE = 1000


def language_for_path(path):
    extension = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return SOURCE_LANGUAGE_BY_EXTENSION.get(extension)


def analyze_source_inventory(repository_files):
    """Return bounded source-file metadata for supported language extensions."""
    source_files = []
    files_by_language = {}

    for file_info in repository_files:
        language = language_for_path(file_info["path"])
        if not language:
            continue

        files_by_language[language] = files_by_language.get(language, 0) + 1
        source_files.append({
            "path": file_info["path"],
            "language": language,
            "size_bytes": file_info.get("size", 0),
        })

    source_files.sort(key=lambda item: (item["language"].lower(), item["path"]))
    returned_files = source_files[:_MAX_SOURCE_FILES_IN_RESPONSE]
    return {
        "files": returned_files,
        "summary": {
            "files_discovered": len(source_files),
            "files_returned": len(returned_files),
            "files_by_language": dict(sorted(files_by_language.items())),
            "languages_detected": sorted(
                files_by_language,
                key=str.lower,
            ),
            "is_truncated": len(source_files) > len(returned_files),
        },
    }
