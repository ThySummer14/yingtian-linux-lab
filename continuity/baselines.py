"""Cross-check results that span several independent, pinned experiments."""

from pathlib import Path

from deploy import milin
from deploy.common import file_sha, json_text, read_json, require

from .board import __main__ as board
from .board import firmware as board_firmware
from .boot import bench as boot_bench
from .bringup import __main__ as bringup
from .handoff import __main__ as handoff
from .ipc import __main__ as ipc
from .maskprobe import __main__ as maskprobe
from .memory_types import __main__ as memory_types
from .milin_apps import __main__ as applications
from .milin_console import __main__ as console
from .milin_launch import __main__ as launcher
from .milin_wire import verify as protocol
from .native_buffer import __main__ as native_buffer
from .panel import __main__ as panel
from .panel_size import __main__ as panel_size
from .portal import __main__ as receivers
from .portal_display import __main__ as display
from .portal_input import __main__ as stylus
from .portal_orientation import __main__ as orientation
from .portal_orientation import candidate as pen_candidate
from .present import __main__ as present
from .reims import composition
from .timing import __main__ as timing
from .transient import __main__ as transient
from .uefi import __main__ as uefi
from .ufs import __main__ as ufs
from .window import __main__ as window
from .xring import __main__ as xring

HERE = Path(__file__).resolve().parent


def check_bridges(wire, kwin, portal, pen, screen):
    src = wire["source_sha256"]
    fixtures = wire["fixtures"]
    archive = "kwin-6.6.7-milin-source.tar.gz"
    require(
        src == protocol.PINS == portal["milin_wire_sha256"] == pen["milin_sha256"] == screen["milin_sha256"]
        and src[archive] == kwin["sha256"][archive]
        and all(kwin["sha256"][part] == milin.FILES[part][1] for part in (*milin.PARTS, "support.tar.gz"))
        and kwin["runtime_import"] == "untested"
        and kwin["rootfs"]["kwin"]["w2"] == kwin["preprocessed"]["target"] == 1
        and kwin["preprocessed"]["standard"] == 0x3140,
        "米粒版本或图像导入参数不一致。",
    )
    require(
        fixtures["producer"] == fixtures["daemon"] == fixtures["consumer"] != fixtures["upstream"]
        and wire["physical_gpu_tested"] is False
        and wire["synthetic"]["delayed_fences"] == wire["synthetic"]["frames"] == 12,
        "米粒三端的协议或同步记录不一致。",
    )
    descriptor_tests = [
        [n, sender, receiver, int(sender == receiver), 0 if sender == receiver else n * (100 if sender else 28)]
        for n in (1, 2, 8)
        for sender in (0, 1)
        for receiver in (0, 1)
    ]
    sample = pen["per_revision"]
    require(
        portal["device_tested"] is False
        and portal["full_handshake"] is False
        and pen["hardware"] is False
        and pen["installed"] is False
        and portal["each_revision"]["manifest"] == descriptor_tests
        and pen["portal_trace_sha256"].keys() == portal["portal"].keys()
        and portal["source_sha256"] == receivers.PINS
        and pen["portal_sha256"]
        == {k: v for k, v in portal["source_sha256"].items() if k.startswith(("old/", "new/"))}
        and [d["portal_transform"] for d in sample["directions"]]
        == portal["each_revision"]["orientation_codes"]
        and sample["pressure_eighths"] == list(range(1, 8))
        and sample["terminal_resets"] == stylus.RESETS,
        "Portal 的协议对照与笔输入记录不一致。",
    )
    revisions = [commit for commit, _ in receivers.PORTAL.values()]
    sources = ("old/" + receivers.CPP, "new/" + receivers.CPP, "new/" + receivers.RUST)
    require(
        screen["installable"] is False
        and screen["physical_gpu"] is False
        and screen["android_fences"] is False
        and screen["milin"] == "v1.0"
        and portal["release"] == pen["release"] == "MilinOS " + screen["milin"]
        and screen["portal_receivers"] == revisions
        and set(revisions) == portal["portal"].keys()
        and screen["size_control_revision"] == receivers.PORTAL["new"][0]
        and screen["portal_sha256"] == {name: pen["portal_sha256"][name] for name in sources}
        and screen["entry_bytes"] == {"milin": 100, "portal": 28, "required_zero_tail": 72}
        and portal["each_revision"]["status_and_received_fd"] == [[0, 1], [0, 0], [1, 0]],
        "Portal 显示转换与收发端的版本、尺寸或完成信号不一致。",
    )
    check_display(screen)


