"""Check the signed base archive and both dependency lists in the lab ARM64 guest."""

import argparse
import io
import json
import tarfile
import tempfile
from pathlib import Path

from comparison import study
from deploy import assets, pack
from deploy import bundle as packages
from deploy.common import file_sha, json_text, publish, require
from deploy.lab.verify import linux

HERE = Path(__file__).resolve().parent


def full_run(folder, pool):
    inventory = packages.inventory("packages")
    with tarfile.open(folder / "packages.tar", "x", format=tarfile.GNU_FORMAT) as archive:
        for name, (size, sha, _) in inventory.items():
            path = pool / name
            require(packages.matches(path, size, sha), "Expected a verified package " + name)
            entry = tarfile.TarInfo(name)
            entry.size = size
            with path.open("rb") as stream:
                archive.addfile(entry, stream)
    image, _, _ = study.kernel(True)
    study.blank_file(folder / "home.img", 14336)
    print("Booting full offline test", flush=True)
    study.boot(
        folder,
        "shared",
        study.acceleration(),
        840,
        image_dir=image,
        output_mib=16,
        gpu_no_reset=True,
        packages=True,
    )
    result = study.collect(folder, "shared")
    return result


def run(folder, cache, dbs, pool=None):
    pins = json.loads((HERE / "packages.json").read_text())
    pins.update(json.loads((HERE.parent / "arch.json").read_text()))
    archive = study.WORK / "src/omarchy.tar.gz"
    require(file_sha(archive) == study.LOCK["omarchy"]["sha256"], "Expected the pinned Omarchy archive")
    with study.guest_archive(folder) as (bundle, add, inputs):

        def data(name, source):
            key = "data/" + name
            metadata = tarfile.TarInfo(key)
            if isinstance(source, bytes):
                import hashlib

                inputs[key] = hashlib.sha256(source).hexdigest()
                metadata.size = len(source)
                bundle.addfile(metadata, io.BytesIO(source))
            else:
                require(file_sha(source) == pins[name]["sha256"], "Incorrect package input " + name)
                inputs[key] = pins[name]["sha256"]
                metadata.size = source.stat().st_size
                with source.open("rb") as f:
                    bundle.addfile(metadata, f)

        add(study.ROOT / "vm/guest/init", "guest/init")
        for name in ("clockcheck.py", "write-report.sh"):
            add(study.ROOT / "mobile" / name, "guest/" + name)
        add(HERE / "init.sh", "guest/start.sh")
        add(HERE / "packages.py", "guest/packages.py")
        if pool:
            add(HERE / "userspace.py", "guest/userspace.py")
            add(HERE / "probe.py", "guest/probe.py")
        for key in assets.GROUPS["linux"]:
            data(assets.CATALOG[key]["name"], assets.read(cache, key))
        tool = pack.build()
        publish(folder / "yingtian.pyz", tool)
        data("yingtian.pyz", tool)
        for k in pins:
            data(k, dbs / k)
        with tarfile.open(archive) as tar:
            (entry,) = [p for p in tar if p.name.endswith("/install/omarchy-aarch64-android.packages")]
            data("android.packages", tar.extractfile(entry).read())
    result = full_run(folder, pool) if pool else study.execute(folder, inputs, "shared")
    publish(folder / "resolver.json", json_text(result))
    summary = linux(result, full=bool(pool))
    if summary:
        publish(folder / "linux.json", json_text(summary))
    print("Verified", len(result["packages"]), "packages in plan, signed base, inventory and staged release")
    if summary:
        print(
            "Verified signatures",
            summary["userspace"]["verified"],
            "probes",
            len(summary["userspace"]["probes"]),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dbs", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=assets.DEFAULT_CACHE)
    parser.add_argument(
        "--pool", type=Path, help="also check every package signature and assemble a disposable /usr tree"
    )
    args = parser.parse_args()
    folder = study.WORK / "results"
    folder.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(dir=folder, prefix="deploy-deps-"))
    print("Run directory", temp, flush=True)
    try:
        run(temp, args.cache, args.dbs, args.pool)
    finally:
        for name in ("home.img", "input.tar", "packages.tar"):
            (temp / name).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
