"""Read public project records without importing their scripts."""

import hashlib
import re

from continuity.board.build import MICODE, XRING
from deploy.common import file_sha, read_json, require

REVISIONS = {
    "MiCode": MICODE,
    "UniXNU-XRING": XRING,
    "iig-port": "ea6d147d668ca15d490da638012243fcd705f30d",
    "UniXNU": "bd69c18a676cbd106c6b0ec2ca0903cbbac884a1",
    "LLVM": "llvmorg-21.1.0",
}
INDEX = "a457127f828c55ffbfe9d8e85cafb68aa24b73a6c0fc731c4bb4d7c931417b3c"
STAGES = "04806c3d6f9404d7fb05463db236d6e1fea0065d323ee6c843e9a40e66f29040"
ZIG_SOURCES = "9d18fafb3922775eeb291b498accc46b2a292904bcbd253267b93823a7d8ac85"
IIG_SOURCES = "3f11f7007371b7bfb48e35ba27f71df8851d844022203d052d98a8f8591b9a4c"


def check_set(folder, paths, expected):
    lines = [f"{file_sha(p)}  {p.relative_to(folder).as_posix()}\n" for p in sorted(paths)]
    digest = hashlib.sha256("".join(lines).encode()).hexdigest()
    require(digest == expected, f"Input mismatch in {folder.name}")
    return digest


def catalog(root):
    stages = root / "stages"
    index = stages / "index.json"
    require(file_sha(index) == INDEX, "Expected the pinned UniXNU-XRING index")
    files = [
        p
        for p in stages.rglob("*")
        if p.is_file() and p.suffix in {".py", ".json", ".c", ".cpp", ".zig", ".sh", ".txt"}
    ]
    check_set(stages, files, STAGES)
    info = read_json(index)
    items = info["stages"]
    listed = {row["id"] for row in items}
    dirs = {p.name.upper() for p in stages.iterdir() if p.is_dir() and re.fullmatch("[234][a-z]", p.name)}
    evidence = {stages / path for row in items for path in row["evidence"]}
    code = {stages / row["code"] for row in items}
    require(code | evidence <= set(files), "Missing stage files")
    for stage in dirs - listed:
        require(stages / stage.lower() / "results.json" in files, "Missing non-indexed report")
    gaps = {dep: sorted(row["id"] for row in items if dep in row["uses"]) for dep in dirs - listed}
    links = {dep for row in items for dep in row["uses"]}
    require(links <= dirs | {"2A"}, "Unresolved dependency")
    upstream = root / "research/uefi.json"
    require(
        file_sha(upstream) == "c61746a8fdd694834504c583fff0b3e02993dc0bbd0fe9c09bde11720ac33939",
        "Unexpected reference UEFI trace",
    )
    efi = read_json(upstream)
    pad = next(case for case in efi["cases"] if case["case"] == "q81a")
    require(
        "source=embedded-test-only" in pad["serial"]
        and "board=Q81A banks=3 fixed=31 gic=match" in pad["serial"],
        "Unrecognized OTA sample",
    )
    syntax = read_json(stages / "3g/checks.json")
    link = read_json(stages / "3j/checks.json")
    review = read_json(stages / "4h/checks.json")
    cache = read_json(stages / "4l/result.json")
    return {
        "stages_sha256": STAGES,
        "stage_files": len(files),
        "directories": len(dirs),
        "indexed": len(listed),
        "code_files": len(code),
        "evidence_files": len(evidence),
        "unlisted_and_used_by": gaps,
        "2A_probe": efi["images"]["yingtian-probe"]["sha256"],
        "2A_embedded_ota_fixed_ranges": 31,
        "3G_syntax_exit": [syntax[k]["syntax_exit"] for k in ("mig", "iig")],
        "3J_stub_link_exit": link["link_exits"]["valid"],
        "3J_target_executed": link["target_executed"],
        "4H_blocked": sorted(k for k, v in review["blocked_claims"].items() if v == "not_established"),
        "4L_stamp_failure": cache["original"]["stamp_write_failure_retry_A"],
        "devices": info["physical_devices_tested"],
        "macos_booted": info["macos_booted"],
        "handoff": info["handoff_performed"],
    }
