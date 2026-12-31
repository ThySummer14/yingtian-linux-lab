#!/usr/bin/env bash
# Read-only, auto-redacted diagnostic summary collector for Xiaomi Pad 9 Pro Max (yingtian).
# Performs ZERO sysfs writes, ZERO credential reads, and omits IPs/MACs/serials/hostnames.
set -euo pipefail

PHASE="baseline"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --phase)
      PHASE="${2:-baseline}"
      shift 2
      ;;
    --phase=*)
      PHASE="${1#--phase=}"
      shift
      ;;
    -h|--help)
      echo "Usage: $0 [--phase baseline|pre|post|dp]"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

case "$PHASE" in
  baseline|pre|post|dp) ;;
  *)
    echo "Invalid phase '$PHASE' (expected baseline|pre|post|dp)" >&2
    exit 2
    ;;
esac

if command -v python3 >/dev/null 2>&1; then
  python3 - "$PHASE" <<'PY'
import glob
import json
import os
import re
import stat
import subprocess
import sys

phase = sys.argv[1]

def redact(text: str) -> str:
    if not text:
        return ""
    # Strip IPv4, IPv6, MAC addresses, and obvious serial/UUID patterns
    text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "[REDACTED_IP]", text)
    text = re.sub(r"\b(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}\b", "[REDACTED_IP6]", text)
    text = re.sub(r"\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b", "[REDACTED_MAC]", text)
    text = re.sub(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b", "[REDACTED_UUID]", text)
    text = re.sub(r"(?i)(serial(?:no)?|androidboot\.serialno)\s*[:=]\s*\S+", r"\1=[REDACTED]", text)
    return text.strip()

def read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return redact(fh.read().replace("\x00", " "))
    except OSError:
        return "unknown"

def run_cmd(cmd: list[str], timeout: float = 4.0) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=timeout, check=False)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError):
        return -1, ""

def parse_kv(text: str, keys: tuple[str, ...]) -> dict[str, str]:
    out = {}
    for k in keys:
        out[k] = "unknown"
    for line in text.splitlines():
        s = line.strip()
        for k in keys:
            if s.startswith(k):
                _, sep, val = s.partition("=" if "=" in s and ":" not in s.split("=")[0] else ":")
                if sep:
                    out[k] = redact(val.strip())
    return out

# 1. Platform / kernel / hardware identity
uname_rc, uname_out = run_cmd(["uname", "-r"])
platform = {
    "kernel_release": redact(uname_out) if uname_rc == 0 and uname_out.strip() else "unknown",
    "dt_compatible": read_text("/proc/device-tree/compatible"),
    "dt_model": read_text("/proc/device-tree/model"),
    "mali_gpuinfo": read_text("/sys/class/misc/mali0/device/gpuinfo"),
}

# 2. GPU / renderers (read-only probes)
vk_rc, vk_out = run_cmd(["vulkaninfo", "--summary"], timeout=3.0)
vulkan = parse_kv(vk_out, ("apiVersion", "deviceName", "driverName", "driverInfo")) if vk_rc == 0 else {
    "apiVersion": "unknown", "deviceName": "unknown", "driverName": "unknown", "driverInfo": "unknown"
}
gl_rc, gl_out = run_cmd(["glxinfo", "-B"], timeout=3.0)
opengl = parse_kv(gl_out, ("OpenGL renderer string", "OpenGL version string")) if gl_rc == 0 else {
    "OpenGL renderer string": "unknown", "OpenGL version string": "unknown"
}
sock_path = "/run/venus/vtest.sock"
sock_info = {"exists": False, "is_socket": False, "mode": "unknown"}
try:
    st = os.lstat(sock_path)
    sock_info = {
        "exists": True,
        "is_socket": stat.S_ISSOCK(st.st_mode),
        "mode": oct(stat.S_IMODE(st.st_mode)),
    }
except OSError:
    pass

gpu_env = {
    k: redact(os.environ.get(k, "")) or "unset"
    for k in ("VTEST_SOCKET_NAME", "VK_ICD_FILENAMES", "GALLIUM_DRIVER", "MESA_LOADER_DRIVER_OVERRIDE", "VN_PERF", "ZINK_DEBUG")
}

# 3. Sleep / wakeup counters
sstats = {}
for key in ("success", "fail", "last_failed_dev", "last_failed_errno", "last_failed_step"):
    sstats[key] = read_text(f"/sys/power/suspend_stats/{key}")
wake_irq = read_text("/sys/power/pm_wakeup_irq")
wake_irq_line = "unknown"
if wake_irq.isdigit():
    irqs = read_text("/proc/interrupts")
    for line in irqs.splitlines():
        if re.match(rf"^\s*{re.escape(wake_irq)}:", line):
            wake_irq_line = redact(re.sub(r"\s+", " ", line))
            break
sleep = {
    "mem_sleep": read_text("/sys/power/mem_sleep"),
    "pm_wakeup_irq": wake_irq,
    "pm_wakeup_irq_line": wake_irq_line,
    "suspend_stats": sstats,
}

