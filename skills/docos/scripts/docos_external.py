"""External projects. Only the vault is writable. Roots provide stat data."""
from contextlib import closing
from datetime import datetime, timezone
from fnmatch import fnmatchcase
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import sqlite3
import docos_observations as observations
import stat
from uuid import uuid4

COMMANDS = ("create", "attach", "root", "scan", "index", "diff", "refresh", "detach")
SKIP = {"node_modules", "__pycache__", "venv", "DocOSNotes", "id_rsa", "id_ed25519",
        "credentials.json", "secrets.json"}
SECRET = (".pem", ".key", ".p12", ".pfx", ".kdbx")


def arguments(subs):
    for cmd in COMMANDS:
        p = subs.add_parser(cmd)
        if cmd == "root":
            ops = p.add_subparsers(dest="op", required=True)
            for op in ("list", "add", "remove", "rebind"):
                q = ops.add_parser(op)
                q.add_argument("name")
                if op in ("remove", "rebind"):
                    q.add_argument("alias")
                if op == "add":
                    binding_args(q)
                if op == "rebind":
                    q.add_argument("source")
            continue
        if cmd == "attach":
            binding_args(p)
            p.add_argument("--name")
            p.add_argument("--mode", choices=["external"], default="external")
            continue
        p.add_argument("name")
        if cmd == "create":
            p.add_argument("--virtual", action="store_true")
        elif cmd != "detach":
            p.add_argument("--root", dest="alias")
            if cmd == "scan":
                p.add_argument("--dry-run", action="store_true", default=True)
            if cmd == "index":
                p.add_argument("--level", type=int, choices=[1], default=1)


def binding_args(p):
    p.add_argument("source")
    p.add_argument("--as", dest="alias")
    p.add_argument("--exclude", action="append", default=[])
    p.add_argument("--max-depth", type=int)


def overlap(x, y):
    return x == y or x in y.parents or y in x.parents


def check_layout(core, source):
    path = Path(source).expanduser().resolve(strict=True)
    core.require(path.is_dir(), "source must be a directory")
    core.require(not overlap(path, core.HOME.resolve()), "source overlaps DOCOS_HOME")
    return path


def identity(s):
    return [s.st_dev, s.st_ino]


def vault(core, name):
    root, cfg = core.member(name, core.registry()["projects"][name])
    core.require(cfg.get("external") and root == core.HOME.resolve() / "vaults" / cfg["id"],
                 "not an external project or vault moved")
    core.plain(core.HOME / "vaults")
    return root, cfg


def load(core, root):
    return core.read(root / ".docos" / "roots.json")["roots"]


def mappings(core, a):
    creating = a.command in ("create", "attach")
    path = check_layout(core, a.source) if hasattr(a, "source") else None
    name = core.valid(a.name or path.name)
    if creating:
        reg = core.registry()
        core.require(name not in reg["projects"], "project name already registered")
        cfg = dict(id=uuid4().hex, schema=1, profile="research", external=True)
        root = core.plain(core.HOME / "vaults") / cfg["id"]
        roots = {}
    else:
        root, cfg = vault(core, name)
        roots = load(core, root)
    op = getattr(a, "op", a.command)
    if path:
        alias = core.valid(a.alias or "main")
        if op == "rebind":
            item = roots[alias]
        else:
            core.require(alias not in roots, "alias already used")
            core.require(a.max_depth is None or a.max_depth >= 0, "negative depth")
            item = dict(id=uuid4().hex, indexed=False, exclude=a.exclude, depth=a.max_depth)
        for k, other in roots.items():
            if k != alias:
                core.require(not overlap(path, Path(other["path"])), "overlapping roots")
        current = identity(path.stat())
        if op == "rebind" and current != item["identity"]:
            # A replacement source must not inherit references or scan consent.
            item.update(id=uuid4().hex, indexed=False)
        item.update(path=str(path), identity=current)
        roots[alias] = item
    elif op == "remove":
        del roots[a.alias]
    elif op == "detach":
        roots.clear()
    if creating:
        root.mkdir(mode=0o700, parents=True)
        (root / ".docos").mkdir(mode=0o700)
        core.atomic(root / ".docos/project.json", cfg, True)
    if op != "list":
        core.atomic(root / ".docos/roots.json", dict(schema=1, roots=roots))
    if creating:
        reg["projects"][name] = dict(id=cfg["id"], path=str(root.resolve()))
        core.atomic(core.HOME / "registry.json", reg)
    return dict(project=name, project_id=cfg["id"], vault=str(root), roots=roots)


