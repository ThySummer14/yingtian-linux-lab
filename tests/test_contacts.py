"""Regression tests for a held contact, input loss and an interrupted watcher."""
import os
from types import SimpleNamespace
import unittest

import replay
from replay import CODES, event
from touch.contacts import SessionEnded, fresh_tracker, guarded_selectors, may_start, require_quiet


class GestureBoundary(unittest.TestCase):
    def setUp(self):
        self.panel = replay.Panel(True)
        self.panel.fd = -1
        self.api = replay.load("after", self.panel)
        self.events = []
        self.actions = []
        self.api.update(time=SimpleNamespace(monotonic=lambda: 1.0), read_display_transform=lambda: 0,
                        dispatch_gesture=lambda *action: self.actions.append(action))
        self.tracker_type = fresh_tracker(self.api["TouchTracker"], self.events.append)

    def start(self, count):
        self.api["fcntl"].ioctl = replay.snapshot(count)
        self.tracker = self.tracker_type(self.panel)

    def feed(self, *frames):
        for frame in frames:
            self.panel.frames = frame
            self.tracker.process_events()

    def dropped(self):
        self.feed([event(CODES.SYN_DROPPED, kind=CODES.EV_SYN),
                   event(CODES.SYN_REPORT, kind=CODES.EV_SYN)])

    def test_all_turns_and_directions(self):
        self.assertEqual(replay.replay_restart(), 16)

    def test_initial_unknown_snapshot_blocks_activation(self):
        with self.assertRaisesRegex(RuntimeError, "complete initial"):
            self.tracker_type(self.panel)

    def test_all_fingers_must_lift_even_if_the_count_changes(self):
        self.start(4)
        # Drop just the last finger. Three old fingers can still move.
        self.feed([event(CODES.ABS_MT_SLOT, 3), event(CODES.ABS_MT_TRACKING_ID, -1),
                   event(CODES.SYN_REPORT, kind=CODES.EV_SYN)])
        _, move, end = replay.swipe(0, 3)
        self.feed(move)
        self.assertEqual(self.events, ["waiting"])
        self.feed(end)
        self.assertEqual(self.events, ["waiting", "released"])
        self.assertFalse(self.actions)
        self.feed(*replay.swipe(0, 3))
        self.assertEqual(self.actions, [(3, "left")])

    def test_event_loss_during_gesture_requires_resync_and_release(self):
        self.start(0)
        down, move, up = replay.swipe(0, 3)
        self.feed(down)
        self.api["fcntl"].ioctl = replay.snapshot(3)
        self.dropped()
        self.feed(move, up)
        self.assertFalse(self.actions)
        self.assertEqual(self.events, ["clear", "waiting", "released"])
        self.feed(*replay.swipe(0, 4, "right"))
        self.assertEqual(self.actions, [(4, "right")])

    def test_lost_snapshot_does_not_reuse_last_known_slots(self):
        self.start(3)
        self.api["fcntl"].ioctl = replay.no_slots
        with self.assertRaisesRegex(RuntimeError, "complete initial"):
            self.dropped()


class ObserverBoundary(unittest.TestCase):
    def test_ambiguous_state_cannot_start_a_reader(self):
        good = [{"solitaryBlockedBy": []}]
        self.assertTrue(may_start(1, good))
        for code in (0, 2, -1, None, True, 1.0):
            self.assertFalse(may_start(code, good))
        for monitors in ([], None, [None], [{}], good * 2, [{"solitaryBlockedBy": None}],
                         [{"solitaryBlockedBy": "LOCK"}], [{"solitaryBlockedBy": [None]}],
                         [{"solitaryBlockedBy": ["WORKSPACE"]}], [{"solitaryBlockedBy": ["LOCK"]}]):
            self.assertFalse(may_start(1, monitors))

    def test_notification_takes_priority_over_a_simultaneously_ready_input(self):
        read, write = os.pipe()
        touch, send = os.pipe()
        for fd in (read, write, touch, send):
            self.addCleanup(os.close, fd)
        api = guarded_selectors(read)
        with api.DefaultSelector() as poll:
            poll.register(touch, api.EVENT_READ)
            require_quiet(read)
            os.write(send, b"1")
            self.assertEqual(poll.select(.5)[0][0].fd, touch)
            os.write(write, b"L")
            with self.assertRaises(SessionEnded):
                poll.select(.5)
            with self.assertRaises(SessionEnded):
                require_quiet(read)
            self.assertEqual(os.read(read, 1), b"L")  # Supervisor still receives the event.

    def test_watcher_eof_wakes_idle_reader(self):
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        os.close(write)
        with guarded_selectors(read).DefaultSelector() as poll:
            with self.assertRaises(SessionEnded):
                poll.select(.5)
            with self.assertRaises(SessionEnded):
                require_quiet(read)
