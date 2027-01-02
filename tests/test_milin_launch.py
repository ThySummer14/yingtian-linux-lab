"""Regressions for the inert launcher reconstruction. These use no third-party scripts or archives."""

import io
import unittest
from unittest.mock import patch

from continuity.milin_launch import __main__ as launch
from continuity.milin_launch import archive
from deploy.common import Problem, read_json


class LaunchTests(unittest.TestCase):
    def test_static_report_is_not_a_performance_measurement(self):
        with patch("subprocess.run", side_effect=AssertionError):
            data = read_json(launch.SAVED)
            launch.verify(data)
        self.assertIsNone(data["measured_fps"])
        app = data["routes"]["runtime"]
        self.assertEqual(app["api"], "vulkan")
        self.assertEqual(app["requested"]["ANLAND_ZEROCOPY"], "1")
        self.assertNotIn("ANLAND_ZEROCOPY", data["literal_markers"][archive.SHIM])
        self.assertIn("libavcodec.so.62", data["binaries"][archive.DISTRO]["needed_subset"])
        self.assertNotIn("libavcodec.so.62", data["binaries"][archive.CUSTOM]["needed_subset"])
        data["measured_fps"] = 144
        with self.assertRaises(Problem):
            launch.verify(data)

    def test_fullscreen_and_maximized_have_distinct_extents(self):
        body = (
            "  800x600|640x480) geometry=(--window-fullscreen) ;;\n"
            "  *) mode=1200x768; geometry=(--window-geometry 0 0 1200 768 --window-maximized) ;;\n"
        )
        self.assertEqual(
            launch.modes(body), {"fullscreen": ["800x600", "640x480"], "other_maximized": "1200x768"}
        )
        with self.assertRaises(Problem):
            launch.modes(body.replace("1200 768", "1200 800"))

    def test_session_change_requires_both_digests_and_preserves_body(self):
        lines = "head\n" * 10
        original = lines + "body\nend\n"
        result = lines + "first\nbody\nsecond\nend\n"
        update = (
            archive.sha(original.encode()) + ") from=11 ;;\nhead -n 10 session.sh\n"
            "<<'MILIN_DRM'\nfirst\nMILIN_DRM\n<<'MILIN_KWIN'\nsecond\nMILIN_KWIN\n"
            "tail -n 1 session.sh\ntarget=" + archive.sha(result.encode()) + "\n"
        )
        self.assertEqual(launch.update_session(original, update), result)
        with self.assertRaises(Problem):
            launch.update_session(original + "extra", update)
        with self.assertRaises(Problem):
            launch.update_session(original, update.replace("second", "other"))

    def test_sender_time_does_not_count_encoded_or_displayed_frames(self):
        text = (
            "YUV420P\nt0 = time.time()\nsys.stdin.buffer.read(size)\ns.sendall(data)\n"
            "sent += 1\ns.close()\ndt = time.time() - t0\nsent/dt"
        )
        self.assertEqual(launch.metric(text), "raw_frames_sent_per_second")
        with self.assertRaises(Problem):
            launch.metric(text.replace("sent += 1", "received += 1"))
        with self.assertRaises(Problem):
            launch.metric(text + "\ns.recv(1)")

    def test_image_reader_is_not_a_codec(self):
        self.assertFalse(archive.has_codec(b"libmediandk.so\0AImageReader_new\0"))
        for name in (b"AMediaCodec_configure", b"Landroid/media/MediaCodec;", b"milin-enc"):
            self.assertTrue(archive.has_codec(name))

    def test_split_volume_does_not_skip_last_bytes(self):
        source = archive.Parts([io.BytesIO(b"abc"), io.BytesIO(b"def")])
        self.assertEqual(b"".join(iter(lambda: source.read(2), b"")), b"abcdef")
        self.assertEqual(source.read(2), b"")
