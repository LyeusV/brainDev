"""search/index.py: FTS5 index, stemming, private/, incremental sync, related notes, CLI."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from tests.helpers import run

from search import index  # noqa: E402


def write(brain: Path, rel: str, text: str) -> Path:
    path = brain / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


@unittest.skipUnless(index.available(), "no FTS5 in this SQLite")
class TestIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        run("init", str(self.brain))
        write(self.brain, "projects/shop/shop.md", "---\ntags: [web]\n---\n# Shop\n\nPgBouncer transaction mode was "
              "decided for PostgreSQL connection pooling (ADR-0042).\n")
        write(self.brain, "knowledge/poolingNotes.md", "# Pooling\n\nConnections to databases are pooled.\n")
        write(self.brain, "private/keys.md", "# Keys\n\nPgBouncer admin password lives in the manager.\n")
        write(self.brain, "trash/2026-12-17/old.md", "PgBouncer in trash\n")
        write(self.brain, "inbox/.raw/big.md", "PgBouncer raw\n")

    def tearDown(self):
        self.tmp.cleanup()

    def paths(self, q, **kw):
        return [h["path"] for h in index.search(self.brain, q, **kw)]

    def testStemmingAndRanking(self):
        self.assertEqual(self.paths("pgbouncer decide"), ["projects/shop/shop.md"])
        self.assertEqual(set(self.paths("connection pool")), {"projects/shop/shop.md", "knowledge/poolingNotes.md"})
        self.assertEqual(self.paths('"transaction mode"'), ["projects/shop/shop.md"])
        self.assertEqual(self.paths("ADR-0042"), ["projects/shop/shop.md"])

    def testTitleFromCamelCaseName(self):
        self.assertEqual(self.paths("pooling notes")[0], "knowledge/poolingNotes.md")

    def testHiddenAndPrivate(self):
        self.assertNotIn("private/keys.md", self.paths("pgbouncer"))
        self.assertIn("private/keys.md", self.paths("pgbouncer", private=True))
        for q in ("trash", "raw"):
            self.assertFalse([p for p in self.paths("pgbouncer " + q, private=True) if "trash" in p or ".raw" in p])

    def testAnyWordWhenNoneHasAll(self):
        self.assertEqual(self.paths("pgbouncer zebra"), ["projects/shop/shop.md"])

    def testIncrementalSync(self):
        with index.Index(self.brain) as ix:
            first = ix.sync()
            self.assertGreater(first["added"], 3)
            self.assertEqual(ix.sync(), {"added": 0, "changed": 0, "removed": 0, "notes": first["notes"]})
            path = write(self.brain, "knowledge/poolingNotes.md", "# Pooling\n\nNothing about zebras.\n")
            os.utime(path, ns=(time.time_ns(), time.time_ns() + 10**9))
            (self.brain / "projects/shop/shop.md").unlink()
            result = ix.sync()
            self.assertEqual((result["changed"], result["removed"]), (1, 1))
        self.assertEqual(self.paths("zebras"), ["knowledge/poolingNotes.md"])
        self.assertEqual(self.paths("pgbouncer"), [])

    def testBrokenIndexIsRebuilt(self):
        index.search(self.brain, "pgbouncer")
        file = index.indexFile(self.brain)
        file.write_bytes(b"not a database" * 100)
        for suffix in ("-wal", "-shm"):
            Path(str(file) + suffix).unlink(missing_ok=True)
        self.assertEqual(self.paths("pgbouncer"), ["projects/shop/shop.md"])

    def testRelated(self):
        write(self.brain, "knowledge/pgbouncerGuide.md", "# PgBouncer guide\n\nPgBouncer transaction pooling for "
              "PostgreSQL.\n")
        for i in range(6):
            write(self.brain, f"resources/other{i}.md", f"# Recipe {i}\n\nBread flour water salt yeast.\n")
        found = [h["path"] for h in index.related(self.brain, "projects/shop/shop.md")]
        self.assertEqual(found[0], "knowledge/pgbouncerGuide.md")
        self.assertFalse([p for p in found if p.startswith("resources/other")])
        self.assertNotIn("private/keys.md", found)

    def testKeywordsSkipStopWords(self):
        with index.Index(self.brain) as ix:
            ix.sync()
            keys = [w for w, _ in index.keywords(ix, "the PgBouncer and the pooling of the PgBouncer")]
        self.assertEqual(keys[0], "pgbouncer")
        self.assertNotIn("the", keys)

    def testCli(self):
        r = run("search", "pgbouncer", "--json", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([h["path"] for h in json.loads(r.stdout)["results"]], ["projects/shop/shop.md"])
        r = run("search", "pgbouncer", "--private", "--brain", str(self.brain))
        self.assertIn("private/keys.md", r.stdout)
        r = run("search", "pgbouncer", "--folder", "knowledge", "--brain", str(self.brain))
        self.assertEqual(r.stdout.strip(), "no notes found")


if __name__ == "__main__":
    unittest.main()
