"""Local harness integration. Never invoke a harness or open a project."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

SOURCE = Path(__file__).resolve().parents[1]
MARK = ".docos-install.json"


def register(subs):
    actions = subs.add_parser("adapter").add_subparsers(dest="op", required=True)
    actions.add_parser("list")
    for op in ("detect", "doctor", "verify", "install", "uninstall", "update"):
        p = actions.add_parser(op)
        if op == "update":
            group = p.add_mutually_exclusive_group(required=True)
            group.add_argument("name", nargs="?")
            group.add_argument("--all", action="store_true")
        else:
            p.add_argument("name", nargs="?" if op in ("detect", "doctor") else None)
        if op == "install":
            p.add_argument("--mode", choices=("copy", "symlink"))


def profiles():
    for file in sorted((SOURCE / "adapters").glob("*.json")):
        data = json.loads(file.read_text(encoding="utf8"))
        if not (isinstance(data, dict) and data.get("schema") == 1
                and data.get("name") == file.stem and re.fullmatch("[a-z][a-z0-9-]*", file.stem)
                and data.get("protocol") == "agent-skills"
                and isinstance(data.get("requires"), list)
                and data.get("strategy") in ("copy", "symlink")
                and isinstance(data.get("commands"), list)
                and all(isinstance(c, str) and re.fullmatch(r"[\w.-]+", c) for c in data["commands"])
                and (data.get("home_env") is None or isinstance(data["home_env"], str))
                and (data.get("default_home") is None or isinstance(data["default_home"], str))):
            raise ValueError("invalid adapter profile: " + file.name)
        yield data


def target(profile):
    home = os.environ.get(profile.get("home_env") or "") or profile.get("default_home")
    if not home:
        return None
    root = Path(home).expanduser()
    if not root.is_absolute():
        raise ValueError("absolute harness home required")
    return root / "skills" / "docos"


def fingerprint(root):
    """Include extra files and empty directories so local additions block removal."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path == root / MARK:
            continue
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("unexpected entry: " + str(path))
        value = "dir" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
        digest.update(json.dumps([str(path.relative_to(root)), value, path.stat().st_mode]).encode())
    return digest.hexdigest()


def inspect_entry(dst, name, version):
    if dst is None:
        return "unconfigured", None
    if dst.is_symlink():
        if os.readlink(dst) != str(SOURCE):
            return "conflict", None
        return "current", "symlink"
    if not dst.exists():
        return "absent", None
    marker = dst / MARK
    if not marker.is_file() or marker.is_symlink():
        return "conflict", None
    try:
        meta = json.loads(marker.read_text(encoding="utf8"))
        if not isinstance(meta, dict) or meta.get("owner") != "docos:" + name:
            return "conflict", None
        if fingerprint(dst) != meta.get("digest"):
            return "modified", "copy"
        return ("current" if version == meta.get("version") else "outdated"), "copy"
    except ValueError:
        return "modified", "copy"


