#!/usr/bin/env python3
"""DocOS 0.5.3. Local, argument-scoped operations. No background services."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Protocol
from uuid import uuid4

sys.dont_write_bytecode = True
import docos_context as context_builder
import docos_external as external
import docos_governance as governance
import docos_observations as observations
import sqlite3

VERSION = "0.5.3"
SCHEMA = 1
KINDS = ("intention", "fact", "judgment", "constraint", "action", "composite")
FOLDERS = {
    "minimal": ["Notes"],
    "research": ["Notes", "Methods", "Records"],
    "software": ["Notes", "Decisions", "Tasks"],
    "knowledge": ["Notes", "Sources"],
    "personal": ["Notes", "Goals", "Records"],
}
NAME = re.compile(r"[\w][\w.-]{0,79}")
ID = re.compile("[0-9a-f]{32}")
HOME = Path(os.environ.get("DOCOS_HOME", "~/.docos")).expanduser().absolute()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def valid(name):
    require(NAME.fullmatch(name), "invalid name: " + name)
    return name


def plain(p):
    require(not p.is_symlink(), "symlink refused: " + str(p))
    return p


def encode(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def read(p):
    obj = json.loads(plain(p).read_text(encoding="utf8"))
    require(isinstance(obj, dict) and obj.get("schema") == SCHEMA, "unknown schema: " + str(p))
    return obj


def atomic(p, data, new=False):
    """Create without replacing or atomically change one file."""
    plain(p)
    if not isinstance(data, bytes):
        data = (encode(data) + "\n").encode()
    fd, tmp = tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if new:
            os.link(tmp, p)
        else:
            os.replace(tmp, p)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def lock(folder):
    try:
        seconds = float(os.environ.get("DOCOS_LOCK_TIMEOUT", "60"))
    except ValueError:
        raise ValueError("invalid DOCOS_LOCK_TIMEOUT") from None
    require(math.isfinite(seconds) and seconds >= 0, "invalid DOCOS_LOCK_TIMEOUT")
    fd = os.open(plain(folder / "lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as f:
        deadline = time.monotonic() + seconds
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"lock timeout after {seconds:g}s at {folder / 'lock'}. "
                                       "Retry later or increase DOCOS_LOCK_TIMEOUT") from None
                time.sleep(min(remaining, 0.025))
        yield


def project(root):
    root = Path(root).expanduser().resolve(strict=True)
    conf = read(plain(root / ".docos") / "project.json")
    require(ID.fullmatch(conf["id"]) and conf["profile"] in FOLDERS, "invalid manifest")
    return root, conf


def init(a):
    root = Path(a.path).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    folder = plain(root / ".docos")
    if folder.exists():
        return project(root)[1]
    require(a.existing or not any(root.iterdir()), "nonempty directory: use --existing")
    require(not (root / "DocOSNotes").exists(), "DocOSNotes already exists")
    conf = dict(schema=1, id=uuid4().hex, profile=a.profile)
    folder.mkdir(mode=0o700)
    if not a.existing:
        for name in FOLDERS[a.profile]:
            (root / "DocOSNotes" / name).mkdir(parents=True)
    atomic(folder / "project.json", conf, True)
    return conf


def registry():
    f = plain(HOME / "registry.json")
    return read(f) if f.exists() else dict(schema=1, projects={})


def register(a):
    root, conf = project(a.path)
    reg = registry()
    entries = reg["projects"]
    key = valid(a.name)
    if key in entries:
        require(entries[key]["id"] == conf["id"], "name already bound to another project")
    require(
        all(k == key or v["id"] != conf["id"] for k, v in entries.items()),
        "duplicate project ID",
    )
    entries[key] = dict(id=conf["id"], path=str(root))
    atomic(HOME / "registry.json", reg)
    return entries[key]


def member(key, entry):
    root, conf = project(entry["path"])
    require(
        conf["id"] == entry["id"] and str(root) == entry["path"],
        "project moved or replaced: " + key,
    )
    return root, conf


def wsfile(name):
    return plain(HOME / ("ws-" + valid(name) + ".json"))


def workspace(a):
    path = wsfile(a.name)
    if a.op == "create":
        require(0 < a.hours <= 720, "TTL must be between 0 and 720 hours")
        entries = registry()["projects"]
        selected = {k: entries[k] for k in a.projects}
        for k, v in selected.items():
            member(k, v)
        cfg = dict(schema=1, projects=selected, expires=time.time() + a.hours * 3600)
        atomic(path, cfg, True)
    elif a.op == "close":
        path.unlink()
        return {"closed": a.name}
    else:
        cfg = read(path)
        if a.op == "remove":
            del cfg["projects"][a.project]
            atomic(path, cfg)
        elif a.op == "add":
            require(time.time() < cfg["expires"], "expired")
            entry = registry()["projects"][a.project]
            member(a.project, entry)
            cfg["projects"][a.project] = entry
            atomic(path, cfg)
    return dict(cfg, active=time.time() < cfg["expires"])


def sources(a):
    if a.workspace:
        cfg = read(wsfile(a.workspace))
        require(time.time() < cfg["expires"], "expired workspace")
        for key, entry in cfg["projects"].items():
            yield key, member(key, entry)
    elif a.project:
        yield a.project, member(a.project, registry()["projects"][a.project])
    else:
        yield "local", project(a.path or ".")


def parse(p):
    raw = plain(p).read_bytes()
    front, meta, body = raw.decode("utf8").split("---\n", 2)
    require(not front, "bad front matter")
    m = json.loads(meta)
    require(m["schema"] == SCHEMA and ID.fullmatch(m["id"]), "unknown schema or malformed ID")
    require(m["type"] in KINDS and m["status"] in ("active", "archived"), "bad type/status")
    require(isinstance(m["title"], str) and m["title"].strip(), "empty title")
    require(
        isinstance(m["links"], list) and all(ID.fullmatch(x) for x in m["links"]), "bad link"
    )
    return dict(meta=m, body=body, path=str(p), revision=sha256(raw).hexdigest())


def scan(root, conf):
    docs = {}
    errors = []
    base = plain(root / "DocOSNotes")
    for name in FOLDERS[conf["profile"]]:
        folder = plain(base / name)
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*.md")):
            try:
                doc = parse(p)
                key = doc["meta"]["id"]
                require(key not in docs, "duplicate ID " + key)
                docs[key] = doc
            except (OSError, ValueError, KeyError, TypeError) as e:
                errors.append(str(p) + ": " + str(e))
    for key, d in docs.items():
        for other in d["meta"]["links"]:
            if other not in docs:
                errors.append(key + " missing link " + other)
    return docs, errors


def render(meta, body):
    return ("---\n" + encode(meta) + "\n---\n" + body).encode()


def write(a):
    root, conf = project(a.path)
    settings = root / ".docos"
    with lock(settings):
        docs, errors = scan(root, conf)
        require(not errors, errors)
        if a.command == "capture":
            require(a.folder in FOLDERS[conf["profile"]], "folder unavailable for profile")
            require(
                a.title.strip() and all(k in docs for k in a.link),
                "empty title or unknown link",
            )
            key = uuid4().hex
            folder = plain(plain(root / "DocOSNotes") / a.folder)
            folder.mkdir(parents=True, exist_ok=True)
            p = folder / (key + ".md")
            m = dict(
                id=key,
                schema=SCHEMA,
                title=a.title,
                type=a.kind,
                links=a.link,
                status="active",
                created=datetime.now(timezone.utc).isoformat(),
            )
            if a.source:
                require(conf.get("external") and a.project, "use --project with external sources")
                core = sys.modules[__name__]
                m["sources"] = external.references(core, root, a.source)
                version = observations.notes(core, root, {key: dict(meta=m, body=a.body + "\n")}, [key], True)
                for ref in m["sources"]:
                    ref["claim_version"] = version[key]
                    ref["claim"] = observations.claim(core, m, a.body + "\n")
            atomic(p, render(m, a.body + "\n"), True)
        else:
            d = docs[a.id]
            p = Path(d["path"])
            old = p.read_bytes()
            require(sha256(old).hexdigest() == a.revision == d["revision"], "stale revision")
            saved = plain(settings / "backups")
            saved.mkdir(mode=0o700, exist_ok=True)
            backup = plain(saved / a.revision)
            if not backup.exists():
                atomic(backup, old, True)
            require(backup.read_bytes() == old, "backup mismatch")
            m = d["meta"]
            if a.command == "restore":
                require(re.fullmatch("[0-9a-f]{64}", a.backup), "invalid backup")
                src = plain(saved / a.backup)
                new = src.read_bytes()
                prior = parse(src)["meta"]
                require(
                    sha256(new).hexdigest() == a.backup and prior["id"] == a.id, "wrong backup"
                )
                require(all(k in docs for k in prior["links"]), "missing restored link")
            else:
                if a.command == "link":
                    require(a.target in docs and a.target != a.id, "invalid local link")
                    m["links"] = sorted(set(m["links"] + [a.target]))
                else:
                    m["status"] = "archived"
                new = render(m, d["body"])
            require(p.read_bytes() == old, "concurrent edit")
            atomic(p, new)
        result = parse(p)
        if a.command != "capture":
            result["backup"] = a.revision
        return result


class SearchProvider(Protocol):
    def score(self, query: str, title: str, body: str) -> int: ...


class Literal:
    def score(self, query, title, body):
        return (
            1
            if not query
            else 3 * title.casefold().count(query.casefold())
            + body.casefold().count(query.casefold())
        )


def query(a, provider=None):
    provider = provider or Literal()
    rows = []
    reports = []
    for label, (root, conf) in sources(a):
        docs, errors = scan(root, conf)
        if a.command == "doctor":
            reports.append(dict(name=label, id=conf["id"], count=len(docs), errors=errors))
            continue
        require(not errors, errors)
        for key, d in docs.items():
            m = d["meta"]
            if m["status"] != "active" and not a.history:
                continue
            score = provider.score(a.query, m["title"], d["body"])
            if score:
                rows.append(dict(project=label, project_id=conf["id"], score=score, **d))
    if a.command == "doctor":
        return dict(ok=not any(r["errors"] for r in reports), projects=reports)
    rows.sort(key=lambda d: (-d["score"], d["meta"]["type"] != "intention", d["meta"]["id"]))
    remaining = a.budget
    out = []
    for row in rows[: a.limit]:
        if remaining <= 0:
            break
        row["truncated"] = len(row["body"]) > remaining
        row["body"] = row["body"][:remaining]
        remaining -= len(row["body"])
        out.append(row)
    return dict(matches=len(rows), results=out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    subs = p.add_subparsers(dest="command", required=True)
    if len(sys.argv) == 1 or sys.argv[1] in ("adapter", "-h", "--help"):
        sys.dont_write_bytecode = True
        import docos_adapters
        docos_adapters.register(subs)
    external.arguments(subs)
    governance.arguments(subs)
    context_builder.arguments(subs)
    s = subs.add_parser("init")
    s.add_argument("path")
    s.add_argument("--profile", choices=FOLDERS, default="minimal")
    s.add_argument("--existing", action="store_true")
    s = subs.add_parser("register")
    s.add_argument("name")
    s.add_argument("path")
    w = subs.add_parser("workspace").add_subparsers(dest="op", required=True)
    for op in ("create", "inspect", "add", "remove", "close"):
        s = w.add_parser(op)
        s.add_argument("name")
        if op == "create":
            s.add_argument("projects", nargs="+")
            s.add_argument("--hours", type=float, default=24)
        if op in ("add", "remove"):
            s.add_argument("project")
    for cmd in ("capture", "archive", "link", "restore"):
        s = subs.add_parser(cmd)
        s.add_argument("path", nargs="?")
        s.add_argument("--project")
        if cmd == "capture":
            s.add_argument("--source", action="append", default=[])
            s.add_argument("kind", choices=KINDS)
            s.add_argument("title")
            s.add_argument("body")
            s.add_argument("--folder", default="Notes")
            s.add_argument("--link", action="append", default=[])
        else:
            s.add_argument("id")
            s.add_argument("revision")
            if cmd == "link":
                s.add_argument("target")
            if cmd == "restore":
                s.add_argument("backup")
    for cmd in ("search", "context", "doctor"):
        s = subs.add_parser(cmd)
        scope = s.add_mutually_exclusive_group()
        scope.add_argument("--path")
        scope.add_argument("--workspace")
        scope.add_argument("--project")
        if cmd == "doctor":
            s.add_argument("--governance", action="store_true")
            s.add_argument("--strict", action="store_true", help="fail on governance attention items")
        if cmd == "context":
            s.add_argument("--cached", action="store_true")
        if cmd != "doctor":
            s.add_argument("query", nargs="?" if cmd == "context" else None, default="")
            s.add_argument("--history", action="store_true")
            s.add_argument("--limit", type=int, default=10)
            s.add_argument("--budget", type=int, default=6000)
    a = p.parse_args()
    core = sys.modules[__name__]
    if a.command in ("capture", "link", "archive", "restore"):
        require(bool(a.path) != bool(a.project), "provide a path or --project")
    if a.command == "doctor" and a.strict:
        require(a.governance, "doctor --strict requires --governance")
    if getattr(a, "governance", False):
        require(not a.workspace, "governance doctor requires a single project")
        a.path = a.path or (None if a.project else ".")
        a.command = "status"
    if a.command == "context-build":
        if a.path:
            result = context_builder.build(core, a)
        else:
            with lock(plain(HOME)):
                result = context_builder.build(core, a)
        # Budget covers the complete UTF-8 JSON line, including its newline.
        sys.stdout.buffer.write((encode(result) + "\n").encode("utf8"))
        return int(not result["ok"])
    if a.command in governance.COMMANDS:
        if a.project:
            with lock(plain(HOME)):
                result = governance.run(core, a)
        else:
            result = governance.run(core, a)
    elif a.command in external.COMMANDS:
        if hasattr(a, "source"):
            external.check_layout(core, a.source)
        plain(HOME).mkdir(mode=0o700, parents=True, exist_ok=True)
        with lock(HOME):
            result = external.run(core, a)
    elif a.command == "adapter":
        if a.op in ("install", "update", "uninstall"):
            plain(HOME).mkdir(mode=0o700, parents=True, exist_ok=True)
            with lock(HOME):
                result = docos_adapters.run(a, VERSION)
        else:
            result = docos_adapters.run(a, VERSION)
    elif a.command in ("register", "workspace") or getattr(a, "workspace", None) or getattr(a, "project", None):
        plain(HOME).mkdir(mode=0o700, parents=True, exist_ok=True)
        with lock(HOME):
            if a.command in ("capture", "archive", "link", "restore"):
                a.path = member(a.project, registry()["projects"][a.project])[0]
                result = write(a)
            else:
                result = {"register": register, "workspace": workspace}.get(a.command, query)(a)
                if a.command in ("search", "context"):
                    result = external.enrich(core, a, result)
    elif a.command in ("search", "context", "doctor"):
        result = query(a)
    elif a.command == "init":
        result = init(a)
    else:
        result = write(a)
    print(encode(result))
    return int(result.get("ok") is False)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, sqlite3.Error) as exc:
        print(encode({"error": str(exc)}), file=sys.stderr)
        sys.exit(2)
