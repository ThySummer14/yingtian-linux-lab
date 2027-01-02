"""Compile only the pinned upstream type-table and mask functions, without a Vulkan runtime."""

import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

from deploy.common import file_sha, read_json, regular, require

HERE = Path(__file__).resolve().parent
MANIFEST = "ed5b063f222a168c1b8f94967926433a46a55346e8c72ce0b2720f9683b06917"
SOURCES = read_json(HERE / "sources.json")
REPORTED = read_json(HERE / "reported.json")
WORKFLOW = ".github/workflows/build-malibridge.yml"
VERSIONS = ("v0.5", "v0.5.2", "v0.5.3", "droidspaces", "head")
MODES = ("table", "alternate_type1", "no_strategy", "no_coherence")
RESOURCES = (
    "image",
    "plain",
    "upload",
    "indirect",
    "upload_no_sharing",
    "indirect_no_sharing",
    "lazy_only",
    "empty",
)
MASKS = (0x1040, 0x4100, 3, 0x1040, 3, 0x1040, 4, 0)
FLAGS = (7, 11, 17, *([7] * 6), *([11] * 6), *([17] * 6), 33)
USAGES = ("storage", "src", "indirect", "indirect_dst", "texel")


def source_urls():
    require(file_sha(HERE / "sources.json") == MANIFEST, "Unexpected source manifest")
    for key, entry in SOURCES.items():
        for path in entry["sha256"]:
            yield (
                f"{key}/{path}",
                f"https://api.github.com/repos/{entry['repository']}/contents/{path}?ref={entry['commit']}",
            )


def read_source(folder, version, name):
    require(file_sha(HERE / "sources.json") == MANIFEST, "Unexpected source manifest")
    path = folder / version / name
    require(regular(path) and path.stat().st_size < 300000, "Missing or oversized source file")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == SOURCES[version]["sha256"][name], "Upstream file changed")
    return data.decode()


def function(source, name):
    pattern = rf"^(?:static )?(?:int|uint32_t|void) {name}\([^\n;]*\)\n\{{\n.*?^\}}$"
    matches = re.findall(pattern, source, re.MULTILINE | re.DOTALL)
    require(len(matches) == 1, "Missing or duplicate selector: " + name)
    return matches[0]


def selections(folder, version):
    client = read_source(folder, version, "client/physdev.c")
    memory = read_source(folder, version, "client/memory.c")
    require(
        tuple(REPORTED["driver_flags"]) == FLAGS
        and tuple(REPORTED["driver_masks"][n] for n in RESOURCES[:4]) == MASKS[:4],
        "Phone fixture differs from the published table",
    )
    functions = [
        "#define DRIVER_FLAGS " + ",".join(map(str, FLAGS)),
        "#define RESOURCE_MASKS " + ",".join(map(str, MASKS[:4])),
    ]
    if version != "v0.5":
        server = read_source(folder, version, "server/server_memory.c")
        functions.append("#define HAVE_PROBE 1")
        # Keep upstream predictions separate from the four measured inputs.
        table = re.findall(r"^static const imit_type imit_xring\[\] = \{[^;]+;", server, re.MULTILINE)
        image = re.findall(r"^static uint32_t imit_image_bits\(void\) \{[^\n]+\}$", server, re.MULTILINE)
        require(len(table) == len(image) == 1, "Cannot locate upstream model")
        functions.extend(
            [
                table[0],
                "static const struct { int on; } imit = {2};",
                image[0],
                function(server, "imit_buffer_bits"),
            ]
        )
        functions.extend(function(server, n) for n in ("ordinary_dl", "ordinary_dl_bits", "probe_dl_types"))
    functions.extend(function(client, n) for n in ("build_memory_model", "vkb_mem_bits_to_client"))
    functions.append(function(memory, "fix_reqs"))
    # Both pointer-based and device-level buffer requirements must use the same helper.
    special = "vkb_mem_buffer_bits_to_client(" in client
    selector = "fix_buf_reqs" if special else "fix_reqs"
    require(
        memory.count(selector + "(dev, pReq, buffer_shareable(") == 1
        and memory.count(selector + "(dev, &pReq->memoryRequirements, buffer_shareable(") == 1
        and selector + "(dev, &pReq->memoryRequirements, 1);" in memory
        and selector + "(dev, &pReq->memoryRequirements, 0);" in memory,
        "Unexpected buffer entry points",
    )
    require(
        re.search(r"fix_reqs\((?:dev|vkb_dev\(device\)), pReq, image_shareable\(", memory)
        and "fix_reqs(dev, &pReq->memoryRequirements, image_shareable(" in memory
        and "ai.memoryTypeIndex = pd->type_map[ct].server_type;" in memory,
        "Unexpected image requirements or allocation mapping",
    )
    if special:
        functions.extend([function(client, "vkb_mem_buffer_bits_to_client"), function(memory, selector)])
    functions.append("#define BUFFER_REQS " + selector)
    return "\n\n".join(functions) + "\n"


def compile_version(folder, version, include):
    source = selections(folder, version)
    with tempfile.TemporaryDirectory(prefix="memory-types-") as scratch:
        root = Path(scratch)
        (root / "selection.inc").write_text(source)
        env = {"PATH": os.defpath, "HOME": scratch, "TMPDIR": scratch, "LC_ALL": "C"}
        cmd = ["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-I", str(root)]
        if include:
            cmd.extend(["-idirafter", str(include.resolve())])
        binary = root / "compare"
        subprocess.run([*cmd, HERE / "fixture.c", "-o", binary], cwd=root, env=env, check=True, timeout=40)
        result = subprocess.run(
            [binary],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            env=env,
            cwd=root,
            check=True,
            timeout=4,
        )
    return source, result.stdout
