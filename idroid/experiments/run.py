#!/usr/bin/env python3
"""Run only the independent, pinned host experiments. Network reads require --fetch."""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(name, *args):
    print("==", name, flush=True)
    path = ROOT / "experiments" / (name + ".py")
    subprocess.run([sys.executable, "-B", str(path), *args], cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="read missing public source files from GitHub")
    args = parser.parse_args()
    fetch = ["--fetch"] if args.fetch else []
    run("sources", *fetch)
    if args.fetch:
        run("heap_inputs", *fetch)
    run("replay", *fetch)
    run("foldora", *fetch)
    run("pulls", *fetch)
    for name in ("host", "policy", "desktop", "scales", "overlay", "heap", "overlap"):
        run(name)
