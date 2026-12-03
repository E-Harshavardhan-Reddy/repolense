import ast
import posixpath
import re
from collections import defaultdict
from pathlib import PurePosixPath

from app.services.language_analyzer import (
    SOURCE_LANGUAGE_BY_EXTENSION,
    language_for_path,
)


ENTRY_POINT_NAMES = {
    "main.py",
    "app.py",
    "run.py",
    "manage.py",
    "wsgi.py",
    "asgi.py",
    "__main__.py",
}


def path_to_module(path):
    """Convert a repository path into a possible Python module name."""
    parts = list(PurePosixPath(path).parts)
    if not parts or not parts[-1].endswith(".py"):
        return None
    if parts[-1] == "__init__.py":
        parts = parts[:-1]
    else:
        parts[-1] = parts[-1][:-3]
    if not parts:
        return None
    return ".".join(parts)


def build_module_index(source_paths):
    """Map possible import names to repository files."""
    index = defaultdict(set)
    for path in source_paths:
        module = path_to_module(path)
        if not module:
            continue
        parts = module.split(".")
        for i in range(len(parts)):
            alias = ".".join(parts[i:])
            index[alias].add(path)
    return index


def resolve_module(module_name, module_index):
    """Return a unique internal file match, if one exists."""
    if not module_name:
        return None
    matches = module_index.get(module_name, set())
    if len(matches) == 1:
        return next(iter(matches))
    return None


def get_relative_base(path, level, module):
    """Resolve the base module of a relative import."""
    current_module = path_to_module(path)
    if not current_module:
        return None
    parts = current_module.split(".")
    if path.endswith("/__init__.py") or path == "__init__.py":
        package_parts = parts
    else:
        package_parts = parts[:-1]
    remove_count = level - 1
    if remove_count >= len(package_parts):
        return None
    base_parts = package_parts[:len(package_parts) - remove_count]
    if module:
        base_parts.extend(module.split("."))
    return ".".join(base_parts)


