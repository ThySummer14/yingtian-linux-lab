"""Accept only complete, ordered measurements. A rejected query contributes no frames."""

import re
from collections import deque

from .build import REVISIONS

CASES = ("compatible", "zero_retry", "dedicated", "disjoint")
PRE = ("clear", "first", "first_white", "moved", "moved_black", "held", "held_white")
POST = ("replacement", "held_again", "held_black")
CONTROL = "control_no_blend"
PIXELS = 128 * 80


def require(ok, label):
    if not ok:
        raise ValueError("Incomplete or inconsistent allocation trace: " + label)


def parse(log, key, case):
    events = deque(line.split() for line in log.splitlines())

    def event(name, count):
        row = events.popleft() if events else []
        require(row[:2] == ["LAB", name] and len(row) == 2 + count, name)
        return row[2:]

    def numbers(name, count):
        values = [int(n) for n in event(name, count)]
        require(min(values) >= 0, name)
        return values

    label, scenario, driver, api, validated = event("device", 5)
    require((label, scenario, driver, validated) == (key, case, "llvmpipe", "1"), "validated CPU driver")
    pr = key == "pr5409"
    first = None
    if case == "zero_retry":
        require(numbers("query", 7)[3:] == [0, 0, 0, 0], "zero injection")
        (first,) = event("first", 1)
        require(first == ("vulkan_error" if pr else "unsupported"), "initial refusal")
    query = numbers("query", 7)
    require(numbers("query", 7) == query, "strict and guest input mismatch")
    bit, raw, own, mask, requested, size, align = query
    require(bit & raw and not own and size >= PIXELS * 4 and align > 1, "real requirements")
    require(mask != 0 and bool(mask & bit) == (case != "disjoint"), "test mask")
    require(requested == int(case == "dedicated"), "dedicated requirement")
    strict, guest, length, alignment = event("fit", 4)
    unusual = case in ("disjoint", "dedicated")
    require(strict == ("unsupported" if unusual else "ok"), "strict fit")
    rejected = unusual and not pr
    require(guest == ("unsupported" if rejected else "ok"), "guest fit")
    data = {"strict": strict, "guest": guest, "first": first, "query": query}
    frames, immediate, settled = {}, None, None
    if rejected:
        require((length, alignment) == ("0", "0"), "unexpected fit")
    else:
        require(int(length) >= size and int(alignment) >= align, "logical size")
        source = "HeapOwn" if unusual else "Heap"
        backing = {"dedicated": "dedicated", "disjoint": "pool"}.get(case, "in_block")
        for fault in ("unaligned", "past_end"):
            if not unusual:
                require(event("source", 1) == [source], "deferred range check")
            require(event("reject", 1) == [fault], "range check")

        def bind():
            require(event("source", 1) == [source], "selection")
            require(event("bound", 2) == [backing, str(size)], "successful binding")

        def frame(phase):
            name, rgb, alpha, clear, edge, solid, digest = event("pixels", 7)
            require((name, rgb, alpha) == (phase, "0", "0"), "pixel comparison")
            counts = list(map(int, (clear, edge, solid)))
            require(min(counts) >= 0 and sum(counts) == PIXELS, "alpha population")
            require(re.fullmatch("[0-9a-f]{64}", digest), "readback SHA-256")
            frames[phase] = {"alpha": counts, "sha256": digest}

        bind()
        bind()
        memory = numbers("memory", 5)
        require(memory[0] >= 2 * int(length), "heap range")
        require(memory[1] == (2 * size if backing == "dedicated" else 0), "dedicated bytes")
        require(memory[3] == (2 * size if backing == "pool" else 0), "pool occupied bytes")
        require(memory[2] >= memory[3], "pool block size")
        for phase in PRE:
            frame(phase)
        bind()
        for phase in POST:
            frame(phase)
        (transferred,) = numbers("transfer", 1)
        frame(CONTROL)
        mismatches = numbers("control", 2)
        require(min(mismatches) > 0 and max(mismatches) <= PIXELS, "negative control")
        require(frames["first"] == frames["held"] == frames["held_again"] == frames[CONTROL], "snapshot")
        require(
            frames["first"] != frames["moved"] and min(frames["first"]["alpha"]) > 0, "motion and edges"
        )
        require(frames["first_white"] == frames["held_white"] != frames[CONTROL], "white composite")
        require(frames["clear"] == frames["replacement"], "replacement")
        immediate = numbers("released", 3)
        settled = numbers("settled", 3)
        data.update(
            fit=[int(length), int(alignment)],
            source=source,
            backing=backing,
            binds=3,
            memory=memory,
            runtime_copy_bytes=transferred,
            control_differences=mismatches,
        )
    require(numbers("teardown", 5) == [0] * 5, "device teardown")
    event("done", 0)
    require(not events, "trailing output")
    return int(api), data, frames, immediate, settled


def summarize(logs, repeats):
    require(set(logs) == set(REVISIONS) and repeats > 0, "revisions")
    cases, reference, versions = {}, {}, set()
    completed = 0
    for key, scenarios in logs.items():
        require(set(scenarios) == set(CASES), "cases")
        cases[key] = {}
        for case, samples in scenarios.items():
            require(len(samples) == repeats, "repetition count")
            record = None
            release = []
            for sample in samples:
                api, observed, frames, immediate, settled = parse(sample, key, case)
                versions.add(api)
                require(record is None or record == observed, "run-to-run difference")
                record = observed
                if frames:
                    require(not reference or reference == frames, "cross-run image difference")
                    reference = frames
                    completed += 1
                    release.append([immediate, settled])
            if release:
                record["release_samples"] = release
            cases[key][case] = record
    require(len(versions) == 1 and completed == 8 * repeats, "comparison coverage")
    return {
        "scope": "macOS CPU llvmpipe with validation, injected Private requirements, no Apple guest",
        "vk_api": versions.pop(),
        "repeats": repeats,
        "successful_scenes": completed,
        "rejected_queries": 4 * repeats,
        "normal_readbacks": (len(PRE) + len(POST)) * completed,
        "no_blend_controls": completed,
        "zero_live_resources_at_device_teardown": True,
        "query_columns": [
            "private_bit",
            "raw_bits",
            "raw_dedicated",
            "test_bits",
            "test_dedicated",
            "size",
            "align",
        ],
        "memory_columns": [
            "heap_len",
            "own_bytes",
            "pool_block_bytes",
            "pool_used_bytes",
            "pool_allocs_in_use",
        ],
        "release_samples": "per run after wait_idle and after at most 1 s: own bytes, pool block bytes, pool used bytes",
        "shared_readbacks": reference,
        "cases": cases,
    }