def check_display(screen):
    # Reuse the live trace parser without compiling native code or rerunning the transport.
    sizes = [[8192, 5120], [16384, 16384], [20480, 32768]]
    layouts = [list(row) + limits for row, limits in zip(display.LAYOUTS, sizes)]
    require(screen["layouts"] == layouts, "Portal 图像布局不一致。")
    sample = screen["per_revision"]
    lines = [f"B {row[0]} {max(row[-2:])}" for row in layouts]
    lines.extend(f"C {code} {fd}" for code, fd in sample["direct_no_fd_status_and_milin_result"])
    for epoch, slots, order in sample["sessions"]:
        lines.extend(f"A {epoch} {slots} {frame} {slot}" for frame, slot in enumerate(order, 1))
    lines.extend("M " + name for name in sample["rejected_manifests"])
    lines.extend("F " + name for name in sample["rejected_completions"])
    counts = sample["fd_sets"]
    lines.append(f"FD {counts['last'] + 1} {counts['compared']} {counts['different']}")
    expected = display.parse(("\n".join(lines) + "\n").encode("ascii"), sizes)
    require(json_text(sample) == json_text(expected), "Portal 帧回读或资源回收记录不完整。")


def check_surfaces(heaps, allocation, order):
    pins = allocation["source"]["revisions"]
    records = order["pr6343"]["records"]
    require(
        pins["v0.15.2"] == heaps["official"]
        and pins["pr5409"] == heaps["pr5409"]
        and allocation["repeats"] == 3
        and allocation["successful_scenes"] == 24
        and allocation["rejected_queries"] == 12
        and allocation["normal_readbacks"] == 240
        and allocation["no_blend_controls"] == 24
        and allocation["zero_live_resources_at_device_teardown"] is True
        and order["fixture_sha256"] == file_sha(HERE / "order/replay.mm")
        and records["stock"] == order["parent"]["records"]["stock"]
        and records["stock"][4:6] == records["deny_read"][4:6] == [17, 84]
        and records["simulated"][4:6] == [84, 84]
        and records["deny_write"][4:6] == [17, 17],
        "纹理分配、私有副本或读写顺序的对照记录不完整。",
    )


def check_display_inputs(frames, mode, memory):
    release = frames["release"]
    require(
        release == "v0.15.2"
        and frames["inputs"]["idroid.tar.gz"]
        == mode["archives"][release]["commit"]
        == memory["source"]["release"],
        "窗口、分辨率和纹理实验的基础版本不一致。",
    )
    width, height = mode["display"][:2]
    rows = {row[0]: row[2] for row in mode[release]["rows"]}
    auto = list(map(int, rows["auto"].split("x")))
    sizes = [[width, height], [height, width], auto]
    require(
        frames["sizes"]["wide"] == sizes[0]
        and frames["sizes"]["tall"] == sizes[1]
        and all(
            [row[:2] for row in memory[key]["panel"]] == [s for s in sizes for _ in range(2)]
            for key in (release, "pr6441")
        ),
        "显示和内存对照使用的尺寸不一致。",
    )


def check(heaps):
    def checked(module):
        data = read_json(module.SAVED)
        module.verify(data)
        return data

    frames = checked(window)
    check_display_inputs(frames, checked(panel_size), checked(transient))
    ipc.compare(frames, checked(ipc))
    for module in (
        composition,
        orientation,
        pen_candidate,
        uefi,
        ufs,  # Includes the stock, firmware-boot and self-built kernel records.
        boot_bench,
        board,
        board_firmware,
        bringup,
        xring,
        handoff,
        timing,
        present,
        panel,
        native_buffer,
        maskprobe,
        console,
        launcher,
        applications,
        memory_types,
    ):
        checked(module)

    def evidence(name):
        return read_json(HERE / name / "evidence.json")

    check_bridges(
        *(
            evidence(name)
            for name in ("milin_wire", "milin_graphics", "portal", "portal_input", "portal_display")
        )
    )
    check_surfaces(heaps, evidence("allocation"), evidence("order"))
