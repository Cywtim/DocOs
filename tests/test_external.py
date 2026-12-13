import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/docos/scripts/docos.py"


class External(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="docos external ")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.home = self.base / "state"
        self.a, self.b = self.base / "A", self.base / "B"
        for d in (self.a, self.b):
            d.mkdir()
            (d / "README.md").write_text("initial")

    def cmd(self, *args, rc=0):
        p = subprocess.run([sys.executable, CLI, *args], cwd=self.base, capture_output=True,
                           text=True, env=dict(os.environ, DOCOS_HOME=str(self.home)))
        self.assertEqual(p.returncode, rc, (args, p.stdout, p.stderr))
        return json.loads(p.stderr if rc == 2 else p.stdout)

    def pair(self):
        vault = self.cmd("create", "P", "--virtual")["vault"]
        for d in (self.a, self.b):
            self.cmd("root", "add", "P", d, "--as", d.name)
        self.cmd("index", "P")
        return Path(vault)

    def test_readonly(self):
        subprocess.run(["git", "init", "-q", self.a], check=True)
        (self.a / "link").symlink_to(self.b)
        (self.a / "loop").symlink_to(self.a)
        (self.a / ".env").write_text("private")
        (self.a / "README.md").chmod(0o000)
        self.a.chmod(0o555)
        self.addCleanup(self.a.chmod, 0o755)
        def tree():
            return {p: (p.lstat().st_mtime_ns, p.lstat().st_size) for p in self.a.rglob("*")}
        before = tree()
        self.cmd("attach", self.a, "--name", "P")
        self.assertEqual(self.cmd("context", "--project", "P")["file_matches"], 0)
        r = self.cmd("scan", "P", "--dry-run")["roots"]["main"]
        self.assertEqual(r["changes"]["added"], ["README.md"])
        self.assertEqual(self.cmd("search", "", "--project", "P")["file_matches"], 0)
        self.cmd("index", "P", "--level", "1")
        self.cmd("refresh", "P")
        self.cmd("detach", "P")
        self.assertEqual(tree(), before)

    def test_overlap(self):
        self.cmd("attach", self.base, rc=2)
        self.assertFalse(self.home.exists())
        self.cmd("attach", self.a, "--name", "P")
        (self.a / "child").mkdir()
        self.cmd("root", "add", "P", self.a / "child", "--as", "other", rc=2)
        self.cmd("root", "add", "P", self.home, "--as", "x", rc=2)
        self.cmd("root", "add", "P", self.b, "--as", "main", rc=2)

    def test_incremental(self):
        self.pair()
        rows = self.cmd("search", "readme", "--project", "P")["files"]
        self.assertEqual([r["root"] for r in rows], ["A", "B"])
        (self.a / "README.md").write_text("changed size")
        preview = self.cmd("diff", "P")["roots"]
        self.assertEqual(preview["A"]["changes"]["modified"], ["README.md"])
        self.assertEqual(preview["B"]["changes"]["modified"], [])
        real = self.cmd("refresh", "P")["roots"]
        self.assertEqual(preview["A"]["changes"], real["A"]["changes"])
        again = self.cmd("refresh", "P")["roots"]["A"]["changes"]
        self.assertFalse(any(again.values()))

    def test_offline(self):
        self.pair()
        moved = self.base / "mount"
        self.a.rename(moved)
        self.a.mkdir()
        (self.b / "new").write_text("ok")
        roots = self.cmd("refresh", "P", rc=1)["roots"]
        self.assertEqual(roots["A"]["state"], "unavailable")
        self.assertNotIn("changes", roots["A"])
        self.assertIsNotNone(roots["A"]["last_success"])
        self.assertEqual(roots["B"]["changes"]["added"], ["new"])
        self.a.rmdir()
        self.assertEqual(self.cmd("context", "--project", "P")["file_matches"], 3)
        self.cmd("root", "rebind", "P", "A", moved)
        self.assertEqual(self.cmd("refresh", "P")["roots"]["A"]["state"], "current")

    def test_provenance(self):
        vault = self.pair()
        d = self.cmd("capture", "--project", "P", "judgment", "判断", "reason",
                     "--source", "A:README.md")
        def status():
            row = self.cmd("context", "--project", "P")["results"][0]
            self.assertEqual(row["revision"], d["revision"])
            return row["source_status"][0]
        self.assertEqual(status(), "current")
        for f in (vault / ".docos").glob("*.sqlite3"):
            f.unlink()
        self.assertEqual(status(), "current")
        (self.a / "README.md").write_text("updated version")
        self.assertEqual(status(), "stale")
        (self.a / "README.md").unlink()
        self.assertEqual(status(), "unknown")
        self.assertEqual(self.cmd("context", "--project", "P", "--cached")["file_matches"], 2)
        self.cmd("index", "P", "--root", "A")
        self.assertEqual(status(), "missing")
        self.cmd("root", "remove", "P", "A")
        self.assertEqual(status(), "detached")
        self.cmd("root", "add", "P", self.a, "--as", "A")
        self.assertEqual(status(), "detached")

    def test_isolation(self):
        for name in ("P", "Q"):
            self.cmd("attach", self.a, "--name", name)
            self.cmd("index", name)
        self.cmd("capture", "--project", "P", "fact", "only P", "x")
        self.cmd("workspace", "create", "pair", "P", "Q")
        (self.a / "later").write_text("y")
        q = self.cmd("context", "--workspace", "pair")
        self.assertEqual(q["file_matches"], 2)
        self.assertEqual(q["matches"], 1)
        self.cmd("detach", "P")
        self.assertEqual(self.cmd("context", "--project", "P")["file_matches"], 0)
        q = self.cmd("context", "--project", "Q")
        self.assertEqual((q["matches"], q["file_matches"]), (0, 2))
        self.cmd("workspace", "close", "pair")
        self.cmd("context", "--workspace", "pair", rc=2)

    def test_replacement(self):
        first = self.cmd("attach", self.a, "--name", "P")["roots"]["main"]
        self.cmd("index", "P")
        self.cmd("capture", "--project", "P", "fact", "original", "x", "--source", "main:README.md")
        other = self.cmd("root", "rebind", "P", "main", self.b)["roots"]["main"]
        self.assertNotEqual(first["id"], other["id"])
        self.assertFalse(other["indexed"])
        self.cmd("index", "P")
        row = self.cmd("context", "--project", "P")["results"][0]
        self.assertEqual(row["source_status"], ["detached"])

    def test_filters(self):
        (self.a / "nested").mkdir()
        (self.a / "nested/other").touch()
        (self.a / "data.fits").touch()
        self.cmd("attach", self.a, "--name", "P", "--exclude", "*.fits", "--max-depth", "0")
        self.cmd("index", "P")
        self.assertEqual(self.cmd("context", "--project", "P")["file_matches"], 1)
