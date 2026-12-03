import json
import unittest

from app.services.database_analyzer import (
    analyze_database_architecture,
    redact_config_file_contents,
)


class DatabaseAnalyzerTests(unittest.TestCase):
    def test_sqlalchemy_and_postgres_driver_combine_without_exposing_url(self):
        source_files = {
            "app/database.py": (
                "from sqlalchemy import create_engine\n"
                "DATABASE_URL = "
                "'postgresql://alice:supersecret@db.example/app'\n"
                "engine = create_engine(DATABASE_URL)\n"
            ),
        }
        dependencies = {
            "runtime": [{
                "name": "SQLAlchemy",
                "normalized_name": "sqlalchemy",
                "source_path": "pyproject.toml",
            }, {
                "name": "psycopg",
                "normalized_name": "psycopg",
                "source_path": "requirements.txt",
            }],
            "development": [],
            "optional": {},
            "locked": [],
            "constraints": [],
        }
        config_files = {
            ".env.example": (
                "DATABASE_URL=postgresql://bob:othersecret@db.example/app\n"
            ),
        }

        result = analyze_database_architecture(
            source_files,
            dependencies,
            config_files,
        )
        serialized = json.dumps(result)

        sqlalchemy = next(
            item
            for item in result["detected_libraries"]
            if item["name"] == "SQLAlchemy"
        )
        postgres = next(
            item
            for item in result["database_technologies"]
            if item["name"] == "PostgreSQL"
        )
        self.assertEqual(sqlalchemy["confidence"], "high")
        self.assertEqual(postgres["confidence"], "high")
        self.assertTrue(result["runtime_connectivity_confirmed"] is False)
        self.assertNotIn("alice", serialized)
        self.assertNotIn("supersecret", serialized)
        self.assertNotIn("othersecret", serialized)
        self.assertNotIn("db.example", serialized)
        self.assertTrue(all(
            item["value_redacted"]
            for item in result["database_configuration"]
        ))

    def test_sqlite_configuration_is_reported_as_configuration_only(self):
        result = analyze_database_architecture(
            {},
            {},
            {
                "config/settings.env": (
                    "DATABASE_URL=sqlite:///var/lib/app.db\n"
                ),
            },
        )

        self.assertEqual(result["confidence"], "high")
        self.assertEqual(
            result["database_configuration"][0]["database"],
            "SQLite",
        )
        self.assertEqual(
            result["database_configuration"][0]["confidence"],
            "high",
        )
        self.assertEqual(
            result["database_technologies"][0]["name"],
            "SQLite",
        )
        self.assertEqual(
            result["database_technologies"][0]["confidence"],
            "high",
        )
        self.assertFalse(result["runtime_connectivity_confirmed"])
        self.assertNotIn(
            "var/lib/app.db",
            json.dumps(result),
        )

    def test_migration_tools_and_django_migration_paths_are_detected(self):
        result = analyze_database_architecture(
            {
                "app/migrations/0001_initial.py": (
                    "from django.db import migrations\n"
                ),
                "app/migrate.py": "from alembic import command\n",
            },
            {
                "runtime": [{
                    "name": "alembic",
                    "normalized_name": "alembic",
                    "source_path": "requirements.txt",
                }],
                "development": [],
                "optional": {},
                "locked": [],
                "constraints": [],
            },
            {"alembic.ini": "[alembic]\n"},
        )

        migration_names = {
            item["name"] for item in result["migration_tools"]
        }
        self.assertEqual(
            migration_names,
            {"Alembic", "Django migrations"},
        )
        self.assertTrue(all(
            item["evidence"]
            for item in result["migration_tools"]
        ))

    def test_no_database_evidence_returns_none_confidence(self):
        result = analyze_database_architecture(
            {"app/main.py": "def main():\n    return True\n"},
            {"runtime": [], "development": [], "optional": {}},
            {},
        )

        self.assertEqual(result["confidence"], "none")
        self.assertEqual(result["detected_libraries"], [])
        self.assertEqual(result["database_drivers"], [])
        self.assertEqual(result["database_configuration"], [])
        self.assertFalse(result["runtime_connectivity_confirmed"])

    def test_untyped_database_configuration_remains_in_evidence(self):
        result = analyze_database_architecture(
            {},
            {},
            {"config/.env": "DATABASE_URL=${DATABASE_URL}\n"},
        )

        self.assertEqual(result["confidence"], "low")
        self.assertEqual(result["database_technologies"], [])
        self.assertTrue(result["evidence"])
        self.assertEqual(
            result["evidence"][0]["source_type"],
            "configuration",
        )

    def test_nested_database_config_files_are_redacted_as_a_whole(self):
        config_files = {
            "settings.yaml": (
                "DATABASES:\n"
                "  default:\n"
                "    ENGINE: django.db.backends.postgresql\n"
                "    NAME: production_db\n"
                "    USER: db_admin\n"
                "    HOST: internal-db.example.com\n"
                "    PASSWORD: yaml-secret\n"
            ),
            "settings.py": (
                "DATABASES = {\n"
                "    'default': {\n"
                "        'ENGINE': 'django.db.backends.postgresql',\n"
                "        'NAME': 'production_db',\n"
                "        'USER': 'db_admin',\n"
                "        'HOST': 'internal-db.example.com',\n"
                "        'PASSWORD': 'python-secret',\n"
                "    }\n"
                "}\n"
            ),
            "settings.json": (
                '{"DATABASES":{"default":{"ENGINE":'
                '"django.db.backends.postgresql","NAME":"production_db",'
                '"USER":"db_admin","HOST":"internal-db.example.com",'
                '"PASSWORD":"json-secret"}}}'
            ),
            "settings.toml": (
                "[database]\n"
                'engine = "postgresql"\n'
                'name = "production_db"\n'
                'user = "db_admin"\n'
                'host = "internal-db.example.com"\n'
                'password = "toml-secret"\n'
            ),
        }

        redacted = redact_config_file_contents(config_files)
        serialized = json.dumps(redacted)

        for secret in (
            "production_db",
            "db_admin",
            "internal-db.example.com",
            "yaml-secret",
            "python-secret",
            "json-secret",
            "toml-secret",
        ):
            self.assertNotIn(secret, serialized)
        self.assertEqual(
            set(redacted),
            set(config_files),
        )
        self.assertTrue(all(
            value.startswith("[REDACTED:")
            for value in redacted.values()
        ))

    def test_mariadb_url_and_driver_are_detected(self):
        result = analyze_database_architecture(
            {},
            {
                "runtime": [{
                    "name": "mariadb",
                    "normalized_name": "mariadb",
                    "source_path": "requirements.txt",
                }],
            },
            {
                ".env": (
                    "DATABASE_URL=mariadb://app:secret@db.example/app\n"
                ),
            },
        )

        self.assertEqual(
            result["database_technologies"][0]["name"],
            "MariaDB",
        )
        self.assertEqual(
            result["database_technologies"][0]["confidence"],
            "high",
        )
        self.assertEqual(
            result["database_drivers"][0]["name"],
            "MariaDB Connector/Python",
        )

    def test_documentation_string_url_is_not_database_configuration(self):
        result = analyze_database_architecture(
            {
                "tests/test_database.py": (
                    '"""Example: postgresql://sample:secret@localhost/test."""\n'
                ),
            },
            {},
            {},
        )

        self.assertEqual(result["database_configuration"], [])
        self.assertEqual(result["database_technologies"], [])
        self.assertEqual(result["confidence"], "none")

    def test_fake_db_variable_is_not_database_configuration(self):
        result = analyze_database_architecture(
            {"docs/example.py": "fake_db = {'items': []}\n"},
            {},
            {},
        )

        self.assertEqual(result["database_configuration"], [])
        self.assertEqual(result["database_technologies"], [])

    def test_development_only_driver_keeps_its_dependency_scope(self):
        result = analyze_database_architecture(
            {},
            {
                "runtime": [],
                "development": [{
                    "name": "psycopg",
                    "normalized_name": "psycopg",
                    "source_path": "requirements-dev.txt",
                }],
            },
            {},
        )

        driver = result["database_drivers"][0]
        self.assertEqual(driver["confidence"], "low")
        self.assertEqual(
            driver["evidence"][0]["dependency_scope"],
            "development",
        )
        self.assertEqual(
            result["database_technologies"][0]["confidence"],
            "low",
        )
        self.assertEqual(result["confidence"], "low")


if __name__ == "__main__":
    unittest.main()
