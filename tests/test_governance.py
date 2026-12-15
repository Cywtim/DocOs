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
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["evidence_health"]["claim_changed"], 1)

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

    def test_missing_after_confirmation(self):
        entry = self.bind()
        self.file.unlink()
        review = self.cmd("review", *self.scope, "--refresh")
        self.cmd("reviewed", *self.scope, self.key, review["items"][0]["token"], *BY)
        report = self.cmd("doctor", "--governance", *self.scope, rc=1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["review_required"], 0)
        self.assertEqual(report["evidence_health"]["missing"], 1)
        row = self.cmd("evidence", "list", *self.scope)["evidence"][0]
        self.assertEqual(row["review_status"], "reviewed")
        self.assertEqual(row["health_issues"], ["missing"])
        self.cmd("retract", *self.scope, entry["id"], *BY)
        self.assertEqual(self.cmd("status", *self.scope)["unhealthy_evidence"], 0)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_overlapping_health_and_detachment(self):
        for flag, date in [("--valid-until", "2000"), ("--valid-from", "2099")]:
            self.cmd("evidence", "add", *self.scope, self.key, "main:data.txt",
                     flag, date + "-01-01T00:00:00Z", *BY)
        self.file.write_text("different size")
        self.cmd("review", *self.scope, "--refresh")
        report = self.cmd("status", *self.scope, rc=1)
        self.assertEqual(report["unhealthy_evidence"], 2)
        for flag, count in [("expired", 1), ("not_yet_valid", 1), ("stale", 2)]:
            self.assertEqual(report["evidence_health"][flag], count)
        self.cmd("root", "remove", "P", "main")
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["detached_evidence"], 2)

    def test_two_roots_and_interruption(self):
        entry = self.bind()
        other = self.base / "second"
        other.mkdir()
        (other / "data.txt").write_text("another")
        self.cmd("root", "add", "P", other, "--as", "second")
        self.cmd("index", "P", "--root", "second")
        self.cmd("evidence", "add", *self.scope, self.key, "second:data.txt", *BY)
        # Simulate termination after the durable checking marker, before completion.
        subprocess.run([sys.executable, "-B", "-c",
                        "import sys; sys.path.insert(0, sys.argv[1]); import docos, docos_observations as obs; "
                        "obs.begin(docos, docos.Path(sys.argv[2]), sys.argv[3])",
                        CLI.parent, self.vault, entry["source"]["binding"]], env=self.env, check=True)
        report = self.cmd("status", *self.scope, rc=1)
        self.assertEqual(report["unavailable_roots"], ["main"])
        self.assertEqual(report["evidence_health"]["unknown"], 1)
        self.assertEqual(report["evidence_health"]["valid"], 1)
        self.src.rename(self.base / "lost")
        (other / "data.txt").write_text("changed other")
        self.cmd("review", *self.scope, "--refresh")
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["evidence_health"]["stale"], 1)
        (self.base / "lost").rename(self.src)
        self.cmd("review", *self.scope, "--refresh")
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["unavailable_roots"], [])

    def test_restore_history(self):
        entry = self.bind()
        path = self.vault / ".docos/observations" / (entry["source"]["binding"] + ".json")
        backup = path.read_bytes()
        path.unlink()
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["evidence_health"]["stale"], 1)
        path.write_bytes(backup)
        self.assertEqual(self.cmd("review", *self.scope, "--refresh")["required"], 0)
        self.assertEqual(self.cmd("status", *self.scope)["evidence_health"]["valid"], 1)

    def test_interrupted_history_write_is_local(self):
        self.bind()
        other = self.base / "second"
        other.mkdir()
        (other / "file").touch()
        self.cmd("root", "add", "P", other, "--as", "second")
        self.cmd("index", "P", "--root", "second")
        code = """
import sys
sys.path.insert(0, sys.argv[1])
import docos, docos_external, docos_observations
finish = docos_observations.finish
def interrupt(core, root, state, report, files):
    if 'data.txt' in files:
        raise OSError('simulated interruption')
    finish(core, root, state, report, files)
docos_observations.finish = interrupt
reports, _ = docos_external.sync(docos, docos.Path(sys.argv[2]), 'refresh')
assert reports['main']['state'] == 'unavailable'
assert reports['second']['state'] == 'current'
"""
        subprocess.run([sys.executable, "-B", "-c", code, CLI.parent, self.vault],
                       env=self.env, check=True)
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["unavailable_roots"], ["main"])
        self.cmd("refresh", "P")
        self.assertTrue(self.cmd("status", *self.scope)["ok"])

    def test_embedded_retirement(self):
        doc = self.cmd("capture", *self.scope, "fact", "case", "test", "--source", "main:data.txt")
        before = Path(doc["path"]).read_bytes()
        old = self.cmd("evidence", "list", *self.scope)["evidence"][0]
        self.file.write_text("updated results")
        self.cmd("review", *self.scope, "--refresh")
        self.cmd("retract", *self.scope, old["id"], *BY)
        self.cmd("evidence", "retract", *self.scope, old["id"], *BY, rc=2)
        self.assertEqual(self.cmd("review", *self.scope)["required"], 0)
        self.assertEqual(self.cmd("status", *self.scope)["evidence"], 0)
        self.assertEqual(self.cmd("evidence", "list", *self.scope)["evidence"], [])
        row = self.cmd("evidence", "list", *self.scope, "--history")["evidence"][0]
        self.assertEqual(row["lifecycle"], "retracted")
        self.assertEqual(row["source"], old["source"])
        self.assertEqual(row["decision"]["author"], "tester")
        self.assertEqual(Path(doc["path"]).read_bytes(), before)
        self.assertEqual(self.file.read_text(), "updated results")

    def test_supersede_chain(self):
        doc = self.cmd("capture", *self.scope, "fact", "case", "test", "--source", "main:data.txt")
        key = doc["meta"]["id"]
        old = self.cmd("evidence", "list", *self.scope)["evidence"][0]["id"]
        for value in ("updated", "newer version"):
            self.file.write_text(value)
            self.cmd("review", *self.scope, "--refresh")
            new = self.cmd("evidence", "add", *self.scope, key, "main:data.txt", *BY)["id"]
            self.cmd("evidence", "supersede", *self.scope, old, new, *BY)
            self.cmd("evidence", "supersede", *self.scope, new, old, *BY, rc=2)
            self.assertEqual(self.cmd("status", *self.scope)["evidence"], 1)
            self.assertEqual(self.cmd("review", *self.scope)["required"], 0)
            old = new
        self.bind()
        rows = self.cmd("evidence", "list", *self.scope, "--note", key, "--history")["evidence"]
        self.assertEqual(len(rows), 3)
        self.assertEqual({r["decision"]["replacement"] for r in rows if r["lifecycle"] == "superseded"},
                         {r["id"] for r in rows if not r["id"].startswith("embedded-")})

    def test_invalid_replacement(self):
        old = self.bind()["id"]
        other = self.cmd("evidence", "add", *self.scope, self.note("other"), "main:other", *BY)["id"]
        stale = self.bind()["id"]
        self.file.write_text("modified results")
        for target in (old, other, stale, "unknown"):
            self.cmd("evidence", "supersede", *self.scope, old, target, *BY, rc=2)
        self.assertEqual(len(self.cmd("evidence", "list", *self.scope)["evidence"]), 3)
        self.cmd("evidence", "retract", *self.scope, old, *BY)
        self.cmd("retract", *self.scope, old, *BY, rc=2)

    def test_embedded_reorder_and_snapshot(self):
        doc = self.cmd("capture", *self.scope, "fact", "case", "test",
                       "--source", "main:data.txt", "--source", "main:other")
        path = Path(doc["path"])
        old = self.cmd("evidence", "list", *self.scope)["evidence"][0]
        self.cmd("evidence", "retract", *self.scope, old["id"], *BY)
        meta = doc["meta"]
        meta["sources"].reverse()
        path.write_text("---\n" + json.dumps(meta) + "\n---\ntest\n")
        row, = self.cmd("evidence", "list", *self.scope)["evidence"]
        self.assertEqual(row["source"]["path"], "other")
        self.assertTrue(self.cmd("status", *self.scope)["ok"])
        meta["sources"].pop()
        path.write_text("---\n" + json.dumps(meta) + "\n---\ntest\n")
        history = self.cmd("evidence", "list", *self.scope, "--history")["evidence"]
        self.assertEqual(history[-1]["source"], old["source"])
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["orphan_records"], 1)

    def test_replacement_and_history_guards(self):
        old = self.bind()["id"]
        expired = self.cmd("evidence", "add", *self.scope, self.key, "main:other", *BY,
                           "--valid-until", "2020-01-01T00:00:00Z")["id"]
        self.cmd("evidence", "supersede", *self.scope, old, expired, *BY, rc=2)
        new = self.bind()["id"]
        self.cmd("evidence", "supersede", *self.scope, old, new, "--author", " ", "--reason", "x", rc=2)
        self.cmd("evidence", "supersede", *self.scope, old, new, *BY)
        (self.vault / ".docos/governance" / (new + ".json")).unlink()
        report = self.cmd("status", *self.scope, rc=1)
        self.assertEqual(report["orphans"][0]["field"], "replacement")

    def test_strict_relation_and_doctor(self):
        self.cmd("relate", *self.scope, self.key, "supports", self.note("B"), *BY)
        self.path.write_bytes(self.original + b"updated")
        for op in [("status",), ("doctor", "--governance")]:
            report = self.cmd(*op, *self.scope)
            self.assertTrue(report["ok"])
            self.assertTrue(report["attention_required"])
            self.assertEqual(report["integrity"], "healthy")
            self.assertEqual(report["review_required"], 1)
            strict = self.cmd(*op, *self.scope, "--strict", rc=1)
            self.assertFalse(strict["ok"])
            self.assertEqual(strict["attention_reasons"], ["review_required"])
        self.cmd("doctor", *self.scope, "--strict", rc=2)

    def test_strict_conflict_and_pending(self):
        draft = self.propose("draft")
        self.assertFalse(self.cmd("status", *self.scope, "--strict")["attention_required"])
        self.path.write_bytes(self.original + b"changed")
        self.assertTrue(self.cmd("status", *self.scope)["ok"])
        result = self.cmd("status", *self.scope, "--strict", rc=1)
        self.assertEqual(result["attention_reasons"], ["proposal_conflict"])
        self.cmd("proposals", "reject", *self.scope, draft["id"], *BY)
        self.assertTrue(self.cmd("status", *self.scope, "--strict")["ok"])

    def test_strict_stale_proposal(self):
        self.propose("draft", "--source", "main:data.txt")
        self.file.write_text("different size")
        self.cmd("refresh", "P")
        self.assertTrue(self.cmd("status", *self.scope)["ok"])
        result = self.cmd("status", *self.scope, "--strict", rc=1)
        self.assertEqual(result["attention_reasons"], ["stale_proposals"])

    def test_metadata_only_and_health(self):
        self.bind()
        stat = self.file.stat()
        self.file.write_text("changed")
        os.utime(self.file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        row = self.cmd("evidence", "list", *self.scope, "--refresh")["evidence"][0]
        self.assertEqual(row["status"], "current")
        for item in [row, self.cmd("status", *self.scope)]:
            self.assertEqual(item["verification_basis"], "metadata")
            self.assertFalse(item["content_verified"])
        self.file.unlink()
        self.cmd("review", *self.scope, "--refresh")
        report = self.cmd("status", *self.scope, rc=1)
        self.assertEqual(report["integrity"], "healthy")
        self.assertIn("unhealthy_evidence", report["attention_reasons"])

    def diff(self, draft):
        return self.cmd("proposals", "diff", *self.scope, draft["id"])

    def approve(self, draft, token, rc=0):
        return self.cmd("proposals", "approve", *self.scope, draft["id"],
                        "--token", token, *BY, rc=rc)

    def test_approval_is_not_application(self):
        self.bind()
        draft = self.propose("revision text", "--source", "main:data.txt")
        diff = self.diff(draft)
        self.assertIn("-正式记录", diff["diff"])
        self.assertIn("+revision text", diff["diff"])
        approved = self.approve(draft, diff["token"])
        self.assertEqual(approved["type"], "approval")
        self.assertEqual(approved["snapshot"]["base_revision"], self.doc["revision"])
        self.assertEqual(len(approved["snapshot"]["evidence"]), 1)
        self.assertEqual(self.cmd("proposals", "show", *self.scope, draft["id"])["status"], "approved")
        self.assertEqual(self.cmd("status", *self.scope)["pending_groups"], 0)
        self.assertEqual(self.cmd("search", "revision text", *self.scope)["matches"], 0)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.approve(draft, diff["token"], rc=2)
        self.cmd("proposals", "reject", *self.scope, draft["id"], *BY, rc=2)
        self.assertEqual(self.cmd("decisions", "list", *self.scope)["decisions"], [approved])

    def test_approval_stale(self):
        draft = self.propose("new", "--source", "main:data.txt")
        token = self.diff(draft)["token"]
        self.approve(draft, "other", rc=2)
        self.file.write_text("changed results")
        self.approve(draft, token, rc=2)
        self.assertIsNone(self.diff(draft)["token"])
        self.path.write_bytes(self.original + b"external edit")
        diff = self.diff(draft)
        self.assertEqual(diff["status"], "conflict")
        self.assertNotIn("external edit", diff["diff"])
        self.assertEqual(self.cmd("decisions", "list", *self.scope)["decisions"], [])

    def test_approval_changed_evidence_set(self):
        draft = self.propose("new")
        token = self.diff(draft)["token"]
        self.bind()
        self.approve(draft, token, rc=2)
        self.assertNotEqual(self.diff(draft)["token"], token)
        self.file.unlink()
        self.approve(draft, self.diff(draft)["token"], rc=2)

    def test_approval_same_baseline(self):
        a, b = self.propose("variant1"), self.propose("variant2")
        token = self.diff(b)["token"]
        self.approve(a, self.diff(a)["token"])
        self.approve(b, token, rc=2)
        self.assertEqual(self.diff(b)["status"], "conflict")
        self.cmd("proposals", "reject", *self.scope, b["id"], *BY)
        status = self.cmd("status", *self.scope, "--strict")
        self.assertEqual(status["proposals"]["approved"], 1)
        self.assertEqual(status["backlog"]["open"], 0)
        self.assertEqual(status["backlog"]["net_change_7d"], 0)

    def test_explicit_batch_review(self):
        self.bind()
        second = self.note("second")
        self.cmd("evidence", "add", *self.scope, second, "main:data.txt", *BY)
        self.file.write_text("updated data")
        r = self.cmd("review", *self.scope, "--refresh", "--summary")
        self.assertEqual(r["summary"]["resolvable"], 2)
        a, b = r["items"]
        args = ["reviewed", *self.scope, a["note"], a["token"], *BY, "--also", b["note"]]
        self.cmd(*args, "wrong", rc=2)
        self.assertEqual(self.cmd("review", *self.scope)["required"], 2)
        self.cmd(*args, b["token"])
        history = self.cmd("review", *self.scope, "--history")
        self.assertEqual(history["required"], 0)
        self.assertEqual(len(history["history"][0]["items"]), 2)
        self.assertEqual(self.cmd("status", *self.scope, rc=1)["unhealthy_evidence"], 2)

    def test_relation_review_blocks_approval(self):
        upstream = self.note("upstream")
        self.cmd("relate", *self.scope, upstream, "supports", self.key, *BY)
        draft = self.propose("new")
        token = self.diff(draft)["token"]
        path = next((self.vault / "DocOSNotes").rglob(upstream + ".md"))
        path.write_bytes(path.read_bytes() + b"edit")
        self.assertIn("review_required", self.diff(draft)["blockers"])
        self.approve(draft, token, rc=2)

    def test_concurrent_approval(self):
        from concurrent.futures import ThreadPoolExecutor
        draft = self.propose("new")
        token = self.diff(draft)["token"]
        def attempt(_):
            return subprocess.run([sys.executable, CLI, "proposals", "approve", *self.scope,
                                   draft["id"], "--token", token, *BY], cwd=self.base, env=self.env,
                                  capture_output=True, timeout=25).returncode
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, range(2))), [0, 2])
        self.assertEqual(self.cmd("decisions", "list", *self.scope)["total"], 1)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_legacy_diff_backlog(self):
        from hashlib import sha256
        draft = self.propose("legacy")
        path = self.vault / ".docos/governance" / (draft["id"] + ".json")
        draft.pop("base_value")
        draft["created"] = "2000-01-01T00:00:00+00:00"
        draft["checksum"] = sha256(json.dumps(draft, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        path.write_text(json.dumps(draft))
        self.assertIn("-正式记录", self.diff(draft)["diff"])
        self.assertEqual(self.cmd("status", *self.scope)["backlog"]["overdue_7d"], 1)
        self.path.write_bytes(self.original + b"edit")
        self.assertIsNone(self.diff(draft)["diff"])
        self.cmd("proposals", "reject", *self.scope, draft["id"], *BY)
        self.assertEqual(self.cmd("status", *self.scope)["backlog"]["net_change_7d"], -1)

    def test_approval_offline_and_tamper(self):
        draft = self.propose("new", "--source", "main:data.txt")
        token = self.diff(draft)["token"]
        self.src.rename(self.base / "lost")
        self.approve(draft, token, rc=2)
        (self.base / "lost").rename(self.src)
        self.cmd("refresh", "P")
        self.approve(draft, token)
        path = self.vault / ".docos/governance" / (draft["id"] + ".json")
        path.write_text("{")
        report = self.cmd("status", *self.scope, rc=1)
        self.assertTrue(report["incomplete"])
        self.assertEqual(report["orphan_records"], 1)

    def show(self, draft):
        return self.cmd("proposals", "show", *self.scope, draft["id"])

    def test_decision_retracted_then_superseded(self):
        old = self.bind()
        p = self.propose("first")
        decision = self.approve(p, self.diff(p)["token"])
        self.assertEqual(self.show(p)["validity"], "current")
        self.cmd("evidence", "retract", *self.scope, old["id"], *BY)
        self.assertEqual(self.show(p)["validity"], "invalidated")
        self.assertTrue(self.show(p)["review_required"])
        self.assertEqual(self.cmd("status", *self.scope, "--strict", rc=1)["approvals"]["invalidated"], 1)
        self.bind()
        q = self.propose("second")
        self.assertEqual(self.diff(q)["status"], "conflict")
        args = [*self.scope, q["id"], "--supersede", decision["id"]]
        token = self.cmd("proposals", "diff", *args)["token"]
        self.cmd("proposals", "approve", *args, "--token", token, *BY)
        self.assertEqual(self.show(p)["lifecycle"], "superseded")
        self.assertFalse(self.show(p)["review_required"])
        self.assertEqual(self.cmd("status", *self.scope, "--strict")["approvals"]["current"], 1)
        self.assertEqual(self.show(p)["decision"], decision)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_decision_baseline_and_archive(self):
        p = self.propose("a")
        d = self.approve(p, self.diff(p)["token"])
        self.path.write_bytes(self.original + b" edit")
        self.assertEqual(self.show(p)["validity"], "stale")
        self.assertIn("stale_approval", self.cmd("status", *self.scope, "--strict", rc=1)["attention_reasons"])
        self.cmd("decisions", "archive", *self.scope, d["id"], *BY)
        self.assertEqual(self.show(p)["lifecycle"], "archived")
        self.assertEqual(self.cmd("status", *self.scope, "--strict")["approvals"]["archived"], 1)
        self.cmd("decisions", "archive", *self.scope, d["id"], *BY, rc=2)

    def test_transitive_approval(self):
        a, b = self.note("a"), self.note("b")
        for x, y in [(a, b), (b, self.key)]:
            self.cmd("relate", *self.scope, x, "supports", y, *BY)
        p = self.propose("new")
        first = self.diff(p)["token"]
        path = next((self.vault / "DocOSNotes").rglob(a + ".md"))
        path.write_bytes(path.read_bytes() + b" edit")
        self.approve(p, first, rc=2)
        self.assertIn("upstream_review_required", self.diff(p)["blockers"])
        entry, = self.cmd("review", *self.scope)["items"]
        self.assertEqual(entry["note"], b)
        self.cmd("reviewed", *self.scope, b, entry["token"], *BY)
        self.approve(p, first, rc=2)
        self.approve(p, self.diff(p)["token"])
        path.write_bytes(path.read_bytes() + b" again")
        self.assertEqual(self.show(p)["validity"], "stale")

    def test_decision_offline_recovery_and_replacement(self):
        old = self.bind()
        p = self.propose("first")
        self.approve(p, self.diff(p)["token"])
        self.src.rename(self.base / "offline")
        self.cmd("refresh", "P", rc=1)
        self.assertEqual(self.show(p)["validity"], "unknown")
        (self.base / "offline").rename(self.src)
        self.cmd("refresh", "P")
        self.assertEqual(self.show(p)["validity"], "current")
        new = self.bind()
        self.cmd("evidence", "supersede", *self.scope, old["id"], new["id"], *BY)
        self.assertEqual(self.show(p)["validity"], "invalidated")

    def test_decision_cycle_and_nonpropagating_edges(self):
        a, b = self.note("a"), self.note("b")
        for x, kind, y in [(a, "supports", self.key), (self.key, "supports", a),
                           (b, "references", a), (b, "responds_to", self.key)]:
            self.cmd("relate", *self.scope, x, kind, y, *BY)
        p = self.propose("test")
        token = self.diff(p)["token"]
        path = next((self.vault / "DocOSNotes").rglob(b + ".md"))
        path.write_bytes(path.read_bytes() + b" update")
        self.approve(p, token)
        self.assertEqual(self.show(p)["validity"], "current")

    def test_decision_concurrent_supersede(self):
        from concurrent.futures import ThreadPoolExecutor
        p = self.propose("first")
        old = self.approve(p, self.diff(p)["token"])["id"]
        wrong = self.propose("another field", "--field", "title")
        self.cmd("proposals", "diff", *self.scope, wrong["id"], "--supersede", old, rc=2)
        self.cmd("proposals", "reject", *self.scope, wrong["id"], *BY)
        args = []
        for draft in [self.propose("v2"), self.propose("v3")]:
            scope = [*self.scope, draft["id"], "--supersede", old]
            token = self.cmd("proposals", "diff", *scope)["token"]
            args.append([sys.executable, CLI, "proposals", "approve", *scope, "--token", token, *BY])
        def attempt(argv):
            return subprocess.run(argv, cwd=self.base, env=self.env, capture_output=True, timeout=25).returncode
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, args)), [0, 2])
        result = self.cmd("status", *self.scope)
        self.assertEqual(result["approvals"]["superseded"], 1)
        self.assertEqual(result["approvals"]["current"], 1)
        self.assertEqual(result["proposals"]["conflict"], 1)

    def test_batch_final_recheck(self):
        self.bind()
        other = self.note("second")
        self.cmd("evidence", "add", *self.scope, other, "main:data.txt", *BY)
        self.file.write_text("updated data")
        a, b = self.cmd("review", *self.scope, "--refresh")["items"]
        # Simulate a non-cooperating editor during the second external scan.
        code = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv.pop(1))
