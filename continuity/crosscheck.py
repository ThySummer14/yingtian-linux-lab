"""Offline comparison of Android vkjson and the isolated feature probe. No device I/O."""

import json

from continuity import vulkan as vk
from deploy import device
from deploy.common import Problem, require

PROBE_LIMIT = 64 * 1024
NOTICE = (
    "只核对同一启动、同一驱动的两份报告。版本相同无法证明来自同一台设备。"
    "保留原始冲突，页大小只来自探针。仍需实测设备创建、共享缓冲区与出图。"
)
# First key is the structure used by the pinned runtime. Null for an unavailable
# alias (e.g. Vulkan 1.4 on a 1.3 GPU with EXT lines) is expected, not false.
READS = {
    "shaderInt8": {"core12": 2, "single": 2, "KHR": "VK_KHR_shader_float16_int8"},
    "bresenhamLines": {
        "EXT": "VK_EXT_line_rasterization",
        "core14": 4,
        "single": 4,
        "KHR": "VK_KHR_line_rasterization",
    },
    "shaderDrawParameters": {"core11": 2, "single": 1},
}
PORTABILITY = (
    "imageViewFormatSwizzle",
    "imageViewFormatReinterpretation",
    "mutableComparisonSamplers",
    "multisampleArrayImage",
    "imageView2DOn3DImage",
)
INVALID = "无法核对报告。请提供完整 vkjson 和同一次采集的探针 NDJSON。"


def _text(raw, limit):
    require(isinstance(raw, (bytes, str)) and len(raw) <= limit, INVALID)
    if isinstance(raw, bytes):
        return raw.decode("utf-8")
    require(len(raw.encode("utf-8")) <= limit, INVALID)
    return raw


def _reject(_):
    raise Problem(INVALID)


def _parse(text):
    return json.loads(text, object_pairs_hook=vk.unique, parse_constant=_reject)


def _probe(raw):
    lines = _text(raw, PROBE_LIMIT).splitlines()
    require(1 <= len(lines) <= 65, INVALID)
    host, *rows = [_parse(line) for line in lines]
    require(vk.obj(host).get("kind") == "host", INVALID)
    count = host.get("device_count")
    require(count is None or (type(count) is int and 0 <= count <= 64), INVALID)

    def numbers(record, fields):
        for field in fields:
            value = record.get(field)
            require(value is None or (type(value) is int and vk.uint(value) is not None), INVALID)

    numbers(host, ("page_size", "loaderVersion"))
    seen = set()
    for row in rows:
        require(vk.obj(row).get("kind") == "gpu", INVALID)
        numbers(row, ("vendorID", "apiVersion", "driverID", "driverVersion"))
        i = row.get("index")
        require(type(i) is int and count is not None and 0 <= i < count and i not in seen, INVALID)
        seen.add(i)
        for field, aliases in READS.items():
            group = row.get(field, {})
            require(isinstance(group, dict), INVALID)
            require(all(group.get(a) is None or type(group[a]) is bool for a in aliases), INVALID)
    return host, rows


def _version(value):
    version = vk.uint(value)
    return version if version and version >> 22 == 1 else None


def _key(props, driver_id, driver_version):
    return (
        vk.uint(props.get("vendorID")) or None,
        _version(props.get("apiVersion")),
        driver_id or None,
        driver_version or None,
    )


def _compatible(a, b):
    # An incomplete second record could denote the same GPU. Do not force a match.
    return all(x == y or x is None or y is None for x, y in zip(a, b))


def _match(i, keys, probe_keys, conflict, common_issue):
    if conflict:
        return "metadata_conflict", None
    if common_issue:
        return common_issue, None
    key = keys[i]
    if None in key:
        return "metadata_missing", None
    possible = [j for j, other in enumerate(probe_keys) if _compatible(key, other)]
    if not possible:
        return "metadata_mismatch", None
    if len(possible) != 1 or sum(_compatible(key, other) for other in keys) != 1:
        return "ambiguous", None
    j = possible[0]
    return ("matched", j) if key == probe_keys[j] else ("metadata_missing", None)


def _compare(field, baseline, native, names, minor):
    prior = next(group for group in ("observed", "below", "conflict", "unknown") if field in baseline[group])
    if native is None:
        return {"vkjson": prior, "probe": "unpaired", "agreement": "unpaired", "readings": {}}
    aliases = READS[field]
    values = {a: native.get(field, {}).get(a) for a in aliases}

    def available(rule):
        if isinstance(rule, int):
            return minor >= rule
        if minor < 1:
            return False
        return None if names is None else rule in names

    legal = {a: available(rule) for a, rule in aliases.items()}
    primary = next(iter(aliases))
    reported = set(values.values()) - {None}
    if len(reported) > 1 or any(legal[a] is False and v is not None for a, v in values.items()):
        result = "conflict"
    elif legal[primary] is not True or any(legal[a] and v is None for a, v in values.items()):
        result = "unknown"
    else:
        result = "observed" if values[primary] else "below"
    if "conflict" in (prior, result):
        agreement = "conflict"
    elif "unknown" in (prior, result):
        agreement = "unknown"
    else:
        agreement = "agree" if prior == result else "disagree"
    return {"vkjson": prior, "probe": result, "agreement": agreement, "readings": values}


