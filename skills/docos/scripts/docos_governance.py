"""Project-local governance records. No operation here writes a formal note."""
from collections import defaultdict, deque
from datetime import datetime, timezone, timedelta
from difflib import unified_diff
from hashlib import sha256
from uuid import uuid4

import docos_external as external
import docos_decisions as decisions_api
import docos_observations as observations
from types import SimpleNamespace

RELATIONS = ("references", "supports", "contradicts", "derived_from", "depends_on",
             "constrains", "supersedes", "responds_to")
COMMANDS = ("relate", "relations", "impact", "evidence", "review", "reviewed",
            "propose", "proposals", "decisions", "retract", "status")


def arguments(subs):
    def scope(p):
        group = p.add_mutually_exclusive_group(required=True)
        group.add_argument("--project")
        group.add_argument("--path")
        return p

    def actor(p):
        p.add_argument("--author", required=True)
        p.add_argument("--reason", required=True)

    for name in COMMANDS:
        p = subs.add_parser(name)
        if name == "decisions":
            ops = p.add_subparsers(dest="op", required=True)
            archive = scope(ops.add_parser("archive"))
            archive.add_argument("id")
            actor(archive)
            q = scope(ops.add_parser("list"))
            q.add_argument("--note")
            q.add_argument("--proposal")
            q.add_argument("--limit", type=int, default=50)
            continue
        if name in ("proposals", "evidence"):
            ops = p.add_subparsers(dest="op", required=True)
            if name == "proposals":
                q = scope(ops.add_parser("list"))
                q.add_argument("--history", action="store_true")
                q.add_argument("--limit", type=int, default=10)
                for op in ("show", "diff", "approve", "reject"):
                    q = scope(ops.add_parser(op))
                    q.add_argument("id")
                    if op in ("diff", "approve"):
                        q.add_argument("--supersede")
                    if op == "diff":
                        q.add_argument("--refresh", action="store_true")
                    if op == "approve":
                        q.add_argument("--token", required=True)
                        q.set_defaults(refresh=True)
                    if op in ("approve", "reject"):
                        actor(q)
            else:
                q = scope(ops.add_parser("add"))
                q.add_argument("note")
                q.add_argument("source")
                actor(q)
                for arg in ("observed-at", "valid-from", "valid-until"):
                    q.add_argument("--" + arg)
                q = scope(ops.add_parser("list"))
                q.add_argument("--note")
                q.add_argument("--history", action="store_true")
                for op in ("retract", "supersede"):
                    action = scope(ops.add_parser(op))
                    action.add_argument("id")
                    if op == "supersede":
                        action.add_argument("replacement")
                    actor(action)
                q.add_argument("--refresh", action="store_true")
            continue
        scope(p)
        if name in ("impact", "relate", "reviewed", "propose"):
            p.add_argument("note")
        if name in ("relate", "propose", "reviewed", "retract"):
            actor(p)
        if name == "status":
            p.add_argument("--strict", action="store_true", help="fail on governance attention items")
        elif name == "relate":
            p.add_argument("kind", choices=RELATIONS)
            p.add_argument("target")
        elif name == "relations":
            p.add_argument("--history", action="store_true")
        elif name == "retract":
            p.add_argument("id")
        elif name == "propose":
            p.add_argument("draft")
            p.add_argument("--field", default="body")
            p.add_argument("--base-revision", required=True)
            p.add_argument("--source", action="append", default=[])
            p.add_argument("--priority", choices=("high", "normal", "low"), default="normal")
        elif name == "reviewed":
            p.add_argument("token")
            p.add_argument("--also", nargs=2, action="append", metavar=("NOTE", "TOKEN"), default=[])
        elif name == "review":
            p.add_argument("--summary", action="store_true")
            p.add_argument("--history", action="store_true")
            p.add_argument("--limit", type=int, default=10)
            p.add_argument("--refresh", action="store_true")


def digest(core, value):
    return sha256(core.encode(value).encode()).hexdigest()