def inventory(core, item):
    path = check_layout(core, item["path"])
    core.require(str(path) == item["path"], "source path redirected")
    expected = item["identity"]
    files = {}
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

    def visit(fd, prefix, depth):
        before = os.fstat(fd)
        core.require(before.st_dev == expected[0], "nested mount requires a separate root")
        with os.scandir(fd) as listing:
            for entry in listing:
                name = entry.name
                if name.startswith(".") or name in SKIP or name.lower().endswith(SECRET):
                    continue
                rel = prefix + name
                if any(fnmatchcase(rel, pat) for pat in item["exclude"]):
                    continue
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    if item["depth"] is not None and depth >= item["depth"]:
                        continue
                    child = os.open(name, flags, dir_fd=fd)
                    try:
                        core.require(identity(os.fstat(child)) == identity(info), "directory replaced")
                        visit(child, rel + "/", depth + 1)
                    finally:
                        os.close(child)
                elif stat.S_ISREG(info.st_mode):
                    files[rel] = (info.st_size, info.st_mtime_ns)
        core.require(before.st_mtime_ns == os.fstat(fd).st_mtime_ns, "directory changed during scan")

    fd = os.open(path, flags)
    try:
        core.require(identity(os.fstat(fd)) == expected, "source replaced or unmounted")
        visit(fd, "", 0)
        core.require(identity(path.stat()) == expected and path.resolve() == path, "root changed")
    finally:
        os.close(fd)
    return files


def bounded_inventory(core, item):
    # A blocked filesystem call must not hold the parent's registry lock indefinitely.
    seconds = float(os.environ.get("DOCOS_SCAN_TIMEOUT", "60"))
    core.require(math.isfinite(seconds) and seconds > 0, "invalid DOCOS_SCAN_TIMEOUT")
    env = dict(os.environ, DOCOS_HOME=str(core.HOME))
    with tempfile.TemporaryFile(dir=core.HOME) as out:
        proc = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve())],
                                stdin=subprocess.PIPE, stdout=out, stderr=subprocess.PIPE,
                                env=env, close_fds=True, cwd=core.HOME)
        try:
            _, err = proc.communicate(json.dumps(item).encode(), timeout=seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                pass
            raise ValueError("source scan timed out after %gs" % seconds) from None
        core.require(proc.returncode == 0, err.decode(errors="replace").strip() or "scan failed")
        out.seek(0)
        return json.load(out)


def cache(core, root, item):
    core.require(core.ID.fullmatch(item["id"]), "invalid binding")
    return core.plain(root / ".docos" / (item["id"] + ".sqlite3"))


def snapshot(db, files=None):
    """Compare one row at a time. Only materialize the old tree for cached reads."""
    records = {}
    added = set(files) if files is not None else set()
    modified, missing = [], []
    stamp = None
    count = 0
    if db.exists():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
            con.execute("BEGIN")
            row = con.execute("SELECT stamp FROM snapshot").fetchone()
            if not row or not isinstance(row[0], str):
                raise sqlite3.DatabaseError("invalid snapshot")
            stamp = row[0]
            for path, size, mtime in con.execute("SELECT path,size,mtime FROM files"):
                if not isinstance(path, str) or not isinstance(size, int) or not isinstance(mtime, int):
                    raise sqlite3.DatabaseError("invalid snapshot")
                count += 1
                if files is None:
                    records[path] = [size, mtime]
                elif path not in files:
                    missing.append(path)
                else:
                    added.discard(path)
                    if files[path] != [size, mtime]:
                        modified.append(path)
    changes = dict(added=sorted(added), modified=sorted(modified), missing=sorted(missing))
    return records, stamp, count, changes


def persist(db, files, changes, stamp):
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY,size INTEGER,mtime INTEGER)")
        con.execute("CREATE TABLE IF NOT EXISTS snapshot(stamp TEXT)")
        con.execute("DELETE FROM snapshot")
        con.execute("INSERT INTO snapshot VALUES (?)", (stamp,))
        con.executemany("DELETE FROM files WHERE path=?", ((p,) for p in changes["missing"]))
        con.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?)",
                        ((p, *files[p]) for p in changes["added"] + changes["modified"]))


