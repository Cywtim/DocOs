"""Fault injection and independent process tests. No actual user sources."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/docos/scripts/docos.py"


class Stability(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.env = dict(os.environ, DOCOS_HOME=str(self.base / "state"), DOCOS_SCAN_TIMEOUT="10")
        self.src = self.base / "src"
        self.src.mkdir()
        (self.src / "a").touch()
        p = self.cmd("attach", self.src, "--name", "P")
        self.db = Path(p["vault"]) / ".docos" / (p["roots"]["main"]["id"] + ".sqlite3")
        self.cmd("index", "P")

    def cmd(self, *args, rc=0, env=None):
        p = subprocess.run([sys.executable, CLI, *args], cwd=self.base,
                           env=env or self.env, capture_output=True, text=True, timeout=25)
        self.assertIn(p.returncode, (rc,) if isinstance(rc, int) else rc, p.stdout + p.stderr)
        return json.loads(p.stderr if p.returncode == 2 else p.stdout)

    def test_corrupt_cache(self):
        b = self.base / "other"
        b.mkdir()
        (b / "b").touch()
        self.cmd("root", "add", "P", b, "--as", "other")
        self.cmd("index", "P", "--root", "other")
        note = self.cmd("capture", "--project", "P", "fact", "note", "body", "--source", "main:a")
        self.db.write_bytes(b"damaged")
        data = self.cmd("context", "--project", "P", "--cached")
        self.assertEqual(data["file_matches"], 1)
        self.assertEqual(data["results"][0]["source_status"], ["unknown"])
        self.assertEqual(self.db.read_bytes(), b"damaged")
        self.cmd("diff", "P", rc=1)
        self.src.rename(self.base / "offline")
        (b / "c").touch()
        report = self.cmd("refresh", "P", rc=1)["roots"]
        self.assertEqual(report["other"]["changes"]["added"], ["c"])
        self.assertEqual(self.db.read_bytes(), b"damaged")
        (self.base / "offline").rename(self.src)
        report = self.cmd("refresh", "P")["roots"]["main"]
        self.assertEqual(Path(report["recovered_backup"]).read_bytes(), b"damaged")
        data = self.cmd("context", "--project", "P")
        self.assertEqual(data["file_matches"], 3)
        self.assertEqual(data["results"][0]["revision"], note["revision"])
        self.assertEqual(data["results"][0]["source_status"], ["current"])

    def test_bad_schema(self):
        con = sqlite3.connect(self.db)
        con.execute("DELETE FROM snapshot")
        con.commit()
        con.close()
        report = self.cmd("refresh", "P")["roots"]["main"]
        self.assertIn("recovered_backup", report)

    def test_timeout_preserves_snapshot(self):
        original = self.db.read_bytes()
        (self.src / "b").touch()
        env = dict(self.env, DOCOS_SCAN_TIMEOUT="0.000001")
        report = self.cmd("refresh", "P", rc=1, env=env)["roots"]["main"]
        self.assertIn("timed out", report["error"])
        self.assertEqual(self.db.read_bytes(), original)
        self.assertEqual(self.cmd("context", "--project", "P", "--cached")["file_matches"], 1)
        self.assertEqual(self.cmd("refresh", "P")["roots"]["main"]["changes"]["added"], ["b"])

    def test_concurrent(self):
        def work(i):
            if i % 4 == 0:
                return self.cmd("refresh", "P")
            if i % 4 == 1:
                return self.cmd("context", "--project", "P", "--cached")
            return self.cmd("capture", "--project", "P", "fact", str(i), "body", "--source", "main:a")
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(work, range(32)))
            notes = [r for r in results if "revision" in r]
            self.assertEqual(len({n["meta"]["id"] for n in notes}), 16)
            first = notes[0]
            def race(i):
                return self.cmd("link", "--project", "P", first["meta"]["id"],
                                first["revision"], notes[i]["meta"]["id"], rc=(0, 2))
            outcomes = list(pool.map(race, range(1, 9)))
        self.assertEqual(sum(v.get("error") == "stale revision" for v in outcomes), 7)
        self.assertEqual(sum("backup" in v for v in outcomes), 1)
        self.assertEqual(self.cmd("doctor", "--project", "P")["projects"][0]["count"], 16)

    def test_cached_limits_and_references(self):
        for name in ("Straße", "STRASSE2", "z", "other"):
            (self.src / name).touch()
        self.cmd("refresh", "P")
        self.cmd("capture", "--project", "P", "fact", "strasse", "note", "--source", "main:z")
        r = self.cmd("search", "strasse", "--project", "P", "--limit", "1")
        self.assertEqual(r["file_matches"], 2)
        self.assertEqual(len(r["files"]), 1)
        self.assertEqual(r["results"][0]["source_status"], ["cached"])
        self.assertEqual(self.cmd("search", "MAIN:", "--project", "P")["file_matches"], 5)

    def test_lock_timeout_and_retry(self):
        import fcntl
        env = dict(self.env, DOCOS_LOCK_TIMEOUT="0.05")
        for directory in [Path(env["DOCOS_HOME"]), self.db.parent]:
            with (directory / "lock").open("a") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                error = self.cmd("status", "--project", "P", env=env, rc=2)
                self.assertIn("lock timeout", error["error"])
                self.assertIn(str(directory), error["error"])
            self.assertTrue(self.cmd("status", "--project", "P", env=env)["ok"])
        for value in ["nan", "-1", "inf", "bad"]:
            error = self.cmd("status", "--project", "P", rc=2,
                             env=dict(env, DOCOS_LOCK_TIMEOUT=value))
            self.assertIn("DOCOS_LOCK_TIMEOUT", error["error"])
