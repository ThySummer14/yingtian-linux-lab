"""Compare MilinOS v1.0 KWin's EGL argument with the standard and the shipped AArch64 call."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

KWIN = "kwin-6.6.7-milin-source.tar.gz"
HYBRIS = "MilinOS-libhybris-source.tar.gz"
MESA = "MilinOS-Mesa-26.2.4-overlay.zip"
BLENDER = "MilinOS-blender-changes.zip"
SUPPORT = "support.tar.gz"
PARTS = ("rootfs.tar.gz.001", "rootfs.tar.gz.002")
PINS = {
    KWIN: "3c9e5045bc435fb240c2a9b9673805481b429f35ca80098a8fff3e2a30fc52fb",
    HYBRIS: "658c47937d403b18dc40b642ea04a33f3120df03850f2298a025407be4e8ca06",
    MESA: "41c9f6f71333881ae2f5eb507eb7d491042a7a4899f6069b315d5b3e745bbb64",
    BLENDER: "9f8de28699195a7170bf022354ca74246a2288855f4768ac0d068e31f20d5f08",
    SUPPORT: "05ef3d93dd5326aac449f4a8f453fee4a429a8a7ed8413946e0b4c03d6248219",
    PARTS[0]: "6d81ee874c838382f446194adeb71e251d99b25068a756f3f3535277aa3e2016",
    PARTS[1]: "488a1b87ebf9558cca4c6fce812b905685120800aebc8e5e8214255314300ade",
}
FLAG = "EGL_ANDROID_image_native_buffer"
TARGET = "EGL_NATIVE_BUFFER_ANDROID"
LIB = "usr/lib/aarch64-linux-gnu/libkwin.so.6.6.7"
HEADERS = {
    "system": "usr/include/EGL/eglext.h",
    "epoxy": "usr/include/epoxy/egl_generated.h",
    "hybris": "root/build/libhybris/hybris/include/EGL/eglext.h",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def one(pattern, data):
    matches = re.findall(pattern, data, re.M)
    require(len(matches) == 1, "Missing or ambiguous match")
    return matches[0]


def check_macro(header, cpp):
    """Only the numeric constants and a pair of verified identifiers reach clang."""
    flag, enum = [
        int(one(rf"^#define\s+{name}\s+(0[xX][\dA-Fa-f]+|\d+)\s*$", header), 0) for name in (FLAG, TARGET)
    ]
    fallback = int(one(rf"#ifndef {FLAG}\s+#define {FLAG} (0x[\da-fA-F]+)\s+#endif", cpp), 0)
    argument = one(r"s_anlandCreateImage\(dpy, EGL_NO_CONTEXT,\s*(\w+),", cpp)
    require(argument in {FLAG, TARGET}, "Unexpected EGL argument")
    # A header without the feature flag is the control for KWin's local fallback.
    guard = f"#ifndef {FLAG}\n#define {FLAG} {fallback}\n#endif\n"
    probe = (
        f"#define {FLAG} {flag}\n#define {TARGET} {enum}\n"
        f"{guard}{argument} {TARGET}\n#undef {FLAG}\n{guard}{argument}\n"
    )
    result = subprocess.run(
        ["clang", "-x", "c++", "-E", "-P", "-nostdinc", "-"],
        input=probe,
        text=True,
        capture_output=True,
        check=True,
    )
    actual, expected, no_flag = map(int, result.stdout.split())
    require(expected == 0x3140 and no_flag == 0x3140, "Changed native-buffer target")
    return {
        "argument": argument,
        "target": actual,
        "standard": expected,
        "without_flag": no_flag,
    }


def cold_imports(cpp):
    """Fold KWin's two predicates for independent first displays. No GL or driver calls."""
    support = one(r'cached = (\(ext && strstr\(ext, "\w+"\)\) \? 1 : 0);', cpp)
    gate = one(r"if \((eglDpy [\s!=>&().\w]+?)\) \{\s+texture = anlandImportHandleAsTexture", cpp)
    unit = f"""
    #define strstr __builtin_strstr
    static bool anlandSupportsDmaBufImport(const char *ext) {{ return {support}; }}
    static bool prefer(const char *eglDpy, int ints) {{
        constexpr auto EGL_NO_DISPLAY = nullptr;
        struct {{ int handle_num_ints; }} fb = {{ints}};
        return {gate};
    }}
    """
    cases = {
        "native_with_metadata": (FLAG, 4),
        "native_without_metadata": (FLAG, 0),
        "both_with_metadata": (FLAG + " EGL_EXT_image_dma_buf_import", 4),
        "neither_with_metadata": ("", 4),
        "no_display": (None, 4),
    }
    for name, (extensions, count) in cases.items():
        display = json.dumps(extensions) if extensions is not None else "nullptr"
        unit += f'extern "C" bool {name}() {{return prefer({display}, {count});}}\n'
    ir = subprocess.run(
        ["clang", "-x", "c++", "-std=c++17", "-nostdinc", "-O2", "-S", "-emit-llvm", "-o", "-", "-"],
        text=True,
        input=unit,
        capture_output=True,
        check=True,
    ).stdout
    decisions = {}
    for name in cases:
        body = one(rf"^define [^\n]*@{name}\(\)[^{{]*\{{([^}}]+)\}}", ir)
        decisions[name] = one(r"ret i1 (true|false)", body) == "true"
    return decisions


