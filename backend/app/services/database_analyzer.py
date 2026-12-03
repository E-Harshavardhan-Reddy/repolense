import ast
import re


_DATABASE_CONFIG_PREFIXES = (
    "DATABASES",
    "DATABASE",
    "DB",
    "MONGODB",
    "MONGO",
    "POSTGRESQL",
    "POSTGRES",
    "MYSQL",
    "MARIADB",
    "SQLITE",
    "SQLALCHEMY",
)
_CONFIG_ASSIGNMENT = re.compile(
    r"""^\s*(?:-\s*)?(?:export\s+)?["']?([A-Za-z_][\w.-]*)["']?\s*[:=]\s*(.*?)\s*$"""
)
_CONFIG_KEY_DECLARATION = re.compile(
    r"""(?i)(?:^|[{\s,])["']?([A-Za-z_][\w.-]*)["']?\s*[:=]"""
)
_DATABASE_CONFIG_SECTION = re.compile(
    r"""(?im)^\s*\[[^\]\r\n]*(?:database|db|postgres|mysql|mariadb|sqlite|mongo|sqlalchemy)[^\]\r\n]*\]\s*$"""
)
_URL_SCHEME = re.compile(r"\b([A-Za-z][A-Za-z0-9+.-]*)://")
_SENSITIVE_CONFIG_KEY = re.compile(
    r"(?:PASSWORD|PASSWD|PASS|PWD|SECRET|TOKEN|CREDENTIALS?)",
    re.IGNORECASE,
)
_DATABASE_URL_VALUE = re.compile(
    r"(?:jdbc:)?(?:postgres(?:ql)?|mysql|mariadb|sqlite|"
    r"mongodb(?:\+srv)?|mongo|mssql|sqlserver|oracle)"
    r"(?:\+[A-Za-z0-9_.-]+)?://[^\s\"'<>]+",
    re.IGNORECASE,
)

_ORM_DEPENDENCIES = {
    "sqlalchemy": "SQLAlchemy",
    "django": "Django ORM",
    "tortoise-orm": "Tortoise ORM",
    "peewee": "Peewee ORM",
    "sqlmodel": "SQLModel",
}
_ORM_IMPORTS = {
    "sqlalchemy": "SQLAlchemy",
    "django.db": "Django ORM",
    "tortoise": "Tortoise ORM",
    "peewee": "Peewee ORM",
    "sqlmodel": "SQLModel",
}
_DRIVER_DEPENDENCIES = {
    "psycopg": ("psycopg", "PostgreSQL"),
    "psycopg2": ("psycopg2", "PostgreSQL"),
    "psycopg2-binary": ("psycopg2", "PostgreSQL"),
    "asyncpg": ("asyncpg", "PostgreSQL"),
    "pg8000": ("pg8000", "PostgreSQL"),
    "pymysql": ("PyMySQL", "MySQL"),
    "mysqlclient": ("mysqlclient", "MySQL"),
    "mysql-connector-python": ("MySQL Connector", "MySQL"),
    "mariadb": ("MariaDB Connector/Python", "MariaDB"),
    "aiosqlite": ("aiosqlite", "SQLite"),
    "pymongo": ("PyMongo", "MongoDB"),
    "motor": ("Motor", "MongoDB"),
    "oracledb": ("python-oracledb", "Oracle"),
    "cx-oracle": ("cx_Oracle", "Oracle"),
    "pyodbc": ("pyodbc", "ODBC"),
    "pymssql": ("pymssql", "Microsoft SQL Server"),
}
_DRIVER_IMPORTS = {
    "psycopg": ("psycopg", "PostgreSQL"),
    "psycopg2": ("psycopg2", "PostgreSQL"),
    "asyncpg": ("asyncpg", "PostgreSQL"),
    "pg8000": ("pg8000", "PostgreSQL"),
    "pymysql": ("PyMySQL", "MySQL"),
    "mysqldb": ("mysqlclient", "MySQL"),
    "mysql.connector": ("MySQL Connector", "MySQL"),
    "mariadb": ("MariaDB Connector/Python", "MariaDB"),
    "sqlite3": ("sqlite3", "SQLite"),
    "aiosqlite": ("aiosqlite", "SQLite"),
    "pymongo": ("PyMongo", "MongoDB"),
    "motor": ("Motor", "MongoDB"),
    "oracledb": ("python-oracledb", "Oracle"),
    "cx_oracle": ("cx_Oracle", "Oracle"),
    "pyodbc": ("pyodbc", "ODBC"),
    "pymssql": ("pymssql", "Microsoft SQL Server"),
}


