"""Project-local governance records. No operation here writes a formal note."""
from collections import defaultdict, deque
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

import docos_external as external
import docos_observations as observations
from types import SimpleNamespace

RELATIONS = ("references", "supports", "contradicts", "derived_from", "depends_on",
             "constrains", "supersedes", "responds_to")
COMMANDS = ("relate", "relations", "impact", "evidence", "review", "reviewed",
            "propose", "proposals", "retract", "status")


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
        if name in ("proposals", "evidence"):
            ops = p.add_subparsers(dest="op", required=True)
            if name == "proposals":
                q = scope(ops.add_parser("list"))
                q.add_argument("--history", action="store_true")
                q.add_argument("--limit", type=int, default=10)
                for op in ("show", "reject"):
                    q = scope(ops.add_parser(op))
                    q.add_argument("id")
                    if op == "reject":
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
                q.add_argument("--refresh", action="store_true")
            continue
        scope(p)
        if name in ("impact", "relate", "reviewed", "propose"):
            p.add_argument("note")
        if name in ("relate", "propose", "reviewed", "retract"):
            actor(p)
        if name == "relate":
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
        elif name == "review":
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
                                             "retraction", "reviewed"), "unknown record type")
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


def proposals(core, a, docs, data, save, alerts):
    drafts = {k: v for k, v in data.items() if v["type"] == "proposal"}
    rejected = {v["proposal"]: v for v in data.values() if v["type"] == "rejection"}

    def state(v):
        if v["id"] in rejected:
            return "rejected"
        return ("pending" if docs.get(v["note"], {}).get("revision") == v["base_revision"]
                else "conflict")

    def details(v):
        flags = alerts.get(v["id"], [])
        return dict(status=state(v), source_status=flags,
                    review_required=state(v) != "rejected" and (state(v) == "conflict" or
                                    any(x not in ("current", "cached") for x in flags)))

    if a.op != "list":
        item = drafts[a.id]
        if a.op == "reject":
            core.require(a.id not in rejected, "already rejected")
            return save("rejection", proposal=a.id, draft_hash=item["draft_hash"])
        return dict(proposal=item, decision=rejected.get(a.id), **details(item))
    core.require(a.limit >= 0, "negative limit")
    groups = defaultdict(list)
    counts = dict(pending=0, conflict=0, rejected=0)
    for v in drafts.values():
        status = state(v)
        counts[status] += 1
        if a.history or status != "rejected":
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
    return dict(counts=counts, group_count=len(rows), groups=rows[:a.limit])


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
    if cfg.get("external") and (refs or a.command == "status"):
        mode = "refresh" if persist else "cached"
        reports, files = external.sync(core, root, mode, selection=("", 0, refs))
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
        evidence_rows.append(dict(e, status=status, validity=validity, current_version=current,
                                  claim_changed=changed, current_generation=gen))
        versions[key].append([e["id"], current, gen, validity, "match" if status in ("cached", "current") else status])
        if status == "unknown":
            unknown.add(key)
        if changed or status not in ("cached", "current") or validity != "in_range":
            issues[key].append(dict(evidence=e["id"], claim_changed=changed, status="match" if status in ("cached", "current")
                                    else status, validity=validity))
    if a.command == "evidence":
        return dict(evidence=[e for e in evidence_rows if not a.note or e["note"] == a.note],
                    roots={k: v["state"] for k, v in reports.items()})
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
    return dict(required=len(rows), items=rows, roots={k: v["state"] for k, v in reports.items()})


def summary(core, cfg, docs, data, edges, evidence, observation, damaged, errors):
    reports, files, claims, generations, alerts, check = observation
    issues = []
    for k, v in data.items():
        for field in ("note", "target", "record", "proposal"):
            if field in v and v[field] not in (docs if field in ("note", "target") else data):
                issues.append(dict(id=k, missing=v[field], field=field))
    queue = proposals(core, SimpleNamespace(op="list", history=False, limit=0),
                      docs, data, None, alerts)
    rejected = {v["proposal"] for v in data.values() if v["type"] == "rejection"}
    stale = sum(any(s not in ("cached", "current") for s in flags)
                for k, flags in alerts.items() if k not in rejected)
    review = assess(core, SimpleNamespace(command="review"), cfg, docs, data, edges,
                    evidence, observation)
    detached = sum(check(e["source"]) == "detached" for e in evidence)
    offline = [k for k, v in reports.items() if v["state"] in ("unavailable", "unindexed")]
    return dict(ok=not (issues or damaged or errors or offline or detached), project_id=cfg["id"],
                detached_evidence=detached,
                documents=len(docs), evidence=len(evidence), relations=len(edges),
                proposals=queue["counts"], pending_groups=queue["group_count"],
                stale_proposals=stale, review_required=review["required"],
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

    if getattr(a, "note", None):
        core.require(a.note in docs, "note not in project")
    removed = {v["record"] for v in data.values() if v["type"] == "retraction"}
    active = [v for k, v in data.items() if k not in removed]
    edges = [v for v in active if v["type"] == "relation"]
    if a.command == "retract":
        core.require(data[a.id]["type"] in ("relation", "evidence") and a.id not in removed,
                     "only active independent evidence or relation can be retracted")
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
    evidence = [v for v in active if v["type"] == "evidence"]
    for key, doc in sorted(docs.items()):
        for i, ref in enumerate(doc["meta"].get("sources", [])):
            evidence.append(dict(id="embedded-%s-%s" % (key, i), note=key, source=ref))
    observation = observations_for(core, a, root, cfg, docs, data, edges, evidence)
    if a.command == "proposals":
        return proposals(core, a, docs, data, save, observation[4])
    if a.command == "status":
        return summary(core, cfg, docs, data, edges, evidence, observation, damaged, errors)
    result = assess(core, a, cfg, docs, data, edges, evidence, observation)
    if a.command == "reviewed":
        match = next((v for v in result["items"] if v["note"] == a.note), None)
        core.require(match and match["token"] == a.token, "review changed or already resolved")
        core.require(match["can_resolve"], "source unavailable")
        return save("reviewed", note=a.note, token=a.token, reasons=match["reasons"])
    if a.command == "review":
        if a.history:
            result["history"] = sorted((v for v in data.values()
                                        if v["type"] in ("reviewed", "retraction")),
                                       key=lambda v: v["created"])
        core.require(a.limit >= 0, "negative limit")
        result["items"] = result["items"][:a.limit]
    return result
