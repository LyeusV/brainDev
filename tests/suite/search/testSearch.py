"""search/index.py: FTS5 index, stemming, private/, incremental sync, related notes, CLI."""

import json
import os
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests import ready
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
        ready.brain(self.brain)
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

    def damage(self, how):
        """The index file as a crash, a full disk or a newer brain leaves it."""
        file = index.indexFile(self.brain)
        for suffix in ("-wal", "-shm"):
            Path(str(file) + suffix).unlink(missing_ok=True)
        raw = file.read_bytes()
        if how == "newer":
            con = sqlite3.connect(file)
            con.executescript(f"DROP TABLE notes; CREATE TABLE notes(other TEXT); PRAGMA user_version={index.SCHEMA + 7};")
            con.close()
        else:
            file.write_bytes({"text": b"not a database" * 100, "empty": b"", "half": raw[:len(raw) // 2],
                              "head": raw[:4096], "holes": raw[:4096] + b"\0" * (len(raw) - 4096),
                              "middle": raw[:8192] + os.urandom(len(raw) - 8192)}[how])

    def testDamagedIndexIsRebuilt(self):
        for i in range(40):
            write(self.brain, f"resources/filler{i}.md", f"# Filler {i}\n\n" + f"bread{i} water salt flour\n" * 40)
        for how in ("text", "empty", "half", "head", "holes", "middle", "newer"):
            index.search(self.brain, "pgbouncer")
            self.damage(how)
            for again in range(2):
                self.assertEqual(self.paths("pgbouncer"), ["projects/shop/shop.md"], (how, again))
            with index.Index(self.brain) as ix:  # the file itself is good again, not only this answer
                self.assertEqual(ix.con.execute("PRAGMA integrity_check").fetchone()[0], "ok", how)
                self.assertEqual(ix.count(), ix.con.execute("SELECT count(*) FROM notes").fetchone()[0], how)

    def testLockedIndexStillAnswers(self):
        index.search(self.brain, "pgbouncer")
        con = sqlite3.connect(index.indexFile(self.brain), isolation_level=None)
        self.addCleanup(con.close)
        saved, index.WAIT = index.WAIT, 0.1
        self.addCleanup(setattr, index, "WAIT", saved)
        con.execute("BEGIN IMMEDIATE")  # another process writes it
        write(self.brain, "notes/fresh.md", "axolotl\n")
        self.assertEqual(self.paths("pgbouncer"), ["projects/shop/shop.md"])
        con.execute("ROLLBACK")
        self.assertEqual(self.paths("axolotl"), ["notes/fresh.md"])
        con.execute("PRAGMA locking_mode=EXCLUSIVE")  # another program keeps it for itself
        con.execute("PRAGMA journal_mode=DELETE")
        con.execute("BEGIN EXCLUSIVE")
        self.assertEqual(self.paths("pgbouncer"), ["projects/shop/shop.md"])

    def testNoPlaceForTheIndex(self):
        saved, index.indexFile = index.indexFile, lambda brain: self.brain / "AGENTS.md" / "index.sqlite"
        try:
            self.assertEqual(self.paths("pgbouncer"), ["projects/shop/shop.md"])
        finally:
            index.indexFile = saved

    def testRelated(self):
        write(self.brain, "knowledge/pgbouncerGuide.md", "# PgBouncer guide\n\nPgBouncer transaction pooling for "
              "PostgreSQL.\n")
        for i in range(6):
            write(self.brain, f"resources/other{i}.md", f"# Recipe {i}\n\nBread flour water salt yeast.\n")
        found = [h["path"] for h in index.related(self.brain, "projects/shop/shop.md")]
        self.assertEqual(found[0], "knowledge/pgbouncerGuide.md")
        self.assertFalse([p for p in found if p.startswith("resources/other")])
        self.assertNotIn("private/keys.md", found)

    def testNameWithAnEnding(self):  # Ahmet'in, Ahmet's: the name is what counts, with either apostrophe
        write(self.brain, "areas/people/ahmet.md", "# Ahmet\n\nlikes blue tea; birthday 14 May\n")
        write(self.brain, "areas/people/oReilly.md", "# O'Reilly\n\nbook seller\n")
        for q in ("Ahmet'in", "Ahmet\u2019in", "Ahmet's", "Ahmet'in doğum günü", "Ahmet'in blue tea"):
            self.assertEqual(self.paths(q), ["areas/people/ahmet.md"], q)
            self.assertEqual(self.paths(q, prefix=True), ["areas/people/ahmet.md"], q)
        for q in ("O'Reilly", "O'Reilly'nin"):
            self.assertEqual(self.paths(q), ["areas/people/oReilly.md"], q)
        self.assertEqual(index.words("Ahmet'in Q3'te it's O'Reilly'nin e-posta'yı 2026'da can't"), ["ahmet", "q3", "o'reilly", "e-posta", "can't"])

    def testCommentsAreNoContent(self):
        write(self.brain, "tasks/bike.md", "# Buy a bike\n\n<!-- status: waiting,\nblocked -->\n\nred `<!-- shown -->` one\n")
        self.assertEqual(self.paths("blocked"), [])
        self.assertEqual(self.paths("shown"), ["tasks/bike.md"])
        write(self.brain, "resources/html.md", "# Page\n\n```html\n<!-- navbar start -->\n<nav>\n```\n")
        self.assertEqual(self.paths("navbar"), ["resources/html.md"])  # code of the user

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
        for short in ("--priv", "--privat"):  # Claude asks before "--private" only
            self.assertNotIn("private/keys.md", run("search", "pgbouncer", short, "--brain", str(self.brain)).stdout)
        r = run("search", "pgbouncer", "--folder", "knowledge", "--brain", str(self.brain))
        self.assertEqual(r.stdout.strip(), "no notes found")

    def testFoundByItsOwnName(self):
        for name in ("howBackupsRotate", "v2Plan", "review0233", "note-2026-12-22"):
            write(self.brain, f"notes/{name}.md", "nothing about it here\n")
        write(self.brain, "notes/other.md", "backups rotate. " * 30 + "How backups rotate, v2 plan, review 0233.\n")
        for q in ("howBackupsRotate", "howbackupsrotate", "BackupsRotate", "howBackups", "howbackups", "how-backups-rotate",
                  "how backups rotate", "backup rotate", "rotate", "backupsrotate", "howBackupsRotate.md"):
            self.assertEqual(self.paths(q)[:1], ["notes/howBackupsRotate.md"], q)
        self.assertEqual(self.paths("howBack")[:1], ["notes/howBackupsRotate.md"])  # the start of a word: no word is so
        for q in ("v2Plan", "v2plan", "v2 plan", "v2"):
            self.assertEqual(self.paths(q)[:1], ["notes/v2Plan.md"], q)
        for q in ("review0233", "review 0233", "0233"):
            self.assertEqual(self.paths(q)[:1], ["notes/review0233.md"], q)
        for q in ("note-2026-12-22", "2026-12-22", "note 2026-12-22", "[[note-2026-12-22]]"):
            self.assertEqual(self.paths(q)[:1], ["notes/note-2026-12-22.md"], q)

    def testManySyncsAtOnceAddANoteOnce(self):
        for i in range(60):
            write(self.brain, f"knowledge/many{i}.md", f"# Many {i}\n\nzebra {i}\n")

        def sync(_):
            with index.Index(self.brain) as ix:
                ix.sync()
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(sync, range(6)))
        with index.Index(self.brain) as ix:
            rows, files = (ix.con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("notes", "files"))
        self.assertEqual(rows, files)

    def testMovedToPrivateIsGoneForAgents(self):
        self.assertEqual(self.paths("databases"), ["knowledge/poolingNotes.md"])
        (self.brain / "Private").mkdir(exist_ok=True)
        (self.brain / "knowledge" / "poolingNotes.md").rename(self.brain / "Private" / "poolingNotes.md")
        self.assertEqual(self.paths("databases"), [])
        write(self.brain, "projects/shop/Private/x.md", "# X\n\nquokka\n")  # Windows: the same folder as private/
        self.assertEqual(self.paths("quokka"), [])
        self.assertEqual(self.paths("quokka", private=True), ["projects/shop/Private/x.md"])

    def testTurkishCodePageIsFound(self):
        (self.brain / "knowledge" / "old.md").write_bytes("# Eski\n\n\u015feftali a\u011fac\u0131\n".encode("cp1254"))
        self.assertEqual(self.paths("\u015feftali"), ["knowledge/old.md"])

    def testDotlessI(self):  # typed either way, whole or the start of a word; the shown text stays as written
        write(self.brain, "notes/light.md", "# Ev\n\n\u0131\u015f\u0131kland\u0131rma sistemi\n")
        write(self.brain, "notes/plain.md", "# Oda\n\nisitma\n")
        for q in ("\u0131\u015f\u0131kland\u0131rma", "isiklandirma", "\u0131\u015f\u0131klandirma", "I\u015fIKLANDIRMA"):
            self.assertIn("notes/light.md", self.paths(q), q)
        self.assertIn("notes/light.md", self.paths("isikl", prefix=True))
        self.assertIn("notes/light.md", self.paths("\u0131\u015f\u0131kl", prefix=True))
        self.assertIn("notes/plain.md", self.paths("\u0131s\u0131tma"))

    def testPhraseWithDotlessI(self):
        write(self.brain, "notes/pen.md", "K\u0131rm\u0131z\u0131 kalem, kitab\u0131n ad\u0131. \u0130stanbul'da ald\u0131m\n")
        for q in ('"kirmizi kalem"', '"k\u0131rm\u0131z\u0131 kalem"', '"KIRMIZI kalem"', '"kitabin adi"', "\u0130STANBUL", '"istanbul\'da aldim"'):
            self.assertEqual(self.paths(q), ["notes/pen.md"], q)
        write(self.brain, "notes/light.md", "I\u015f\u0131k yolu boyunca\n")
        self.assertEqual(self.paths('"\u0131\u015f\u0131k yolu"'), ["notes/light.md"])  # FTS reads its first letter as i
        write(self.brain, "notes/long.md", "Bu k\u0131rm\u0131z\u0131 kitapl\u0131k bir bildiri\n")
        self.assertEqual(self.paths('"k\u0131rm\u0131z\u0131 kitapl\u0131k bir bildiri"'), ["notes/long.md"])  # many, both kinds in a word
        self.assertEqual(self.paths('"kalem kirmizi"'), [])
        self.assertEqual(self.paths('"iki kisi izin istedi ise iki kisilik bir bilet"'), [])  # very many of them
        self.assertEqual(index.words("\u0130\u00e7in \u0130stanbul istanbul"), ["istanbul", "istanbul"])

    def testFolder(self):
        write(self.brain, "projects/shop/deep/quokka.md", "# Quokka\n")
        write(self.brain, "projects/shopping.md", "# Quokka\n")
        write(self.brain, "knowledge/q.md", "# Quokka\n")
        for folder, found in (("Projects/Shop", ["deep/quokka.md"]), ("projects", ["quokka.md", "shopping.md"]),
                              ("projects\\shop, KNOWLEDGE", ["deep/quokka.md", "knowledge/q.md"])):
            r = run("search", "quokka", "--folder", folder, "--brain", str(self.brain))
            hits = [line for line in r.stdout.splitlines() if ".md  (" in line]
            self.assertEqual(len(hits), len(found), (folder, r.stdout))
            self.assertTrue(all(f in r.stdout for f in found), (folder, r.stdout))
        r = run("search", "quokka", "--folder", "nope", "--brain", str(self.brain))
        self.assertEqual((r.returncode, r.stderr.strip()), (1, "error: no folder nope in the brain"))


if __name__ == "__main__":
    unittest.main()