def _database_type(value):
    if not isinstance(value, str):
        return None

    lowered = value.lower()
    engine_matches = (
        ("mariadb", "MariaDB"),
        ("postgresql", "PostgreSQL"),
        ("postgres", "PostgreSQL"),
        ("mysql", "MySQL"),
        ("sqlite", "SQLite"),
        ("mongodb", "MongoDB"),
        ("mongo", "MongoDB"),
        ("mssql", "Microsoft SQL Server"),
        ("sqlserver", "Microsoft SQL Server"),
        ("oracle", "Oracle"),
    )
    for engine, database in engine_matches:
        if f"django.db.backends.{engine}" in lowered:
            return database

    for scheme in _URL_SCHEME.findall(value):
        normalized = scheme.lower().split("+", 1)[0]
        for engine, database in engine_matches:
            if normalized == engine:
                return database
    return None


def _database_type_from_value(value):
    database = _database_type(value)
    if database:
        return database
    if isinstance(value, dict):
        for key, nested_value in value.items():
            if str(key).lower() == "engine":
                database = _database_type_from_value(nested_value)
                if database:
                    return database
            database = _database_type_from_value(nested_value)
            if database:
                return database
    elif isinstance(value, (list, tuple)):
        for nested_value in value:
            database = _database_type_from_value(nested_value)
            if database:
                return database
    return None


def _is_database_config_key(key):
    normalized = key.upper().replace(".", "_").replace("-", "_")
    if normalized == "SQLALCHEMY":
        return False
    return any(
        normalized == prefix or normalized.startswith(prefix + "_")
        for prefix in _DATABASE_CONFIG_PREFIXES
    )


def _contains_database_configuration(content):
    if (
        _DATABASE_URL_VALUE.search(content)
        or _DATABASE_CONFIG_SECTION.search(content)
        or _SENSITIVE_CONFIG_KEY.search(content)
    ):
        return True

    for match in _CONFIG_KEY_DECLARATION.finditer(content):
        key = match.group(1)
        if _is_database_config_key(key):
            return True
        line_end = content.find("\n", match.end())
        if line_end < 0:
            line_end = len(content)
        value = content[match.end():line_end]
        if _database_type(value):
            return True
    return False


def redact_config_file_contents(config_files):
    """Omit config files containing database settings, credentials, or URLs."""
    redacted_files = {}
    for path, content in config_files.items():
        if not isinstance(content, str):
            redacted_files[path] = content
            continue
        if _contains_database_configuration(content):
            redacted_files[path] = (
                "[REDACTED: database configuration or credentials]"
            )
            continue

        redacted_lines = []
        for line in content.splitlines():
            assignment = _CONFIG_ASSIGNMENT.match(line)
            if assignment:
                key, value = assignment.groups()
                if (
                    _is_database_config_key(key)
                    or _SENSITIVE_CONFIG_KEY.search(
                        key.upper().replace(".", "_").replace("-", "_")
                    )
                    or _database_type(value)
                ):
                    redacted_lines.append(
                        line[:assignment.start(2)] + "[REDACTED]"
                    )
                    continue
            redacted_lines.append(
                _DATABASE_URL_VALUE.sub("[REDACTED]", line)
            )
        redacted_files[path] = "\n".join(redacted_lines)
        if content.endswith(("\n", "\r")):
            redacted_files[path] += "\n"
    return redacted_files


def _target_name(target):
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return None


def _evidence(path, source_type, detail, line=None, **extra):
    item = {
        "source_path": path,
        "source_type": source_type,
        "detail": detail,
    }
    if line is not None:
        item["line"] = line
    item.update(extra)
    return item


def _add_record(records, name, category, evidence):
    record = records.setdefault(
        name,
        {"name": name, "category": category, "evidence": []},
    )
    evidence_key = (
        evidence.get("source_path"),
        evidence.get("source_type"),
        evidence.get("line"),
        evidence.get("detail"),
        evidence.get("related_source_path"),
    )
    if not any(
        (
            item.get("source_path"),
            item.get("source_type"),
            item.get("line"),
            item.get("detail"),
            item.get("related_source_path"),
        ) == evidence_key
        for item in record["evidence"]
    ):
        record["evidence"].append(evidence)


def _confidence(evidence):
    if any(item.get("confidence") == "high" for item in evidence):
        return "high"
    source_types = {item["source_type"] for item in evidence}
    runtime_dependency = any(
        item.get("source_type") == "dependency"
        and item.get("dependency_scope") == "runtime"
        for item in evidence
    )
    if "combined" in source_types or (
        runtime_dependency
        and source_types.intersection({"python_import", "configuration"})
    ):
        return "high"
    if evidence:
        if runtime_dependency or "python_import" in source_types:
            return "medium"
        if source_types == {"configuration"}:
            return "low"
        if source_types == {"dependency"}:
            return "low"
        return "medium"
    return "none"


