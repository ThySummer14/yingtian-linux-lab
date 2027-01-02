"""Reject incomplete EFI handoffs and attempts to conflate samples with live hardware."""

import unittest

from continuity.handoff import __main__ as link
from deploy.common import Problem, read_json


def serial(case):
    events = read_json(link.SAVED)["runs"][case]["events"]
    events[:2] = [
        "UEFI firmware (version edk2-stable202608-test)",
        'BdsDxe: starting Boot0002 "UEFI Misc Device"',
    ]
    return "\r\n".join(events)


class HandoffTests(unittest.TestCase):
    def test_record_and_machine_scope(self):
        record = read_json(link.SAVED)
        link.verify(record)
        for field in ("tablet", "xnu", "linux_received_tablet_tree"):
            with self.subTest(field=field), self.assertRaises(Problem):
                link.verify({**record, field: True})

    def test_every_restore_and_both_volume_checks_are_mandatory(self):
        raw = serial("bridge")
        link.parse(raw, "bridge")
        for item in (
            "restored OTA",
            "restored MICODE",
            "native identical",
            "loader same volume",
            "EFI same volume",
            "firmware-table",
            "fixed=30",
            "fixed=31",
            "PID 1",
            link.PROPERTIES,
            "Power down",
        ):
            with self.subTest(item=item), self.assertRaises(Problem):
                link.parse(raw.replace(item, "changed", 1), "bridge")

    def test_rejections_must_never_continue_to_linux(self):
        for case in ("reject-copy", "no-table"):
            raw = serial(case)
            link.parse(raw, case)
            for event in ("YBOOT EFI entry", "EFI stub: booting", "Kernel command line: foo"):
                with self.subTest(case=case, event=event), self.assertRaises(Problem):
                    link.parse(raw + "\n" + event, case)

    def test_direct_control_requires_matching_exported_tree(self):
        raw = serial("direct")
        link.parse(raw, "direct")
        with self.assertRaises(Problem):
            link.parse(raw.replace("285", "284"), "direct")