def has_main_guard(tree):
    """Detect the common if __name__ == '__main__' pattern."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if not isinstance(test, ast.Compare):
            continue
        if not isinstance(test.left, ast.Name):
            continue
        if test.left.id != "__name__":
            continue
        if len(test.comparators) != 1:
            continue
        comparator = test.comparators[0]
        if isinstance(comparator, ast.Constant) and comparator.value == "__main__":
            return node.lineno
    return None


def analyze_python_architecture(source_files):
    """
    Detect likely entry points and internal Python import relationships.

    source_files: {repository_path: source_code}
    """
    module_index = build_module_index(source_files.keys())
    entry_points = []
    edges = []
    syntax_errors = []
    for path, source_code in source_files.items():
        try:
            tree = ast.parse(source_code)
        except SyntaxError as error:
            syntax_errors.append({
                "path": path,
                "line": error.lineno,
                "message": error.msg,
            })
            continue
        filename = PurePosixPath(path).name
        reasons = []
        score = 0
        if filename in ENTRY_POINT_NAMES:
            score += 2
            reasons.append(f"Recognized entry-point filename: {filename}")
        main_guard_line = has_main_guard(tree)
        if main_guard_line is not None:
            score += 3
            reasons.append(
                f"Contains __main__ execution guard at line {main_guard_line}"
            )
        if score:
            entry_points.append({
                "path": path,
                "score": score,
                "confidence": ("high" if score >= 3 else "medium"),
                "evidence": reasons,
            })
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = resolve_module(alias.name, module_index)
                    if target and target != path:
                        edges.append({
                            "source": path,
                            "target": target,
                            "import": alias.name,
                            "line": node.lineno,
                            "type": "import",
                        })
            elif isinstance(node, ast.ImportFrom):
                base = get_relative_base(path, node.level, node.module or "")
                if node.level > 0:
                    candidates = [base] if base else []
                else:
                    candidates = [node.module] if node.module else []
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    for candidate in candidates:
                        possible_module = (
                            f"{candidate}.{alias.name}" if candidate else alias.name
                        )
                        target = resolve_module(possible_module, module_index)
                        if target and target != path:
                            edges.append({
                                "source": path,
                                "target": target,
                                "import": possible_module,
                                "line": node.lineno,
                                "type": "from_import",
                            })
                            break
                    else:
                        for candidate in candidates:
                            target = resolve_module(candidate, module_index)
                            if target and target != path:
                                edges.append({
                                    "source": path,
                                    "target": target,
                                    "import": candidate,
                                    "line": node.lineno,
                                    "type": "from_import",
                                })
                                break
    unique_edges = []
    seen = set()
    for edge in edges:
        key = (edge["source"], edge["target"], edge["line"], edge["import"])
        if key not in seen:
            seen.add(key)
            unique_edges.append(edge)
    entry_points.sort(key=lambda item: item["score"], reverse=True)
    return {
        "entry_points": entry_points,
        "internal_imports": unique_edges,
        "syntax_errors": syntax_errors,
        "summary": {
            "files_processed": len(source_files) - len(syntax_errors),
            "entry_point_candidates": len(entry_points),
            "internal_import_relationships": len(unique_edges),
            "files_with_syntax_errors": len(syntax_errors),
        },
    }


_GENERIC_ENTRY_POINT_NAMES = {
    "app",
    "index",
    "main",
    "server",
    "start",
    "cli",
    "program",
    "run",
}

_PATH_IMPORT_LANGUAGES = {
    "Assembly",
    "C",
    "C++",
    "CSS",
    "Dart",
    "HTML",
    "Objective-C",
    "Objective-C++",
    "PHP",
    "PowerShell",
    "Ruby",
    "Sass",
    "SCSS",
    "Shell",
    "Verilog",
    "Yacc",
}

_GENERIC_IMPORT_PATTERNS = {
    "JavaScript": [
        re.compile(
            r"""^\s*(?:import|export)\b.*?\bfrom\s*['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
        re.compile(r"""^\s*import\s*['"]([^'"]+)['"]""", re.MULTILINE),
        re.compile(
            r"""(?:require|import)\s*\(\s*['"]([^'"]+)['"]\s*\)"""
        ),
    ],
    "TypeScript": [
        re.compile(
            r"""^\s*(?:import|export)\b.*?\bfrom\s*['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
        re.compile(r"""^\s*import\s*['"]([^'"]+)['"]""", re.MULTILINE),
        re.compile(
            r"""(?:require|import)\s*\(\s*['"]([^'"]+)['"]\s*\)"""
        ),
    ],
    "Vue": [
        re.compile(
            r"""^\s*(?:import|export)\b.*?\bfrom\s*['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
        re.compile(r"""^\s*import\s*['"]([^'"]+)['"]""", re.MULTILINE),
    ],
    "Svelte": [
        re.compile(
            r"""^\s*(?:import|export)\b.*?\bfrom\s*['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
        re.compile(r"""^\s*import\s*['"]([^'"]+)['"]""", re.MULTILINE),
    ],
    "Astro": [
        re.compile(
            r"""^\s*(?:import|export)\b.*?\bfrom\s*['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
        re.compile(r"""^\s*import\s*['"]([^'"]+)['"]""", re.MULTILINE),
    ],
    "Go": [
        re.compile(r'^\s*import\s+"([^"]+)"', re.MULTILINE),
        re.compile(r'^\s*"([^"]+)"', re.MULTILINE),
    ],
    "Rust": [
        re.compile(r"^\s*mod\s+([A-Za-z_]\w*)\s*;", re.MULTILINE),
        re.compile(r"\buse\s+(crate::[\w:]+|super::[\w:]+)", re.MULTILINE),
    ],
    "Java": [
        re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;", re.MULTILINE),
    ],
    "Kotlin": [
        re.compile(r"^\s*import\s+([\w.]+)", re.MULTILINE),
    ],
    "Scala": [
        re.compile(r"^\s*import\s+([\w.]+)", re.MULTILINE),
    ],
    "Groovy": [
        re.compile(r"^\s*import\s+([\w.]+)", re.MULTILINE),
    ],
    "C#": [
        re.compile(r"^\s*using\s+([\w.]+)\s*;", re.MULTILINE),
    ],
    "F#": [
        re.compile(r"^\s*open\s+([\w.]+)", re.MULTILINE),
    ],
    "C": [
        re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE),
    ],
    "C++": [
        re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE),
    ],
    "Objective-C": [
        re.compile(r'^\s*#\s*import\s+"([^"]+)"', re.MULTILINE),
        re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE),
    ],
    "Objective-C++": [
        re.compile(r'^\s*#\s*import\s+"([^"]+)"', re.MULTILINE),
        re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE),
    ],
    "Ruby": [
        re.compile(
            r"""^\s*require_relative\s*['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
        re.compile(
            r"""^\s*require\s*['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
    ],
    "PHP": [
        re.compile(
            r"""(?:require|include)(?:_once)?\s*(?:\(\s*)?['"]([^'"]+)['"]"""
        ),
        re.compile(r"^\s*use\s+([A-Za-z_][\w\\]*)\s*;", re.MULTILINE),
    ],
    "Dart": [
        re.compile(
            r"""^\s*(?:import|export|part)\s+['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
    ],
    "Shell": [
        re.compile(
            r"""^\s*(?:source|\.)\s+['"]?([./][^'"\s]+)['"]?""",
            re.MULTILINE,
        ),
    ],
    "HTML": [
        re.compile(
            r"""<(?:script|link)\b[^>]*?\b(?:src|href)\s*=\s*['"]([^'"]+)['"]""",
            re.IGNORECASE,
        ),
    ],
    "CSS": [
        re.compile(
            r"""@(?:import|use|forward)\s+(?:url\()?['"]([^'"]+)['"]"""
        ),
    ],
    "SCSS": [
        re.compile(
            r"""@(?:import|use|forward)\s+(?:url\()?['"]([^'"]+)['"]"""
        ),
    ],
    "Sass": [
        re.compile(
            r"""@(?:import|use|forward)\s+(?:url\()?['"]([^'"]+)['"]"""
        ),
    ],
    "Elixir": [
        re.compile(r"^\s*(?:alias|import|use|require)\s+([\w.]+)", re.MULTILINE),
    ],
    "Perl": [
        re.compile(r"^\s*(?:use|require)\s+['\"]?([\w./]+)", re.MULTILINE),
    ],
    "Haskell": [
        re.compile(
            r"^\s*import\s+(?:qualified\s+)?([\w.]+)",
            re.MULTILINE,
        ),
    ],
    "Julia": [
        re.compile(r"""include\s*\(\s*['"]([^'"]+)['"]\s*\)"""),
    ],
    "Lua": [
        re.compile(r"""require\s*\(?\s*['"]([^'"]+)['"]\s*\)?"""),
    ],
    "R": [
        re.compile(r"""source\s*\(\s*['"]([^'"]+)['"]"""),
    ],
    "Solidity": [
        re.compile(r"""^\s*import\s+['"]([^'"]+)['"]""", re.MULTILINE),
    ],
    "Ada": [
        re.compile(r"^\s*with\s+([\w.]+)\s*;", re.MULTILINE | re.IGNORECASE),
    ],
    "Clojure": [
        re.compile(r"\[\s*([A-Za-z_][\w.-]+)\s*(?:\:as\b|\])"),
    ],
    "Elm": [
        re.compile(r"^\s*import\s+([\w.]+)", re.MULTILINE),
    ],
    "Swift": [
        re.compile(r"^\s*import\s+([\w.]+)", re.MULTILINE),
    ],
    "ActionScript": [
        re.compile(r"^\s*import\s+([\w.]+)\s*;", re.MULTILINE),
    ],
    "CoffeeScript": [
        re.compile(
            r"""^\s*import\s+.*?\s+from\s+['"]([^'"]+)['"]""",
            re.MULTILINE,
        ),
        re.compile(r"""require\s*\(?\s*['"]([^'"]+)['"]\s*\)?"""),
    ],
    "Emacs Lisp": [
        re.compile(r"\(require\s+'([\w-]+)"),
    ],
    "OCaml": [
        re.compile(r"^\s*open\s+([A-Z][\w.]*)", re.MULTILINE),
    ],
    "PowerShell": [
        re.compile(
            r"""^\s*(?:\.|&)\s*['"]?([./\\][^'"\s]+)['"]?""",
            re.MULTILINE,
        ),
        re.compile(
            r"""^\s*Import-Module\s+['"]?([\w./\\-]+)""",
            re.MULTILINE | re.IGNORECASE,
        ),
    ],
    "Fortran": [
        re.compile(
            r"""^\s*include\s+['"]([^'"]+)['"]""",
            re.MULTILINE | re.IGNORECASE,
        ),
        re.compile(r"^\s*use\s+([\w]+)", re.MULTILINE | re.IGNORECASE),
    ],
    "Verilog": [
        re.compile(r'^\s*`include\s+"([^"]+)"', re.MULTILINE),
    ],
    "VHDL": [
        re.compile(r"^\s*use\s+([\w.]+)\s*;", re.MULTILINE | re.IGNORECASE),
    ],
    "Yacc": [
        re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE),
    ],
    "Assembly": [
        re.compile(
            r"""^\s*(?:\.include|INCLUDE)\s+['"]([^'"]+)['"]""",
            re.MULTILINE | re.IGNORECASE,
        ),
    ],
    "Haml": [
        re.compile(r"""^\s*=+\s*render\s+['"]([^'"]+)['"]""", re.MULTILINE),
    ],
}

_ALL_SOURCE_EXTENSIONS = set(SOURCE_LANGUAGE_BY_EXTENSION)


def _module_indexes(source_files):
    aliases = defaultdict(set)
    class_symbols = defaultdict(set)
    namespace_symbols = defaultdict(set)
    for path, source in source_files.items():
        language = language_for_path(path)
        if not language:
            continue
        path_without_extension = path.rsplit(".", 1)[0]
        basename = PurePosixPath(path_without_extension).name
        for alias in (
            path_without_extension,
            path_without_extension.replace("/", "."),
            basename,
        ):
            aliases[alias].add(path)
            aliases[alias.lower()].add(path)
        path_parts = path_without_extension.split("/")
        for index in range(len(path_parts)):
            alias = ".".join(path_parts[index:])
            aliases[alias].add(path)
            aliases[alias.lower()].add(path)

        if language in {
            "Java",
            "Kotlin",
            "Scala",
            "Groovy",
            "C#",
            "F#",
            "PHP",
        }:
            namespace_match = re.search(
                r"^\s*(?:package|namespace|module)\s+([\w.\\]+)",
                source,
                re.MULTILINE,
            )
            namespace = (
                namespace_match.group(1).replace("\\", ".")
                if namespace_match
                else ""
            )
            if namespace:
                namespace_symbols[namespace].add(path)
                namespace_symbols[namespace.lower()].add(path)
            for class_match in re.finditer(
                r"\b(?:class|interface|enum|object|record)\s+([A-Za-z_]\w*)",
                source,
            ):
                class_name = class_match.group(1)
                class_symbols[class_name].add(path)
                class_symbols[class_name.lower()].add(path)
                if namespace:
                    qualified_name = f"{namespace}.{class_name}"
                    class_symbols[qualified_name].add(path)
                    class_symbols[qualified_name.lower()].add(path)

        if language == "Elixir":
            for module_match in re.finditer(
                r"\bdefmodule\s+([\w.]+)",
                source,
            ):
                module_name = module_match.group(1)
                aliases[module_name].add(path)
                aliases[module_name.lower()].add(path)
        if language in {"Elm", "Haskell"}:
            module_match = re.search(
                r"^\s*module\s+([\w.]+)",
                source,
                re.MULTILINE,
            )
            if module_match:
                module_name = module_match.group(1)
                aliases[module_name].add(path)
                aliases[module_name.lower()].add(path)

    return aliases, class_symbols, namespace_symbols


def _resolve_path(
    path,
    specifier,
    language,
    source_paths,
    stem_index,
    allow_bare=False,
):
    if specifier.startswith((
        "http://",
        "https://",
        "data:",
        "node:",
        "package:",
        "dart:",
    )):
        return []
    directory = posixpath.dirname(path)
    if specifier.startswith("crate::"):
        directory = "src"
        specifier = specifier[len("crate::"):].replace("::", "/")
    elif specifier.startswith("super::"):
        specifier = posixpath.join(
            posixpath.dirname(path),
            specifier[len("super::"):].replace("::", "/"),
        )

    if specifier.startswith("/"):
        base = posixpath.normpath(specifier.lstrip("/"))
    elif specifier.startswith(("./", "../")):
        base = posixpath.normpath(posixpath.join(directory, specifier))
    elif allow_bare or (
        PurePosixPath(specifier).suffix
        and language in _PATH_IMPORT_LANGUAGES
    ):
        base = posixpath.normpath(posixpath.join(directory, specifier))
    else:
        return []

    if base == ".." or base.startswith("../"):
        return []

    exact_matches = set()
    if base in source_paths:
        exact_matches.add(base)
    exact_matches.update(stem_index.get(base, set()))

    if not PurePosixPath(base).suffix:
        for extension in _ALL_SOURCE_EXTENSIONS:
            exact = f"{base}{extension}"
            if exact in source_paths:
                exact_matches.add(exact)
            index_base = posixpath.join(base, f"index{extension}")
            if index_base in source_paths:
                exact_matches.add(index_base)
            module_base = posixpath.join(base, f"mod{extension}")
            if module_base in source_paths:
                exact_matches.add(module_base)
    return list(exact_matches) if len(exact_matches) == 1 else []


def _resolve_import_targets(
    path,
    specifier,
    language,
    import_kind,
    source_paths,
    stem_index,
    go_directory_index,
    aliases,
    class_symbols,
    namespace_symbols,
    go_module,
):
    if language == "Go" and go_module and (
        specifier == go_module or specifier.startswith(go_module + "/")
    ):
        relative_package = (
            specifier[len(go_module) + 1:]
            if specifier != go_module
            else ""
        )
        directory = posixpath.normpath(relative_package)
        return sorted(go_directory_index.get(directory, set()))

    if import_kind == "rust_mod":
        return _resolve_path(
            path,
            f"./{specifier}.rs",
            language,
            source_paths,
            stem_index,
            allow_bare=True,
        ) or _resolve_path(
            path,
            f"./{specifier}/mod.rs",
            language,
            source_paths,
            stem_index,
            allow_bare=True,
        )

    if import_kind == "rust_use":
        path_module = specifier
        for prefix in ("crate::", "super::", "self::"):
            path_module = path_module.removeprefix(prefix)
        parts = path_module.replace("::", ".").split(".")
        for index in range(len(parts), 0, -1):
            target = aliases.get(".".join(parts[:index]), set())
            if len(target) == 1:
                return list(target)
        return []

    if import_kind == "path":
        return _resolve_path(
            path,
            specifier,
            language,
            source_paths,
            stem_index,
            allow_bare=True,
        )

    if specifier.startswith(("./", "../", "/")):
        return _resolve_path(
            path,
            specifier,
            language,
            source_paths,
            stem_index,
            allow_bare=import_kind == "path",
        )

    if import_kind in {"jvm", "namespace"}:
        symbol = class_symbols if import_kind == "jvm" else namespace_symbols
        normalized = specifier.replace("\\", ".")
        matches = symbol.get(normalized, set()) or symbol.get(
            normalized.lower(),
            set(),
        )
        if len(matches) == 1:
            return list(matches)
        if import_kind == "namespace":
            return []

    alias_names = [
        specifier,
        specifier.replace("\\", "."),
        specifier.replace("/", "."),
    ]
    if "." in specifier:
        alias_names.append(specifier.rsplit(".", 1)[-1])
    for alias in alias_names:
        matches = aliases.get(alias, set()) or aliases.get(alias.lower(), set())
        if len(matches) == 1:
            return list(matches)
    return []


def _imports_for_file(language, source):
    patterns = _GENERIC_IMPORT_PATTERNS.get(language, [])
    for import_kind, pattern in enumerate(patterns):
        kind = "import"
        if language == "Rust":
            kind = "rust_mod" if import_kind == 0 else "rust_use"
        elif language in {"Java", "Kotlin", "Scala", "Groovy"}:
            kind = "jvm"
        elif language == "C#":
            kind = "namespace"
        elif language == "F#":
            kind = "namespace"
        elif language == "PHP" and import_kind == 1:
            kind = "jvm"
        elif language == "Ruby" and import_kind == 0:
            kind = "path"
        elif language == "Elm":
            kind = "elm"
        elif language in _PATH_IMPORT_LANGUAGES:
            kind = "path"
        if language == "PHP" and import_kind == 0:
            kind = "path"
        elif language == "Fortran" and import_kind == 0:
            kind = "path"
        for match in pattern.finditer(source):
            specifier = match.group(1)
            line = source.count("\n", 0, match.start()) + 1
            yield specifier, line, kind


def _generic_entry_point(path, language, source):
    filename = PurePosixPath(path).name.lower()
    stem = PurePosixPath(path).stem.lower()
    reasons = []
    score = 0
    if (
        stem in _GENERIC_ENTRY_POINT_NAMES
        and language not in {"CSS", "Haml", "Sass", "SCSS", "SQL"}
    ) or filename in {
        "main.rs",
        "main.go",
        "main.swift",
        "main.dart",
        "index.html",
        "index.php",
    }:
        score += 2
        reasons.append(f"Recognized entry-point filename: {filename}")

    patterns = {
        "JavaScript": r"require\.main\s*===?\s*module|process\.argv\[1\]",
        "TypeScript": r"require\.main\s*===?\s*module|process\.argv\[1\]",
        "Go": r"(?m)^\s*package\s+main\b[\s\S]*?\bfunc\s+main\s*\(",
        "Rust": r"\bfn\s+main\s*\(",
        "Java": r"\b(?:(?:public|private|protected)\s+)?static\s+void\s+main\s*\(",
        "Kotlin": r"\bfun\s+main\s*\(",
        "C": r"\bmain\s*\([^;]*\)\s*\{",
        "C++": r"\bmain\s*\([^;]*\)\s*\{",
        "C#": r"\bstatic\s+(?:void|int|Task)\s+Main\s*\(",
        "Dart": r"\bvoid\s+main\s*\(",
        "Swift": r"@main\b|\bmain\.swift$",
        "Ruby": r"\$PROGRAM_NAME\s*==?\s*__FILE__",
        "PHP": r"\b(?:require|include)_once\b",
        "Elixir": r"\bdef\s+main\s*\(",
        "Shell": r"^#!",
    }
    pattern = patterns.get(language)
    if pattern and re.search(pattern, source, re.MULTILINE):
        score += 3
        reasons.append(f"Contains a recognized {language} program entry")

    if language == "Go" and re.search(r"(?m)^\s*package\s+main\b", source):
        if not any("recognized Go program entry" in reason for reason in reasons):
            score += 1
            reasons.append("Declares the Go main package")
    if not score:
        return None
    return {
        "path": path,
        "language": language,
        "score": score,
        "confidence": "high" if score >= 3 else "medium",
        "evidence": reasons,
    }


def analyze_repository_architecture(source_files):
    """Build a bounded static module graph for recognized repository languages."""
    recognized_files = {
        path: source
        for path, source in source_files.items()
        if language_for_path(path)
        and language_for_path(path) != "YAML"
    }
    python_files = {
        path: source
        for path, source in recognized_files.items()
        if language_for_path(path) == "Python" and path.endswith(".py")
    }
    python_result = analyze_python_architecture(python_files)
    aliases, class_symbols, namespace_symbols = _module_indexes(
        recognized_files
    )
    source_paths = set(recognized_files)
    stem_index = defaultdict(set)
    go_directory_index = defaultdict(set)
    for source_path in source_paths:
        stem_index[source_path.rsplit(".", 1)[0]].add(source_path)
        if language_for_path(source_path) == "Go":
            go_directory_index[posixpath.dirname(source_path)].add(source_path)
    go_module = None
    for path, source in source_files.items():
        if PurePosixPath(path).name == "go.mod":
            match = re.search(r"(?m)^\s*module\s+(\S+)", source)
            if match:
                go_module = match.group(1)
                break

    entries = [
        {**entry, "language": "Python"}
        for entry in python_result["entry_points"]
    ]
    edges = [
        {**edge, "language": "Python"}
        for edge in python_result["internal_imports"]
    ]
    for path, source in recognized_files.items():
        language = language_for_path(path)
        if language == "Python":
            continue
        entry = _generic_entry_point(path, language, source)
        if entry:
            entries.append(entry)
        for specifier, line, import_kind in _imports_for_file(language, source):
            targets = _resolve_import_targets(
                path,
                specifier,
                language,
                import_kind,
                source_paths,
                stem_index,
                go_directory_index,
                aliases,
                class_symbols,
                namespace_symbols,
                go_module,
            )
            for target in targets:
                target_language = language_for_path(target)
                cross_language_path = (
                    import_kind == "path"
                    or specifier.startswith(("./", "../", "/"))
                )
                if target == path or (
                    target_language != language and not cross_language_path
                ):
                    continue
                edges.append({
                    "source": path,
                    "target": target,
                    "import": specifier,
                    "line": line,
                    "type": import_kind,
                    "language": language,
                })

    unique_edges = []
    seen_edges = set()
    for edge in edges:
        signature = (
            edge["source"],
            edge["target"],
            edge["line"],
            edge["import"],
            edge["language"],
        )
        if signature not in seen_edges:
            seen_edges.add(signature)
            unique_edges.append(edge)

    files_by_language = defaultdict(int)
    for path in recognized_files:
        files_by_language[language_for_path(path)] += 1
    entries.sort(key=lambda item: (-item["score"], item["path"]))
    unique_edges.sort(
        key=lambda item: (
            item["language"],
            item["source"],
            item["line"],
            item["target"],
        )
    )
    return {
        "files": [
            {"path": path, "language": language_for_path(path)}
            for path in sorted(recognized_files)
        ],
        "entry_points": entries,
        "internal_imports": unique_edges,
        "syntax_errors": python_result["syntax_errors"],
        "summary": {
            "files_processed": (
                len(recognized_files)
                - len(python_result["syntax_errors"])
            ),
            "entry_point_candidates": len(entries),
            "internal_import_relationships": len(unique_edges),
            "files_with_syntax_errors": len(python_result["syntax_errors"]),
            "files_by_language": dict(sorted(files_by_language.items())),
            "languages_detected": sorted(files_by_language, key=str.lower),
        },
    }