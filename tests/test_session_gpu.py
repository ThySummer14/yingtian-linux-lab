"""Synthetic local desktop outputs. No system utilities, sockets or GPU calls."""

import json
import os
import subprocess
import unittest
from unittest.mock import patch

from deploy import session_gpu as session
from deploy.common import Problem

# Keep the observable field names used by Mesa and Vulkan-Tools. All values are synthetic.
VK = """GPU0:
    deviceType = PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU
    deviceName = Immortalis-G999-private
    driverName = Mali
    deviceUUID = private
GPU1:
    deviceName = Virtio-GPU Venus (Mali)
GPU2:
    deviceName = Virtio-GPU Venus (llvmpipe)
GPU3:
    deviceType = PHYSICAL_DEVICE_TYPE_CPU
    driverName = venus
GPU4:
    deviceName = private
    driverInfo = Mali
"""
EGL = """GBM platform:
OpenGL core profile renderer: llvmpipe
Wayland platform:
EGL driver name: private
OpenGL core profile renderer: zink Vulkan 1.4(Mali-G999-private)
OpenGL compatibility profile renderer: zink Vulkan 1.4(Mali-G999-private)
OpenGL ES profile renderer: llvmpipe (LLVM)
X11 platform:
OpenGL compatibility profile renderer: zink Vulkan 1.4(Virtio-GPU Venus)
Surfaceless platform:
OpenGL ES profile renderer: Mali-G999-private
"""
WL = """interface: 'wp_presentation', version:  1, name:  45
    clock_id: 1
    refresh: 144.000 Hz
"""


class SessionTests(unittest.TestCase):
    def read(self, env, responses):
        calls = {}

        def run(argv, **kwargs):
            tool = argv[0].rsplit("/", 1)[-1]
            calls[tool] = (argv[1:], kwargs["env"])
            self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stdout"], subprocess.PIPE)
            self.assertLessEqual(kwargs["timeout"], 4)
            self.assertFalse(kwargs.get("shell"))
            result = responses[tool]
            if isinstance(result, Exception):
                raise result
            if isinstance(result, int):
                return subprocess.CompletedProcess(argv, result, stdout=EGL.encode())
            return subprocess.CompletedProcess(argv, 0, stdout=result.encode())

        def which(tool):
            return "/private/" + tool if responses.get(tool) is not None else None

        with patch.dict(os.environ, env, clear=True), patch("sys.platform", "linux"):
            with patch("os.geteuid", return_value=1000), patch("shutil.which", which):
                with patch("subprocess.run", run):
                    data = session.observe()
                    self.assertEqual(os.environ, env)
        text = session.describe(data)
        self.assertNotIn("private", json.dumps(data) + text)
        self.assertIn("零拷贝", text)
        self.assertIn("未采集实际帧率", text)
        self.assertIsNone(data["fps"])
        return data, calls

    def test_three_sources_are_independent(self):
        env = {
            "XDG_CURRENT_DESKTOP": "KDE:Plasma",
            "WAYLAND_DISPLAY": "wayland-private",
            "DISPLAY": ":0.0",
            "MESA_LOG_FILE": "/private",
            "VTEST_SOCKET_NAME": "/private",
            "VN_DEBUG": "vtest,dump",
            "MESA_VK_WSI_DEBUG": "sw",
            "VK_DRIVER_FILES": "/private",
        }
        data, calls = self.read(
            env,
            {
                "wayland-info": WL,
                "vulkaninfo": VK,
                "eglinfo": EGL,
                "glxinfo": "direct rendering: Yes\nOpenGL renderer string: softpipe (private)\n",
            },
        )
        self.assertEqual((data["desktop"], data["session"]), ("kde", "wayland"))
        self.assertEqual(data["wayland"], {"state": "ok", "presentation": "advertised"})
        self.assertEqual(data["vulkan"]["adapters"], ["mali", "venus", "llvmpipe", "software", "unknown"])
        self.assertEqual(data["egl"]["renderers"], ["zink-mali", "llvmpipe"])
        self.assertEqual(data["glx"]["renderers"], ["software"])
        self.assertEqual(calls["vulkaninfo"][0], ["--summary"])
        self.assertEqual(calls["glxinfo"][0], ["-B"])
        self.assertEqual(calls["eglinfo"][0], ["-B", "-p", "wayland"])
        self.assertEqual(calls["wayland-info"][0], ["-i", "wp_presentation"])
        for _, passed in calls.values():
            self.assertNotIn("MESA_LOG_FILE", passed)
            self.assertEqual(passed["MESA_SHADER_CACHE_DISABLE"], "true")
            self.assertEqual(passed["VN_DEBUG"], "vtest")
            for key in ("VK_DRIVER_FILES", "MESA_VK_WSI_DEBUG", "VTEST_SOCKET_NAME"):
                self.assertEqual(passed[key], env[key])

    def test_no_context_is_not_a_renderer(self):
        env = {"HYPRLAND_INSTANCE_SIGNATURE": "private", "XDG_SESSION_TYPE": "wayland"}
        data, _ = self.read(
            env,
            {
                "eglinfo": "Wayland platform:\nEGL driver name: zink\n",
                "vulkaninfo": "driverName = Mali",
                "wayland-info": "",
            },
        )
        self.assertEqual(data["desktop"], "hyprland")
        self.assertEqual(data["glx"]["state"], "skipped")
        self.assertEqual(data["egl"]["state"], "unknown")
        self.assertEqual(data["vulkan"]["state"], "unknown")
        self.assertEqual(data["wayland"]["presentation"], "not-seen")

    def test_x11_never_claims_the_wayland_or_surfaceless_context(self):
        data, calls = self.read({"DISPLAY": ":1", "XDG_CURRENT_DESKTOP": "KDE:Hyprland"}, {"eglinfo": EGL})
        self.assertEqual(data["desktop"], "unknown")
        self.assertEqual(data["session"], "x11")
        self.assertEqual(data["egl"]["renderers"], ["zink-venus"])
        self.assertEqual(data["glx"]["state"], "unavailable")
        self.assertNotIn("wayland-info", calls)

    def test_no_remote_x_connection_even_for_the_vulkan_loader(self):
        data, calls = self.read({"DISPLAY": "private:10.0"}, {"vulkaninfo": VK, "glxinfo": "", "eglinfo": ""})
        self.assertEqual(set(calls), {"vulkaninfo"})
        self.assertNotIn("DISPLAY", calls["vulkaninfo"][1])
        self.assertEqual(data["session"], "unknown")

    def test_failure_does_not_reuse_partial_output(self):
        data, _ = self.read(
            {"DISPLAY": ":0", "WAYLAND_DISPLAY": "private"},
            {
                "wayland-info": OSError("private"),
                "vulkaninfo": subprocess.TimeoutExpired("private", 4, output=VK),
                "eglinfo": 1,
                "glxinfo": "OpenGL renderer string: Mali\n" + "a" * 2**20,
            },
        )
        self.assertEqual(data["wayland"]["state"], "unavailable")
        self.assertEqual(data["vulkan"], {"state": "timeout", "adapters": []})
        for key in ("egl", "glx"):
            self.assertEqual(data[key]["state"], "failed")
            self.assertEqual(data[key]["renderers"], [])

    def test_unprivileged_linux_only(self):
        with patch("subprocess.run", side_effect=AssertionError):
            for system, uid in (("darwin", 1000), ("linux", 0)):
                with patch("sys.platform", system), patch("os.geteuid", return_value=uid):
                    with self.assertRaises(Problem):
                        session.observe()
