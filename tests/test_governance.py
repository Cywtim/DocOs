import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/docos/scripts/docos.py"
BY = ["--author", "tester", "--reason", "independent check"]


class Governance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.env = dict(os.environ, DOCOS_HOME=str(self.base / "state"))
        self.src = self.base / "src"
        self.src.mkdir()
        self.file = self.src / "data.txt"
        self.file.write_text("initial")
        (self.src / "other").touch()
        self.vault = Path(self.cmd("attach", self.src, "--name", "P")["vault"])
        self.cmd("index", "P")
        self.scope = ["--project", "P"]
        self.doc = self.cmd("capture", *self.scope, "judgment", "结论", "正式记录")
        self.key = self.doc["meta"]["id"]
        self.path = Path(self.doc["path"])
        self.original = self.path.read_bytes()

    def cmd(self, *args, rc=0):
        proc = subprocess.run([sys.executable, CLI, *args], env=self.env, cwd=self.base,
                              text=True, capture_output=True, timeout=25)
        self.assertEqual(proc.returncode, rc, (args, proc.stdout, proc.stderr))
        return json.loads(proc.stderr if rc == 2 else proc.stdout)

    def note(self, name):
        return self.cmd("capture", *self.scope, "fact", name, "body")["meta"]["id"]

    def propose(self, draft, *args, rc=0):
        return self.cmd("propose", *self.scope, self.key, draft, "--base-revision",
                        self.doc["revision"], *BY, *args, rc=rc)

    def test_isolated_proposals(self):
        a = self.propose("private-draft", "--source", "main:data.txt")
        b = self.propose("private-draft", "--source", "main:other")
        self.assertNotEqual(a["sources"], b["sources"])
        self.assertNotEqual(a["id"], b["id"])
        q = self.cmd("proposals", "list", *self.scope)
        self.assertEqual(q["group_count"], 1)
        self.assertEqual(q["counts"]["pending"], 2)
        self.assertEqual(q["groups"][0]["variants"], 1)
        self.assertEqual(self.cmd("search", "private-draft", *self.scope)["matches"], 0)
        self.cmd("proposals", "reject", *self.scope, a["id"], *BY)
        self.cmd("proposals", "reject", *self.scope, a["id"], *BY, rc=2)
        show = self.cmd("proposals", "show", *self.scope, a["id"])
        self.assertEqual(show["status"], "rejected")
        self.assertEqual(show["proposal"]["sources"], a["sources"])
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.cmd("proposals", "list", *self.scope)["counts"]["pending"], 1)

    def test_conflict(self):
        self.propose("unpublished")
        self.path.write_bytes(self.original + b"external edit")
        self.propose("retry", rc=2)
        q = self.cmd("proposals", "list", *self.scope)
        self.assertEqual(q["counts"]["conflict"], 1)
        self.assertEqual(self.cmd("proposals", "list", *self.scope, "--limit", "0")["groups"], [])

    def test_evidence_review(self):
        e = self.cmd("evidence", "add", *self.scope, self.key, "main:data.txt", *BY)
        self.file.write_text("changed version")
        self.assertEqual(self.cmd("review", *self.scope)["required"], 0)
        self.assertEqual(self.cmd("evidence", "list", *self.scope)["evidence"][0]["status"], "cached")
        review = self.cmd("review", *self.scope, "--refresh")
        t = review["items"][0]["token"]
        self.cmd("reviewed", *self.scope, self.key, t, *BY)
        self.assertEqual(self.cmd("review", *self.scope)["required"], 0)
        self.file.write_text("another revision with evidence")
        self.cmd("reviewed", *self.scope, self.key, t, *BY, rc=2)
        self.assertEqual(self.cmd("review", *self.scope)["required"], 1)
        self.cmd("retract", *self.scope, e["id"], *BY)
        self.assertEqual(self.cmd("review", *self.scope)["required"], 0)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_offline(self):
        self.cmd("evidence", "add", *self.scope, self.key, "main:data.txt", *BY)
        self.src.rename(self.base / "offline")
        row = self.cmd("review", *self.scope, "--refresh")["items"][0]
        self.assertFalse(row["can_resolve"])
        self.cmd("reviewed", *self.scope, self.key, row["token"], *BY, rc=2)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_temporal(self):
        args = ["evidence", "add", *self.scope, self.key, "main:other", *BY]
        self.cmd(*args, "--observed-at", "2000-01-01", rc=2)
        self.cmd(*args, "--valid-until", "2000-01-01T00:00:00Z")
        r = self.cmd("review", *self.scope)["items"][0]
        self.assertEqual(r["reasons"][0]["validity"], "expired")
        self.cmd("reviewed", *self.scope, self.key, r["token"], *BY)

    def test_cycles(self):
        a, b, c = self.key, self.note("B"), self.note("C")
        def edge(x, kind, y, rc=0):
            return self.cmd("relate", *self.scope, x, kind, y, *BY, rc=rc)
        e = edge(a, "supports", b)
        edge(a, "supports", b, rc=2)
        edge(b, "supports", c)
        edge(a, "depends_on", c)
        edge(a, "references", c)
        self.assertEqual(self.cmd("impact", *self.scope, a), dict(direct=[b], indirect=[c]))
        self.path.write_bytes(self.original + b"change")
        r = self.cmd("review", *self.scope)
        self.assertEqual([v["note"] for v in r["items"]], [b])
        self.cmd("retract", *self.scope, e["id"], *BY)
        self.assertFalse(self.cmd("impact", *self.scope, a)["direct"])

    def test_embedded_and_isolation(self):
        self.cmd("init", "embedded")
        m = self.cmd("capture", "embedded", "fact", "A", "x")
        self.cmd("propose", "--path", "embedded", m["meta"]["id"], "draft", *BY,
                 "--base-revision", m["revision"])
        self.assertEqual(self.cmd("proposals", "list", "--path", "embedded")["group_count"], 1)
        self.assertEqual(self.cmd("proposals", "list", *self.scope)["group_count"], 0)
        self.cmd("relate", *self.scope, self.key, "supports", m["meta"]["id"], *BY, rc=2)
        self.assertEqual(self.cmd("doctor", "--path", "embedded")["projects"][0]["count"], 1)

    def test_tamper(self):
        proposal = self.propose("draft")
        f = self.vault / ".docos/governance" / (proposal["id"] + ".json")
        f.write_text(f.read_text().replace('"draft": "draft"', '"draft": "edited"'))
        result = self.cmd("proposals", "list", *self.scope, rc=1)
        self.assertTrue(result["incomplete"])
        self.assertEqual(result["damaged"][0]["id"], proposal["id"])
        self.propose("another", rc=2)
        self.assertTrue(self.cmd("doctor", *self.scope)["ok"])

    def bind(self):
        return self.cmd("evidence", "add", *self.scope, self.key, "main:data.txt", *BY)

    def test_change_without_source_change(self):
        self.bind()
        self.path.write_bytes(self.original.replace(b'"schema": 1', b'"tags": ["tag"], "schema": 1'))
        self.assertEqual(self.cmd("review", *self.scope)["required"], 0)
        self.path.write_bytes(self.original + b"change")
        r = self.cmd("review", *self.scope)
        self.assertTrue(r["items"][0]["reasons"][0]["claim_changed"])

    def test_offline_cache_and_recovery(self):
        self.bind()
        self.src.rename(self.base / "lost")
        self.cmd("refresh", "P", rc=1)
        for _ in range(2):
            r = self.cmd("review", *self.scope)
            self.assertEqual(r["required"], 1)
            self.assertFalse(r["items"][0]["can_resolve"])
        (self.base / "lost").rename(self.src)
        self.assertEqual(self.cmd("review", *self.scope, "--refresh")["required"], 0)

    def test_source_generation(self):
        self.bind()
        self.file.write_text("B")
        stamp = self.file.stat().st_mtime_ns
        t = self.cmd("review", *self.scope, "--refresh")["items"][0]["token"]
        self.cmd("reviewed", *self.scope, self.key, t, *BY)
        (self.src / "other").write_text("irrelevant")
        self.cmd("refresh", "P")
        self.assertEqual(self.cmd("review", *self.scope)["required"], 0)
        self.file.write_text("CCC")
        self.cmd("context", *self.scope)
        self.file.write_text("B")
        os.utime(self.file, ns=(stamp, stamp))
        self.cmd("refresh", "P")
        new = self.cmd("review", *self.scope)["items"][0]["token"]
        self.assertNotEqual(t, new)
        self.cmd("reviewed", *self.scope, self.key, t, *BY, rc=2)

    def test_proposal_evidence(self):
        p = self.propose("draft", "--source", "main:data.txt")
        self.file.write_text("updated draft evidence")
        self.cmd("refresh", "P")
        result = self.cmd("proposals", "show", *self.scope, p["id"])
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["source_status"], ["stale"])
        self.assertTrue(result["review_required"])
        self.assertEqual(self.cmd("status", *self.scope)["stale_proposals"], 1)

    def test_orphan_and_bad_record(self):
        e = self.bind()
        self.propose("draft")
        self.path.unlink()
        r = self.cmd("doctor", "--governance", *self.scope, rc=1)
        self.assertEqual(r["orphan_records"], 2)
        path = self.vault / ".docos/governance" / (e["id"] + ".json")
        path.write_text("{")
        r = self.cmd("proposals", "list", *self.scope, rc=1)
        self.assertEqual(r["counts"]["conflict"], 1)
        self.assertTrue(r["incomplete"])
        self.assertEqual(self.cmd("doctor", "--governance", *self.scope, rc=1)["corrupted_records"], 1)

    def test_embedded_reference_claim(self):
        d = self.cmd("capture", *self.scope, "fact", "case", "test", "--source", "main:other")
        with Path(d["path"]).open("a") as f:
            f.write("new")
        self.assertEqual(self.cmd("review", *self.scope)["required"], 1)

    def test_history_loss_and_cache_rebuild(self):
        e = self.bind()
        self.file.write_text("updated")
        t = self.cmd("review", *self.scope, "--refresh")["items"][0]["token"]
        self.cmd("reviewed", *self.scope, self.key, t, *BY)
        base = self.vault / ".docos"
        binding = e["source"]["binding"]
        (base / (binding + ".sqlite3")).unlink()
        self.assertEqual(self.cmd("review", *self.scope, "--refresh")["required"], 0)
        (base / "observations" / (binding + ".json")).unlink()
        again = self.cmd("review", *self.scope, "--refresh")
        self.assertNotEqual(again["items"][0]["token"], t)

    def test_note_generation(self):
        self.bind()
        self.path.write_bytes(self.original + b"B")
        token = self.cmd("review", *self.scope, "--refresh")["items"][0]["token"]
        self.cmd("reviewed", *self.scope, self.key, token, *BY)
        self.path.write_bytes(self.original + b"C")
        self.cmd("review", *self.scope, "--refresh")
        self.path.write_bytes(self.original + b"B")
        again = self.cmd("review", *self.scope, "--refresh")["items"][0]
        self.assertNotEqual(again["token"], token)

    def test_concurrent_drafts(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=6) as pool:
            drafts = list(pool.map(lambda i: self.propose("draft " + str(i)), range(12)))
        self.assertEqual(len({d["id"] for d in drafts}), 12)
        summary = self.cmd("status", *self.scope)
        self.assertEqual(summary["pending_groups"], 1)
        self.assertEqual(summary["proposals"]["pending"], 12)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_observation_corruption(self):
        e = self.bind()
        path = self.vault / ".docos/observations" / (e["source"]["binding"] + ".json")
        path.write_text("{")
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["unavailable_roots"], ["main"])
        self.assertFalse(self.cmd("review", *self.scope)["items"][0]["can_resolve"])
        self.assertEqual(path.read_text(), "{")
