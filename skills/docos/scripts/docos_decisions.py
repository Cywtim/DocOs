"""Derived approval state. Original decisions are immutable."""
from collections import defaultdict
from hashlib import sha256


def lifecycle(data):
    retired = {}
    for rec in data.values():
        if rec["type"] == "decision_archive":
            retired[rec["decision"]] = ("archived", rec["id"])
        elif rec["type"] == "approval" and rec["snapshot"].get("supersedes"):
            retired[rec["snapshot"]["supersedes"]] = ("superseded", rec["id"])
    return retired


class Dependencies:
    """Index one observation, then walk incoming edges without recursion."""
    def __init__(self, core, docs, edges, assessment, observation):
        self.core, self.docs = core, docs
        self.claims = observation[2]
        self.pending = assessment["pending"]
        self.incoming = defaultdict(list)
        self.evidence = defaultdict(dict)
        self.cache = {}
        for source, target, edge in edges:
            self.incoming[target].append((source, edge))
        for row in assessment["evidence"]:
            self.evidence[row["note"]][row["id"]] = row

    def upstream(self, note):
        if note in self.cache:
            return self.cache[note]
        seen, stack, links = {note}, [note], []
        while stack:
            dest = stack.pop()
            for src, edge in self.incoming.get(dest, ()):
                links.append((src, dest, edge))
                if src not in seen:
                    seen.add(src)
                    stack.append(src)
        nodes, blocked = [], []
        for key in sorted(seen - {note}):
            rows = self.evidence.get(key, {})
            claim = self.claims.get(key)
            if (key in self.pending or key not in self.docs or not claim or claim[1] is None
                    or any(r["health_issues"] for r in rows.values())):
                blocked.append(key)
            versions = [(k, r["current_generation"], r["current_version"], r["health_issues"])
                        for k, r in sorted(rows.items())]
            nodes.append((key, claim, versions, self.pending.get(key)))
        fingerprint = sha256(self.core.encode([sorted(links), nodes]).encode()).hexdigest()
        self.cache[note] = fingerprint, blocked, sorted(seen)
        return self.cache[note]

    def validate_notes(self, keys):
        for key in keys:
            doc = self.docs[key]
            current = self.core.parse(self.core.Path(doc["path"]))
            self.core.require(current["revision"] == doc["revision"],
                              "note changed during check, refresh and retry: " + key)

    def evaluate(self, record, data, observation, retired):
        snap, note = record["snapshot"], record["note"]
        phase, successor = retired.get(record["id"], ("active", None))
        result = dict(lifecycle=phase, successor=successor, validity=None, reasons=[],
                      review_required=False, verification_basis="metadata", content_verified=False)
        if phase != "active":
            return result
        reasons = result["reasons"]
        invalid, unknown, stale = [], [], []
        if self.docs.get(note, {}).get("revision") != snap["base_revision"]:
            stale.append("baseline_changed")
        if record["proposal"] not in data:
            unknown.append("missing_proposal")
        elif sha256(self.core.encode(data[record["proposal"]]).encode()).hexdigest() != snap["proposal_hash"]:
            invalid.append("proposal_changed")
        if note in self.pending:
            stale.append("review_required")
        rows = self.evidence.get(note, {})
        prior = {r["id"]: r for r in snap["evidence"]}
        removed = prior.keys() - rows.keys()
        if removed:
            changes = {v["record"]: v for v in data.values() if v["type"] == "retraction"}
            for key in removed:
                if key not in changes:
                    invalid.append("evidence_removed")
                elif "replacement" in changes[key]:
                    invalid.append("evidence_superseded")
                else:
                    invalid.append("evidence_retracted")
        if rows.keys() - prior.keys():
            stale.append("evidence_added")
        for key in rows.keys() & prior.keys():
            row = rows[key]
            for flag in row["health_issues"]:
                bucket = (unknown if flag == "unknown" else stale if flag in
                          ("stale", "claim_changed") else invalid)
                bucket.append("evidence_" + flag)
            old = prior[key]
            if (old["source"] != row["source"] or old["generation"] != row["current_generation"]
                    or any(old.get(k) != row.get(k) for k in ("valid_from", "valid_until"))):
                stale.append("evidence_changed")
        for ref in snap["sources"]:
            flag = observation[5](ref)
            if flag == "unknown":
                unknown.append("source_unknown")
            elif flag in ("missing", "detached"):
                invalid.append("source_" + flag)
            elif flag == "stale":
                stale.append("source_stale")
        generations = [observation[3].get((r["alias"], r["path"])) for r in snap["sources"]]
        if generations != snap["source_generations"]:
            stale.append("source_generation_changed")
        fingerprint, blocked, _ = self.upstream(note)
        legacy = "dependency_fingerprint" not in snap
        if blocked:
            stale.append("upstream_review_required")
        if not legacy and fingerprint != snap["dependency_fingerprint"]:
            stale.append("dependency_changed")
        if "<note-history>" in observation[0]:
            unknown.append("note_history_unavailable")
        reasons.extend(sorted(set(invalid + unknown + stale)))
        if legacy:
            reasons.append("missing_dependency_snapshot")
        result["validity"] = ("invalidated" if invalid else "unknown" if unknown else
                              "stale" if stale else "legacy_unverified" if legacy else "current")
        result["review_required"] = bool(reasons)
        if reasons:
            result["next_step"] = ("Restore access and refresh" if unknown else
                                   "Review evidence and dependencies, then supersede or archive explicitly")
        return result
