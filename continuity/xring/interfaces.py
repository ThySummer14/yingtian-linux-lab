"""Compile the two stage 3G interface samples using the local macOS SDKs."""

import ast
import os
import shutil
import subprocess
import struct
from pathlib import Path

from deploy.common import file_sha, require

from .inputs import IIG_SOURCES, check_set

HERE = Path(__file__).resolve().parent
TARGET = "arm64-apple-macos13.0"
SDKS = ("26.5", "27.2")
PATCHED = "a72e6a52959afc8533d5aeea25eb73ca2a6096600e795fb336dd60f04fa4c75a"
HEADERS = (
    "BuildSystem",
    "CXDiagnostic",
    "CXErrorCode",
    "CXFile",
    "CXSourceLocation",
    "CXString",
    "ExternC",
    "Index",
    "Platform",
)


def sample(source, marker):
    # The catalog digest was checked before this call. Parse constants, never run upstream Python.
    tree = ast.parse(source.read_text())
    matches = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and marker in node.value
    ]
    require(len(matches) == 1, "Ambiguous upstream interface sample")
    return matches[0]


def execute(folder, *args, sdk=None, reject=None):
    env = {"PATH": os.defpath, "LC_ALL": "C", "TMPDIR": str(folder), "HOME": str(folder)}
    if sdk:
        env["SDKROOT"] = str(sdk)
    process = subprocess.run(
        args,
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=45,
    )
    if reject:
        require(process.returncode == 1 and reject in process.stdout, f"Missing diagnostic: {reject}")
    else:
        process.check_returncode()
    return process.stdout.strip()


def generator(work, source, clang, sdk):
    (work / "clang-c").mkdir()
    names = ["iig.cpp", "iig-port-darwin-target.patch"] + ["clang-c/" + h + ".h" for h in HEADERS]
    for name in names:
        shutil.copyfile(source / name, work / name)
    check_set(work, [work / name for name in names], IIG_SOURCES)
    execute(work, "/usr/bin/patch", "-o", "parsed.cpp", "-i", "iig-port-darwin-target.patch", "iig.cpp")
    require(file_sha(work / "parsed.cpp") == PATCHED, "iig-port build input changed")
    lib = clang.parent.parent / "lib"
    execute(
        work,
        clang,
        "-std=c++17",
        "-I.",
        "-L",
        lib,
        "-Xlinker",
        "-rpath",
        "-Xlinker",
        lib,
        "parsed.cpp",
        "-lclang",
        "-o",
        "iig",
        sdk=sdk,
    )
    require(execute(work, "./iig", "--version") == "DriverKit-440", "Unexpected iig-port version")
    return work / "iig"


def check_arm64(path, kind):
    # Thin Mach-O, CPU_TYPE_ARM64, CPU_SUBTYPE_ARM64_ALL, then mach_header_64.filetype.
    expected = struct.pack("<4I", 0xFEEDFACF, 0x0100000C, 0, kind)
    with path.open("rb") as file:
        require(file.read(len(expected)) == expected, f"Unexpected Mach-O header in {path.name}")


def probe(work, sdk, iig, toy, math):
    work.mkdir()

    def run(*args, reject=None):
        return execute(work, *args, sdk=sdk, reject=reject)

    c = ["/usr/bin/xcrun", "clang", "-target", TARGET, "-std=c11", "-Werror"]
    mig = ["/usr/bin/xcrun", "mig", "-arch", "arm64", "-target", TARGET, "Toy.defs"]
    (work / "Toy.defs").write_text(toy)
    run(*mig)
    run(*c, "-fsyntax-only", "-nostdinc", "ToyUser.c", reject="'string.h' file not found")
    run(*c, "-fsyntax-only", "ToyUser.c", reject="unknown type name 'word_t'")
    (work / "Toy.defs").write_text(toy.replace("INTEGER_32;", "INTEGER_32 ctype: int32_t;"))
    run(*mig)
    run(*c, "-c", "ToyUser.c")
    # Both stubs are in one executable. Only the service symbol needs a distinct name.
    run(*c, "-DSum=Check_Sum", "-c", "ToyServer.c")
    run(*c, "-Wall", "-Wextra", HERE / "roundtrip.c", "-I.", "ToyUser.o", "ToyServer.o", "-o", "exchange")
    reply = run("./exchange")
    require(reply == "private replies=2 sum=5680 overflow=rejected", "MIG result changed")

    (work / "Math.iig").write_text(math)
    run(
        iig,
        "--def",
        "Math.iig",
        "--header",
        "Math.h",
        "--impl",
        "Math.cpp",
        "--log",
        "info",
        "--",
        "-x",
        "c++",
        "-std=c++17",
        "-isysroot",
        sdk,
    )
    cxx = ["/usr/bin/xcrun", "clang++", "-target", TARGET, "-std=c++17", "-Werror"]
    context = ["-include", "DriverKit/OSObject.h"]
    generated = ["-include", "Math.h"]
    for files, symbol in [([], "IORPCMessage"), (context, "Math"), (generated, "OSMetaClass")]:
        run(*cxx, *files, "-fsyntax-only", "Math.cpp", reject=f"'{symbol}'")
    run(*cxx, *context, *generated, "-c", "Math.cpp")
    run(*cxx, "-dynamiclib", "Math.o", "-framework", "DriverKit", "-o", "Math.dylib")
    symbols = run("/usr/bin/xcrun", "nm", "-gU", "Math.dylib")
    deps = run("/usr/bin/xcrun", "otool", "-l", "Math.dylib", "exchange")
    versions = [line.split() for line in deps.splitlines() if line.strip().startswith("sdk ")]
    require(versions == [["sdk", work.name]] * 2, "Linked libraries or executable used another SDK")
    require("Sum_Invoke" in symbols and "DriverKit.framework/" in deps, "Unexpected IIG dylib")
    for name in ("ToyUser.o", "ToyServer.o", "Math.o"):
        check_arm64(work / name, 1)  # MH_OBJECT
    check_arm64(work / "exchange", 2)  # MH_EXECUTE
    check_arm64(work / "Math.dylib", 6)  # MH_DYLIB
    return {
        "mig_diagnostics": ["string.h", "word_t"],
        "private_mig": reply,
        "iig_missing_declarations": ["IORPCMessage", "Math", "OSMetaClass"],
        "arm64_objects": 3,
        "driverkit_load_command": True,
        "sum_invoke_exported": True,
        "driverkit_library_executed": False,
    }


def run(work, inputs):
    xcrun = "/usr/bin/xcrun"
    clang = Path(execute(work, xcrun, "-f", "clang++"))
    compiler = execute(work, xcrun, "clang", "--version").splitlines()[0]
    mig = execute(work, xcrun, "mig", "-version")
    require(mig == "bootstrap_cmds-138", "Expected MIG bootstrap_cmds-138")
    sdks = {v: Path(execute(work, xcrun, "--sdk", "macosx" + v, "--show-sdk-path")) for v in SDKS}
    require(len(set(sdks.values())) == len(SDKS), "Expected distinct SDK roots")
    iig = generator(work, inputs / "driverkit", clang, sdks[SDKS[-1]])
    stages = inputs / "xring/stages"
    toy = sample(stages / "2z/probe.py", "subsystem Toy ")
    math = sample(stages / "3g/probe.py", "class Math {")
    return {
        "compiler": compiler,
        "target": TARGET,
        "mig": mig,
        "iig_source": PATCHED,
        "sdks": {v: probe(work / v, sdk, iig, toy, math) for v, sdk in sdks.items()},
        "scope": "stage 3G interface inputs, independent macOS user-space build",
    }