def rebuild(db, files, changes, stamp):
    # Only swap after a complete scan and a successful local transaction.
    if any(Path(str(db) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("database has transaction sidecars, refusing replacement")
    with tempfile.TemporaryDirectory(dir=db.parent) as folder:
        new = Path(folder) / "new.sqlite3"
        persist(new, files, changes, stamp)
        backup = db.with_name(db.name + ".damaged-" + uuid4().hex)
        os.link(db, backup)
        os.replace(new, db)
        return str(backup)


def cached_selection(db, key, query, limit, refs):
    """Bound cached results without materializing all paths in Python."""
    if not db.exists():
        return {}, None, 0, 0
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
        con.execute("BEGIN")
        row = con.execute("SELECT stamp FROM snapshot").fetchone()
        if not row or not isinstance(row[0], str):
            raise sqlite3.DatabaseError("invalid snapshot")
        count = con.execute("SELECT count(*) FROM files").fetchone()[0]
        match = ""
        if query:
            prefix = key.casefold() + ":"
            needle = query.casefold()
            con.create_function("matches_path", 1, lambda p: needle in prefix + p.casefold())
            match = " WHERE matches_path(path)"
        total = con.execute("SELECT count(*) FROM files" + match).fetchone()[0] if query else count
        rows = con.execute("SELECT path,size,mtime FROM files" + match + " ORDER BY path LIMIT ?",
                           (max(0, limit),))
        records = {p: [n, t] for p, n, t in rows}
        for path in refs:
            if path not in records:
                values = con.execute("SELECT size,mtime FROM files WHERE path=?", (path,)).fetchone()
                if values:
                    records[path] = list(values)
        return records, row[0], count, total


def sync(core, root, mode, alias=None, selection=None):
    roots = load(core, root)
    reports, entries = {}, {}
    selected = {alias: roots[alias]} if alias else roots
    for key, item in selected.items():
        report = reports[key] = dict(id=item["id"], state="registered", basis="size+mtime_ns")
        if not item["indexed"] and mode not in ("scan", "index"):
            continue
        state = None
        writing = mode in ("index", "refresh")
        try:
            db = cache(core, root, item)
            if writing:
                state = observations.begin(core, root, item["id"])
            elif mode == "cached":
                state = observations.read(core, root, item["id"])
            if mode == "cached" and selection is not None:
                query, limit, refs = selection
                records, stamp, count, total = cached_selection(db, key, query, limit, refs.get(key, ()))
                report.update(last_success=stamp, count=count, file_matches=total,
                              state="cached" if stamp else "unindexed")
                entries[key] = records
                continue
            damaged = False
            files = None
            if mode != "cached":
                try:
                    files = bounded_inventory(core, item)
                except (OSError, ValueError, RuntimeError) as exc:
                    report.update(state="unavailable", error=str(exc))
            try:
                old, stamp, count, changes = snapshot(db, files)
            except sqlite3.DatabaseError as exc:
                # A lock, I/O failure or permissions error is not proof of corruption.
                if not any(msg in str(exc).lower() for msg in (
                        "not a database", "malformed", "no such table", "no such column",
                        "invalid snapshot")):
                    raise
                report["index_error"] = str(exc)
                if files is None or mode not in ("index", "refresh"):
                    raise
                damaged = True
                stamp, count = None, 0
                changes = dict(added=sorted(files), modified=[], missing=[])
            report.update(last_success=stamp, count=count)
            if files is None:
                entries[key] = old
                if mode == "cached":
                    report["state"] = "cached" if stamp else "unindexed"
                continue
            if count and not files and (mode == "refresh" or (mode == "index" and not alias)):
                entries[key] = snapshot(db)[0]
                raise ValueError("previously populated root is empty, confirm with index --root " + key)
            now = datetime.now(timezone.utc).isoformat()
            if mode in ("index", "refresh"):
                if damaged:
                    core.require(files or (mode == "index" and alias), "empty source during recovery")
                    report["recovered_backup"] = rebuild(db, files, changes, now)
                else:
                    persist(db, files, changes, now)
                report["last_success"] = now
                if not item["indexed"]:
                    item["indexed"] = True
                    core.atomic(root / ".docos/roots.json", dict(schema=1, roots=roots))
            entries[key] = files
            report.update(state="preview" if mode in ("scan", "diff") else "current",
                          count=len(files), changes=changes)
        except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as exc:
            report.update(state="unavailable", error=str(exc))
        finally:
            if state is not None:
                if writing:
                    try:
                        observations.finish(core, root, state, report, entries.get(key, {}))
                    except (OSError, ValueError, RuntimeError) as exc:
                        # The durable checking marker remains until a successful retry.
                        state.update(availability="checking")
                        report.update(state="unavailable", error=str(exc))
                observations.annotate(state, report)
    return reports, entries


def run(core, a):
    if a.command in ("create", "attach", "root", "detach"):
        return mappings(core, a)
    root, cfg = vault(core, a.name)
    reports, _ = sync(core, root, a.command, a.alias)
    return dict(project=a.name, project_id=cfg["id"], roots=reports,
                ok=all(r["state"] != "unavailable" for r in reports.values()))


def references(core, root, args):
    reports, files = sync(core, root, "cached")
    refs = []
    for value in args:
        key, sep, path = value.partition(":")
        core.require(sep and path in files.get(key, {}), "source must be indexed: " + value)
        core.require(reports[key]["state"] == "cached", "source unavailable: " + value)
        generation = observations.bind(core, root, reports[key]["id"], path, files[key][path])
        refs.append(dict(binding=reports[key]["id"], alias=key, path=path, generation=generation,
                         version=files[key][path], observed=reports[key]["last_success"]))
    return refs


def reference_status(ref, reports, files):
    k = ref["alias"]
    r = reports.get(k)
    if not r or r["id"] != ref["binding"]:
        return "detached"
    if r["state"] not in ("current", "cached"):
        return "unknown"
    version = files[k].get(ref["path"])
    if not version:
        return "missing"
    return "stale" if list(version) != ref["version"] else r["state"]


def enrich(core, a, result):
    if a.workspace:
        members = core.read(core.wsfile(a.workspace))["projects"]
    else:
        members = {a.project: core.registry()["projects"][a.project]}
    matches = []
    total = 0
    for name, entry in members.items():
        root, cfg = core.member(name, entry)
        if not cfg.get("external"):
            continue
        vault(core, name)
        mode = "refresh" if a.command == "context" and not a.workspace and not a.cached else "cached"
        refs = {}
        for row in result["results"]:
            if row["project"] == name:
                for ref in row["meta"].get("sources", []):
                    refs.setdefault(ref["alias"], set()).add(ref["path"])
        reports, files = sync(core, root, mode, selection=(a.query, a.limit, refs))
        generations = observations.versions(core, root, reports, files, refs, mode == "refresh")
        for r in reports.values():
            if "changes" in r:
                r["changes"] = {k: len(v) for k, v in r["changes"].items()}
        result.setdefault("sources", {})[name] = reports
        for row in result["results"]:
            if row["project"] == name and "sources" in row["meta"]:
                row["source_status"] = []
                for ref in row["meta"]["sources"]:
                    status = reference_status(ref, reports, files)
                    current = generations.get((ref["alias"], ref["path"]))
                    if status in ("cached", "current") and ref.get("generation") and ref["generation"] != current:
                        status = "stale"
                    row["source_status"].append(status)
        for key in sorted(files):
            records = files[key]
            if mode == "cached":
                total += reports[key]["file_matches"]
            for path in sorted(records):
                size, mtime = records[path]
                if a.query.casefold() in (key + ":" + path).casefold():
                    if mode != "cached":
                        total += 1
                    if len(matches) >= a.limit:
                        continue
                    matches.append(dict(project=name, root=key, path=path, size=size,
                                        mtime_ns=mtime, state=reports[key]["state"]))
    if "sources" in result:
        result.update(file_matches=total, files=matches)
    return result

if __name__ == "__main__":
    # Private stat-only worker. No project mutations or inherited lock descriptors.
    import docos
    try:
        print(json.dumps(inventory(docos, json.load(sys.stdin)), separators=(",", ":")))
    except (ValueError, OSError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