def objdump(blob, *flags):
    command = ["llvm-objdump"] if shutil.which("llvm-objdump") else ["xcrun", "llvm-objdump"]
    return subprocess.run(
        [*command, *flags, "-"], input=blob, capture_output=True, check=True
    ).stdout.decode()


def call_target(assembly):
    """Match only the pinned AArch64 image call, including the neighboring ABI arguments."""
    ops = []
    for line in assembly.splitlines():
        if re.match(r"^\s*[0-9a-f]+:", line):
            op = line.split(":", 1)[1].split("//", 1)[0]
            ops.append(re.sub(r"\s+", "", op))
    pattern = (
        r"^ldrx5,\[x0\]\naddx0,sp,#\d+\nmovx4,#0\nmovx3,x0\n"
        r"movw2,#(\d+)\nmovx1,#0\nldrx0,\[sp,#\d+\]\nblrx5$"
    )
    return int(one(pattern, "\n".join(ops)))


def check_object(blob):
    sym = one(rb"\x00(_ZN\w+anlandImportHandleAsTexture\w+)\x00", blob).decode()
    assembly = objdump(blob, "--disassemble-symbols=" + sym, "--no-show-raw-insn", "--no-print-imm-hex")
    return {
        "library_sha256": hashlib.sha256(blob).hexdigest(),
        "w2": call_target(assembly),
    }


def files(stream, names, links=()):
    """Read only specified members, never follow or unpack links."""
    found = {}
    with tarfile.open(fileobj=stream, mode="r|gz", bufsize=1 << 20) as archive:
        for member in archive:
            name = member.name.removeprefix("./")
            if name in links:
                require(
                    member.issym() and member.linkname == "libdril_dri.so",
                    "Changed DRI alias",
                )
                value = None
            elif name in names:
                require(member.isfile() and member.size <= 50 << 20, "Unexpected member")
                value = archive.extractfile(member).read()
            else:
                continue
            require(name not in found, "Duplicate member")
            found[name] = value
    require(found.keys() == set(names).union(links), "Incomplete archive")
    return found


def anchors(content, *values):
    require(all(value.encode() in content for value in values), "Missing v1.0 anchor")


def audit_seed(source):
    base = ".local/opt/krita-gles-k5/"
    menu = ".local/share/applications/milin-start-"
    names = [menu + app + ".desktop" for app in ("blender", "krita")]
    with tarfile.open(source) as bundle:
        data = files(
            bundle.extractfile("seed.tar.gz"),
            names + [base + f for f in ("start", "gles", "libEGL.so.1")],
        )
    anchors(data[names[0]], "Exec=/bin/bash /run/blender")
    anchors(data[names[1]], "Exec=/bin/bash /home/milin/" + base + "start")
    anchors(data[base + "start"], "exec bash ./gles")
    anchors(
        data[base + "gles"],
        "QT_OPENGL=es2",
        "libhybris/libGLESv2.so.2",
        base + "libEGL.so.1",
        "xring_o3_asic",
        "ANLAND_SHIM_PATH=",
        "ANLAND_ZINK_ALLOW_ANY_PDEV=1",
        "/usr/bin/krita",
    )
    lib = data[base + "libEGL.so.1"]
    require(
        re.search(r"NEEDED\s+libhybris-common\.so\.1\s", objdump(lib, "--private-headers")),
        "Unexpected K5 EGL dependencies",
    )
    return {
        "krita_k5_egl_sha256": hashlib.sha256(lib).hexdigest(),
        "krita_k5_needed": "libhybris-common.so.1",
        "blender_menu": "/run/blender",
    }


