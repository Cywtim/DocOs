import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "skills/docos/scripts/docos.py"


class DocOS(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "state"
        self.a = self.base / "A"

    def cmd(self, *args, rc=0):
        p = subprocess.run(
            [sys.executable, CLI, *args],
            env=dict(os.environ, DOCOS_HOME=str(self.home)),
            cwd=self.base,
            text=True,
            capture_output=True,
        )
        self.assertEqual(p.returncode, rc, p.stdout + p.stderr)
        return json.loads(p.stderr if rc == 2 else p.stdout)

    def test_existing(self):
        self.a.mkdir()
        f = self.a / "README.md"
        f.write_text("私有笔记")
        self.cmd("init", "A", rc=2)
        x = self.cmd("init", "A", "--existing")
        self.assertEqual(self.cmd("init", "A"), x)
        self.assertEqual(self.cmd("context", "--path", "A")["matches"], 0)
        self.assertEqual(f.read_text(), "私有笔记")
        self.assertFalse((self.a / "DocOSNotes").exists())

    def test_workspace(self):
        for name in "ABC":
            self.cmd("init", name)
            self.cmd("register", name, name)
            self.cmd("capture", name, "intention", name, "目标")
        self.cmd("workspace", "create", "test", "A", "B")

        def names():
            return {
                r["project"]
                for r in self.cmd("search", "目标", "--workspace", "test")["results"]
            }

        self.assertEqual(names(), {"A", "B"})
        self.cmd("workspace", "remove", "test", "B")
        self.assertEqual(names(), {"A"})
        self.cmd("workspace", "add", "test", "C")
        self.assertEqual(names(), {"A", "C"})
        self.cmd("workspace", "close", "test")
        self.cmd("context", "--workspace", "test", rc=2)
        self.assertEqual(self.cmd("context", "--path", "B")["matches"], 1)
        self.cmd("workspace", "create", "ttl", "A", "--hours", "0.00000001")
        self.cmd("context", "--workspace", "ttl", rc=2)
        self.cmd("workspace", "inspect", "../secret", rc=2)

    def test_content(self):
        self.cmd("init", "A", "--profile", "research")
        d = self.cmd(
            "capture", "A", "judgment", "例子", "观察\n---\n说明", "--folder", "Methods"
        )
        q = self.cmd("capture", "A", "fact", "原始资料", "1")
        key = d["meta"]["id"]
        old = Path(d["path"]).read_bytes()
        linked = self.cmd("link", "A", key, d["revision"], q["meta"]["id"])
        self.cmd("archive", "A", key, d["revision"], rc=2)
        archived = self.cmd("archive", "A", key, linked["revision"])
        self.assertEqual(self.cmd("search", "例子", "--path", "A")["matches"], 0)
        self.assertEqual(self.cmd("search", "例子", "--path", "A", "--history")["matches"], 1)
        self.cmd("restore", "A", key, archived["revision"], linked["backup"])
        self.assertEqual(Path(d["path"]).read_bytes(), old)
        self.assertTrue(self.cmd("doctor", "--path", "A")["ok"])

    def test_malformed(self):
        self.cmd("init", "A")
        folder = self.a / "DocOSNotes/Notes"
        bad = folder / "bad.md"
        bad.write_text("broken")
        self.assertFalse(self.cmd("doctor", "--path", "A", rc=1)["ok"])
        bad.unlink()
        bad.symlink_to(self.a / ".docos/project.json")
        self.cmd("search", "x", "--path", "A", rc=2)
        self.cmd("capture", "A", "fact", "x", "x", "--folder", "../bad", rc=2)

    def test_rename(self):
        self.cmd("init", "A")
        d = self.cmd("capture", "A", "action", "标题", "x" * 70)
        p = Path(d["path"])
        p.rename(p.with_name("new.md"))
        got = self.cmd("context", "--path", "A", "--budget", "3")["results"][0]
        self.assertEqual(got["meta"]["id"], d["meta"]["id"])
        self.assertEqual(got["body"], "xxx")
        self.assertTrue(got["truncated"])