def copy_bundle(folder, name, version):
    for item in ("SKILL.md", "scripts", "references", "agents", "adapters"):
        src = SOURCE / item
        if src.is_symlink() or any(p.is_symlink() for p in src.rglob("*")):
            raise ValueError("symlink in source bundle")
        if src.is_dir():
            shutil.copytree(src, folder / item, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
        else:
            shutil.copy2(src, folder / item)
    meta = dict(owner="docos:" + name, version=version, digest=fingerprint(folder))
    (folder / MARK).write_text(json.dumps(meta), encoding="utf8")


def change(dst, name, version, state, mode, op):
    if state in ("conflict", "modified", "unconfigured"):
        raise ValueError(name + ": " + state + ", refused")
    if state == "absent" and op != "install":
        return "skipped"
    if state != "absent" and op == "install":
        return "unchanged"
    if mode == "symlink":
        if op == "uninstall":
            dst.unlink()
        elif op == "install":
            dst.symlink_to(SOURCE, target_is_directory=True)
        else:
            return "shared"
        return op
    # Stage on the same filesystem. Preserve the old copy if publishing fails.
    with tempfile.TemporaryDirectory(dir=dst.parent, prefix=".docos-stage-") as tmp:
        new = Path(tmp) / "new"
        if op != "uninstall":
            new.mkdir()
            copy_bundle(new, name, version)
        if inspect_entry(dst, name, version)[0] != state:
            raise ValueError("entry changed during operation")
        old = dst.parent / (Path(tmp).name + "-old")
        if state != "absent":
            dst.rename(old)
        try:
            if op != "uninstall":
                new.rename(dst)
        except OSError:
            if old.exists() and not os.path.lexists(dst):
                old.rename(dst)
            raise
        if old.exists():
            shutil.rmtree(old)
    return op


def capabilities(dst):
    """Local probes only. Host permissions and model routing require a live session."""
    def readable(rel):
        return bool(dst and (dst / rel).is_file() and os.access(dst / rel, os.R_OK))

    return dict(read_skill=readable("SKILL.md") and readable("references/operations.md"),
                read_scripts=readable("scripts/docos.py") and readable("scripts/docos_adapters.py")
                and readable("scripts/docos_external.py") and readable("scripts/docos_governance.py")
                and readable("scripts/docos_observations.py") and readable("scripts/docos_decisions.py")
                and readable("scripts/docos_context.py"),
                python3=shutil.which("python3"))


def run(a, version):
    catalog = configs = list(profiles())
    if a.op == "list":
        return dict(adapters=configs)
    selected = getattr(a, "name", None)
    if selected:
        configs = [c for c in configs if c["name"] == selected]
    if not configs:
        raise ValueError("unknown adapter or missing profiles")
    rows = []
    mutate = a.op in ("install", "update", "uninstall")
    if mutate and (SOURCE / MARK).exists():
        raise ValueError("manage adapters from the original DocOS CLI")
    for cfg in configs:
        name = cfg["name"]
        row = dict(name=name, ok=True)
        rows.append(row)
        try:
            dst = target(cfg)
            state, mode = inspect_entry(dst, name, version)
            row.update(path=str(dst) if dst else None, state=state, mode=mode,
                       executable=next((shutil.which(c) for c in cfg["commands"] if shutil.which(c)), None),
                       home_exists=bool(dst and dst.parent.parent.is_dir()),
                       required=cfg["requires"], runtime_verified=False)
            if mutate and not (not selected and state in ("absent", "unconfigured")):
                if dst and any(other["name"] != name and target(other) and
                               target(other).parent.resolve() == dst.parent.resolve()
                               for other in catalog):
                    raise ValueError("multiple adapters share this destination")
                if dst and a.op == "install":
                    if SOURCE in dst.parent.resolve().parents or dst.parent.resolve() == SOURCE:
                        raise ValueError("destination inside source")
                    dst.parent.mkdir(parents=True, exist_ok=True)
                requested = getattr(a, "mode", None)
                if requested and mode and requested != mode:
                    raise ValueError("uninstall before switching modes")
                row["action"] = change(dst, name, version, state, mode or requested or cfg["strategy"], a.op)
                state, mode = inspect_entry(dst, name, version)
                row.update(state=state, mode=mode)
            if state in ("current", "outdated"):
                row["local"] = capabilities(dst)
            if a.op != "detect":
                if state == "current":
                    probe = row["local"]
                    row["ok"] = bool(probe["read_skill"] and probe["read_scripts"] and probe["python3"])
                else:
                    row["ok"] = (state in ("absent", "unconfigured") and
                                 (not selected or a.op == "uninstall"))
        except (OSError, ValueError, RuntimeError) as exc:
            row.update(ok=False, error=str(exc))
    return dict(ok=all(r["ok"] for r in rows), version=version, adapters=rows)
