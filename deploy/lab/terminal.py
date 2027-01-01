"""Wrapper around the comparison workload. Only used inside the diskless lab."""

import json
import os
import pty
import select
import subprocess
import sys
import tempfile
from pathlib import Path

import hybrid
from clockcheck import guard, require


def main():
    guard(("resume",))
    cli = [sys.executable, "-I", "-B", "/lab/guest/yingtian.pyz"]
    opts = {"user": 65534, "group": 65534, "extra_groups": [], "cwd": "/tmp", "text": True}
    cmd = [*cli, "linux-check", "--pair"]
    refusal = subprocess.run(cmd, input="", capture_output=True, timeout=5, check=False, **opts)
    require(refusal.returncode == 2 and "交互终端" in refusal.stderr, "noninteractive pair should be refused")

    def sample(action):
        master, slave = pty.openpty()
        with subprocess.Popen(cmd, stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opts) as p:
            os.close(slave)
            try:
                require(select.select([p.stderr], [], [], 6)[0], "no prompt")
                require(p.stderr.readline().startswith("第一次采样完成"), "no first snapshot")
                status = Path("/proc", str(p.pid), "status").read_text().splitlines()
                uid = next(s for s in status if s.startswith("Uid:")).split()[1:]
                require(uid == ["65534"] * 4, "unprivileged process expected")
                require(
                    int(next(s for s in status if s.startswith("CapEff:")).split()[1], 16) == 0,
                    "effective privileges",
                )
                action()
                os.write(master, b"\n")
                text, err = p.communicate(timeout=8)
                require(not p.returncode and not err, "sampling failed")
                return json.loads(text)
            finally:
                os.close(master)
                if p.poll() is None:
                    p.terminate()

    initial = sample(lambda: None)
    test = sample(hybrid.main)
    with tempfile.NamedTemporaryFile(dir="/tmp", mode="w") as f:
        json.dump(test, f)
        f.flush()
        review = subprocess.run(
            [*cli, "linux-review", f.name, "--json"], check=True, capture_output=True, text=True, timeout=5
        )
    summary = json.loads(review.stdout)
    require(summary["counter_delta"] == test["comparison"]["counter_delta"], "CLI review is inconsistent")
    result_file = Path("/out/mobile.json")
    result = json.loads(result_file.read_text())
    abi = subprocess.run([*cli, "linux-libs", "--json"], check=False, capture_output=True, timeout=10, **opts)
    result["terminal"] = dict(
        venus={"exit": abi.returncode, "result": json.loads(abi.stdout)},
        uid=65534,
        capabilities=0,
        no_tty=refusal.returncode,
        initial_control=initial["comparison"]["suspend"],
        **test["comparison"],
    )
    result_file.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