def timestamp(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timestamp must include UTC offset")
    return dt.astimezone(timezone.utc)


def records(core, folder, project_id):
    data, damaged = {}, []
    if folder.exists():
        for file in sorted(folder.iterdir()):
            if file.suffix != ".json":
                continue
            try:
                obj = core.read(file)
                core.require(obj["project_id"] == project_id and file.stem == obj["id"]
                             and core.ID.fullmatch(file.stem), "wrong governance record")
                checksum = obj.pop("checksum")
                core.require(checksum == digest(core, obj), "changed governance record " + file.stem)
                core.require(obj["type"] in ("evidence", "relation", "proposal", "rejection",
                                             "retraction", "reviewed", "review_batch", "approval", "decision_archive"), "unknown record type")
                if obj["type"] == "approval":
                    core.require(obj["token"] == digest(core, obj["snapshot"])
                                 and obj["snapshot"]["proposal"] == obj["proposal"]
                                 and obj["snapshot"]["note"] == obj["note"]
                                 and obj["snapshot"]["project_id"] == project_id
                                 and not obj["applied"], "invalid approval snapshot")
                if obj["type"] == "decision_archive":
                    core.require(core.ID.fullmatch(obj["decision"]), "invalid archive decision")
                if obj["type"] == "proposal":
                    core.require(obj["draft_hash"] == digest(core, obj["draft"]), "draft hash mismatch")
                    timestamp(obj["created"])
                data[file.stem] = obj
            except (OSError, ValueError, TypeError, KeyError) as exc:
                damaged.append(dict(id=file.stem, error=str(exc)))
    return data, damaged


def endpoints(edge):
    # Direction of impact, not necessarily direction of the written assertion.
    a, b = edge["note"], edge["target"]
    if edge["kind"] in ("derived_from", "depends_on"):
        return [(b, a)]
    if edge["kind"] == "contradicts":
        return [(a, b), (b, a)]
    if edge["kind"] in ("references", "responds_to"):
        return []
    return [(a, b)]


def impact(edges, start):
    graph = defaultdict(set)
    for edge in edges:
        for src, dest in endpoints(edge):
            graph[src].add(dest)
    depth = {start: 0}
    todo = deque([start])
    while todo:
        src = todo.popleft()
        for dest in sorted(graph[src]):
            if dest not in depth:
                depth[dest] = depth[src] + 1
                todo.append(dest)
    return dict(direct=sorted(graph[start]), indirect=[k for k, v in depth.items() if v > 1])


def proposal_key(item):
    return item["note"], item["field"], item["base_revision"]


def field_value(core, doc, field):
    if field == "body":
        return doc["body"]
    value = doc["meta"].get(field)
    return value if isinstance(value, str) else core.encode(value)


def inspect_proposal(core, item, doc, detail, cfg, docs, data, edges, evidence, observation, deps, supersede):
    note, field, revision = proposal_key(item)
    matching = doc is not None and doc["revision"] == revision
    current = field_value(core, doc, field) if doc else None
    base = item.get("base_value", current if matching else None)
    delta = None if base is None else "\n".join(unified_diff(
        base.splitlines(), item["draft"].splitlines(), "baseline/" + field,
        "proposal/" + field, lineterm=""))
    rows = list(deps.evidence.get(note, {}).values())
    blockers = []
    if detail["status"] != "pending":
        blockers.append(detail["status"])
    if not matching or current != base:
        blockers.append("baseline_changed")
    if any(flag not in ("current", "cached") for flag in detail["source_status"]):
        blockers.append("proposal_source_changed_or_unavailable")
    if any(row["health_issues"] for row in rows):
        blockers.append("unhealthy_evidence")
    if note in deps.pending:
        blockers.append("review_required")
    if "<note-history>" in observation[0]:
        blockers.append("unavailable_note_history")
    fingerprint, upstream, _ = deps.upstream(note)
    if upstream:
        blockers.append("upstream_review_required")
    graph = impact(edges, note)
    snapshot = dict(dependency_fingerprint=fingerprint, supersedes=supersede, impact=graph,
                    project_id=cfg["id"], proposal=item["id"], note=note, field=field,
                    base_revision=revision, draft_hash=item["draft_hash"], proposal_hash=digest(core, item),
                    sources=item["sources"],
                    source_generations=[observation[3].get((r["alias"], r["path"])) for r in item["sources"]],
                    evidence=[dict(id=r["id"], source=r["source"],
                        generation=r["current_generation"], validity=r["validity"],
                        valid_from=r.get("valid_from"), valid_until=r.get("valid_until")) for r in rows])
    return dict(diff=delta, baseline=base, current=current, draft=item["draft"],
                snapshot=snapshot, blockers=blockers, upstream_blockers=upstream, impact=graph,
                token=None if blockers else digest(core, snapshot), **detail)


def backlog(drafts, decisions):
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=7)
    opened = []
    previous = 0
    for key, draft in drafts.items():
        created = timestamp(draft["created"])
        decision = decisions.get(key)
        if not decision:
            opened.append(created)
        if created < start and (not decision or timestamp(decision["created"]) >= start):
            previous += 1
    oldest = min(opened, default=None)
    return dict(open=len(opened), overdue_7d=sum(t <= start for t in opened),
                oldest=oldest.isoformat() if oldest else None,
                oldest_wait_seconds=max(0, int((now - oldest).total_seconds())) if oldest else 0,
                net_change_7d=len(opened) - previous)


