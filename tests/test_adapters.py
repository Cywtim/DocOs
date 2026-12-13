import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills/docos/scripts/docos.py"


class Adapters(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="DocOS test ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.env = dict(os.environ, HOME=temp.name, DOCOS_HOME=str(self.base / "state"),
                        DSH_HOME=str(self.base / "custom dsh"), CODEX_HOME=str(self.base / "codex"))
        self.env.pop("DOCOS_GENERIC_HOME", None)

    def cmd(self, *args, cli=CLI, rc=0):
        p = subprocess.run([sys.executable, cli, *args], cwd=self.base, env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, rc, p.stdout + p.stderr)
        return json.loads(p.stderr if rc == 2 else p.stdout)

    def adapter(self, *args, **kw):
        return self.cmd("adapter", *args, **kw)["adapters"][0]

    def test_discovery(self):
        self.assertEqual({c["name"] for c in self.cmd("adapter", "list")["adapters"]},
                         {"codex", "dsh", "qoder", "generic"})
        self.assertEqual(self.adapter("detect", "generic")["state"], "unconfigured")
        self.adapter("doctor", "dsh", rc=1)
        for folder in ("state", "codex", "custom dsh", ".qoder"):
            self.assertFalse((self.base / folder).exists())
        self.cmd("adapter", "install", "../bad", rc=2)
        self.adapter("install", "generic", rc=1)
        self.env["DOCOS_GENERIC_HOME"] = str(self.base / "another")
        self.assertEqual(self.adapter("install", "generic")["state"], "current")

    def test_lifecycle(self):
        link = self.adapter("install", "codex")
        self.assertTrue(Path(link["path"]).is_symlink())
        self.assertEqual(self.adapter("install", "codex")["action"], "unchanged")
        self.adapter("install", "codex", "--mode", "copy", rc=1)
        copy = Path(self.adapter("install", "dsh")["path"])
        self.assertEqual(copy, self.base / "custom dsh/skills/docos")
        self.assertFalse(copy.is_symlink())
        self.adapter("verify", "dsh")
        marker = copy / ".docos-install.json"
        data = json.loads(marker.read_text())
        data["version"] = "0.1.0"
        marker.write_text(json.dumps(data))
        self.assertEqual(self.adapter("doctor", "dsh", rc=1)["state"], "outdated")
        self.cmd("adapter", "update", "--all")
        self.assertEqual(self.adapter("verify", "dsh")["state"], "current")
        self.assertFalse((self.base / ".qoder").exists())
        self.adapter("uninstall", "dsh")
        self.assertFalse(copy.exists())
        self.adapter("verify", "codex")
        self.adapter("uninstall", "codex")
        self.assertFalse(os.path.lexists(link["path"]))
        self.assertTrue(CLI.exists())

    def test_local_edits(self):
        folder = Path(self.adapter("install", "qoder")["path"])
        file = folder / "SKILL.md"
        file.write_text("personal")
        for args in [("update", "--all"), ("install", "qoder"), ("uninstall", "qoder")]:
            self.cmd("adapter", *args, rc=1)
            self.assertEqual(file.read_text(), "personal")

    def test_conflicts(self):
        dst = Path(self.adapter("detect", "codex")["path"])
        dst.mkdir(parents=True)
        self.adapter("install", "codex", rc=1)
        dst.rmdir()
        dst.symlink_to(self.base / "unrelated")
        self.adapter("uninstall", "codex", rc=1)
        self.assertTrue(dst.is_symlink())

    def test_shared_destination(self):
        dst = Path(self.adapter("install", "codex")["path"])
        self.env["DSH_HOME"] = self.env["CODEX_HOME"]
        self.adapter("uninstall", "dsh", rc=1)
        self.assertTrue(dst.is_symlink())

    def test_cross_entry(self):
        a, b = [Path(self.adapter("install", n)["path"]) / "scripts/docos.py"
                for n in ("codex", "dsh")]
        for project in ("A", "B"):
            self.cmd("init", project, cli=a)
            self.cmd("register", project, project, cli=b)
        note = self.cmd("capture", "A", "fact", "标题", "body", cli=a)
        key = note["meta"]["id"]
        other = self.cmd("capture", "A", "action", "任务", "next", cli=b)
        self.cmd("workspace", "create", "shared", "A", "B", cli=a)
        self.assertEqual(self.cmd("context", "--workspace", "shared", cli=b)["matches"], 2)
        self.cmd("link", "A", key, note["revision"], other["meta"]["id"], cli=b)
        self.cmd("archive", "A", key, note["revision"], cli=a, rc=2)
        self.cmd("workspace", "close", "shared", cli=b)
        self.cmd("context", "--workspace", "shared", cli=a, rc=2)
        self.adapter("uninstall", "dsh")
        self.assertEqual(self.cmd("doctor", "--path", "A")["projects"][0]["count"], 2)