def audit_rootfs(directory, cpp, reference):
    bridge = "usr/local/share/vkbridge/droidbridge_icd.json"
    virtio = "usr/share/vulkan/icd.d/virtio_icd.json"
    shim = "root/shimdir/libvulkan.so.1"
    k5 = "usr/local/lib/milin-krita/mali-1215/shimdir/libvulkan.so.1"
    zink = [prefix + "lib/aarch64-linux-gnu/dri/zink_dri.so" for prefix in ("usr/", "opt/mesa-new/")]
    wanted = {
        LIB,
        *HEADERS.values(),
        shim,
        k5,
        bridge,
        virtio,
        "run-kwin.sh",
        "usr/local/bin/blender-safe",
        "usr/share/applications/blender.desktop",
        "usr/lib/aarch64-linux-gnu/libvulkan_virtio.so",
        "usr/local/lib/vkbridge/libvulkan_droidbridge.so",
        "root/blender-zcwin.sh",
    }
    with subprocess.Popen(["cat", *(directory / name for name in PARTS)], stdout=subprocess.PIPE) as p:
        root = files(p.stdout, wanted, zink)
        while p.stdout.read(1 << 20):
            pass
        require(p.wait() == 0, "Split archive read failed")
    for header in HEADERS.values():
        require(check_macro(root[header].decode(), cpp) == reference, "Headers disagree")
    obj = check_object(root[LIB])
    require(obj["w2"] == reference["target"], "Object differs from KWin source")
    anchors(
        root["run-kwin.sh"],
        "export KWIN_COMPOSE=O2ES",
        "export HYBRIS_EGLPLATFORM=null",
        "$D/egl/.libs:$D/glesv2/.libs",
        "unset VK_ICD_FILENAMES GALLIUM_DRIVER",
    )
    anchors(
        root["usr/share/applications/blender.desktop"],
        "Exec=/usr/local/bin/blender-safe",
    )
    anchors(
        root["usr/local/bin/blender-safe"],
        "exec /usr/bin/blender --gpu-backend vulkan",
        "VK_ICD_FILENAMES=/" + bridge,
        "VKBRIDGE_SOCKET=/vk/server.sock",
        "GALLIUM_DRIVER=zink",
    )
    anchors(root["root/blender-zcwin.sh"], "LD_LIBRARY_PATH=/root/shimdir:", "blender-one")
    anchors(root["usr/local/lib/vkbridge/libvulkan_droidbridge.so"], "VKBRIDGE_SOCKET")
    anchors(root["usr/lib/aarch64-linux-gnu/libvulkan_virtio.so"], "VK_MESA_venus_protocol")
    for key in (shim, k5):
        anchors(root[key], "libhybris-common.so.1", "/system/lib64/libvulkan.so")
    drivers = [json.loads(root[key])["ICD"]["library_path"] for key in (bridge, virtio)]
    require(
        drivers == ["/usr/local/lib/vkbridge/libvulkan_droidbridge.so", "libvulkan_virtio.so"],
        "Unexpected Vulkan driver manifest",
    )
    return {
        "kwin": obj,
        "matching_headers": list(HEADERS),
        "dri_aliases": len(zink),
        "installed_icd_examples": drivers,
        "shim_sha256": {
            name: hashlib.sha256(root[path]).hexdigest() for name, path in [("root", shim), ("krita", k5)]
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--rootfs", action="store_true", help="also check support and both rootfs parts")
    args = parser.parse_args()
    directory = args.directory.resolve()
    checked = {}
    for name, digest in PINS.items():
        if not args.rootfs and name in (SUPPORT, *PARTS):
            continue
        with (directory / name).open("rb") as f:
            require(
                hashlib.file_digest(f, "sha256").hexdigest() == digest,
                "Wrong digest for " + name,
            )
        checked[name] = digest
    with tarfile.open(directory / KWIN) as archive:
        cpp = archive.extractfile("kwin-source/anland/anland_egl_backend.cpp").read().decode()
    with tarfile.open(directory / HYBRIS) as archive:
        header = archive.extractfile("libhybris/hybris/include/EGL/eglext.h").read().decode()
    with zipfile.ZipFile(directory / MESA) as archive:
        anchors(
            archive.read("src/gallium/drivers/zink/zink_screen.c"),
            'getenv("ANLAND_ZINK_SCREEN_CACHE")',
            'getenv("ANLAND_ZINK_ALLOW_ANY_PDEV")',
        )
    with zipfile.ZipFile(directory / BLENDER) as archive:
        anchors(
            archive.read("blender-5.0.1-three-files.patch"),
            "vk_texture.cc",
            "eevee_shadow.cc",
        )
    result = {
        "release": "v1.0",
        "sha256": checked,
        "preprocessed": check_macro(header, cpp),
        "cold_handle_branch": cold_imports(cpp),
        "executed_package_code": False,
        "runtime_import": "untested",
    }
    if args.rootfs:
        result["seed"] = audit_seed(directory / SUPPORT)
        result["rootfs"] = audit_rootfs(directory, cpp, result["preprocessed"])
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