def proposals(core, a, docs, data, save, alerts, states, context=None):
    drafts = {k: v for k, v in data.items() if v["type"] == "proposal"}
    decisions = {v["proposal"]: v for v in data.values() if v["type"] in ("approval", "rejection")}
    approved = defaultdict(set)
    for key, rec in decisions.items():
        if rec["type"] == "approval" and states[rec["id"]]["lifecycle"] == "active":
            snap = rec["snapshot"]
            approved[snap["note"], snap["field"], snap["base_revision"]].add(rec["id"])
    replace = getattr(a, "supersede", None)
    if replace is not None:
        old = data.get(replace)
        core.require(old and old["type"] == "approval" and
                     states[replace]["lifecycle"] == "active", "expected an active approval ID")
        core.require(a.id in drafts and old["note"] == drafts[a.id]["note"] and
                     old["snapshot"]["field"] == drafts[a.id]["field"],
                     "replacement must target the same note and field")

    def state(v):
        decision = decisions.get(v["id"])
        if decision:
            return "approved" if decision["type"] == "approval" else "rejected"
        if approved.get(proposal_key(v), set()) - {replace}:
            return "conflict"
        return ("pending" if docs.get(v["note"], {}).get("revision") == v["base_revision"]
                else "conflict")

    def details(v):
        flags = alerts.get(v["id"], [])
        status = state(v)
        changed = docs.get(v["note"], {}).get("revision") != v["base_revision"]
        if status == "approved":
            return dict(status=status, source_status=flags, baseline_changed=changed,
                        **states[decisions[v["id"]]["id"]])
        return dict(status=status, source_status=flags, baseline_changed=changed,
                    review_required=status != "rejected" and (changed or status == "conflict" or
                                    any(x not in ("current", "cached") for x in flags)))

    if a.op != "list":
        core.require(a.id in drafts, "unknown proposal, run proposals list --history")
        item = drafts[a.id]
        if a.op in ("reject", "approve"):
            core.require(a.id not in decisions, "already decided, check decisions list")
        if a.op == "reject":
            return save("rejection", proposal=a.id, draft_hash=item["draft_hash"],
                        base_revision=item["base_revision"], field=item["field"])
        if a.op in ("diff", "approve"):
            cfg, edges, evidence, observation, deps = context
            result = inspect_proposal(core, item, docs.get(item["note"]), details(item),
                                      cfg, docs, data, edges, evidence, observation, deps, replace)
            if a.op == "diff":
                return dict(proposal=item, **result)
            core.require(not result["blockers"], "approval blocked: " + ", ".join(result["blockers"])
                         + ". Check proposals diff --refresh and review the current baseline")
            core.require(result["token"] == a.token, "approval changed, rerun proposals diff --refresh")
            # Source refresh may have taken time. Recheck the target immediately before recording.
            deps.validate_notes(deps.upstream(item["note"])[2])
            return save("approval", proposal=a.id, note=item["note"], token=a.token,
                        snapshot=result["snapshot"], applied=False)
        return dict(proposal=item, decision=decisions.get(a.id), **details(item))
    core.require(a.limit >= 0, "negative limit")
    groups = defaultdict(list)
    counts = dict(pending=0, conflict=0, rejected=0, approved=0)
    for v in drafts.values():
        status = state(v)
        counts[status] += 1
        if a.history or status in ("pending", "conflict"):
            groups[v["note"], v["field"]].append(v)
    rows = []
    for (note, field), items in groups.items():
        items.sort(key=lambda v: v["created"])
        rank = min(("high", "normal", "low").index(v["priority"]) for v in items)
        rows.append(dict(note=note, field=field, oldest=items[0]["created"],
                         priority=("high", "normal", "low")[rank],
                         variants=len({v["draft_hash"] for v in items}),
                         items=[dict(id=v["id"], **details(v)) for v in items]))
    rows.sort(key=lambda g: (("high", "normal", "low").index(g["priority"]), g["oldest"]))
    return dict(counts=counts, backlog=backlog(drafts, decisions), group_count=len(rows), groups=rows[:a.limit])


