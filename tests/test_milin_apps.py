import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from continuity.milin_apps import __main__ as apps
from continuity.milin_apps.weston import toplevel
from deploy.common import Problem, read_json


class MilinApplicationComparison(unittest.TestCase):
    def test_does_not_upgrade_software_or_lose_work(self):
        report = read_json(apps.SAVED)
        apps.verify(report)
        for key, value in (
            ("milin", 3),
            ("milin_composed", 0),
            ("vk_server", "dmabuf"),
            ("vk_connections", 1),
            ("stock_stale", False),
            ("gl_trace", "dmabuf"),
            ("vk_submitted", True),
            ("sample_pixels", 614399),
            ("reopened", 1),
            ("codec_frames", {"libx264": 8, "libx265": 7}),
            ("measured_fps", 120),
        ):
            with self.subTest(key=key):
                bad = copy.deepcopy(report)
                bad["result"][key] = value
                with self.assertRaises(Problem):
                    apps.verify(bad)

    def test_only_the_top_level_connection_can_account_for_buffers(self):
        prefix = "[01:02:03][proto] client 0x10 (PID 31) "
        second = prefix.replace("0x10", "0x11")
        helper = second.replace("PID 31", "PID 42")
        title = 'xdg_toplevel@6.set_title("private")'
        window = "xdg_surface@5.get_toplevel(new id xdg_toplevel@6)"
        lines = [
            second + "rq wl_surface@4.commit()",
            prefix + "rq " + window,
            prefix + "rq " + title,
            prefix + "rq wl_surface@4.attach(wl_buffer@7, 0, 0)",
            prefix + "ev wl_display@1.delete_id(10)",
            helper + "rq wl_surface@99.commit()",
        ]
        count, text = toplevel(lines)
        self.assertEqual(count, 2)
        self.assertEqual(
            text,
            "[0.000] -> " + window + "\n"
            "[0.000] -> wl_surface@4.attach(wl_buffer@7, 0, 0)\n"
            "[0.000] wl_display@1.delete_id(10)\n",
        )
        for wrong in (
            lines[:1],
            [*lines, second + "rq " + window],
            [*lines, prefix + 'ev wl_display@1.error("a")'],
        ):
            with self.assertRaises(ValueError):
                toplevel(wrong)

    def test_bound_to_source_and_both_volumes(self):
        report = read_json(apps.SAVED)
        for field, key in (("inputs", "guest/view.py"), ("inputs", "guest/yingtian.pyz"), (None, "rootfs")):
            bad = copy.deepcopy(report)
            (bad[field] if field else bad)[key] = "0" * 64
            with self.assertRaises(Problem):
                apps.verify(bad)

    def test_verify_is_offline_and_output_is_never_overwritten(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(apps, "run") as runner,
            patch("builtins.print"),
        ):
            path = Path(directory) / "report.json"
            path.write_text("keep", encoding="ascii")
            apps.main(["--verify", str(apps.SAVED)])
            with self.assertRaises(Problem):
                apps.main(["--release", directory, "--output", str(path)])
            runner.assert_not_called()
            self.assertEqual(path.read_text(encoding="ascii"), "keep")