path = Path(sys.argv.pop(1))
import docos, docos_external
sync = docos_external.sync
calls = []
def during_scan(*args, **kwargs):
    calls.append(1)
    if len(calls) == 2:
        path.write_bytes(path.read_bytes() + b'external')
    return sync(*args, **kwargs)
docos_external.sync = during_scan
try:
    docos.main()
except ValueError as exc:
    assert 'notes changed during batch' in str(exc), str(exc)
else:
    raise AssertionError('batch not stopped')
"""
        subprocess.run([sys.executable, "-B", "-c", code, CLI.parent, self.path, "reviewed",
                        *self.scope, a["note"], a["token"], "--also", b["note"], b["token"], *BY],
                       env=self.env, cwd=self.base, check=True, timeout=25)
        self.assertEqual(self.cmd("review", *self.scope, "--history")["history"], [])
        self.assertEqual(self.path.read_bytes(), self.original + b"external")

    def test_legacy_reapproval_and_explicit_token(self):
        from hashlib import sha256
        def checksum(record):
            return sha256(json.dumps(record, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        p = self.propose("old")
        d = self.approve(p, self.diff(p)["token"])
        path = self.vault / ".docos/governance" / (d["id"] + ".json")
        d["snapshot"].pop("dependency_fingerprint")
        d["snapshot"].pop("supersedes")
        d["token"] = checksum(d["snapshot"])
        d["checksum"] = checksum(d)
        path.write_text(json.dumps(d))
        original = path.read_bytes()
        self.assertEqual(self.show(p)["validity"], "legacy_unverified")
        self.assertEqual(self.cmd("status", *self.scope, "--strict", rc=1)["approvals"]["legacy_unverified"], 1)
        draft = self.propose("rechecked")
        args = [*self.scope, draft["id"], "--supersede", d["id"]]
        token = self.cmd("proposals", "diff", *args)["token"]
        self.approve(draft, token, rc=2)
        self.cmd("proposals", "approve", *args, "--token", token, *BY)
        self.assertEqual(self.cmd("status", *self.scope, "--strict")["approvals"]["superseded"], 1)
        self.assertEqual(path.read_bytes(), original)
