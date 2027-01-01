"""Read-only, per-device evidence for iDroid 0.15.2's direct metal2vulkan path."""

import argparse
import json
import sys
from pathlib import Path

from continuity.android import retail
from deploy import device, plan
from deploy.common import Problem, json_text, regular, require
from idroid.phase2.driver_profile import number

# floor.rs REQUIRED after applying the pinned iDroid series. Never print keys from the input.
FEATURES = {
    "features": """shaderInt64 shaderSampledImageArrayDynamicIndexing shaderStorageImageArrayDynamicIndexing
        shaderStorageImageWriteWithoutFormat shaderStorageImageExtendedFormats samplerAnisotropy
        shaderImageGatherExtended shaderInt16 independentBlend fragmentStoresAndAtomics fullDrawIndexUint32
        imageCubeArray depthBiasClamp drawIndirectFirstInstance depthClamp tessellationShader largePoints
        sampleRateShading occlusionQueryPrecise""",
    "core11": "multiview shaderDrawParameters",
    "core12": """bufferDeviceAddress runtimeDescriptorArray descriptorBindingPartiallyBound
        descriptorBindingUpdateUnusedWhilePending descriptorBindingSampledImageUpdateAfterBind
        descriptorBindingStorageImageUpdateAfterBind shaderSampledImageArrayNonUniformIndexing
        shaderStorageImageArrayNonUniformIndexing descriptorBindingUniformTexelBufferUpdateAfterBind
        descriptorBindingStorageTexelBufferUpdateAfterBind shaderUniformTexelBufferArrayDynamicIndexing
        shaderStorageTexelBufferArrayDynamicIndexing shaderUniformTexelBufferArrayNonUniformIndexing
        shaderStorageTexelBufferArrayNonUniformIndexing samplerMirrorClampToEdge shaderInt8 scalarBlockLayout
        uniformBufferStandardLayout vulkanMemoryModel vulkanMemoryModelDeviceScope shaderOutputLayer
        shaderSubgroupExtendedTypes timelineSemaphore hostQueryReset""",
    "core13": """subgroupSizeControl computeFullSubgroups robustImageAccess shaderDemoteToHelperInvocation
        shaderTerminateInvocation shaderZeroInitializeWorkgroupMemory synchronization2 maintenance4
        dynamicRendering pipelineCreationCacheControl""",
    "line": "bresenhamLines",
}
NOTICE = "只核对 iDroid 0.15.2 直接 Vulkan 路径的部分条件。实际驱动选择、设备创建、共享内存和出图仍需实测。"


def obj(value):
    return value if isinstance(value, dict) else {}


def uint(value):
    return number(int(value) if type(value) is float and value.is_integer() else value)


def bit(value):
    if type(value) is bool:
        return value
    return {0: False, 1: True}.get(uint(value))


def minimum(value, needed):
    return None if value is None else value >= needed


def extensions(data):
    rows = data.get("extensions")
    if isinstance(rows, list) and all(isinstance(obj(r).get("extensionName"), str) for r in rows):
        return {r["extensionName"] for r in rows}
    return None


def features(row, names):
    # Prefer the core table (or EXT for line rasterization). An alias cannot fill a missing core bit.
    groups = {key: obj(obj(row.get(key)).get("features")) for key in ("core11", "core12", "core13")}
    groups["features"] = obj(row.get("features"))
    groups["line"] = obj(obj(row.get("VK_EXT_line_rasterization")).get("lineRasterizationFeaturesEXT"))
    primary = {name: bit(groups[key].get(name)) for key, fields in FEATURES.items() for name in fields.split()}
    aliases = [obj(row.get("core14")).get("features")]
    aliases += [v for k, v in row.items() if k.endswith("Features")]
    for ext in names or ():
        aliases.extend(v for k, v in obj(row.get(ext)).items() if "Features" in k)
    conflicts = set()
    for alias in aliases:
        for key, value in obj(alias).items():
            if primary.get(key) is not None and bit(value) is not None and primary[key] != bit(value):
                conflicts.add(key)
    return primary, conflicts


def queue_bits(rows):
    if not isinstance(rows, list) or not rows:
        return None
    for row in rows:
        flags = uint(obj(row).get("queueFlags"))
        if flags is None:
            return None
        if flags & 3 == 3:  # First family offering GRAPHICS and COMPUTE, as selected by floor.rs.
            return minimum(uint(row.get("timestampValidBits")), 36)
    return False


