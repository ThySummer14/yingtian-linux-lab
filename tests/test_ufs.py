"""Only full, ordered user-space observations count as a successful read-only boot."""

import hashlib
import io
import struct
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

from continuity.ufs import __main__ as ufs
from continuity.ufs import guest
from deploy.common import Problem, read_json
from deploy.samples import WIDTH, HEIGHT, drawing


class UfsTests(unittest.TestCase):
    def test_diagnostic_bootconfig_is_aligned_and_checksummed(self):
        for size in (0, 131073, 131074, 131075):
            blob = guest.trailer(size)
            self.assertEqual((len(blob) + size) % 4, 0)
            self.assertEqual(blob[-12:], b"#BOOTCONFIG\n")
            body = blob[:-20]
            self.assertEqual(struct.unpack_from("<II", blob, -20), (len(body), sum(body)))
            self.assertEqual(body.rstrip(b"\0"), guest.SAMPLE.rstrip(b"\0"))
            self.assertTrue(len(guest.SAMPLE) <= len(body) < len(guest.SAMPLE) + 4)

    def test_no_direct_kernel_or_host_disk_and_readonly_even_when_swapped(self):
        for case in guest.CASES:
            cmd = guest.command(Path("/bin/qemu"), case, 17)
            self.assertFalse({"-kernel", "-append", "-initrd", "-dtb", "-netdev", "-fsdev"} & set(cmd))
            self.assertEqual(cmd[cmd.index("-nic") + 1], "none")
            disks = [cmd[i + 1] for i, opt in enumerate(cmd) if opt == "-drive"]
            writable = [s for s in disks if "readonly=on" not in s]
            self.assertEqual(writable, ["if=pflash,unit=1,format=raw,snapshot=on,file=vars.fd"])
            self.assertEqual(sum("art.raw" in d for d in disks), int(case != "no-art"))
            self.assertEqual(sum("root.raw" in d for d in disks), 1)
            self.assertFalse(any("file=/" in d for d in disks))
            if case == "virtio-only":
                self.assertFalse(
                    any(cmd[i + 1].startswith("ufs") for i, opt in enumerate(cmd) if opt == "-device")
                )
            else:
                lun = "art" if case == "swapped" else "root"
                self.assertIn(f"ufs-lu,drive={lun},bus=ufs0,lun=0", cmd)

    def test_independent_rgb_reference_from_generated_png_samples(self):
        # The lab generator writes one IDAT, filter 0 and opaque RGBA. No pygame or VM decoder here.
        with zipfile.ZipFile(io.BytesIO(drawing()["layers.ora"])) as file:
            for name, digest in (("mergedimage.png", guest.BOTH), ("data/base.png", guest.BASE)):
                png = file.read(name)
                self.assertEqual(png[37:41], b"IDAT")
                raw = zlib.decompress(png[41:-16])
                stride = WIDTH * 4 + 1
                self.assertEqual(len(raw), HEIGHT * stride)
                self.assertEqual(raw[::stride], bytes(HEIGHT))
                pixels = b"".join(raw[i + 1 : i + stride] for i in range(0, len(raw), stride))
                self.assertEqual(pixels[3::4], b"\xff" * (HEIGHT * WIDTH))
                rgb = bytearray(WIDTH * HEIGHT * 3)
                for channel in range(3):
                    rgb[channel::3] = pixels[channel::4]
                self.assertEqual(hashlib.sha256(rgb).hexdigest(), digest)

    def test_wrong_or_unrequested_frame_never_sends_mouse_or_keyboard(self):
        control = guest.Input(None)
        with patch.object(control, "call") as send:
            for marker in ("both " + guest.BASE, "base " + guest.BASE, "both " + guest.BOTH):
                with self.assertRaises(Problem):
                    control.message(marker)
            send.assert_not_called()
            control.message("terminal open")
            control.message("both " + guest.BOTH)
            with self.assertRaises(Problem):
                control.message("both " + guest.BOTH)
            control.message("base " + guest.BASE)
            control.message("terminal closed")
            self.assertEqual(control.keys, ["n", "q", "f12"])
            self.assertTrue(control.clicked)

    def test_rejections_and_hardware_scope_are_bound_to_the_record(self):
        record = read_json(ufs.SAVED)
        ufs.verify(record)
        for flag in ("tablet", "gpu_acceleration", "scanout", "physical_ufs", "vendor_modules_loaded"):
            with self.subTest(flag=flag), self.assertRaises(Problem):
                ufs.verify({**record, flag: True})
        for key in ("no-bootconfig", "virtio-only", "swapped", "no-art"):
            self.assertTrue(record["runs"][key]["markers"][-1].startswith("rejected "))
            bad = read_json(ufs.SAVED)
            bad["runs"][key] = bad["runs"]["ufs"]
            with self.assertRaises(Problem):
                ufs.verify(bad)
        record["runs"]["ufs"]["usb_clicked"] = False
        with self.assertRaises(Problem):
            ufs.verify(record)