def observations_for(core, a, root, cfg, docs, data, edges, evidence):
    drafts = [p for p in data.values() if p["type"] == "proposal"]
    refs = defaultdict(set)
    for e in evidence:
        ref = e["source"]
        refs[ref["alias"]].add(ref["path"])
    for draft in drafts:
        for ref in draft["sources"]:
            refs[ref["alias"]].add(ref["path"])
    reports, files = {}, {}
    persist = getattr(a, "refresh", False) or a.command == "reviewed"
    if cfg.get("external") and (refs or a.command in ("status", "context-build")):
        mode = "refresh" if persist else "cached"
        selection = (a.query, a.limit, refs) if a.command == "context-build" else ("", 0, refs)
        reports, files = external.sync(core, root, mode, selection=selection)
    generations = observations.versions(core, root, reports, files, refs, persist)
    keys = {e["note"] for e in evidence}
    for edge in edges:
        keys.update((edge["note"], edge["target"]))
    try:
        claims = observations.notes(core, root, docs, keys, persist)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        reports["<note-history>"] = dict(state="unavailable", error=str(exc))
        claims = {key: [None, None, None] for key in keys}

    def check(ref):
        state = external.reference_status(ref, reports, files)
        gen = generations.get((ref["alias"], ref["path"]))
        if state in ("current", "cached") and gen:
            if ref.get("generation") and ref["generation"] != gen:
                return "stale"
        return state

    alerts = {v["id"]: [check(ref) for ref in v["sources"]] for v in drafts}
    return reports, files, claims, generations, alerts, check


