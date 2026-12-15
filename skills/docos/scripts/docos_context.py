"""Task reminders from existing notes and cached metadata. No generation or writeback."""
from collections import defaultdict, deque


def arguments(subs):
    p = subs.add_parser("context-build", help="Build a bounded, cached task view")
    scope = p.add_mutually_exclusive_group(required=True)
    for name in ("path", "project", "workspace"):
        scope.add_argument("--" + name)
    p.add_argument("query", nargs="?", default="", help="Literal task keyword (omit for resume)")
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


def candidates(core, query, docs, edges, assessment, states, data):
    active = {k: d for k, d in docs.items() if d["meta"]["status"] == "active"}
    scores = {}
    reasons = defaultdict(set)
    scorer = core.Literal()
    for key, doc in active.items():
        m = doc["meta"]
        scores[key] = scorer.score(query, m["title"], doc["body"])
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
        priority = {"constraint": 0, "intention": 1}.get(kind, 2 if scores[key] else 3)
        return priority, -scores[key], key

    ordered = sorted(reasons, key=rank)
    if query:
        # Reserve a place for the best direct hit even with many reminders.
        first = min((k for k in ordered if scores[k]), key=lambda k: (-scores[k], k), default=None)
        if first:
            ordered.remove(first)
            ordered.insert(0, first)
    for key in ordered:
        doc = active[key]
        yield dict(id=key, revision=doc["revision"], title=doc["meta"]["title"],
                   type=doc["meta"]["type"], body=doc["body"], reasons=sorted(reasons[key]),
                   relations=related[key], review_required=key in assessment["pending"],
                   evidence=evidence[key], approvals=approvals[key])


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
    notes = list(candidates(core, a.query, docs, edges, checks, states, data)) if (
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
                direct_matches=sum("match" in n["reasons"] for n in notes),
                related_omitted=sum("related" in n["reasons"] for n in notes),
                reminders_omitted=sum("project_reminder" in n["reasons"] for n in notes))
    return info, [dict(project=name, **n) for n in notes], rotate(queues)


def build(core, a):
    core.require(a.limit > 0 and a.budget > 0, "limit and budget must be positive")
    projects, notes, files = {}, [], []
    for name, (root, cfg) in core.sources(a):
        info, rows, hints = collect(core, a, name, root, cfg)
        projects[name] = info
        notes.append(rows)
        files.append(hints)
    core.require(projects, "empty scope")
    result = dict(ok=all(p["integrity"] == "healthy" for p in projects.values()),
                  projects=projects, notes=[], files=[], budget_bytes=a.budget,
                  verification_basis="cached_metadata", content_verified=False,
                  attention_required=any(p["attention_reasons"] for p in projects.values()),
                  incomplete=False)

    def size(obj):
        return len(core.encode(obj).encode("utf8"))

    remaining = a.budget - size(result) - 1
    core.require(remaining >= 0, "budget too small for project and governance summary")
    for field, groups in (("notes", notes), ("files", files)):
        out = result[field]
        for row in rotate(groups):
            if len(out) >= a.limit:
                break
            cost = size(row) + (2 if out else 0)
            if cost > remaining:
                continue
            remaining -= cost
            out.append(row)
            project = projects[row["project"]]
            if field == "notes":
                project["omitted"] -= 1
                if "related" in row["reasons"]:
                    project["related_omitted"] -= 1
                if "project_reminder" in row["reasons"]:
                    project["reminders_omitted"] -= 1
            else:
                project["roots"][row["root"]]["omitted"] -= 1
    result["incomplete"] = not result["ok"] or any(
        p["omitted"] or any(r["omitted"] or r["state"] != "cached" for r in p["roots"].values())
        for p in projects.values())
    # Counters only shrink; check final serialization independently.
    core.require(size(result) + 1 <= a.budget, "budget exceeded")
    if any(p["reminders_omitted"] or p["related_omitted"] for p in projects.values()):
        result["attention_required"] = True
    if a.workspace:
        list(core.sources(a))  # recheck expiry before returning
    return result
