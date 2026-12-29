from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path
import unittest
from contextlib import closing

from mh_growth_assistant.knowledge_database import (
    KNOWLEDGE_SCHEMA_SUPPORTED_VERSIONS,
    KNOWLEDGE_SCHEMA_V3_REQUIRED_OBJECTS,
    KNOWLEDGE_SCHEMA_VERSION,
    initialize_knowledge_database,
)


class KnowledgeSchemaCompatibilityV3Tests(unittest.TestCase):
    def test_program_supports_schema_versions_one_through_three(self) -> None:
        self.assertEqual(3, KNOWLEDGE_SCHEMA_VERSION)
        self.assertEqual((1, 2, 3), KNOWLEDGE_SCHEMA_SUPPORTED_VERSIONS)

    def test_schema_two_is_really_migrated_to_three_without_losing_data(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "knowledge.sqlite3"
            with closing(sqlite3.connect(path)) as connection:
                connection.executescript(
                    """
                    CREATE TABLE knowledge_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    INSERT INTO knowledge_meta(key, value) VALUES('schema_version', '2');
                    CREATE TABLE legacy_evidence(id INTEGER PRIMARY KEY, payload TEXT NOT NULL);
                    INSERT INTO legacy_evidence(payload) VALUES('must-stay');
                    """
                )
                connection.commit()

            initialize_knowledge_database(path)

            with closing(sqlite3.connect(path)) as connection:
                version = connection.execute(
                    "SELECT value FROM knowledge_meta WHERE key='schema_version'"
                ).fetchone()[0]
                evidence = connection.execute(
                    "SELECT payload FROM legacy_evidence"
                ).fetchone()[0]
                objects = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE name IN ({})".format(
                            ",".join("?" for _ in KNOWLEDGE_SCHEMA_V3_REQUIRED_OBJECTS)
                        ),
                        KNOWLEDGE_SCHEMA_V3_REQUIRED_OBJECTS,
                    )
                }
            self.assertEqual("3", version)
            self.assertEqual("must-stay", evidence)
            self.assertEqual(set(KNOWLEDGE_SCHEMA_V3_REQUIRED_OBJECTS), objects)

    def test_existing_schema_three_opens_and_preserves_records(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "knowledge.sqlite3"
            initialize_knowledge_database(path)
            with closing(sqlite3.connect(path)) as connection:
                connection.execute(
                    "INSERT INTO knowledge_meta(key, value) VALUES('compatibility_probe', 'kept')"
                )
                connection.commit()
            initialize_knowledge_database(path)
            with closing(sqlite3.connect(path)) as connection:
                result = connection.execute(
                    "SELECT value FROM knowledge_meta WHERE key='compatibility_probe'"
                ).fetchone()[0]
                integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
            self.assertEqual("kept", result)
            self.assertEqual("ok", integrity)

    def test_future_schema_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "knowledge.sqlite3"
            with closing(sqlite3.connect(path)) as connection:
                connection.executescript(
                    """
                    CREATE TABLE knowledge_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    INSERT INTO knowledge_meta(key, value) VALUES('schema_version', '4');
                    """
                )
                connection.commit()
            with self.assertRaisesRegex(RuntimeError, "当前 4，程序 3"):
                initialize_knowledge_database(path)


if __name__ == "__main__":
    unittest.main()
