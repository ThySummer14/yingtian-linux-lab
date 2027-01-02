"""Synthetic client traces. No compositor, display, user files or system tools."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy import wayland_trace as trace
from deploy.common import Problem


def request(message):
    return "[  348.105] {private-queue}  -> " + message + "\n"


def event(message):
    return "[12:34:56.000123] TID#123 {queue} " + message + "\n"


def window(s=10):
    return (
        request(f"wl_compositor#3.create_surface(new id wl_surface#{s})")
        + request(f"xdg_wm_base#4.get_xdg_surface(new id xdg_surface#{s+1}, wl_surface#{s})")
        + request(f"xdg_surface#{s+1}.get_toplevel(new id xdg_toplevel#{s+2})")
    )


def attach(b=20, s=10):
    name = f"wl_buffer#{b}" if b is not None else "nil"
    return request(f"wl_surface#{s}.attach({name}, 0, 0)")


def commit(s=10):
    return request(f"wl_surface#{s}.commit()")


DMA = request("zwp_linux_buffer_params_v1#7.create_immed(new id wl_buffer#20, 8, 8, 875713089, 0)")
ASYNC = request("zwp_linux_buffer_params_v1#8.create(8, 8, 875713089, 0)")
CREATED = event("zwp_linux_buffer_params_v1#8.created(new id wl_buffer#4278190080)")
SHM = request("wl_shm_pool#6.create_buffer(new id wl_buffer#21, 0, 8, 8, 32, 0)")


class ClientTraceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private-name.log"

    def read(self, text):
        self.path.write_bytes(text.encode())
        result = trace.inspect(self.path)
        self.assertNotIn("private", json.dumps(result) + trace.describe(result))
        self.assertEqual(self.path.read_bytes(), text.encode())
        return result

    def test_creation_and_pool_are_not_window_submissions(self):
        d = self.read(window() + DMA + request("wl_shm#5.create_pool(new id wl_shm_pool#6, fd 5, 256)") + commit())
        self.assertEqual((d["buffers"]["create_immed"], d["buffers"]["shm"]), (1, 0))
        self.assertEqual((d["state"], d["windows"]["unknown"]), ("unknown", 1))
        self.assertEqual(sum(d["submissions"].values()), 0)

    def test_only_last_non_null_pending_buffer_counts_once(self):
        d = self.read(window() + DMA + SHM + attach() + attach(21) + commit() + commit()
                      + attach() + attach(None) + commit())
        self.assertEqual(d["state"], "shm")
        self.assertEqual(d["window_submissions"], {"dmabuf": 0, "shm": 1, "unknown": 0})
        self.assertEqual((d["attach"], d["commit"]), (4, 3))

    def test_unrelated_surface_cannot_turn_into_window_or_consume_its_buffer(self):
        cursor = request("wl_compositor#3.create_surface(new id wl_surface#40)")
        d = self.read(window() + cursor + DMA + SHM + attach() + attach(21, 40) + commit(40) + commit())
        self.assertEqual(d["state"], "dmabuf")
        self.assertEqual(d["window_submissions"]["shm"], 0)
        self.assertEqual(d["submissions"]["shm"], 1)
        self.assertEqual(self.read(cursor + DMA + attach(20, 40) + commit(40))["state"], "unknown")

    def test_mixed_window_vs_two_windows(self):
        d = self.read(window() + DMA + SHM + attach() + commit() + attach(21) + commit())
        self.assertEqual((d["state"], d["windows"]["mixed"]), ("mixed", 1))
        d = self.read(window() + window(30) + DMA + SHM + attach() + attach(21, 30) + commit(30) + commit())
        self.assertEqual(d["state"], "mixed")
        self.assertEqual(d["windows"], {"dmabuf": 1, "shm": 1, "mixed": 0, "unknown": 0})

    def test_release_allows_reuse_and_real_destruction_starts_a_new_generation(self):
        old = window() + DMA + attach() + commit() + event("wl_buffer#20.release()") + attach() + commit()
        reuse = request("wl_buffer#20.destroy()") + event("wl_display#1.delete_id(20)")
        fresh = SHM.replace("buffer#21", "buffer#20")
        d = self.read(old + reuse + fresh + attach() + commit())
        self.assertEqual(d["window_submissions"], {"dmabuf": 2, "shm": 1, "unknown": 0})
        # A destroyed pending object must never resolve to the replacement.
        d = self.read(window() + DMA + attach() + reuse + fresh + commit())
        self.assertEqual(d["state"], "unknown")
        self.assertEqual(d["window_submissions"]["unknown"], 1)

    def test_retired_role_and_surface_id_do_not_transfer_to_new_object(self):
        end = (request("xdg_toplevel#12.destroy()") + request("xdg_surface#11.destroy()")
               + request("wl_surface#10.destroy()") + event("wl_display#1.delete_id(10)"))
        d = self.read(window() + DMA + SHM + attach() + commit() + end
                      + request("wl_compositor#3.create_surface(new id wl_surface#10)") + attach(21) + commit())
        self.assertEqual((d["state"], d["submissions"]["shm"], d["window_submissions"]["shm"]), ("dmabuf", 1, 0))

    def test_asynchronous_requires_the_matching_created_event(self):
        sequence = ASYNC + CREATED + request("zwp_linux_buffer_params_v1#8.destroy()")
        d = self.read(window() + sequence + attach(4278190080) + commit())
        self.assertEqual(d["state"], "dmabuf")
        self.assertEqual((d["buffers"]["create"], d["buffers"]["created"]), (1, 1))
        d = self.read(window() + ASYNC + CREATED.replace("#8.", "#9.") + attach(4278190080) + commit())
        self.assertEqual(d["state"], "unknown")
        self.assertIn("incomplete", d["warnings"])
        self.assertIn("pending", d["warnings"])

    def test_even_immediate_import_can_fail_after_commit_request(self):
        failed = event("zwp_linux_buffer_params_v1#7.failed()")
        d = self.read(window() + DMA + attach() + commit() + failed)
        self.assertEqual((d["state"], d["buffers"]["failed"]), ("unknown", 1))
        self.assertIn("failed", d["warnings"])
        self.assertEqual(self.read(window() + DMA + failed + attach() + commit())["window_submissions"]["unknown"], 1)

    def test_mixed_connections_and_server_or_malformed_records_hide_pairings(self):
        valid = window() + DMA + attach() + commit()
        reg = request("wl_display#1.get_registry(new id wl_registry#2)")
        for extra, warning in (
            (reg + reg, "ambiguous"), (DMA, "ambiguous"), (event("wl_surface#10.commit()"), "format"),
            (attach().split("wl_buffer")[0], "format"), (event('wl_display#1.error(wl_surface#10, 1, "private")'), "protocol_error"),
        ):
            with self.subTest(warning=warning):
                d = self.read(valid + extra)
                self.assertEqual(d["state"], "unknown")
                self.assertIn(warning, d["warnings"])
                self.assertIsNone(d["windows"])
                self.assertIsNone(d["submissions"])
                self.assertIsNone(d["window_submissions"])

    def test_clipped_and_unresolved_records_cannot_confirm_a_path(self):
        d = self.read(window() + DMA + attach())
        self.assertIn("pending", d["warnings"])
        self.assertEqual(d["state"], "unknown")
        self.assertEqual(self.read(attach() + commit())["state"], "unknown")
        d = self.read(window() + DMA + attach() + commit() + attach(43) + commit())
        self.assertEqual((d["state"], d["window_submissions"]["unknown"]), ("unknown", 1))

    def test_display_object_ids_can_return_after_delete_but_not_while_live(self):
        registry = request("wl_display#1.get_registry(new id wl_registry#2)")
        sync = request("wl_display#1.sync(new id wl_callback#2)")
        valid = window() + DMA + attach() + commit()
        self.assertEqual(self.read(sync + event("wl_display#1.delete_id(2)") + registry + valid)["state"], "dmabuf")
        self.assertEqual(self.read(registry + sync + valid)["state"], "unknown")

    def test_legacy_and_coloured_format_no_title_or_id_disclosure(self):
        title = request('xdg_toplevel#12.set_title("private wl_surface#10.attach(wl_buffer#21, 0, 0)")')
        old = (window() + title + DMA + attach() + commit()).replace("#", "@").replace("{private-queue} ", "")
        d = self.read("\033[32m" + old.replace("\n", "\033[0m\r\n\033[32m").removesuffix("\033[32m"))
        self.assertEqual(d["state"], "dmabuf")
        self.assertEqual(d["attach"], 1)
        self.assertNotIn("875713089", json.dumps(d))
        self.assertIn("零拷贝", trace.describe(d))

    def test_reject_unsafe_or_unrecognised_input_without_path_in_error(self):
        def rejected(path):
            with self.assertRaises(Problem) as caught:
                trace.inspect(path)
            self.assertNotIn("private", str(caught.exception))

        rejected(self.path)
        rejected(self.path.parent)
        for payload in ("", "private create_immed() wl_buffer", window() + "\0", "x" * (trace.MAX_LINE + 1)):
            self.path.write_text(payload)
            rejected(self.path)
        self.path.write_text(window())
        with patch.object(trace, "MAX_BYTES", 10):
            rejected(self.path)
        with patch.object(trace, "MAX_LINES", 1):
            rejected(self.path)
        link = self.path.with_suffix(".link")
        link.symlink_to(self.path)
        rejected(link)