# 4. Display connectors & backlights
connectors = {}
for cdir in sorted(glob.glob("/sys/class/drm/card*-*")):
    name = os.path.basename(cdir)
    status = read_text(os.path.join(cdir, "status"))
    dpms = read_text(os.path.join(cdir, "dpms"))
    modes_raw = read_text(os.path.join(cdir, "modes"))
    modes = modes_raw.splitlines()[:3] if modes_raw != "unknown" else []
    connectors[name] = {"status": status, "dpms": dpms, "modes_top3": modes}

backlights = {}
for bdir in sorted(glob.glob("/sys/class/backlight/*")):
    name = os.path.basename(bdir)
    backlights[name] = {
        f: read_text(os.path.join(bdir, f))
        for f in ("brightness", "actual_brightness", "max_brightness", "bl_power")
    }

# 5. Touch & hall sensors
hall_disable = {}
for path in sorted(set(
    glob.glob("/sys/class/hall/xiaomi_hall/disable_algo")
    + glob.glob("/sys/devices/platform/xiaomi_hall/disable_algo")
    + glob.glob("/sys/devices/platform/*/xiaomi_hall/disable_algo")
    + glob.glob("/sys/devices/platform/soc/*/xiaomi_hall/disable_algo")
)):
    hall_disable[path] = read_text(path)
input_matches = {}
for np in sorted(glob.glob("/sys/class/input/input*/name")):
    nm = read_text(np)
    if nm in ("Xiaomi_Touch_Input_0", "xiaomi-hall"):
        input_matches[nm] = True
switch_state_path = "/sys/kernel/debug/tp_debug/switch_state"
touch_hall = {
    "xiaomi_hall_disable_algo": hall_disable if hall_disable else "unknown",
    "inputs_present": {
        "Xiaomi_Touch_Input_0": input_matches.get("Xiaomi_Touch_Input_0", False),
        "xiaomi-hall": input_matches.get("xiaomi-hall", False),
    },
    "tp_switch_state_exists": os.path.exists(switch_state_path),
    "tp_switch_state_writable": os.access(switch_state_path, os.W_OK),
}

# 6. Service health
services = {}
for unit in (
    "loa-venus.service",
    "loa-power-sleep.service",
    "loa-power.service",
    "loa-backlight-watch.service",
    "loa-thp.service",
    "loa-autorotate.service",
):
    rc, out = run_cmd(["systemctl", "show", unit, "-p", "ActiveState,SubState,NRestarts"])
    if rc == 0 and out.strip():
        services[unit] = parse_kv(out, ("ActiveState", "SubState", "NRestarts"))
    else:
        services[unit] = {"ActiveState": "unknown", "SubState": "unknown", "NRestarts": "unknown"}

# 7. Kernel log counts only (never emit raw journal/dmesg lines)
log_counts = {
    "dsi_power_on_success": 0,
    "dpu_pm_suspend": 0,
    "mtk_pci_suspend": 0,
    "vtest_client_error": 0,
}
j_rc, j_out = run_cmd(["journalctl", "-b", "--no-pager", "-q"], timeout=3.0)
if j_rc == 0 and j_out:
    log_counts["dsi_power_on_success"] = j_out.count("power change from (Off) to (On) : success")
    log_counts["dpu_pm_suspend"] = j_out.count("dpu_pm_suspend")
    log_counts["mtk_pci_suspend"] = j_out.count("mtk_pci_suspend")
    log_counts["vtest_client_error"] = j_out.count("VTEST_CLIENT_ERROR")
else:
    log_counts = {k: "unknown" for k in log_counts}

# 8. Battery snapshot
battery = {}
for pdir in sorted(glob.glob("/sys/class/power_supply/*")):
    btype = read_text(os.path.join(pdir, "type"))
    if btype.lower() == "battery" or btype == "unknown":
        name = os.path.basename(pdir)
        battery[name] = {
            f: read_text(os.path.join(pdir, f))
            for f in ("type", "status", "capacity", "charge_now", "energy_now", "current_now", "voltage_now")
        }

out = {
    "schema": "yingtian-collect-summary/v1",
    "phase": phase,
    "platform": platform,
    "vulkan": vulkan,
    "opengl": opengl,
    "venus_socket": sock_info,
    "gpu_env": gpu_env,
    "sleep": sleep,
    "drm_connectors": connectors if connectors else "unknown",
    "backlights": backlights if backlights else "unknown",
    "touch_hall": touch_hall,
    "services": services,
    "log_counts": log_counts,
    "battery": battery if battery else "unknown",
}
print(json.dumps(out, ensure_ascii=False, indent=2))
PY
else
  echo "schema=yingtian-collect-summary/v1-fallback"
  echo "phase=$PHASE"
  echo "kernel=$(uname -r 2>/dev/null || echo unknown)"
  echo "suspend_success=$(cat /sys/power/suspend_stats/success 2>/dev/null || echo unknown)"
  echo "suspend_fail=$(cat /sys/power/suspend_stats/fail 2>/dev/null || echo unknown)"
  echo "vtest_sock=$([[ -S /run/venus/vtest.sock ]] && echo socket || echo missing)"
fi
