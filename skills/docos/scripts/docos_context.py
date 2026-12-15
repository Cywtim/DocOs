"""Task reminders from existing notes and cached metadata. No generation or writeback."""
from collections import defaultdict, deque


REVIEW_KINDS = ("contradicts", "supersedes")


def arguments(subs):
    p = subs.add_parser("context-build", help="Build a bounded, cached task view")
    scope = p.add_mutually_exclusive_group(required=True)
    for name in ("path", "project", "workspace"):
        scope.add_argument("--" + name)
    p.add_argument("query", nargs="?", default="", help="Literal task keyword (omit for resume)")
    p.add_argument("--note-id", help="Use an active note ID instead of a literal keyword")
    p.add_argument("--limit", type=int, default=10, help="Maximum notes and maximum file hints")
    p.add_argument("--budget", type=int, default=12000, help="UTF-8 bytes including JSON and newline")


def rotate(groups):
    queue = deque(map(iter, groups))
    while queue:
        group = queue.popleft()
        item = next(group, None)
        if item is not None:
            yield item
            queue.append(group)


def note_order(groups, query):
    """Exhaust direct matches across projects before spending slots on reminders."""
    if not query:
        yield from rotate(groups)
        return
    for direct in (True, False):
        yield from rotate([[row for row in group if ("match" in row["reasons"]) == direct]
                           for group in groups])


def review_edges(rows):
    # Both endpoints may match. Count the original directed edge only once.
    return sorted({(edge["kind"], edge["note"], edge["target"])
                   for row in rows for edge in row["relations"] if edge["kind"] in REVIEW_KINDS})


def missing_edges(result, edges, limit):
    """Count missing endpoints before emitting optional, bounded navigation hints."""
    shown = {(row["project"], row["id"]) for row in result["notes"]}
    groups = []
    for name, links in edges.items():
        alerts = result["projects"][name]["relation_alerts"]
        hints = []
        for kind, left, right in links:
            if (name, left) in shown and (name, right) in shown:
                alerts[kind]["omitted"] -= 1
            elif len(hints) < limit:
                hints.append(dict(project=name, kind=kind, note=left, target=right))
        groups.append(hints)
    return rotate(groups)


def candidates(core, query, docs, edges, assessment, states, data, note_id=None):
    active = {k: d for k, d in docs.items() if d["meta"]["status"] == "active"}
    scores = {}
    reasons = defaultdict(set)
    scorer = core.Literal()
    for key, doc in active.items():
        m = doc["meta"]
        scores[key] = int(key == note_id) if note_id else scorer.score(query, m["title"], doc["body"])
        if scores[key]:
            reasons[key].add("match" if query else "resume")
        if m["type"] in ("intention", "constraint"):
            reasons[key].add("project_reminder")
    # Only direct matches seed expansion. Neither adjacent nodes nor reminders recurse.
    related = defaultdict(list)
    if query:
        links = [(e["note"], e["kind"], e["target"]) for e in edges]
        links.extend((k, "link", other) for k, doc in active.items() for other in doc["meta"]["links"])
        for left, kind, right in sorted(set(links)):
            if left not in active or right not in active:
                continue
            for seed, other in ((left, right), (right, left)):
                if scores[seed]:
                    reasons[other].add("related")
                    related[other].append(dict(note=left, kind=kind, target=right))
    else:
        # An overview already contains all active candidates. Keep dissent visible
        # without expanding the scope or treating an old judgment as an instruction.
        for edge in edges:
            left, kind, right = edge["note"], edge["kind"], edge["target"]
            if kind in REVIEW_KINDS and left in active and right in active:
                related[right].append(dict(note=left, kind=kind, target=right))
    evidence = defaultdict(list)
    approvals = defaultdict(list)
    for e in assessment["evidence"]:
        evidence[e["note"]].append(dict(id=e["id"], status=e["status"], issues=e["health_issues"]))
    for ident, state in states.items():
        record = data[ident]
        key = record.get("note", data.get(record["proposal"], {}).get("note"))
        approvals[key].append(dict(id=ident, lifecycle=state["lifecycle"], validity=state["validity"]))

    def rank(key):
        kind = active[key]["meta"]["type"]
        priority = {"constraint": 0, "intention": 1}.get(kind, 2)
        return -scores[key], priority, key

    for key in sorted(reasons, key=rank):
        doc = active[key]
        past = assessment["evidence_history"].get(key, {})
        # Lifecycle describes bindings, not their health or the truth of the note.
        state = "active" if evidence[key] else "unbound"
        if not evidence[key] and past:
            state = "retracted" if past["retracted"] else "superseded"
        yield dict(id=key, revision=doc["revision"], title=doc["meta"]["title"],
                   type=doc["meta"]["type"], body=doc["body"], reasons=sorted(reasons[key]),
                   relations=related[key], review_required=key in assessment["pending"],
                   evidence=evidence[key], evidence_state=state, evidence_history=past,
                   approvals=approvals[key])


