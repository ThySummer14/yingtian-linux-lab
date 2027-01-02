"""Build a disposable, offline ARM64 guest around the pinned Ubuntu /usr and /etc."""

import hashlib
import tempfile
from pathlib import Path

from deploy import milin, pack
from deploy.common import file_sha, publish, require

HERE = Path(__file__).resolve().parent


DRIVERS = ("start.sh", "probe.py", "app.py", "scene.py", "art.py", "view.py", "weston.py")


def driver_digests():
    root = HERE.parents[1]
    paths = {"guest/init": root / "vm/guest/init"}
    paths.update({"guest/" + s: root / "mobile" / s for s in ("clockcheck.py", "write-report.sh")})
    paths.update({"guest/" + s: HERE / s for s in DRIVERS})
    return {
        **{k: file_sha(p) for k, p in paths.items()},
        "guest/yingtian.pyz": hashlib.sha256(pack.build()).hexdigest(),
    }


def prepare(sources, target):
    digest = hashlib.sha256()
    with target.open("xb") as output:
        for name in milin.PARTS:
            single = hashlib.sha256()
            size, sha = milin.FILES[name]
            path = sources / name
            require(
                path.is_file() and not path.is_symlink() and path.stat().st_size == size,
                "Unexpected system volume",
            )
            with path.open("rb") as f:
                for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
                    single.update(chunk)
                    digest.update(chunk)
                    output.write(chunk)
            require(single.hexdigest() == sha, "Volume digest mismatch")
        require(digest.hexdigest() == milin.ROOTFS, "System digest mismatch")
        output.write(bytes(-output.tell() % 512))


def run(release):
    from comparison import study

    require(release.is_dir() and not release.is_symlink(), "Expected the original release directory")
    with tempfile.TemporaryDirectory(prefix="milin-apps-", dir=study.WORK) as tmp:
        scratch = Path(tmp)
        prepare(release, scratch / "packages.tar")
        image, _, _ = study.kernel(True)
        study.blank_file(scratch / "home.img", 14336)
        with study.guest_archive(scratch) as (_, add, inputs):
            add(study.ROOT / "vm/guest/init", "guest/init")
            for name in ("clockcheck.py", "write-report.sh"):
                add(study.ROOT / "mobile" / name, "guest/" + name)
            for name in DRIVERS:
                add(HERE / name, "guest/" + name)
            publish(scratch / "yingtian.pyz", pack.build())
            add(scratch / "yingtian.pyz", "guest/yingtian.pyz")
        require(inputs == driver_digests(), "Unexpected guest inputs")
        try:
            study.boot(
                scratch,
                "shared",
                study.acceleration(),
                720,
                image_dir=image,
                output_mib=16,
                gpu_no_reset=True,
                packages=True,
            )
            result = study.collect(scratch, "shared")
        except (SystemExit, Exception):
            log = scratch / "shared.log"
            if log.is_file():
                for msg in log.read_text(errors="replace").splitlines():
                    if msg.startswith(
                        (
                            "MILIN_",
                            "viewport ",
                            "RuntimeError: ",
                            "AssertionError",
                            "CalledProcessError: ",
                            '  File "/lab/guest/',
                            '  File "/app.py',
                        )
                    ):
                        print(msg[:140])
            raise
        return {"rootfs": milin.ROOTFS, "inputs": inputs, "result": result}