def _conditional(row, names):
    out = {status: [] for status in ("observed", "below", "unknown", "conflict")}
    if names is None:
        out["unknown"].append("VK_KHR_portability_subset")
    elif "VK_KHR_portability_subset" in names:
        group = vk.obj(vk.obj(row.get("VK_KHR_portability_subset")).get("portabilitySubsetFeaturesKHR"))
        for name in PORTABILITY:
            status = {True: "observed", False: "below", None: "unknown"}[vk.bit(group.get(name))]
            out[status].append(name)

    # Only EXT is queried in floor.rs. A false/missing extension costs one
    # descriptor, not a refusal. Resolve just the two exact boundary cases.
    def nulls(tag):
        ext = f"VK_{tag}_robustness2"
        if names is None or ext not in names:
            return None
        features = vk.obj(vk.obj(row.get(ext)).get(f"robustness2Features{tag}"))
        return vk.bit(features.get("nullDescriptor"))

    ext, khr = nulls("EXT"), nulls("KHR")
    if names is not None and "VK_EXT_robustness2" not in names:
        ext = False
    elif ext is not None and khr is not None and ext != khr:
        out["conflict"].append("nullDescriptor")
        ext = None
    limits = vk.obj(vk.obj(row.get("properties")).get("limits"))
    desc = vk.obj(vk.obj(row.get("core12")).get("properties"))
    for name, extra in (
        ("maxPerStageUpdateAfterBindResources", vk.uint(limits.get("maxColorAttachments"))),
        ("maxUpdateAfterBindDescriptorsInAllPools", 24000),
    ):
        if extra is not None and vk.uint(desc.get(name)) == 393216 + extra:
            out[{True: "observed", False: "below", None: "unknown"}[ext]].append(name)
    return out


def crosscheck(raw_vkjson, raw_probe=None):
    """Compare two in-memory reports. Return allowlisted fields only, in vkjson order."""
    try:
        raw = _text(raw_vkjson, device.SDK_SIZE)
        doc = _parse(raw)
        require(isinstance(doc, dict) and "source" not in doc and "paired" not in doc, INVALID)
        summaries = device.gpu(raw)
        require(summaries, INVALID)
        require(
            all(
                any(
                    isinstance(row.get(name), dict) and row[name]
                    for name in ("properties", "features", "core11", "core12", "driverProperties")
                )
                for row in doc["devices"]
            ),
            INVALID,
        )
        host, probes = _probe(raw_probe) if raw_probe is not None else ({}, [])
    except (Problem, ValueError, OverflowError, RecursionError):
        if raw_probe is None:
            raise Problem("无法核对报告。请提供完整的系统 vkjson 原始文件。") from None
        raise Problem(INVALID) from None

    rows = doc["devices"]
    keys = [
        _key(vk.obj(r.get("properties")), s["driver_id"], s["driver_version"]) for r, s in zip(rows, summaries)
    ]
    probe_keys = [_key(r, r.get("driverID"), r.get("driverVersion")) for r in probes]
    loader = _version(host.get("loaderVersion"))
    common_issue = None
    if raw_probe is None:
        common_issue = "not_supplied"
    elif host.get("device_count") != len(probes):
        common_issue = "probe_incomplete"
    elif len(rows) != len(probes):
        common_issue = "count_mismatch"
    elif not loader or not _version(doc.get("apiVersion")):
        common_issue = "metadata_missing"
    elif loader != _version(doc["apiVersion"]):
        common_issue = "loader_mismatch"

    devices = []
    for i, (row, summary) in enumerate(zip(rows, summaries)):
        pairing, j = _match(i, keys, probe_keys, summary["conflict"], common_issue)
        native = probes[j] if j is not None else None
        baseline = vk.classify(summary, doc, row)
        names = vk.extensions(row)
        # probe.cpp asks for Vulkan 1.4 on a 1.1+ loader. The actual device can expose less.
        minor = ((keys[i][1] or 0) >> 12) & 1023 if loader and loader >= (1 << 22) + (1 << 12) else 0
        checks = {name: _compare(name, baseline, native, names, minor) for name in READS}
        devices.append(
            {
                "index": i,
                "pairing": pairing,
                "vulkan": baseline,
                "checks": checks,
                "conditional": _conditional(row, names),
            }
        )
    page = host.get("page_size")
    return {
        "schema": 1,
        "paired": sum(d["pairing"] == "matched" for d in devices),
        "probe_count": host.get("device_count"),
        "page_size": page if page in (4096, 16384, 65536) else None,
        "devices": devices,
        "notice": NOTICE if raw_probe is not None else vk.NOTICE,
    }
