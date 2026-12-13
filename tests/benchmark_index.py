"""Opt-in CLI benchmark on real, empty files in an isolated directory."""
import argparse
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

DEFAULT = Path(__file__).resolve().parents[1] / "skills/docos/scripts/docos.py"


def measure(cli, root, count):
    env = dict(os.environ, DOCOS_HOME=str(root / "state"))
    def run(*args):
        start = time.perf_counter()
        raw = subprocess.check_output([sys.executable, cli, *args], env=env)
        elapsed = time.perf_counter() - start
        print(args[0], round(elapsed, 3), "s", flush=True)
        return json.loads(raw)
    run("attach", root / "src", "--name", "P")
    assert run("index", "P")["roots"]["main"]["count"] == count
    delta = run("refresh", "P")["roots"]["main"]["changes"]
    assert not any(delta.values())
    (root / "src/0/0.txt").write_text("x")
    assert run("refresh", "P")["roots"]["main"]["changes"]["modified"] == ["0/0.txt"]
    assert run("search", ".txt", "--project", "P")["file_matches"] == count
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    print("peak child MiB", round(peak / (1048576 if sys.platform == "darwin" else 1024), 2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cli", type=Path, default=DEFAULT)
    p.add_argument("--count", type=int, default=100000)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for n in range(args.count):
            if n % 1000 == 0:
                d = root / "src" / str(n // 1000)
                d.mkdir(parents=True)
            (d / (str(n) + ".txt")).touch()
        measure(args.cli, root, args.count)