def _finalize_records(records):
    output = []
    for record in records.values():
        record["evidence"].sort(
            key=lambda item: (
                item.get("source_path") or "",
                item.get("line") or 0,
                item["source_type"],
            )
        )
        record["confidence"] = _confidence(record["evidence"])
        output.append(record)
    return sorted(output, key=lambda item: item["name"].lower())


def _iter_dependencies(dependency_analysis):
    for category in ("runtime", "development", "locked", "constraints"):
        for dependency in dependency_analysis.get(category, []):
            yield dependency, category, None
    for group, dependencies in dependency_analysis.get(
        "optional",
        {},
    ).items():
        for dependency in dependencies:
            yield dependency, "optional", group


def analyze_database_architecture(
    source_files,
    dependency_analysis,
    config_files,
):
    """Detect database-related static evidence without claiming connectivity."""
    libraries = {}
    drivers = {}
    technologies = {}
    migration_tools = {}
    database_configuration = []
    all_evidence = []
    seen_configuration = set()
    django_evidence = []

    def add_library(name, source_evidence):
        _add_record(libraries, name, "orm", source_evidence)
        all_evidence.append(source_evidence)

    def add_driver(name, database, source_evidence):
        _add_record(drivers, name, "driver", source_evidence)
        _add_record(technologies, database, "database", source_evidence)
        all_evidence.append(source_evidence)

    def add_migration_tool(name, source_evidence):
        _add_record(migration_tools, name, "migration_tool", source_evidence)
        all_evidence.append(source_evidence)

    def add_configuration(path, line, key, database):
        signature = (path, line, key, database)
        if signature in seen_configuration:
            return
        seen_configuration.add(signature)

        confidence = "high" if database else "low"
        detail = (
            f"Detected {database} database configuration; value redacted."
            if database
            else f"Detected database-related configuration key {key}; value redacted."
        )
        source_evidence = _evidence(
            path,
            "configuration",
            detail,
            line=line,
            confidence=confidence,
        )
        database_configuration.append({
            "database": database,
            "path": path,
            "line": line,
            "key": key,
            "value_redacted": True,
            "confidence": confidence,
        })
        all_evidence.append(source_evidence)
        if database:
            _add_record(technologies, database, "database", source_evidence)

    for path, source in source_files.items():
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules.extend(
                    (alias.name, node.lineno)
                    for alias in node.names
                )
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.append((node.module, node.lineno))

            for module, line in modules:
                lowered_module = module.lower()
                for root, name in _ORM_IMPORTS.items():
                    if (
                        lowered_module == root
                        or lowered_module.startswith(root + ".")
                    ):
                        evidence = _evidence(
                            path,
                            "python_import",
                            f"Imported {module}.",
                            line=line,
                        )
                        add_library(name, evidence)
                        if name == "Django ORM":
                            django_evidence.append(evidence)

                for root, (name, database) in _DRIVER_IMPORTS.items():
                    if (
                        lowered_module == root
                        or lowered_module.startswith(root + ".")
                    ):
                        evidence = _evidence(
                            path,
                            "python_import",
                            f"Imported {module}.",
                            line=line,
                        )
                        add_driver(name, database, evidence)

                if lowered_module == "alembic" or lowered_module.startswith(
                    "alembic."
                ):
                    add_migration_tool(
                        "Alembic",
                        _evidence(
                            path,
                            "python_import",
                            f"Imported {module}.",
                            line=line,
                        ),
                    )
                if lowered_module.startswith("django.db.migrations"):
                    evidence = _evidence(
                        path,
                        "python_import",
                        f"Imported {module}.",
                        line=line,
                    )
                    add_migration_tool("Django migrations", evidence)

            assignment = None
            if isinstance(node, ast.Assign):
                assignment = (node.targets, node.value)
            elif isinstance(node, ast.AnnAssign):
                assignment = ([node.target], node.value)

            if assignment:
                targets, value_node = assignment
                for target in targets:
                    key = _target_name(target)
                    if not key or not _is_database_config_key(key):
                        continue
                    try:
                        value = ast.literal_eval(value_node)
                    except (ValueError, TypeError):
                        value = None
                    database = _database_type_from_value(value)
                    if database is None:
                        source_segment = ast.get_source_segment(
                            source,
                            value_node,
                        ) or ""
                        database = _database_type(source_segment)
                    add_configuration(
                        path,
                        node.lineno,
                        key,
                        database,
                    )

    dependency_evidence_by_name = {}
    for dependency, dependency_scope, dependency_group in _iter_dependencies(
        dependency_analysis
    ):
        name = dependency.get("normalized_name")
        if not name:
            continue
        source_path = dependency.get("source_path")
        evidence = _evidence(
            source_path,
            "dependency",
            f"Declared {dependency_scope} dependency "
            f"{dependency.get('name', name)}.",
            dependency_scope=dependency_scope,
        )
        if dependency_group:
            evidence["dependency_group"] = dependency_group
        dependency_evidence_by_name.setdefault(name, []).append(evidence)

        orm_name = _ORM_DEPENDENCIES.get(name)
        if orm_name:
            add_library(orm_name, evidence)
            if orm_name == "Django ORM":
                django_evidence.append(evidence)

        driver = _DRIVER_DEPENDENCIES.get(name)
        if driver:
            driver_name, database = driver
            add_driver(driver_name, database, evidence)

        if name == "alembic":
            add_migration_tool("Alembic", evidence)
        elif name == "yoyo-migrations":
            add_migration_tool("yoyo-migrations", evidence)

    sqlalchemy_imports = [
        evidence
        for record in libraries.values()
        if record["name"] == "SQLAlchemy"
        for evidence in record["evidence"]
        if evidence["source_type"] == "python_import"
    ]
    postgres_dependency_evidence = [
        evidence
        for name, evidence_items in dependency_evidence_by_name.items()
        if name in {
            "psycopg",
            "psycopg2",
            "psycopg2-binary",
            "asyncpg",
            "pg8000",
        }
        for evidence in evidence_items
        if evidence.get("dependency_scope") == "runtime"
    ]
    for orm_evidence in sqlalchemy_imports:
        for driver_evidence in postgres_dependency_evidence:
            combined_evidence = _evidence(
                orm_evidence["source_path"],
                "combined",
                "SQLAlchemy import and runtime PostgreSQL driver declaration "
                "indicate PostgreSQL-related application support.",
                line=orm_evidence.get("line"),
                related_source_path=driver_evidence["source_path"],
            )
            _add_record(
                technologies,
                "PostgreSQL",
                "database",
                combined_evidence,
            )
            all_evidence.append(combined_evidence)

    source_paths = set(source_files)
    has_django = any(
        evidence["source_type"] == "python_import"
        or evidence.get("dependency_scope") == "runtime"
        for evidence in django_evidence
    )
    if has_django:
        for path in source_paths:
            if "migrations" not in path.lower().split("/"):
                continue
            add_migration_tool(
                "Django migrations",
                _evidence(
                    path,
                    "migration_path",
                    "Found a Django migration-directory path.",
                ),
            )

    for path in config_files:
        filename = path.rsplit("/", 1)[-1].lower()
        if filename == "alembic.ini":
            add_migration_tool(
                "Alembic",
                _evidence(
                    path,
                    "migration_config",
                    "Found an Alembic configuration file.",
                ),
            )

    for path, content in config_files.items():
        if not isinstance(content, str):
            continue
        for line_number, line in enumerate(content.splitlines(), start=1):
            assignment = _CONFIG_ASSIGNMENT.match(line)
            if assignment:
                key, value = assignment.groups()
                database = _database_type(value)
                if _is_database_config_key(key):
                    if database is None and key.upper() == "ENGINE":
                        database = _database_type(value)
                    add_configuration(path, line_number, key, database)
                    continue
            database = _database_type(line)
            if database:
                add_configuration(
                    path,
                    line_number,
                    "connection URL",
                    database,
                )

    for record in technologies.values():
        record["confidence"] = _confidence(record["evidence"])
    finalized_libraries = _finalize_records(libraries)
    finalized_drivers = _finalize_records(drivers)
    finalized_technologies = _finalize_records(technologies)
    finalized_migrations = _finalize_records(migration_tools)
    database_configuration.sort(
        key=lambda item: (
            item["path"],
            item["line"] or 0,
            item["key"],
        )
    )

    unique_evidence = []
    seen_evidence = set()
    for item in all_evidence:
        key = (
            item.get("source_path"),
            item.get("source_type"),
            item.get("line"),
            item["detail"],
            item.get("related_source_path"),
        )
        if key not in seen_evidence:
            seen_evidence.add(key)
            unique_evidence.append(item)

    confidence_sources = (
        finalized_libraries
        + finalized_drivers
        + finalized_technologies
        + finalized_migrations
    )
    confidence_levels = [
        item["confidence"]
        for item in confidence_sources
    ]
    if "high" in confidence_levels:
        overall_confidence = "high"
    elif "medium" in confidence_levels:
        overall_confidence = "medium"
    elif "low" in confidence_levels or database_configuration:
        overall_confidence = "low"
    else:
        overall_confidence = "none"

    return {
        "detected_libraries": finalized_libraries,
        "database_drivers": finalized_drivers,
        "database_technologies": finalized_technologies,
        "database_configuration": database_configuration,
        "migration_tools": finalized_migrations,
        "evidence": unique_evidence,
        "confidence": overall_confidence,
        "runtime_connectivity_confirmed": False,
    }
