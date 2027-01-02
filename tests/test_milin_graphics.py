"""Keep the native-buffer feature flag separate from the EGL image target."""

import json
import shutil
import unittest
from pathlib import Path

from continuity.milin_graphics.__main__ import FLAG, PINS, TARGET, call_target, check_macro


class NativeEglTests(unittest.TestCase):
    def test_shipped_call_matches_preprocessor_but_not_standard(self):
        path = Path(__file__).resolve().parents[1] / "continuity/milin_graphics/evidence.json"
        data = json.loads(path.read_text())
        self.assertEqual(data["sha256"], PINS)
        self.assertEqual(data["runtime_import"], "untested")
        self.assertFalse(data["executed_package_code"])
        self.assertEqual(data["rootfs"]["kwin"]["w2"], data["preprocessed"]["target"])
        self.assertEqual(data["preprocessed"]["target"], 1)
        self.assertEqual(data["preprocessed"]["standard"], 0x3140)
        self.assertEqual(
            data["cold_handle_branch"],
            {
                "both_with_metadata": False,
                "native_with_metadata": True,
                "native_without_metadata": False,
                "neither_with_metadata": True,
                "no_display": False,
            },
        )

    @unittest.skipUnless(shutil.which("clang"), "clang preprocessor unavailable")
    def test_target_substitution_control(self):
        header = f"#define {FLAG} 1\n#define {TARGET} 0x3140\n"
        guard = f"#ifndef {FLAG}\n#define {FLAG} 0x3140\n#endif\n"
        for name, expected in [(FLAG, 1), (TARGET, 0x3140)]:
            cpp = guard + f"s_anlandCreateImage(dpy, EGL_NO_CONTEXT, {name}, data, nullptr);"
            result = check_macro(header, cpp)
            self.assertEqual(result["target"], expected)
            self.assertEqual(result["without_flag"], 0x3140)
        with self.assertRaises(ValueError):
            check_macro(header + header, cpp)

    def test_only_a_single_complete_argument_sequence_counts(self):
        example = [
            "ldr x5,[x0]",
            "add x0,sp,#32",
            "mov x4,#0",
            "mov x3,x0",
            "mov w2,#12608",
            "mov x1,#0",
            "ldr x0,[sp,#8]",
            "blr x5",
        ]
        asm = "".join(f"  {4 * i:x}: {op}\n" for i, op in enumerate(example))
        self.assertEqual(call_target(asm), 0x3140)
        for invalid in (asm * 2, asm.replace("blr x5", "blr x6"), asm.replace("w2", "w3")):
            with self.assertRaises(ValueError):
                call_target(invalid)
