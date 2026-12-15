import json
import subprocess
import sys
import unittest
import test_governance as fixtures


class Context(unittest.TestCase):
    setUp = fixtures.Governance.setUp
    cmd = fixtures.Governance.cmd

    def view(self, *args, rc=0):
        return self.cmd("context-build", *self.scope, *args, rc=rc)

    def capture(self, kind, title, body="note"):
        return self.cmd("capture", *self.scope, kind, title, body)["meta"]["id"]

    def test_reminders_and_one_hop(self):
        intent = self.capture("intention", "goal")
        constraint = self.capture("constraint", "local only")
        adjacent = self.capture("fact", "earlier")
        far = self.capture("action", "later")
        for left, right in [(adjacent, self.key), (adjacent, far)]:
            self.cmd("relate", *self.scope, left, "supports", right, *fixtures.BY)
        self.assertEqual(len(self.cmd("context", *self.scope, "结论")["results"]), 1)
        result = self.view("结论")
        self.assertEqual(result, self.view("结论"))
        rows = {n["id"]: n for n in result["notes"]}
        self.assertEqual(set(rows), {intent, constraint, adjacent, self.key})
        self.assertEqual(rows[adjacent]["relations"][0]["target"], self.key)
        short = self.view("结论", "--limit", "1")
        self.assertEqual(short["notes"][0]["id"], self.key)
        self.assertEqual(short["projects"]["P"]["reminders_omitted"], 2)
        self.assertTrue(short["incomplete"])
        self.assertEqual({n["id"] for n in self.view("absent")["notes"]}, {intent, constraint})

    def test_health_and_retraction(self):
        e = self.cmd("evidence", "add", *self.scope, self.key, "main:data.txt", *fixtures.BY)
        self.file.write_text("updated file")
        self.assertFalse(self.view()["attention_required"])
        self.cmd("review", *self.scope, "--refresh")
        result = self.view()
        self.assertTrue(result["attention_required"])
        self.assertTrue(result["notes"][0]["review_required"])
        self.assertIn("stale", result["notes"][0]["evidence"][0]["issues"])
        self.cmd("retract", *self.scope, e["id"], *fixtures.BY)
        self.assertEqual(self.view()["notes"][0]["evidence"], [])

    def test_budget_and_unicode(self):
        self.capture("constraint", "long", "重要" * 800 + "不可省略")
        p = subprocess.run([sys.executable, fixtures.CLI, "context-build", *self.scope,
                            "--budget", "1800"], cwd=self.base, env=self.env, capture_output=True, check=True)
        self.assertLessEqual(len(p.stdout), 1800)
        result = json.loads(p.stdout)
        self.assertEqual(result["projects"]["P"]["reminders_omitted"], 1)
        self.assertEqual([n["body"] for n in result["notes"]], [self.doc["body"]])
        self.view("--budget", "20", rc=2)
        self.view("--limit", "0", rc=2)

    def test_workspace_and_roots(self):
        for label in ("second", "third"):
            folder = self.base / label
            folder.mkdir()
            (folder / "example").write_text("private body")
        self.cmd("root", "add", "P", self.base / "second", "--as", "extra")
        self.cmd("index", "P")
        self.cmd("attach", self.base / "third", "--name", "Q")
        self.cmd("index", "Q")
        self.cmd("workspace", "create", "pair", "P", "Q")
        args = ("context-build", "--workspace", "pair", "--limit", "3")
        r = self.cmd(*args)
        self.assertEqual([(f["project"], f["root"]) for f in r["files"]],
                         [("P", "extra"), ("Q", "main"), ("P", "main")])
        self.assertNotIn("private body", json.dumps(r))
        self.cmd("workspace", "remove", "pair", "P")
        self.assertEqual(list(self.cmd(*args)["projects"]), ["Q"])
        self.cmd("workspace", "close", "pair")
        self.cmd(*args, rc=2)

    def test_corrupt_governance(self):
        folder = self.vault / ".docos/governance"
        folder.mkdir(exist_ok=True)
        (folder / "invalid.json").write_text("{}")
        r = self.view(rc=1)
        self.assertTrue(r["incomplete"])
        self.assertEqual(r["notes"], [])

    def test_embedded_links_and_archive(self):
        self.cmd("init", "local")
        one = self.cmd("capture", "local", "fact", "A", "first")
        key = one["meta"]["id"]
        self.cmd("capture", "local", "action", "B", "second", "--link", key)
        args = ("context-build", "--path", "local", "second")
        self.assertEqual(len(self.cmd(*args)["notes"]), 2)
        self.cmd("archive", "local", key, one["revision"])
        self.assertEqual(len(self.cmd(*args)["notes"]), 1)

    def test_decision_and_retracted_relation(self):
        draft = fixtures.Governance.propose(self, "not applied")
        diff = fixtures.Governance.diff(self, draft)
        approval = fixtures.Governance.approve(self, draft, diff["token"])
        r = self.view("结论")
        self.assertNotIn("not applied", str(r))
        self.assertEqual(r["notes"][0]["approvals"][0]["validity"], "current")
        self.assertEqual(r["notes"][0]["approvals"][0]["id"], approval["id"])
        prior = self.capture("fact", "prior")
        link = self.cmd("relate", *self.scope, prior, "contradicts", self.key, *fixtures.BY)
        self.assertEqual(len(self.view("结论")["notes"]), 2)
        self.cmd("retract", *self.scope, link["id"], *fixtures.BY)
        self.assertEqual(len(self.view("结论")["notes"]), 1)
        self.path.write_bytes(self.original + b"change")
        changed = next(n for n in self.view()["notes"] if n["id"] == self.key)
        self.assertNotEqual(changed["approvals"][0]["validity"], "current")

    def test_unindexed_and_offline(self):
        folder = self.base / "new"
        folder.mkdir()
        self.cmd("root", "add", "P", folder, "--as", "more")
        self.assertTrue(self.view()["incomplete"])
        self.src.rename(self.base / "moved")
        self.cmd("refresh", "P", rc=1)
        r = self.view()
        self.assertEqual(r["projects"]["P"]["roots"]["main"]["state"], "unavailable")
        self.assertTrue(r["attention_required"])
        self.assertEqual(r["files"], [])
        self.assertEqual(r["projects"]["P"]["roots"]["main"]["omitted_by"],
                         dict(budget=0, limit=0, unavailable=2))

    def test_large_direct_hit_can_be_recovered(self):
        body = "示例🙂" * 1600
        key = self.capture("action", "large", body)
        self.capture("constraint", "reminder")
        r = self.view("large")
        self.assertTrue(r["incomplete"] and r["attention_required"])
        self.assertEqual([n["type"] for n in r["notes"]], ["constraint"])
        self.assertEqual(r["deferred"], [dict(project="P", id=key, title="large",
                                             body_bytes=len((body + "\n").encode()), reason="budget")])
        self.assertEqual(r["projects"]["P"]["direct_omitted"], 1)
        self.assertNotIn("示例", str(r))
        full = self.view("--note-id", key, "--budget", "24000")
        self.assertEqual(full["notes"][0]["body"], body + "\n")
        self.assertEqual(full["deferred"], [])
        self.assertFalse(full["incomplete"])
        self.view("large", "--note-id", key, rc=2)
        self.view("--note-id", "0" * 32, rc=2)
        self.view("--note-id", "invalid", rc=2)

    def test_budget_then_limit(self):
        self.capture("action", "match match", "A" * 15000)
        self.capture("fact", "match")
        self.capture("judgment", "match")
        r = self.view("match", "--limit", "1")
        p = r["projects"]["P"]
        self.assertEqual(p["omitted_by"], dict(budget=1, limit=1, unavailable=0))
        self.assertEqual(p["direct_omitted"], 2)
        self.assertEqual(p["omitted"], sum(p["omitted_by"].values()))
        self.assertEqual(len(r["deferred"]), 1)
        self.assertEqual(len(r["notes"]), 1)
        self.assertEqual(r, self.view("match", "--limit", "1"))
        limit = self.view("--limit", "1")["projects"]["P"]["roots"]["main"]
        self.assertEqual(limit["omitted_by"], dict(budget=0, limit=1, unavailable=0))

    def test_long_title_compact_fallback(self):
        key = self.capture("action", "special" + "x" * 3000)
        r = self.view("special", "--budget", "1800")
        self.assertEqual(r["deferred"][0]["id"], key)
        self.assertNotIn("title", r["deferred"][0])
        self.assertLessEqual(len(json.dumps(r, ensure_ascii=False).encode()) + 1, 1800)

    def test_note_id_respects_workspace(self):
        self.cmd("init", "other")
        self.cmd("register", "Q", "other")
        self.cmd("workspace", "create", "pair", "P", "Q")
        args = ("context-build", "--workspace", "pair", "--note-id", self.key)
        self.assertEqual(self.cmd(*args)["notes"][0]["id"], self.key)
        self.cmd("workspace", "remove", "pair", "P")
        self.cmd(*args, rc=2)

    def test_tiny_budget_never_silently_drops_only_hit(self):
        self.capture("action", "oversized", "X" * 15000)
        r = self.view("oversized")
        r["deferred"] = []
        header = len(json.dumps(r, ensure_ascii=False).encode()) + 1
        issue = self.view("oversized", "--budget", str(header + 32), rc=2)
        self.assertIn("reference", issue["error"])

    def test_workspace_direct_hits_before_reminders(self):
        self.capture("constraint", "local policy")
        self.cmd("init", "other")
        self.cmd("register", "Q", "other")
        self.cmd("workspace", "create", "pair", "P", "Q")
        target = self.cmd("capture", "other", "action", "export", "now")["meta"]["id"]
        args = ("context-build", "--workspace", "pair")
        for query in [("export",), ("--note-id", target)]:
            r = self.cmd(*args, *query, "--limit", "1")
            self.assertEqual([n["id"] for n in r["notes"]], [target])
            self.assertEqual(r["projects"]["Q"]["direct_omitted"], 0)
            self.assertEqual(r["projects"]["P"]["reminders_omitted"], 1)
        self.capture("fact", "export one")
        self.capture("fact", "export two")
        r = self.cmd(*args, "export", "--limit", "3")
        self.assertEqual([n["project"] for n in r["notes"]], ["P", "Q", "P"])
        self.assertTrue(all("match" in n["reasons"] for n in r["notes"]))

    def test_overruled_judgment_is_history_not_instruction(self):
        old = self.capture("judgment", "legacy", "Always choose A")
        new = self.capture("judgment", "revision", "Use B under changed conditions")
        objection = self.capture("fact", "exception", "A failed the new check")
        self.capture("constraint", "unrelated policy")
        self.capture("intention", "initial goal")
        for left, kind in [(new, "supersedes"), (objection, "contradicts")]:
            self.cmd("relate", *self.scope, left, kind, old, *fixtures.BY)
        r = self.view("legacy", "--limit", "3")
        self.assertTrue(r["attention_required"])
        self.assertEqual(r["notes"][0]["type"], "judgment")
        self.assertNotIn("project_reminder", r["notes"][0]["reasons"])
        self.assertEqual(r["projects"]["P"]["relation_alerts"],
                         {kind: dict(total=1, omitted=1) for kind in ("contradicts", "supersedes")})
        self.assertEqual([(x["kind"], x["note"], x["target"]) for x in r["relation_hints"]],
                         [("contradicts", objection, old), ("supersedes", new, old)])
        detail = self.view("--note-id", new)
        self.assertEqual(detail["notes"][0]["id"], new)
        self.assertEqual(detail["projects"]["P"]["relation_alerts"],
                         {"supersedes": dict(total=1, omitted=0)})
        self.assertEqual(detail["relation_hints"], [])
        self.assertNotIn(old, [n["id"] for n in self.view("unrelated")["notes"]])
        self.assertEqual(self.view("legacy", "--limit", "3"), r)

    def test_direction_deduplication_and_retraction(self):
        new = self.capture("judgment", "option new")
        old = self.capture("judgment", "option old")
        link = self.cmd("relate", *self.scope, new, "supersedes", old, *fixtures.BY)
        for keyword in ("option", "new", "old"):
            r = self.view(keyword, "--limit", "1")
            self.assertEqual(r["projects"]["P"]["relation_alerts"],
                             {"supersedes": dict(total=1, omitted=1)})
            self.assertEqual(r["relation_hints"], [dict(project="P", kind="supersedes", note=new, target=old)])
        self.assertEqual(self.view()["projects"]["P"]["relation_alerts"]["supersedes"]["omitted"], 0)
        self.cmd("retract", *self.scope, link["id"], *fixtures.BY)
        self.assertEqual(self.view("option")["projects"]["P"]["relation_alerts"], {})
        self.assertEqual(self.view()["relation_hints"], [])

    def test_counterevidence_oversized_or_archived(self):
        large = self.cmd("capture", *self.scope, "fact", "exception", "X" * 16000)
        key = large["meta"]["id"]
        self.cmd("relate", *self.scope, key, "contradicts", self.key, *fixtures.BY)
        r = self.view("结论")
        info = r["projects"]["P"]
        self.assertEqual(info["relation_alerts"]["contradicts"]["omitted"], 1)
        self.assertEqual(info["omitted_by"]["budget"], 1)
        self.assertEqual(r["relation_hints"][0]["note"], key)
        self.assertTrue(r["attention_required"])
        # Leave space for the summary but not even one navigation hint.
        r.update(notes=[], relation_hints=[])
        budget = len(json.dumps(r, ensure_ascii=False).encode()) + 32
        tight = self.view("--budget", str(budget))
        self.assertEqual(tight["relation_hints"], [])
        self.assertEqual(tight["projects"]["P"]["relation_alerts"]["contradicts"]["omitted"], 1)
        self.assertLessEqual(len(json.dumps(tight, ensure_ascii=False).encode()) + 1, budget)
        self.cmd("archive", *self.scope, key, large["revision"])
        self.assertEqual(self.view("结论")["projects"]["P"]["relation_alerts"], {})

    def test_no_binding_vs_final_withdrawal(self):
        initial = self.view()["notes"][0]
        self.assertEqual(initial["evidence_state"], "unbound")
        self.assertEqual(initial["evidence_history"], {})
        e = fixtures.Governance.bind(self)
        self.cmd("retract", *self.scope, e["id"], *fixtures.BY)
        r = self.view()
        n = r["notes"][0]
        self.assertEqual(n["evidence_state"], "retracted")
        self.assertEqual(n["evidence_history"], dict(retracted=1, superseded=0))
        self.assertEqual(n["evidence"], [])
        self.assertNotIn(e["id"], str(n))
        self.assertTrue(r["attention_required"])
        self.assertEqual(r["projects"]["P"]["retracted_only"], 1)
        self.assertFalse(n["review_required"])
        self.assertFalse(self.cmd("status", *self.scope)["attention_required"])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_replacement_and_partial_retirement(self):
        first = fixtures.Governance.bind(self)["id"]
        second = fixtures.Governance.bind(self)["id"]
        self.cmd("evidence", "supersede", *self.scope, first, second, *fixtures.BY)
        n = self.view()["notes"][0]
        self.assertEqual(n["evidence_history"], dict(retracted=0, superseded=1))
        self.assertEqual(n["evidence_state"], "active")
        self.assertEqual([e["id"] for e in n["evidence"]], [second])
        other = fixtures.Governance.bind(self)["id"]
        self.cmd("evidence", "retract", *self.scope, second, *fixtures.BY)
        r = self.view()
        self.assertFalse(r["attention_required"])
        self.assertEqual(r["notes"][0]["evidence_state"], "active")
        self.assertEqual(r["notes"][0]["evidence_history"], dict(retracted=1, superseded=1))
        self.cmd("retract", *self.scope, other, *fixtures.BY)
        self.assertEqual(self.view()["notes"][0]["evidence_state"], "retracted")
        expired = self.cmd("evidence", "add", *self.scope, self.key, "main:other",
                           "--valid-until", "2000-01-01T00:00:00Z", *fixtures.BY)
        n = self.view()["notes"][0]
        self.assertEqual(n["evidence_state"], "active")
        self.assertEqual(n["evidence"][0]["id"], expired["id"])
        self.assertIn("expired", n["evidence"][0]["issues"])
        self.assertEqual(n["evidence_history"], dict(retracted=2, superseded=1))

    def test_embedded_withdrawal_and_scope(self):
        doc = self.cmd("capture", *self.scope, "fact", "sample", "X" * 15000,
                       "--source", "main:data.txt")
        old = self.cmd("evidence", "list", *self.scope)["evidence"][0]
        self.cmd("retract", *self.scope, old["id"], *fixtures.BY)
        small = self.view("sample")
        self.assertEqual(small["projects"]["P"]["retracted_only"], 1)
        full = self.view("--note-id", doc["meta"]["id"], "--budget", "24000")
        self.assertEqual(full["notes"][0]["evidence_state"], "retracted")
        self.assertEqual(full["notes"][0]["evidence"], [])
        self.assertEqual(self.view("结论")["projects"]["P"]["retracted_only"], 0)
        self.assertFalse(self.view("结论")["attention_required"])

    def test_relation_retirement_is_not_evidence(self):
        key = self.capture("fact", "previous")
        link = self.cmd("relate", *self.scope, key, "references", self.key, *fixtures.BY)
        self.cmd("retract", *self.scope, link["id"], *fixtures.BY)
        self.assertTrue(all(n["evidence_state"] == "unbound" for n in self.view()["notes"]))