def assess(core, a, cfg, docs, data, edges, evidence, observation):
    reports, files, claims, generations, alerts, check = observation
    issues = defaultdict(list)
    evidence_rows = []
    health = dict.fromkeys(("valid", "missing", "unknown", "detached", "stale",
                            "expired", "not_yet_valid", "claim_changed"), 0)
    now = datetime.now(timezone.utc)
    versions = defaultdict(list)
    unknown = {k for k, v in claims.items() if v[1] is None}
    for e in evidence:
        key, ref = e["note"], e["source"]
        status = check(ref)
        gen = generations.get((ref["alias"], ref["path"]))
        baseline = e.get("claim", ref.get("claim"))
        changed = (claims[key][0] != baseline if baseline else
                   e.get("revision") != docs.get(key, {}).get("revision") if "revision" in e else None)
        prior = e.get("claim_version", ref.get("claim_version"))
        if baseline is None and claims[key][1] and claims[key][1] > 1:
            changed = True
        if prior and prior != claims[key]:
            changed = True
        if key not in docs:
            changed = True
            unknown.add(key)
        current = files.get(ref["alias"], {}).get(ref["path"]) if status != "detached" else None
        validity = "in_range"
        if e.get("valid_from") and now < timestamp(e["valid_from"]):
            validity = "not_yet_valid"
        if e.get("valid_until") and now >= timestamp(e["valid_until"]):
            validity = "expired"
        flags = [] if status in ("cached", "current") else [status]
        if validity != "in_range":
            flags.append(validity)
        if key not in docs or claims[key][1] is None:
            if "unknown" not in flags:
                flags.append("unknown")
        elif changed:
            flags.append("claim_changed")
        for flag in flags or ["valid"]:
            health[flag] += 1
        if a.command == "dependencies" or (a.command == "evidence" and (not a.note or key == a.note)):
            evidence_rows.append(dict(e, status=status, validity=validity, current_version=current,
                                      claim_changed=changed, current_generation=gen, health_issues=flags))
        versions[key].append([e["id"], current, gen, validity, "match" if status in ("cached", "current") else status])
        if status == "unknown":
            unknown.add(key)
        if flags:
            issues[key].append(dict(evidence=e["id"], claim_changed=changed, status="match" if status in ("cached", "current")
                                    else status, validity=validity))
    direct = set(issues)
    for edge in edges:
        for src, dest in endpoints(edge):
            revision = claims[src][0] if "claims" in edge else docs.get(src, {}).get("revision")
            baseline = edge.get("claims", edge["revisions"])[src]
            if src not in docs or dest not in docs:
                unknown.add(dest)
            versions[dest].append([edge["id"], src, claims[src]])
            prior = edge.get("claim_versions", {}).get(src)
            if src in direct or revision != baseline or (prior and prior != claims[src]):
                issues[dest].append(dict(upstream=src, relation=edge["id"], revision=revision))
    resolved = {v["token"] for v in data.values() if v["type"] == "reviewed"}
    for batch in data.values():
        if batch["type"] == "review_batch":
            resolved.update(item["token"] for item in batch["items"])
    rows = []
    for key in sorted(issues):
        token = digest(core, [cfg["id"], key, claims[key],
                              versions[key], issues[key],
                              {v["upstream"]: versions[v["upstream"]] for v in issues[key] if "upstream" in v}])
        row = dict(note=key, title=docs.get(key, {}).get("meta", {}).get("title"),
                   reasons=issues[key], token=token, can_resolve=key not in unknown and not any(
                       v.get("upstream") in unknown for v in issues[key]))
        if token not in resolved:
            rows.append(row)
    if a.command == "dependencies":
        return dict(evidence=evidence_rows, health=health, pending={r["note"]: r["token"] for r in rows})
    if a.command == "evidence":
        pending = {row["note"] for row in rows}
        for row in evidence_rows:
            key = row["note"]
            row["review_status"] = ("required" if key in pending else
                                    "reviewed" if key in issues else "not_required")
        return dict(evidence=evidence_rows, note_review_required=a.note in pending, roots={k: v["state"] for k, v in reports.items()})
    return dict(required=len(rows), items=rows, roots={k: v["state"] for k, v in reports.items()})


def evidence_catalog(core, docs, data):
    catalog = {k: v for k, v in data.items() if v["type"] == "evidence"}
    for key, doc in sorted(docs.items()):
        # A positional ID could silently retire a different source after a note edit.
        counts = defaultdict(int)
        for ref in doc["meta"].get("sources", []):
            fingerprint = digest(core, ref)
            ident = "embedded-%s-%s-%d" % (key, fingerprint, counts[fingerprint])
            counts[fingerprint] += 1
            catalog[ident] = dict(id=ident, note=key, source=ref)
    return catalog


def retired_evidence(catalog, removed):
    """Resolve only evidence withdrawals, including edits to embedded sources."""
    for decision in removed.values():
        old = catalog.get(decision["record"], decision.get("snapshot"))
        if old:
            yield old, decision, "superseded" if "replacement" in decision else "retracted"


def retire(core, a, cfg, docs, catalog, removed, save, root):
    old = catalog.get(a.id)
    core.require(old and a.id not in removed,
                 "expected active evidence ID, run evidence list for the current IDs")
    fields = dict(record=a.id, note=old["note"])
    if a.id.startswith("embedded-"):
        fields["snapshot"] = old
    if getattr(a, "replacement", None) is not None:
        new = catalog.get(a.replacement)
        core.require(new and a.replacement not in removed and a.replacement != a.id,
                     "replacement must be a different active evidence ID")
        core.require(new["note"] == old["note"] and new["note"] in docs,
                     "replacement must belong to the same existing note")
        # Recheck the replacement under the project lock before the single atomic decision.
        query = SimpleNamespace(command="evidence", note=new["note"], refresh=True)
        obs = observations_for(core, query, root, cfg, docs, {}, [], [new])
        row = assess(core, query, cfg, docs, {}, [], [new], obs)["evidence"][0]
        core.require(not row["health_issues"], "replacement requires attention: " +
                     ", ".join(row["health_issues"]) + ". Refresh and verify a new binding")
        fields["replacement"] = a.replacement
    return save("retraction", **fields)


