"""Drive a synthetic Wayland client through a private QMP socket, never host inputs."""

import hashlib
import json
import mmap
import time

from deploy.common import file_sha, publish, read_json, regular, require
from .disk import HERE

TABLE = HERE / "frames.json"
REFERENCE = "898765de4aea9a237e26b3db70581527bd5706711355070fb498b74850f7f6e5"
SHADES = (bytes.fromhex("101d2f"), bytes.fromhex("073d39"))


def frames(case):
    require(file_sha(TABLE) == REFERENCE, "The reference frame set changed")
    return read_json(TABLE)[f"{case.page // 1024}k-{case.width}"]


def raster(path, width, height, index, workers):
    """Hash all RGB bytes. The single pixel only filters earlier compositor frames."""
    prefix = f"P6\n{width} {height}\n255\n".encode()
    pixels = width * height * 3
    require(
        regular(path) and path.stat().st_size == len(prefix) + pixels and height % 16 == 0,
        "Unexpected dimensions or incomplete scanout",
    )
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        require(data[: len(prefix)] == prefix, "Expected an unmodified QEMU RGB framebuffer")
        pos = len(prefix) + (width * (height // 10) + width // 10) * 3
        if data[pos : pos + 3] != SHADES[index]:
            return None
        size = pixels // 16
        with memoryview(data) as view:

            def stripe(i):
                return hashlib.sha256(view[i : i + size]).digest()

            strips = range(len(prefix), len(data), size)
            collect = workers.map if workers else map
            return hashlib.sha256(b"".join(collect(stripe, strips))).hexdigest()


class Controls:
    """A QMP channel carried over an inherited socket pair."""

    def __init__(self, stream):
        self.stream = stream
        self.keys = []

    def call(self, name, **args):
        self.stream.write((json.dumps({"execute": name, "arguments": args}) + "\n").encode())
        self.stream.flush()
        while True:
            reply = json.loads(self.stream.readline())
            if "event" not in reply:
                require(reply == {"return": {}}, "Virtual display command failed: " + name)
                return

    def start(self):
        require("QMP" in json.loads(self.stream.readline()), "Expected QMP greeting")
        self.call("qmp_capabilities")

    def key(self, code):
        require(code == ("n", "q", "f12")[len(self.keys)], "Unexpected virtual key order")
        self.call(
            "input-send-event",
            events=[
                {"type": "key", "data": {"key": {"type": "qcode", "data": code}, "down": flag}}
                for flag in (True, False)
            ],
        )
        self.keys.append(code)


class Screen(Controls):
    """Do not send the next key until the prior frame is visible outside the guest."""

    def __init__(self, stream, folder, case, workers, export, clock):
        super().__init__(stream)
        self.folder = folder
        self.case = case
        self.workers = workers
        self.export = export
        self.clock = clock
        self.expected = frames(case)
        self.count = 0
        self.flushed = False
        self.pending = False
        self.captures = 0

    def message(self, marker):
        if marker in ("terminal open", "keyboard n"):
            require(
                not self.pending and self.count == int(marker == "keyboard n"),
                "Unexpected terminal transition",
            )
            self.pending = True
        elif marker == "terminal closed":
            require(self.count == 2, "The terminal closed before both frames were verified")
            self.key("f12")

    def capture(self):
        if not (self.pending and self.flushed):
            return
        self.flushed = False
        self.captures += 1
        path = self.folder / f"screen-{self.count}.ppm"
        self.call("screendump", filename=path.name)
        found = raster(path, self.case.width, self.case.height, self.count, self.workers)
        if found != self.expected[self.count]["rgb16"]:
            # A flush can belong to a partial draw. Wait for the next GPU event, never poll the disk.
            return
        self.clock[f"frame{self.count}"] = time.perf_counter_ns()
        self.key(("n", "q")[self.count])
        self.pending = False
        self.count += 1

    def finish(self):
        require(self.keys == ["n", "q", "f12"] and self.count == 2, "Missing screen or key event")
        if self.export:
            for n, item in enumerate(self.expected):
                sample = self.folder / f"screen-{n}.ppm"
                require(file_sha(sample) == item["ppm_sha256"], "Unexpected PPM image")
                publish(self.export / f"{self.case.name}-{n}.ppm", sample.read_bytes())
        return {"keys": self.keys, "rgb16": [f["rgb16"] for f in self.expected]}
