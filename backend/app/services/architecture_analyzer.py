import ast
from collections import defaultdict
from pathlib import PurePosixPath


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