def summary(core, cfg, docs, data, edges, evidence, observation, damaged, errors, catalog, strict, states, assessment):
    reports, files, claims, generations, alerts, check = observation
    issues = []
    for k, v in data.items():
        prior = v.get("decision") if v["type"] == "decision_archive" else v.get("snapshot", {}).get("supersedes")
        if prior and data.get(prior, {}).get("type") != "approval":
            issues.append(dict(id=k, missing=prior, field="decision"))
        if v["type"] == "review_batch":
            for item in v["items"]:
                if item["note"] not in docs:
                    issues.append(dict(id=k, missing=item["note"], field="note"))
        if v["type"] == "approval" and v["proposal"] in data:
            if v["snapshot"]["proposal_hash"] != digest(core, data[v["proposal"]]):
                issues.append(dict(id=k, mismatch=v["proposal"], field="proposal_hash"))
        for field in ("note", "target", "record", "proposal", "replacement"):
            if field in ("record", "replacement") and v.get(field) in catalog:
                continue
            if field in v and v[field] not in (docs if field in ("note", "target") else data):
                issues.append(dict(id=k, missing=v[field], field=field))
    queue = proposals(core, SimpleNamespace(op="list", history=False, limit=0),
                      docs, data, None, alerts, states)
    rejected = {v["proposal"] for v in data.values() if v["type"] == "rejection" or
                (v["type"] == "approval" and states[v["id"]]["lifecycle"] != "active")}
    stale = sum(any(s not in ("cached", "current") for s in flags)
                for k, flags in alerts.items() if k not in rejected)
    required = len(assessment["pending"])
    health = assessment["health"]
    unhealthy = len(evidence) - health["valid"]
    offline = [k for k, v in reports.items() if v["state"] in ("unavailable", "unindexed")]
    integrity_ok = not (issues or damaged or errors)
    checks = {"integrity": not integrity_ok, "unavailable_roots": offline,
              "unhealthy_evidence": unhealthy, "review_required": required,
              "proposal_conflict": queue["counts"]["conflict"], "stale_proposals": stale}
    totals = dict(total=len(states), current=0, stale=0, invalidated=0, unknown=0,
                  legacy_unverified=0, superseded=0, archived=0)
    for state in states.values():
        totals[state["validity"] or state["lifecycle"]] += 1
    for flag in ("stale", "invalidated", "unknown", "legacy_unverified"):
        checks[flag + "_approval"] = totals[flag]
    reasons = [name for name, value in checks.items() if value]
    default_ok = integrity_ok and not offline and not unhealthy
    return dict(ok=not reasons if strict else default_ok, project_id=cfg["id"],
                integrity="healthy" if integrity_ok else "impaired", strict=strict, approvals=totals,
                attention_required=bool(reasons), attention_reasons=reasons,
                verification_basis="metadata", content_verified=False,
                detached_evidence=health["detached"], evidence_health=health,
                unhealthy_evidence=unhealthy,
                documents=len(docs), evidence=len(evidence), relations=len(edges),
                proposals=queue["counts"], backlog=queue["backlog"], pending_groups=queue["group_count"],
                stale_proposals=stale, review_required=required,
                orphan_records=len({v["id"] for v in issues}), orphans=issues,
                corrupted_records=len(damaged), unavailable_roots=offline,
                roots={k: {f: r.get(f) for f in ("state", "availability", "last_attempt",
                       "last_success", "error")} for k, r in reports.items()})


def run(core, a):
    if a.project:
        root, cfg = core.member(a.project, core.registry()["projects"][a.project])
    else:
        root, cfg = core.project(a.path)
    if cfg.get("external"):
        core.require(a.project, "use --project for external vaults")
        external.vault(core, a.project)
    folder = core.plain(root / ".docos" / "governance")
    with core.lock(root / ".docos"):
        docs, errors = core.scan(root, cfg)
        data, damaged = records(core, folder, cfg["id"])
        if damaged or errors:
            core.require(not hasattr(a, "author"), "governance incomplete, run doctor --governance")
        result = dispatch(core, a, root, cfg, docs, data, folder, damaged, errors)
        if damaged or errors:
            if "token" in result:
                result["token"] = None
                result["blockers"].append("incomplete_project")
            result.update(ok=False, incomplete=True, damaged=damaged, errors=errors)
        return result