def raw_checks(instance, row):
    names = extensions(row)
    checks, conflicts = features(row, names)
    props = obj(row.get("properties"))
    for label, data in (("instance", instance), ("device", props)):
        version = uint(data.get("apiVersion"))
        checks[label + ".Vulkan1.3"] = (
            minimum(version, (1 << 22) | (3 << 12)) if version and version >> 22 == 1 else None
        )
    for name, available in (
        ("VK_KHR_surface", extensions(instance)),
        ("VK_KHR_swapchain", names),
        ("VK_EXT_line_rasterization", names),
    ):
        checks[name] = name in available if available is not None else None
    limits = obj(props.get("limits"))
    desc = obj(obj(row.get("core12")).get("properties"))
    for key in ("timestampComputeAndGraphics", "standardSampleLocations"):
        checks[key] = bit(limits.get(key))
    for key, n in (
        ("maxColorAttachments", 8),
        ("maxFragmentOutputAttachments", 8),
        ("maxSamplerAllocationCount", 4000),
    ):
        checks[key] = minimum(uint(limits.get(key)), n)
    for prefix in ("maxPerStageDescriptorUpdateAfterBind", "maxDescriptorSetUpdateAfterBind"):
        for kind, n in (("SampledImages", 196608), ("StorageImages", 196608), ("Samplers", 24000)):
            checks[prefix + kind] = minimum(uint(desc.get(prefix + kind)), n)
    # Without nullDescriptor the runtime needs one extra descriptor. Keep the boundary undecided.
    for key, extra in (
        ("maxPerStageUpdateAfterBindResources", uint(limits.get("maxColorAttachments"))),
        ("maxUpdateAfterBindDescriptorsInAllPools", 24000),
    ):
        value = uint(desc.get(key))
        checks[key] = None if extra is None or value == 393216 + extra else minimum(value, 393216 + extra)
    checks["graphicsComputeQueue.timestampValidBits"] = queue_bits(row.get("queues"))
    memory = obj(row.get("memory"))
    types = memory.get("memoryTypes")
    flags = [uint(obj(t).get("propertyFlags")) for t in types] if isinstance(types, list) else []
    complete = flags and len(flags) == uint(memory.get("memoryTypeCount")) and None not in flags
    for name, mask in (("private", 1), ("shared", 10), ("ring", 7)):
        checks["memory." + name] = any(f & mask == mask for f in flags) if complete else None
    size = limits.get("maxComputeWorkGroupSize")
    return checks, conflicts, size if isinstance(size, list) and len(size) == 3 else [None] * 3


def classify(summary, instance=None, row=None):
    if row is None:
        checks = {"shaderInt64": summary["shader_int64"], "remainingVkJsonFields": None}
        conflicts, size = set(), []
    else:
        checks, conflicts, size = raw_checks(instance, row)
    relaxed = []
    if checks.get("shaderOutputLayer") is False and "shaderOutputLayer" not in conflicts:
        relaxed.append("shaderOutputLayer")
    groups = {"maxComputeWorkGroupInvocations": (summary["max_compute_invocations"], 1024)}
    for index, value in enumerate(size):
        groups[f"maxComputeWorkGroupSize[{index}]"] = (uint(value), (1024, 1024, 64)[index])
    for key, (value, needed) in groups.items():
        checks[key] = minimum(value, needed)
        if value is not None and min(384, needed) <= value < needed:
            relaxed.append(key)
    return {
        **{
            group: sorted(k for k, v in checks.items() if v is state and k not in conflicts)
            for group, state in (("below", False), ("unknown", None), ("observed", True))
        },
        "conflict": sorted(conflicts),
        "relaxed": sorted(relaxed),
    }


def unique(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), "重复字段。")
    return fields


def from_vkjson(raw):
    summaries = device.gpu(raw)
    require(summaries, "无法读取 Vulkan 设备列表。")
    data = json.loads(raw, object_pairs_hook=unique)
    return [classify(s, data, r) for s, r in zip(summaries, data["devices"])]


def from_target(target, guard=retail):
    """Read capabilities into memory. Never persist the raw report or merge devices."""
    target.same()
    guard(target.properties())
    raw = target.query("cmd gpu vkjson")
    target.same()
    return from_vkjson(raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description=NOTICE)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--scan", type=Path, help="部署助手保存的 device.json")
    inputs.add_argument("--vkjson", type=Path, help="已保存的 cmd gpu vkjson 文件")
    inputs.add_argument(
        "--device", action="store_true", help="通过已授权的 ADB 只读核对 yingtian，不保存原始报告"
    )
    parser.add_argument("--transport", type=int, help="多台设备时指定临时连接编号，与 --device 一起使用")
    parser.add_argument("--json", action="store_true", help="输出完整字段分类，省略设备标识")
    args = parser.parse_args(argv)
    if args.transport is not None and not args.device:
        parser.error("--transport 需要 --device")
    try:
        if args.device:
            source = "ADB 只读查询"
            results = from_target(device.Bridge().connect(args.transport))
        elif args.scan:
            record = plan.read_record(args.scan)
            source = "扫描记录" if record["source"] == "adb" else "演示记录，不能代表真机"
            results = [classify(s) for s in record["device"]["gpu"]]
        else:
            source = "本地 vkjson"
            require(regular(args.vkjson) and args.vkjson.stat().st_size <= device.SDK_SIZE, "文件异常。")
            results = from_vkjson(args.vkjson.read_bytes())
        require(results, "缺少 GPU 记录。")
    except (Problem, ValueError, OSError, OverflowError, RecursionError):
        if args.device:
            print("无法确认设备或读取 Vulkan。请检查 yingtian 机型、ADB 授权与临时连接编号。", file=sys.stderr)
        else:
            print("无法读取记录。请核对输入格式和 GPU 列表，vkjson 限 4 MiB。", file=sys.stderr)
        return 2
    if args.json:
        print(json_text({"source": source, "devices": results, "notice": NOTICE}).rstrip())
    else:
        print(source)
        for i, result in enumerate(results, 1):
            print(f"设备 {i}，已有读数支持的条件共 {len(result['observed'])} 项。")
            for key, label in (
                ("below", "常规要求不符"),
                ("relaxed", "其中可由 small 模式放宽"),
                ("conflict", "同名读数矛盾"),
                ("unknown", "缺失或无法确认"),
            ):
                if result[key]:
                    values = result[key]
                    text = "、".join(values[:6]).replace("remainingVkJsonFields", "其他条件需原始 vkjson")
                    print(label, text if len(values) <= 6 else f"{text} 等 {len(values)} 项（--json 查看全部）")
        print(NOTICE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
