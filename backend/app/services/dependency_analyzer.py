import ast
import configparser
import json
import re
import shlex
import tomllib
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet


_DEVELOPMENT_GROUP_NAMES = {
    "dev",
    "develop",
    "development",
    "test",
    "tests",
    "testing",
}
_MAX_REQUIREMENTS_INCLUDE_DEPTH = 10
_MAX_REQUIREMENTS_INCLUDE_COUNT = 100


def normalize_dependency(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_requirement_line(line):
    if not isinstance(line, str):
        return None

    declaration = line.strip()
    requirement_text = re.split(r"\s+#", declaration, maxsplit=1)[0].strip()
    if not requirement_text or requirement_text.startswith("-"):
        return None

    try:
        requirement = Requirement(requirement_text)
    except InvalidRequirement:
        return None

    return {
        "name": requirement.name,
        "normalized_name": normalize_dependency(requirement.name),
        "version_specifier": str(requirement.specifier),
        "extras": sorted(requirement.extras),
        "markers": str(requirement.marker) if requirement.marker else None,
        "declaration": declaration,
    }


def parse_requirements(content):
    dependencies = []
    for line_number, line in enumerate(content.splitlines(), start=1):
        dependency = parse_requirement_line(line)
        if dependency:
            dependency["line"] = line_number
            dependencies.append(dependency)
    return dependencies


def _parse_requirement_list(values):
    if not isinstance(values, list):
        return []
    return [
        dependency
        for value in values
        if (dependency := parse_requirement_line(value))
    ]


def parse_pyproject(content):
    data = tomllib.loads(content)
    project = data.get("project", {})

    runtime = _parse_requirement_list(project.get("dependencies", []))
    optional = {
        group: _parse_requirement_list(requirements)
        for group, requirements in project.get(
            "optional-dependencies", {}
        ).items()
    }
    development = {
        group: _parse_requirement_list(requirements)
        for group, requirements in data.get(
            "dependency-groups", {}
        ).items()
    }

    return {
        "runtime": runtime,
        "optional": optional,
        "development": development,
    }


def parse_setup_cfg(content):
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(content)
    result = {
        "runtime": [],
        "development": [],
        "optional": {},
    }

    if parser.has_section("options"):
        result["runtime"] = parse_requirements(
            parser.get("options", "install_requires", fallback="")
        )

    if parser.has_section("options.extras_require"):
        for group, requirements in parser.items("options.extras_require"):
            parsed = parse_requirements(requirements)
            if group.lower() in _DEVELOPMENT_GROUP_NAMES:
                result["development"].extend(parsed)
            else:
                result["optional"][group] = parsed

    return result


def _parse_setup_values(values):
    if not isinstance(values, (list, tuple)):
        return []
    return [
        dependency
        for value in values
        if isinstance(value, str)
        and (dependency := parse_requirement_line(value))
    ]


def _get_setup_call_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _get_setup_call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


class _SetupImportVisitor(ast.NodeVisitor):
    def __init__(self):
        self.setup_names = set()
        self.module_names = set()

    def visit_FunctionDef(self, node):
        return

    def visit_AsyncFunctionDef(self, node):
        return

    def visit_ClassDef(self, node):
        return

    def visit_Import(self, node):
        for alias in node.names:
            if alias.name == "setuptools":
                self.module_names.add(alias.asname or alias.name)
            elif alias.name == "distutils":
                self.module_names.add(alias.asname or alias.name)
            elif alias.name == "distutils.core":
                self.module_names.add(alias.asname or "distutils")

    def visit_ImportFrom(self, node):
        if (
            node.module not in {"setuptools", "distutils.core"}
        ):
            return
        for alias in node.names:
            if alias.name == "setup":
                self.setup_names.add(alias.asname or alias.name)


class _SetuptoolsSetupCallVisitor(ast.NodeVisitor):
    def __init__(self, setup_names, module_names):
        self.setup_names = setup_names
        self.module_names = module_names
        self.calls = []

    def visit_FunctionDef(self, node):
        return

    def visit_AsyncFunctionDef(self, node):
        return

    def visit_ClassDef(self, node):
        return

    def visit_Call(self, node):
        call_name = _get_setup_call_name(node.func)
        if call_name in self.setup_names or any(
            call_name in {
                f"{module_name}.setup",
                f"{module_name}.core.setup",
            }
            for module_name in self.module_names
        ):
            self.calls.append(node)
        self.generic_visit(node)


def parse_setup_py(content):
    """Extract literal setup dependencies without executing repository code."""
    try:
        tree = ast.parse(content)
    except SyntaxError as error:
        raise ValueError(f"Invalid Python syntax: {error.msg}") from error

    imports = _SetupImportVisitor()
    imports.visit(tree)
    calls = _SetuptoolsSetupCallVisitor(
        imports.setup_names,
        imports.module_names,
    )
    calls.visit(tree)

    result = {
        "runtime": [],
        "development": [],
        "optional": {},
    }

    for node in calls.calls:
        for keyword in node.keywords:
            if keyword.arg not in {"install_requires", "extras_require"}:
                continue
            try:
                values = ast.literal_eval(keyword.value)
            except (ValueError, TypeError):
                continue

            if keyword.arg == "install_requires":
                result["runtime"].extend(_parse_setup_values(values))
                continue

            if not isinstance(values, dict):
                continue
            for group, requirements in values.items():
                if not isinstance(group, str):
                    continue
                parsed = _parse_setup_values(requirements)
                if group.lower() in _DEVELOPMENT_GROUP_NAMES:
                    result["development"].extend(parsed)
                else:
                    result["optional"][group] = parsed

    return result


def _pipfile_dependency(name, value):
    if isinstance(value, dict):
        version = value.get("version")
        extras = value.get("extras", [])
        markers = value.get("markers")
        source_type = next(
            (
                source
                for source in ("git", "hg", "bzr", "svn", "path", "file")
                if source in value
            ),
            "version" if version is not None else "unspecified",
        )
        source_reference = value.get(source_type)
        editable = value.get("editable", False)
    else:
        version = value
        extras = []
        markers = None
        source_type = "version"
        source_reference = value
        editable = False

    version_specifier = None
    if isinstance(version, str):
        try:
            version_specifier = str(SpecifierSet(version))
        except InvalidSpecifier:
            pass

    declaration = f"{name} = {json.dumps(value, sort_keys=True)}"
    return {
        "name": name,
        "normalized_name": normalize_dependency(name),
        "version_specifier": version_specifier,
        "source_type": source_type,
        "source_reference": source_reference,
        "editable": editable if isinstance(editable, bool) else False,
        "extras": sorted(extras) if isinstance(extras, list) else [],
        "markers": markers,
        "declaration": declaration,
    }


def _convert_pipfile_packages(packages):
    if not isinstance(packages, dict):
        raise ValueError("Pipfile dependency groups must be tables.")
    return [
        _pipfile_dependency(name, value)
        for name, value in packages.items()
        if isinstance(name, str)
    ]


def parse_pipfile(content):
    data = tomllib.loads(content)
    return {
        "runtime": _convert_pipfile_packages(data.get("packages", {})),
        "development": _convert_pipfile_packages(
            data.get("dev-packages", {})
        ),
    }


def _convert_locked_packages(packages):
    if not isinstance(packages, dict):
        raise ValueError("Pipfile.lock dependency groups must be objects.")

    results = []
    for name, details in packages.items():
        if not isinstance(details, dict):
            raise ValueError(f"Invalid locked dependency details for {name}.")
        results.append({
            "name": name,
            "normalized_name": normalize_dependency(name),
            "version": details.get("version"),
            "markers": details.get("markers"),
            "declaration": (
                f"{name} = {json.dumps(details, sort_keys=True)}"
            ),
        })
    return results


def parse_pipfile_lock(content):
    data = json.loads(content)
    return {
        "runtime": _convert_locked_packages(data.get("default", {})),
        "development": _convert_locked_packages(data.get("develop", {})),
    }


def _manifest_dependency(name, value):
    source_type = "version"
    source_reference = value
    version = value
    if isinstance(value, dict):
        version = value.get("version")
        source_type = next(
            (
                source
                for source in ("git", "path", "url")
                if source in value
            ),
            "version" if version is not None else "unspecified",
        )
        source_reference = value.get(source_type)

    return {
        "name": name,
        "normalized_name": normalize_dependency(name),
        "version_specifier": version if isinstance(version, str) else None,
        "source_type": source_type,
        "source_reference": source_reference,
        "declaration": f"{name} = {json.dumps(value, sort_keys=True)}",
    }


def _manifest_group(data, key):
    values = data.get(key, {})
    if not isinstance(values, dict):
        return []
    return [
        _manifest_dependency(name, value)
        for name, value in values.items()
        if isinstance(name, str)
    ]


def parse_package_json(content):
    data = json.loads(content)
    optional = {}
    peer = _manifest_group(data, "peerDependencies")
    if peer:
        optional["peer"] = peer
    return {
        "runtime": _manifest_group(data, "dependencies"),
        "development": _manifest_group(data, "devDependencies"),
        "optional": {
            **({"optional": _manifest_group(data, "optionalDependencies")}
               if data.get("optionalDependencies") else {}),
            **optional,
        },
    }


def parse_cargo_toml(content):
    data = tomllib.loads(content)
    return {
        "runtime": _manifest_group(data, "dependencies"),
        "development": (
            _manifest_group(data, "dev-dependencies")
            + _manifest_group(data, "build-dependencies")
        ),
        "optional": {},
    }


def parse_go_mod(content):
    dependencies = []
    in_require_block = False
    for line in content.splitlines():
        declaration = line.split("//", 1)[0].strip()
        if not declaration:
            continue
        if declaration.startswith("require ("):
            in_require_block = True
            continue
        if in_require_block and declaration == ")":
            in_require_block = False
            continue
        if declaration.startswith("require "):
            declaration = declaration[len("require "):].strip()
        elif not in_require_block:
            continue

        match = re.match(r"^(\S+)\s+(\S+)", declaration)
        if not match:
            continue
        name, version = match.groups()
        dependency = _manifest_dependency(name, version)
        dependency["declaration"] = declaration
        dependencies.append(dependency)
    return {
        "runtime": dependencies,
        "development": [],
        "optional": {},
    }


def parse_composer_json(content):
    data = json.loads(content)
    return {
        "runtime": _manifest_group(data, "require"),
        "development": _manifest_group(data, "require-dev"),
        "optional": {},
    }


def parse_gemfile(content):
    runtime = []
    development = []
    in_development_group = False
    for line in content.splitlines():
        if re.match(
            r"^\s*group\s+:(?:development|test|testing|dev)\b",
            line,
        ):
            in_development_group = True
            continue
        if in_development_group and re.match(r"^\s*end\b", line):
            in_development_group = False
            continue
        match = re.match(
            r"""^\s*gem\s+['"]([^'"]+)['"](?:\s*,\s*['"]([^'"]+)['"])?""",
            line,
        )
        if not match:
            continue
        name, version = match.groups()
        dependency = _manifest_dependency(name, version or "*")
        dependency["declaration"] = line.strip()
        (development if in_development_group else runtime).append(dependency)
    return {
        "runtime": runtime,
        "development": development,
        "optional": {},
    }


def parse_gradle(content):
    runtime = []
    development = []
    configurations = {
        "api",
        "implementation",
        "compileonly",
        "runtimeonly",
        "annotationprocessor",
        "kapt",
    }
    development_configurations = {
        "testimplementation",
        "testruntimeonly",
        "testcompileonly",
        "testannotationprocessor",
    }
    pattern = re.compile(
        r"""^[ \t]*([A-Za-z]+)[ \t]*(?:\([ \t]*)?['"]([^'"]+)['"][ \t]*\)?""",
        re.MULTILINE,
    )
    for match in pattern.finditer(content):
        configuration, coordinate = match.groups()
        configuration = configuration.lower()
        if configuration not in configurations | development_configurations:
            continue
        parts = coordinate.split(":")
        if len(parts) < 2:
            continue
        name = ":".join(parts[:2])
        version = parts[2] if len(parts) > 2 else None
        dependency = _manifest_dependency(name, version)
        dependency["declaration"] = match.group(0).strip()
        target = (
            development
            if configuration in development_configurations
            else runtime
        )
        target.append(dependency)
    return {
        "runtime": runtime,
        "development": development,
        "optional": {},
    }


def _xml_local_name(tag):
    return tag.rsplit("}", 1)[-1]


def parse_pom_xml(content):
    root = ET.fromstring(content)
    runtime = []
    development = []
    for element in root.iter():
        if _xml_local_name(element.tag) != "dependency":
            continue
        values = {
            _xml_local_name(child.tag): (child.text or "").strip()
            for child in element
        }
        name = ":".join(
            value for value in (values.get("groupId"), values.get("artifactId"))
            if value
        )
        if not name:
            continue
        dependency = _manifest_dependency(name, values.get("version"))
        dependency["declaration"] = name
        (development if values.get("scope") == "test" else runtime).append(
            dependency
        )
    return {
        "runtime": runtime,
        "development": development,
        "optional": {},
    }


def parse_csproj(content):
    root = ET.fromstring(content)
    runtime = []
    for element in root.iter():
        if _xml_local_name(element.tag) != "PackageReference":
            continue
        name = element.attrib.get("Include") or element.attrib.get("Update")
        version = element.attrib.get("Version")
        for child in element:
            if _xml_local_name(child.tag) == "Version":
                version = child.text
        if not name:
            continue
        dependency = _manifest_dependency(name, version)
        dependency["declaration"] = name
        runtime.append(dependency)
    return {
        "runtime": runtime,
        "development": [],
        "optional": {},
    }


def parse_pubspec_yaml(content):
    runtime = []
    development = []
    active_group = None
    package_pattern = re.compile(
        r"^[ \t]{2}([A-Za-z0-9_-]+):(?:[ \t]*(.*))?$"
    )
    for line in content.splitlines():
        section = re.match(r"^([A-Za-z_]+):\s*(?:#.*)?$", line)
        if section:
            group = section.group(1)
            active_group = (
                "runtime" if group == "dependencies"
                else "development" if group == "dev_dependencies"
                else None
            )
            continue
        if active_group is None:
            continue
        match = package_pattern.match(line)
        if not match:
            continue
        name, version = match.groups()
        version = (version or "*").split("#", 1)[0].strip().strip("'\"")
        dependency = _manifest_dependency(name, version or "*")
        dependency["declaration"] = line.strip()
        (runtime if active_group == "runtime" else development).append(
            dependency
        )
    return {
        "runtime": runtime,
        "development": development,
        "optional": {},
    }


def _is_requirements_file(path):
    lowered_path = path.lower()
    filename = lowered_path.rsplit("/", 1)[-1]
    return filename.endswith(".txt") and (
        filename.startswith("requirements")
        or filename.endswith("-requirements.txt")
        or filename.endswith("_requirements.txt")
        or lowered_path.startswith("requirements/")
    )


def _is_constraint_file(path):
    lowered_path = path.lower()
    filename = lowered_path.rsplit("/", 1)[-1]
    return filename.endswith(".txt") and (
        filename.startswith("constraints")
        or lowered_path.startswith("constraints/")
    )


def _is_development_requirements_file(path):
    lowered_path = path.lower()
    parts = lowered_path.split("/")
    filename = parts[-1]
    stem = filename[:-4] if filename.endswith(".txt") else filename
    tokens = set(re.split(r"[-_.]", stem))
    return bool(
        tokens.intersection(_DEVELOPMENT_GROUP_NAMES)
        or any(part in _DEVELOPMENT_GROUP_NAMES for part in parts[:-1])
    )


def _add_source_path(dependencies, path):
    for dependency in dependencies:
        dependency["source_path"] = path


def _parse_requirements_include(line):
    declaration = re.split(r"\s+#", line, maxsplit=1)[0].strip()
    match = re.match(
        r"^(--requirement|--constraint|-r|-c)(?:\s+|=\s*)(.+)$",
        declaration,
        flags=re.IGNORECASE,
    )
    if not match:
        match = re.match(r"^(-r|-c)(\S+)$", declaration, flags=re.IGNORECASE)
        if not match:
            return None
        option, include_path = match.groups()
    else:
        option, include_path = match.groups()

    try:
        paths = shlex.split(include_path)
    except ValueError:
        paths = []
    kind = (
        "constraint"
        if option.lower() in {"-c", "--constraint"}
        else "requirement"
    )
    return kind, paths[0] if len(paths) == 1 else None


def _resolve_requirement_include(current_path, include_path):
    if not include_path or "\\" in include_path or include_path.startswith("/"):
        return None
    try:
        if urlsplit(include_path).scheme:
            return None
    except ValueError:
        return None

    current_parts = current_path.split("/")[:-1]
    if any(part in {"", ".", ".."} for part in current_parts):
        return None
    resolved_parts = current_parts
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


def _included_requirements_paths(config_files):
    included_paths = set()
    for path, content in config_files.items():
        if not (
            _is_requirements_file(path)
            or _is_constraint_file(path)
        ) or not isinstance(content, str):
            continue
        for line in content.splitlines():
            include = _parse_requirements_include(line)
            if include:
                target = _resolve_requirement_include(path, include[1])
                if target:
                    included_paths.add(target)
    return included_paths


def _append_dependency_error(results, path, message):
    results["errors"].append({
        "path": path,
        "error": message,
    })


def _parse_requirements_file(
    path,
    config_files,
    results,
    processed_paths,
    include_state,
    stack=(),
    depth=0,
    is_constraint=False,
):
    if path in stack:
        _append_dependency_error(
            results,
            path,
            "Circular requirements include detected.",
        )
        return
    if depth > _MAX_REQUIREMENTS_INCLUDE_DEPTH:
        _append_dependency_error(
            results,
            path,
            "Requirements include depth limit exceeded.",
        )
        return

    content = config_files.get(path)
    if not isinstance(content, str):
        _append_dependency_error(
            results,
            path,
            "Included requirements file is unavailable.",
        )
        return

    processed_paths.add(path)
    next_stack = (*stack, path)
    for line_number, line in enumerate(content.splitlines(), start=1):
        include = _parse_requirements_include(line)
        if include:
            include_state["count"] += 1
            if include_state["count"] > _MAX_REQUIREMENTS_INCLUDE_COUNT:
                if not include_state["limit_reported"]:
                    _append_dependency_error(
                        results,
                        path,
                        "Requirements include count limit exceeded.",
                    )
                    include_state["limit_reported"] = True
                continue

            include_kind, include_path = include
            target = _resolve_requirement_include(path, include_path)
            if not target:
                _append_dependency_error(
                    results,
                    path,
                    "Requirements includes must be repository-relative paths.",
                )
                continue
            if target not in config_files:
                _append_dependency_error(
                    results,
                    path,
                    f"Included requirements file is unavailable: {target}",
                )
                continue

            _parse_requirements_file(
                target,
                config_files,
                results,
                processed_paths,
                include_state,
                stack=next_stack,
                depth=depth + 1,
                is_constraint=is_constraint or include_kind == "constraint",
            )
            continue

        dependency = parse_requirement_line(line)
        if not dependency:
            continue
        dependency["line"] = line_number
        dependency["source_path"] = path
        if is_constraint:
            results["constraints"].append(dependency)
        else:
            category = (
                "development"
                if _is_development_requirements_file(path)
                else "runtime"
            )
            results[category].append(dependency)


def _append_manifest_results(results, parsed, path):
    for category in ("runtime", "development", "locked"):
        dependencies = parsed.get(category, [])
        _add_source_path(dependencies, path)
        results[category].extend(dependencies)

    for group, dependencies in parsed.get("optional", {}).items():
        _add_source_path(dependencies, path)
        results["optional"].setdefault(group, []).extend(dependencies)


def analyze_dependencies(config_files):
    """Analyze dependency declarations independently for each config file."""
    results = {
        "runtime": [],
        "development": [],
        "optional": {},
        "locked": [],
        "constraints": [],
        "files_processed": 0,
        "errors": [],
    }
    processed_paths = set()
    requirement_paths = [
        path
        for path in config_files
        if _is_requirements_file(path) or _is_constraint_file(path)
    ]
    included_paths = _included_requirements_paths(config_files)
    requirement_roots = [
        path for path in requirement_paths if path not in included_paths
    ]
    if requirement_paths and not requirement_roots:
        requirement_roots = requirement_paths

    include_state = {"count": 0, "limit_reported": False}
    for path in requirement_roots:
        _parse_requirements_file(
            path,
            config_files,
            results,
            processed_paths,
            include_state,
            is_constraint=_is_constraint_file(path),
        )

    for path, content in config_files.items():
        filename = path.rsplit("/", 1)[-1].lower()
        if _is_requirements_file(path) or _is_constraint_file(path):
            continue

        try:
            if filename == "pyproject.toml":
                parsed = parse_pyproject(content)
                _add_source_path(parsed["runtime"], path)
                results["runtime"].extend(parsed["runtime"])

                for group, dependencies in parsed["optional"].items():
                    _add_source_path(dependencies, path)
                    results["optional"].setdefault(group, []).extend(
                        dependencies
                    )

                for group, dependencies in parsed["development"].items():
                    _add_source_path(dependencies, path)
                    results["development"].extend(dependencies)

            elif filename == "setup.cfg":
                parsed = parse_setup_cfg(content)
                _add_source_path(parsed["runtime"], path)
                results["runtime"].extend(parsed["runtime"])
                _add_source_path(parsed["development"], path)
                results["development"].extend(parsed["development"])
                for group, dependencies in parsed["optional"].items():
                    _add_source_path(dependencies, path)
                    results["optional"].setdefault(group, []).extend(
                        dependencies
                    )

            elif filename == "setup.py":
                parsed = parse_setup_py(content)
                _add_source_path(parsed["runtime"], path)
                results["runtime"].extend(parsed["runtime"])
                _add_source_path(parsed["development"], path)
                results["development"].extend(parsed["development"])
                for group, dependencies in parsed["optional"].items():
                    _add_source_path(dependencies, path)
                    results["optional"].setdefault(group, []).extend(
                        dependencies
                    )

            elif filename == "pipfile":
                parsed = parse_pipfile(content)
                _add_source_path(parsed["runtime"], path)
                results["runtime"].extend(parsed["runtime"])
                _add_source_path(parsed["development"], path)
                results["development"].extend(parsed["development"])

            elif filename == "pipfile.lock":
                parsed = parse_pipfile_lock(content)
                dependencies = parsed["runtime"] + parsed["development"]
                _add_source_path(dependencies, path)
                results["locked"].extend(dependencies)

            elif filename == "package.json":
                _append_manifest_results(
                    results,
                    parse_package_json(content),
                    path,
                )

            elif filename == "cargo.toml":
                _append_manifest_results(
                    results,
                    parse_cargo_toml(content),
                    path,
                )

            elif filename == "go.mod":
                _append_manifest_results(
                    results,
                    parse_go_mod(content),
                    path,
                )

            elif filename == "composer.json":
                _append_manifest_results(
                    results,
                    parse_composer_json(content),
                    path,
                )

            elif filename == "gemfile":
                _append_manifest_results(
                    results,
                    parse_gemfile(content),
                    path,
                )

            elif filename in {"build.gradle", "build.gradle.kts"}:
                _append_manifest_results(
                    results,
                    parse_gradle(content),
                    path,
                )

            elif filename == "pom.xml":
                _append_manifest_results(
                    results,
                    parse_pom_xml(content),
                    path,
                )

            elif filename == "pubspec.yaml":
                _append_manifest_results(
                    results,
                    parse_pubspec_yaml(content),
                    path,
                )

            elif filename.endswith((".csproj", ".fsproj", ".vbproj")):
                _append_manifest_results(
                    results,
                    parse_csproj(content),
                    path,
                )

            else:
                continue

            processed_paths.add(path)
        except (
            configparser.Error,
            ET.ParseError,
            KeyError,
            TypeError,
            ValueError,
        ) as error:
            results["errors"].append({
                "path": path,
                "error": str(error),
            })

    results["files_processed"] = len(processed_paths)
    return results