def collect(core, a, name, root, cfg):
    gov = core.governance
    if cfg.get("external"):
        core.require(not a.path, "use --project for external vaults")
        core.external.vault(core, name)
    folder = core.plain(root / ".docos" / "governance")
    with core.lock(root / ".docos"):
        docs, errors = core.scan(root, cfg)
        data, damaged = gov.records(core, folder, cfg["id"])
        status, edges, checks, (reports, files), states = gov.dispatch(
            core, a, root, cfg, docs, data, folder, damaged, errors)
    # Never treat partial governance as a clean assessment.
    notes = list(candidates(core, a.query, docs, edges, checks, states, data, a.note_id)) if (
        status["integrity"] == "healthy") else []
    roots, queues = {}, []
    for alias, report in sorted(reports.items()):
        state = report["state"]
        count = report.get("file_matches")
        roots[alias] = dict(state=state, count=report.get("count"), matches=count,
                            omitted=count, last_success=report.get("last_success"))
        if state == "cached":
            paths = (p for p in sorted(files[alias]) if a.query.casefold() in (alias + ":" + p).casefold())
            queues.append([dict(project=name, root=alias, path=p) for p in paths][:a.limit])
    info = {k: status[k] for k in ("project_id", "integrity", "attention_reasons", "review_required",
                                   "unhealthy_evidence", "approvals", "proposals", "documents")}
    info.update(roots=roots, candidates=len(notes), omitted=len(notes),
                retracted_only=sum(n["evidence_state"] == "retracted" for n in notes),
                direct_matches=sum("match" in n["reasons"] for n in notes),
                related_omitted=sum("related" in n["reasons"] for n in notes),
                reminders_omitted=sum("project_reminder" in n["reasons"] for n in notes))
    return info, [dict(project=name, **n) for n in notes], rotate(queues)


def build(core, a):
    if a.note_id is not None:
        core.require(not a.query and core.ID.fullmatch(a.note_id), "expected a note ID without a query")
        a.query = a.note_id
    core.require(a.limit > 0 and a.budget > 0, "limit and budget must be positive")
    projects, notes, files, edges = {}, [], [], {}
    for name, (root, cfg) in core.sources(a):
        info, rows, hints = collect(core, a, name, root, cfg)
        edges[name] = review_edges(rows)
        info["relation_alerts"] = {}
        for kind, _, _ in edges[name]:
            counts = info["relation_alerts"].setdefault(kind, dict(total=0, omitted=0))
            counts["total"] += 1
            counts["omitted"] += 1
        projects[name] = info
        notes.append(rows)
        files.append(hints)
    core.require(projects, "empty scope")
    if a.note_id and all(p["integrity"] == "healthy" for p in projects.values()):
        core.require(any(p["direct_matches"] for p in projects.values()), "no active note in scope")
    result = dict(ok=all(p["integrity"] == "healthy" for p in projects.values()),
                  projects=projects, notes=[], files=[], deferred=[], relation_hints=[],
                  budget_bytes=a.budget,
                  verification_basis="cached_metadata", content_verified=False,
                  attention_required=any(p["attention_reasons"] or p["retracted_only"] for p in projects.values()),
                  incomplete=False)

    def size(obj):
        return len(core.encode(obj).encode("utf8"))

    # Unvisited candidates (including unpaged cache hits) count toward the
    # limit. As we visit them they are either included or charged to budget.
    reserve = 0
    for project in projects.values():
        project["direct_omitted"] = project["direct_matches"]
        for group in [project, *project["roots"].values()]:
            count = group["omitted"] or 0
            available = group.get("state", "cached") == "cached"
            group["omitted_by"] = dict(budget=0, limit=count if available else 0,
                                       unavailable=0 if available else count)
            # Only the budget counter can gain digits during packing.
            reserve += len(str(group["omitted_by"]["limit"])) - 1
    remaining = a.budget - size(result) - reserve - 1
    core.require(remaining >= 0, "budget too small for project and governance summary")

    def include(field, row):
        nonlocal remaining
        out = result[field]
        cost = size(row) + (2 if out else 0)
        if cost > remaining:
            return False
        remaining -= cost
        out.append(row)
        return True

    def pack(field, row, group):
        group["omitted_by"]["limit"] -= 1
        if not include(field, row):
            group["omitted_by"]["budget"] += 1
            return False
        group["omitted"] -= 1
        return True

    direct_budget_skip = False
    for row in note_order(notes, a.query):
        if len(result["notes"]) >= a.limit:
            break
        project = projects[row["project"]]
        if pack("notes", row, project):
            if "match" in row["reasons"]:
                project["direct_omitted"] -= 1
            if "related" in row["reasons"]:
                project["related_omitted"] -= 1
            if "project_reminder" in row["reasons"]:
                project["reminders_omitted"] -= 1
        elif "match" in row["reasons"]:
            direct_budget_skip = True
            if len(result["deferred"]) >= a.limit:
                continue
            ref = dict(project=row["project"], id=row["id"], title=row["title"],
                       body_bytes=len(row["body"].encode("utf8")), reason="budget")
            if not include("deferred", ref):
                # Unbounded titles must not displace the lookup key.
                del ref["title"]
                include("deferred", ref)

    # Mandatory counts were budgeted up front. Hints never displace notes.
    for hint in missing_edges(result, edges, a.limit):
        if len(result["relation_hints"]) >= a.limit:
            break
        include("relation_hints", hint)
    for row in rotate(files):
        if len(result["files"]) >= a.limit:
            break
        pack("files", row, projects[row["project"]]["roots"][row["root"]])
    if direct_budget_skip and not result["deferred"]:
        core.require(any("match" in n["reasons"] for n in result["notes"]),
                     "budget too small for a direct match reference; increase --budget")
    result["incomplete"] = not result["ok"] or any(
        p["omitted"] or any(r["omitted"] or r["state"] != "cached" for r in p["roots"].values())
        for p in projects.values())
    if any(p["direct_omitted"] or p["reminders_omitted"] or p["related_omitted"]
           or any(alert["omitted"] for alert in p["relation_alerts"].values())
           for p in projects.values()):
        result["attention_required"] = True
    core.require(size(result) + 1 <= a.budget, "budget exceeded")
    if a.workspace:
        list(core.sources(a))  # recheck expiry before returning
    return result
