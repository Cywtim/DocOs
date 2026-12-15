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
