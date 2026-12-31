"""Only admit gestures that start after the synthetic reader is ready."""
import select
import selectors
from types import SimpleNamespace


class SessionEnded(Exception):
    """The watch pipe changed state or its writer went away."""


def require_quiet(watch):
    # Leave the bytes for the supervisor. EOF is readable, too.
    if select.select([watch], [], [], 0)[0]:
        raise SessionEnded()


def guarded_selectors(watch):
    """Wake the pinned event loop on changes even when the touchscreen is idle."""
    class SessionSelector(selectors.DefaultSelector):
        def __init__(self):
            super().__init__()
            self.register(watch, selectors.EVENT_READ)

        def select(self, timeout=None):
            ready = super().select(timeout)
            if any(key.fd == watch for key, _ in ready):
                raise SessionEnded()
            return ready

    return SimpleNamespace(DefaultSelector=SessionSelector, EVENT_READ=selectors.EVENT_READ)


def may_start(probe_status, monitors):
    """The lab models exactly one initialized display and a trusted session owner."""
    if (type(probe_status) is not int or probe_status != 1 or not isinstance(monitors, list)
            or len(monitors) != 1 or not isinstance(monitors[0], dict)):
        return False
    blockers = monitors[0].get("solitaryBlockedBy")
    return (isinstance(blockers, list) and all(isinstance(b, str) for b in blockers)
            and "WORKSPACE" not in blockers and "LOCK" not in blockers)


def fresh_tracker(base, report):
    """Use the pinned recognizer unchanged once every previous slot is up."""

    class FreshTracker(base):
        def __init__(self, dev):
            super().__init__(dev)
            self._check_start()

        def _check_start(self):
            # The upstream snapshot helper tolerates a failed kernel query.
            # A missing snapshot cannot establish a clean session boundary.
            if any(type(self.slots.get(i, {}).get("tid")) is not int
                   for i in range(self.num_slots)):
                raise RuntimeError("No complete initial slot snapshot")
            self.waiting = self._held()
            report("waiting" if self.waiting else "clear")

        def _held(self):
            return any(slot["tid"] >= 0 for slot in self.slots.values())

        def reset(self):
            # On SYN_DROPPED invalidate both old contacts and the old gesture.
            self.slots.clear()
            super().reset()
            self.btn_touch_released = False
            self._check_start()

        def _handle_syn_report(self):
            if not self.waiting:
                return super()._handle_syn_report()
            self.btn_touch_released = False
            if not self._held():
                self.waiting = False
                report("released")

    return FreshTracker
