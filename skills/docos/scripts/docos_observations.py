"""Durable observation history. Separate from deletable SQLite file indexes."""
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4


def digest(core, value):
    return sha256(core.encode(value).encode()).hexdigest()


def claim(core, meta, body):
    # Tags, UI fields, storage path and unrelated links are not assertions.
    return digest(core, [meta["title"], meta["type"], meta["status"], body])


def location(core, root, key):
    core.require(key == "notes" or core.ID.fullmatch(key), "invalid observation key")
    return core.plain(core.plain(root / ".docos" / "observations") / (key + ".json"))


def read(core, root, key):
    path = location(core, root, key)
    if not path.exists():
        return dict(schema=1, key=key, epoch=None, tracked={})
    obj = core.read(path)
    check = obj.pop("checksum", None)
    core.require(check == digest(core, obj) and obj["key"] == key and
                 core.ID.fullmatch(obj["epoch"]) and isinstance(obj["tracked"], dict),
                 "invalid observation history: " + key)
    return obj


def store(core, root, state):
    path = location(core, root, state["key"])
    path.parent.mkdir(mode=0o700, exist_ok=True)
    if not state["epoch"]:
        state["epoch"] = uuid4().hex
    core.atomic(path, dict(state, checksum=digest(core, state)))


def advance(state, key, value):
    prev = state["tracked"].get(key)
    if not prev or prev[0] != value:
        state["tracked"][key] = [value, prev[1] + 1 if prev else 1]
    return state["tracked"][key][1]


def begin(core, root, binding):
    state = read(core, root, binding)
    state.update(last_attempt=datetime.now(timezone.utc).isoformat(), availability="checking")
    store(core, root, state)
    return state


def finish(core, root, state, report, files):
    if report["state"] == "current":
        for name in state["tracked"]:
            advance(state, name, files.get(name))
        state.update(availability="online", last_success=report["last_success"])
    else:
        state.update(availability="unavailable")
    store(core, root, state)


def annotate(state, report):
    for field in ("last_attempt", "availability"):
        report[field] = state.get(field, "unknown")
    if state.get("last_success") and not report.get("last_success"):
        report["last_success"] = state["last_success"]
    if report["state"] == "cached" and state.get("availability") in ("checking", "unavailable"):
        report["state"] = "unavailable"


def bind(core, root, binding, path, value):
    state = read(core, root, binding)
    generation = advance(state, path, value)
    store(core, root, state)
    return [state["epoch"], generation]


def versions(core, root, reports, files, refs, persist=False):
    """Map only the selected references. Never observe disappearance on failure."""
    result = {}
    for key, paths in refs.items():
        report = reports.get(key)
        if not report or report["state"] not in ("cached", "current"):
            continue
        state = read(core, root, report["id"])
        for path in paths:
            advance(state, path, files[key].get(path))
        if persist:
            store(core, root, state)
        for path in paths:
            result[key, path] = [state["epoch"], state["tracked"][path][1]]
    return result


def notes(core, root, docs, keys, persist):
    state = read(core, root, "notes")
    result = {}
    for key in sorted(keys):
        doc = docs.get(key)
        value = claim(core, doc["meta"], doc["body"]) if doc else None
        generation = advance(state, key, value)
        result[key] = [value, generation, state["epoch"]]
    if persist and keys:
        store(core, root, state)
        for row in result.values():
            row[2] = state["epoch"]
    return result