def dispatch(core, a, root, cfg, docs, data, folder, damaged, errors):

    def save(record_type, **fields):
        core.require(not damaged and not errors, "incomplete project, run doctor --governance")
        core.require(a.author.strip() and a.reason.strip(), "empty author or reason")
        if record_type in ("relation", "evidence"):
            keys = fields.get("revisions") or [fields["note"]]
            current = observations.notes(core, root, docs, keys, True)
            if record_type == "relation":
                fields["claim_versions"] = current
            else:
                fields["claim_version"] = current[fields["note"]]
        record = dict(schema=1, id=uuid4().hex, project_id=cfg["id"], type=record_type,
                      created=datetime.now(timezone.utc).isoformat(),
                      author=a.author, reason=a.reason, **fields)
        folder.mkdir(mode=0o700, exist_ok=True)
        core.atomic(folder / (record["id"] + ".json"),
                    dict(record, checksum=digest(core, record)), True)
        return record

    if a.command != "decisions" and getattr(a, "note", None):
        core.require(a.note in docs, "note not in project")
    removed = {v["record"]: v for v in data.values() if v["type"] == "retraction"}
    active = [v for k, v in data.items() if k not in removed]
    edges = [v for v in active if v["type"] == "relation"]
    if a.command == "retract" and data.get(a.id, {}).get("type") == "relation":
        core.require(a.id not in removed, "relation already retracted")
        return save("retraction", record=a.id)
    if a.command == "relate":
        core.require(a.target in docs and a.note != a.target, "invalid target")
        core.require(not any((v["note"], v["kind"], v["target"]) ==
                             (a.note, a.kind, a.target) for v in edges), "duplicate relation")
        return save("relation", note=a.note, target=a.target, kind=a.kind,
                    claims={k: observations.claim(core, docs[k]["meta"], docs[k]["body"])
                            for k in (a.note, a.target)},
                    revisions={k: docs[k]["revision"] for k in (a.note, a.target)})
    if a.command == "relations":
        return dict(relations=[dict(v, retracted=k in removed) for k, v in data.items()
                               if v["type"] == "relation" and (a.history or k not in removed)])
    if a.command == "impact":
        return impact(edges, a.note)
    if a.command == "propose":
        core.require(a.draft.strip() and a.field.strip(), "empty draft or field")
        core.require(a.base_revision == docs[a.note]["revision"], "stale revision")
        core.require(not a.source or cfg.get("external"), "sources require an external project")
        refs = external.references(core, root, a.source) if a.source else []
        return save("proposal", note=a.note, base_revision=a.base_revision, field=a.field,
                    base_value=field_value(core, docs[a.note], a.field),
                    draft=a.draft, draft_hash=digest(core, a.draft), sources=refs, priority=a.priority)
    if a.command == "evidence" and a.op == "add":
        core.require(cfg.get("external"), "indexed sources require an external project")
        for t in (a.observed_at, a.valid_from, a.valid_until):
            if t:
                timestamp(t)
        if a.valid_from and a.valid_until:
            core.require(timestamp(a.valid_from) < timestamp(a.valid_until), "invalid interval")
        ref = external.references(core, root, [a.source])[0]
        return save("evidence", note=a.note, source=ref, observed_at=a.observed_at,
                    valid_from=a.valid_from, valid_until=a.valid_until,
                    claim=observations.claim(core, docs[a.note]["meta"], docs[a.note]["body"]),
                    revision=docs[a.note]["revision"])
    catalog = evidence_catalog(core, docs, data)
    if a.command == "retract" or (a.command == "evidence" and a.op in ("retract", "supersede")):
        return retire(core, a, cfg, docs, catalog, removed, save, root)
    evidence = [v for k, v in catalog.items() if k not in removed]
    observation = observations_for(core, a, root, cfg, docs, data, edges, evidence)
    if a.command in ("proposals", "status", "decisions", "context-build"):
        assessment = assess(core, SimpleNamespace(command="dependencies"), cfg, docs, data,
                            edges, evidence, observation)
        links = ((src, dest, edge["id"]) for edge in edges for src, dest in endpoints(edge))
        deps = decisions_api.Dependencies(core, docs, links, assessment, observation)
        retired = decisions_api.lifecycle(data)
        states = {k: deps.evaluate(v, data, observation, retired)
                  for k, v in data.items() if v["type"] == "approval"}
    if a.command == "decisions":
        if a.op == "archive":
            core.require(a.id in states and states[a.id]["lifecycle"] == "active", "expected active approval")
            return save("decision_archive", decision=a.id)
        core.require(a.limit >= 0, "negative limit")
        selected = []
        for record in data.values():
            if record["type"] not in ("approval", "rejection"):
                continue
            if a.proposal and a.proposal != record["proposal"]:
                continue
            note = record.get("note", data.get(record["proposal"], {}).get("note"))
            if not a.note or a.note == note:
                selected.append(record)
        selected.sort(key=lambda r: (r["created"], r["id"]), reverse=True)
        page = selected[:a.limit]
        page_ids = {x["id"] for x in page}
        return dict(total=len(selected), decisions=page,
                    assessment={r["id"]: states[r["id"]] for r in page if r["id"] in states},
                    archives=[r for r in data.values() if r["type"] == "decision_archive"
                              and r["decision"] in page_ids])
    if a.command == "proposals":
        return proposals(core, a, docs, data, save, observation[4], states, (cfg, edges, evidence, observation, deps))
    if a.command == "context-build":
        status = summary(core, cfg, docs, data, edges, evidence, observation, damaged, errors,
                         catalog, False, states, assessment)
        history = defaultdict(lambda: dict(retracted=0, superseded=0))
        for old, _, lifecycle in retired_evidence(catalog, removed):
            history[old["note"]][lifecycle] += 1
        assessment["evidence_history"] = dict(history)
        return status, edges, assessment, observation[:2], states
    if a.command == "status":
        return summary(core, cfg, docs, data, edges, evidence, observation, damaged, errors, catalog, a.strict, states, assessment)
    result = assess(core, a, cfg, docs, data, edges, evidence, observation)
    if a.command == "evidence":
        for row in result["evidence"]:
            row.update(lifecycle="active", verification_basis="metadata", content_verified=False)
        if a.history:
            history = sorted(retired_evidence(catalog, removed), key=lambda item: item[1]["created"])
            for old, decision, state in history:
                if not a.note or a.note == old["note"]:
                    result["evidence"].append(dict(old, lifecycle=state, decision=decision,
                                                   verification_basis="metadata", content_verified=False))
    if a.command == "reviewed":
        pending = {row["note"]: row for row in result["items"]}
        pairs = [(a.note, a.token)] + a.also
        core.require(len({key for key, _ in pairs}) == len(pairs), "duplicate review note")
        confirmed = []
        for key, token in pairs:
            match = pending.get(key)
            core.require(match and match["token"] == token, "review changed or already resolved: " + key)
            core.require(match["can_resolve"], "source unavailable: " + key)
            confirmed.append(dict(note=key, token=token, reasons=match["reasons"]))
        if a.also:
            # A single batch record is created only after a second complete observation.
            fresh, failures = core.scan(root, cfg)
            core.require(not failures, "notes unreadable during batch")
            def revision(entries):
                return {k: v["revision"] for k, v in entries.items()}
            core.require(revision(fresh) == revision(docs), "notes changed during batch")
            second = observations_for(core, a, root, cfg, fresh, data, edges, evidence)
            latest = assess(core, a, cfg, fresh, data, edges, evidence, second)
            valid = {(r["note"], r["token"]) for r in latest["items"] if r["can_resolve"]}
            core.require(all((key, token) in valid for key, token in pairs), "batch changed, refresh review")
            final, failures = core.scan(root, cfg)
            core.require(not failures and revision(final) == revision(docs), "notes changed during batch")
            return save("review_batch", items=confirmed)
        return save("reviewed", **confirmed[0])
    if a.command == "review":
        if a.summary:
            ready = sum(row["can_resolve"] for row in result["items"])
            result["summary"] = dict(resolvable=ready, blocked=result["required"] - ready)
        if a.history:
            result["history"] = sorted((v for v in data.values()
                                        if v["type"] in ("reviewed", "review_batch", "retraction")),
                                       key=lambda v: v["created"])
        core.require(a.limit >= 0, "negative limit")
        result["items"] = result["items"][:a.limit]
    return result
