"""Run the actual single-file tool and suspend the already-running comparison desktop."""

import argparse
import tempfile
from pathlib import Path

from comparison import study, verify
from deploy import pack
from deploy.common import json_text, publish, require


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track", choices=("stable", "edge"), default="edge")
    track = parser.parse_args().track
    base = study.WORK / "results"
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=base, prefix="deploy-desktop-"))
    print("Run directory", folder, flush=True)
    packfile = folder / "yingtian.pyz"
    packfile.write_bytes(pack.build())
    study.artifacts(False)
    sources = folder / "selected"
    study.release(sources)

    def add_cli(add):
        add(Path(__file__).with_name("terminal.py"), "guest/combined.py")
        add(packfile, "guest/yingtian.pyz")

    result = study.desktop(folder / track, sources, track, False, harness=add_cli)
    verify.check_desktop(result, track)
    evidence = result["terminal"]
    require(
        evidence["counter_delta"] == result["witness"]["counter_delta"] == {"success": 2, "fail": 0},
        "counter mismatch",
    )
    require(evidence["uid"] == 65534 and evidence["initial_control"] == "none-recorded", "unexpected baseline")
    report = {"track": track, "terminal": evidence, "comparison_desktop_verified": True}
    from deploy.lab.verify import desktop

    desktop(report, track)
    publish(folder / "desktop.json", json_text(report))
    print(json_text(report))


if __name__ == "__main__":
    main()
