"""Opt-in governance read benchmark using generated records based on a real CLI proposal."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

CLI = Path(__file__).resolve().parents[1] / "skills/docos/scripts/docos.py"


def run(count):
    with tempfile.TemporaryDirectory(prefix="docos-governance-") as tmp:
        base = Path(tmp)
        env = dict(os.environ, DOCOS_HOME=str(base / "state"))

        def cmd(*args):
            return json.loads(subprocess.check_output([sys.executable, CLI, *args], cwd=base, env=env))

        cmd("init", "test")
        doc = cmd("capture", "test", "judgment", "test", "unchanged")
        cmd("propose", "--path", "test", doc["meta"]["id"], "draft",
            "--author", "test", "--reason", "benchmark", "--base-revision", doc["revision"])
        folder = base / "test/.docos/governance"
        record = json.loads(next(folder.glob("*.json")).read_text())
        for i in range(1, count):
            record.pop("checksum")
            record.update(id="%032x" % i, field="field-%d" % (i % 100))
            record["checksum"] = hashlib.sha256(json.dumps(record, ensure_ascii=False,
                                                           sort_keys=True).encode()).hexdigest()
            (folder / (record["id"] + ".json")).write_text(json.dumps(record))
        for op in (("status",), ("proposals", "list"), ("review",)):
            start = time.perf_counter()
            result = cmd(*op, "--path", "test")
            elapsed = round(time.perf_counter() - start, 3)
            if op[0] == "review":
                assert result["required"] == 0
            else:
                assert result.get("counts", result.get("proposals"))["pending"] == count
            print(*op, count, elapsed, "s", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=10000)
    run(parser.parse_args().count)
