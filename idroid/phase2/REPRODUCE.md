# 如何复核和重跑 iDroid 实验

[选择驱动](README.md) · [结果和失败清单](RESULTS.md) · [补丁](patches/README.md) · [English](../README.en.md)

## 快速复核

在 macOS 或 Linux 上用普通账号执行。先取得仓库，后面的快速检查都可以断网运行。没有测试平板也可以做。

```sh
git clone https://github.com/ThySummer14/yingtian-linux-lab.git
cd yingtian-linux-lab
python3 -B idroid/verify.py
python3 -B idroid/phase2/verify.py
python3 -B idroid/phase2/frame_check.py --demo
```

前两条检查只用 Python 3.9+ 标准库，已在 macOS 的 3.9 和 3.12 上测试。保留默认断言，避免使用 `-O`。第一阶段核对 8 个版本、30 个标签和 8 个 PR 的记录。第二阶段会核对 [SHA-256 清单](SHA256SUMS)，从 CSV、JSON 和截图重新检查数据关系，重建页面内容并运行解析器测试。校验通过表示保留的失败和跳过项也符合记录。它们不会重新编译上游或启动模拟器。

### 真正重新计算驱动选择

把 JDK 21 的 `java` 和 `javac` 放在 PATH 上。以下命令仍然无需联网，使用临时目录，结束后清理。

```sh
python3 -B idroid/phase2/replay_matrix.py
```

预期每版 2,880 行与完整应用类的输出逐行一致。脚本用 [官方](vendor/jvm/base/Gpu.java) 和 [平板版](vendor/jvm/t15/Gpu.java)的 Java 方法执行相同的 [DriverMatrix](DriverMatrix.java)。测试输入覆盖两种系统、五种打包方式、两种 Mali 节点状态、四种偏好、九种历史及四档内存。SoC 的 Turnip 优先条件设置为否，不模拟每个真实 Android 驱动的启动。能力、系统状态、缓存和失败日志均为构造输入。

若要用上游源码复核这些方法，在仓库根目录另开干净副本，联网取两个固定版本，再比较提取结果。

```sh
cd idroid
python3 -B experiments/sources.py --fetch base t15
python3 -B phase2/replay_matrix.py --check-sources
```

`--check-sources` 会核对六个 Java 输入的 SHA-256，再比较提取结果和仓内文件。只有维护这些文件时才需要 `--extract`，该选项会重写两份 Java 文件。

## 在本地检查日志

本节从仓库根目录运行。输入可以保存在已忽略的 `idroid/local-inputs/`，也可以改成仓库外的路径。下列 Python 工具只读给定文件，不主动查询、连接或修改设备。不要上传包含设备和账户信息的原始日志、归档或 JSON。

| 输入 | 用法 | 含义 |
|---|---|---|
| iDroid 导出的 ZIP | `python3 -B idroid/phase2/report_zip.py idroid/local-inputs/report.zip` | 只检查指定名称的摘要和 GPU 日志，不解压到磁盘。当前、历史丢失记录和探测日志分开报告。 |
| 一份 GPU 日志 | `python3 -B idroid/phase2/diagnose.py idroid/local-inputs/gpu-host.log` | 查探测状态、缺失能力与日志中的实际路径。已有缓存文本时可追加 `--record idroid/local-inputs/gpu-driver`。 |
| Android Vulkan 枚举 | `python3 -B idroid/phase2/vk_report.py idroid/local-inputs/gpu.json` | 分设备判读系统列出的 Vulkan 驱动。不会把不同设备的字段拼凑在一起。 |
| 单一驱动的三个字段 | `python3 -B idroid/phase2/driver_profile.py idroid/local-inputs/driver.json` | 读取 `driverID`、`driverVersion`、`driverInfo`，只匹配固定版本的 O3 规则。字段不全可能返回未知。 |
| SurfaceFlinger 连续时间戳 | `python3 -B idroid/phase2/frame_check.py idroid/local-inputs/actual.sf` | 要求同一图层。无起点时按相邻间隔和首尾跨度计速。需要固定时间窗时加入 `--start-ns` 与同一时钟的起点值及 `--seconds 12`，采样必须覆盖整个窗口。 |

均可加 `--json` 输出结构化结果。Vulkan 工具另支持管道输入。如果将来已经连接并授权一台测试平板，可选用 `adb shell cmd gpu vkjson | python3 -B idroid/phase2/vk_report.py -`。这一步会查询该设备。该命令在本轮 AVD 可用，零售系统是否提供仍要确认。应用自带的驱动可能和系统枚举的结果不同。

使用网页时，直接在浏览器中打开 `idroid/phase2/iDroid-GPU.html`。无需启动服务器。页面只处理本地输入，没有上传功能。网页中的示例只包含完整打包、16 GiB 条件下的 144 种输入。`python3 -B idroid/phase2/page.py` 可从模板、截图和报告重新生成页面。

## 完整研究环境

以下是重做实验的工程笔记。重跑会写入 `idroid/.work/`，也会生成新的 `evidence/`、`phase2/reports/`、截图和部分补丁文件。请在独立副本运行，保留原始快照作为对照。每个代码块都以 `idroid` 为工作目录，除非另有说明。

**全套构建仍需自己提供工具和缓存。** 本轮使用 Apple Silicon、macOS 27.2、Python 3.12、Xcode 工具、硬件虚拟化。中间文件一度超过 50 GiB。按 [tools.json](reports/tools.json) 核对版本与散列。没有在另一台全新 Mac 上从头安装整套工具链。轻量复算没有这些依赖。

| 目录或变量 | 本轮约定 |
|---|---|
| `.work/tools` | `java21-mini`、`go`、`android-36.jar`。部分阶段支持 `LAB_JDK`、`LAB_GO`、`LAB_ANDROID_JAR` 覆盖。 |
| `.work/phase2/tools` | `jdk21`、`gradle-9.9.4`、`android-ndk-r30`、`ndk29`、`rust`、`nextest`、`brew`、`apple`。Rust nightly 需含 `aarch64-linux-android` 标准库。CMake、Ninja、LLVM、SPIRV-Tools 与 Metal 的搜索顺序见 [lab.py](lab.py) 和 [gpu_next.py](gpu_next.py)。 |
| `.work/phase2/tools/android` | Android SDK platforms 37.0、37.2，build-tools 36.0.0、37.0.0，platform-tools，emulator，系统镜像 `system-images/android-37.2/default/arm64-v8a`。 |
| `.work/phase2/deps` | 缓存官方 Google SDK 软件包索引 `android-repo.xml`、GitHub 源码元数据、归档、需要时的 APK 和 GKI 输入。 |
| `.work/phase2/cache` | `cargo`、`go-mod`、`go-build` 和 `gradle`。构建前将所需依赖放到对应缓存。Gradle 首次可联网，`go_check.py` 和大部分 Rust 运行脚本按离线设置启动。 |
| `LAB_VM` | 默认取父仓库的 `.work`，需要 `vm/Image`、`vm/initramfs.gz`、`tools/runtime/bin/qemu-system-aarch64` 及其运行库。详见父仓库 [VM 准备](../../docs/vm.md)。 |
| `.work/phase2/tools/apple/Developer` | 从自己的开发环境提供所需 SDK 和 Metal 工具。移动客户端路径见 [ipad_client.py](ipad_client.py)。不需要 Apple 客体固件。 |

### 准备源码与图形依赖

```sh
python3 -B experiments/sources.py --fetch base t15
python3 -B phase2/lab.py
python3 -B phase2/graphics.py --fetch
```

`--fetch` 只取缺失的公开文件。脚本核对两份 iDroid 源码和三个图形库的 Git blob，再在独立目录按序应用补丁。完整 API 响应和只保留文件条目的缓存都可用。发布前另建了 Git 工作区，重新下载两份 iDroid 归档和 GitHub 目录数据，复用三个校验过的图形库归档。两份快照记录和图形库重放记录都与第一次相同，六份候选补丁和两份对照补丁通过文本预检。GitHub 限流或网络暂时不可用时保留成功的文件，稍后重跑。没有缓存时，不能用 `--offline` 跳过准备步骤。

在另一个全新 Git 工作区使用已有完整缓存重跑了第一阶段，11 份 JSON 与原先一致。第一阶段如需完整重做，改用 `python3 -B experiments/run.py --fetch`，还需 JDK、Go、Git、curl 和更多 API 读取额度。已备齐时移除 `--fetch` 即可。与上面只取两条分支的流程相互独立。

### 原生程序、面板与图形库

以下按构建顺序分组。`p` 为本轮私有工作目录，`ndk29` 是可选的交叉版本对照。在每版 NDK 切换前保留一份构建输出，`native.py` 使用默认文件名 `native.json`。

```sh
p="$PWD/.work/phase2"
ANDROID_NDK="$p/tools/ndk29" python3 -B phase2/native.py
cp phase2/reports/native.json phase2/reports/native-ndk29.json
for n in base t15
do
  mkdir -p "$p/out/$n/ndk29"
  cp -R "$p/$n/build/host" "$p/$n/build/android" "$p/out/$n/ndk29/"
done
python3 -B phase2/native.py
python3 -B phase2/go_check.py
python3 -B phase2/panel_build.py --offline
python3 -B phase2/panel_tests.py
python3 -B phase2/matrix.py
```

空 Gradle 缓存首次移除 `--offline`。Go 依赖需预先用各版 `tools/fwprep/go.mod` 准备好 `GOMODCACHE`。图形翻译器的 Cargo 锁文件见 [locks](locks/metal2vulkan.lock)。`gpu_tests.py --fetch` 可以填充部分 Cargo 主机依赖，首次试跑有环境失败。请另行准备 Android 目标依赖，对照每个库的 `Cargo.lock`。不要混用不同版本的测试二进制和报告。

```sh
python3 -B phase2/gpu_tests.py --fetch
python3 -B phase2/graphics_build.py
python3 -B phase2/ipad_client.py
python3 -B phase2/gpu_next.py
python3 -B phase2/finalize.py
python3 -B phase2/variants.py
python3 -B phase2/vkbackend.py
python3 -B phase2/profile_check.py
python3 -B phase2/performance.py
python3 -B phase2/translation_check.py
python3 -B phase2/shader_candidate.py
python3 -B phase2/shader_outputs.py
python3 -B phase2/geometry.py
python3 -B phase2/geometry_copy.py
python3 -B phase2/geometry_controls.py
```

`gpu_next.py` 用各自的 nextest 配置，`finalize.py` 从本次日志核对最终计数。翻译器候选和几何对照运行在副本中。测试中有保留的失败，[结果](RESULTS.md)列出了基线。部分脚本专门验证这些失败能否复现，换版本后可能停在断言处。

### 临时 Android 模拟器

准备[官方 v0.15.1](https://github.com/tiann/iDroid/releases/tag/v0.15.1)安装包及 GitHub 公共元数据。以下命令只涉及公开来源，运行前确认当前副本的 `deps` 中没有需要保留的同名文件。`apk.py` 会核对固定 SHA-256、发布页摘要、签名方案和对齐。不要用来源不明的重新打包文件替换。

```sh
deps="$PWD/.work/phase2/deps"
curl -fLsS https://api.github.com/repos/tiann/iDroid/releases/tags/v0.15.1 -o "$deps/tiann-releases.json"
curl -fLsS https://api.github.com/repos/TeslaZY/iDroid/releases -o "$deps/TeslaZY-releases.json"
curl -fLsS https://github.com/tiann/iDroid/releases/download/v0.15.1/iDroid-v0.15.1.apk -o "$deps/official-v0.15.1.apk"
python3 -B phase2/apk.py
```

[启动器](android_vm.py)每次创建独立的 AVD 和本地 ADB 服务，串号限于新实例，关闭摄像头、音频、SIM、常规网络出口和快照。它不会选择个人平板。每次只跑一个模拟器，`guide.py` 会安装 APK，止于设备检查。`trace_welcome.py` 只切换欢迎页选项。其他脚本分别用编译产物直接运行组件测试。

```sh
python3 -B phase2/android_tests.py swiftshader
python3 -B phase2/android_tests.py host --probe-only
python3 -B phase2/android_tests.py lavapipe --probe-only
for guest in mac pad
do
  for backend in host lavapipe swiftshader
  do
    python3 -B phase2/guide.py "$guest" "$backend" 8192
  done
done
python3 -B phase2/guide.py mac host 3072
python3 -B phase2/policy_android.py
python3 -B phase2/export_check.py
python3 -B phase2/vkjson_check.py
python3 -B phase2/readback.py
python3 -B phase2/diagnostics.py
python3 -B phase2/trace_welcome.py
python3 -B phase2/gpu_android_build.py
python3 -B phase2/gpu_android_run.py
python3 -B phase2/gpu_android_run.py --8g
python3 -B phase2/android_replay.py
```

### ARM64 Linux 和 AOSP 内核

如果尚未准备 Debian 引导内核和初始内存文件系统，先按[父仓库说明](../../docs/vm.md)准备。以下命令在 `idroid` 中执行，只跑独立的测试程序。`reference.py` 在 macOS 本地读取环回路由行为并测试临时目录事件。QEMU 使用 HVF 和内存文件系统，无需连接平板。

```sh
python3 -B phase2/vm.py
python3 -B phase2/vm.py --ndk29
python3 -B phase2/fd_limits.py
python3 -B phase2/reference.py
python3 -B phase2/compat.py
python3 -B phase2/gki.py --fetch
python3 -B phase2/gki.py
python3 -B phase2/gki_ext.py --small-inodes
python3 -B phase2/gki_ext.py --tmp-only
python3 -B phase2/gki_ext.py
python3 -B phase2/stack_check.py
python3 -B phase2/arena_check.py
python3 -B phase2/fileport_check.py
python3 -B phase2/gki_combined.py
```

跳过 NDK 29 构建时也跳过 `vm.py --ndk29`。`gki.py --fetch` 仅准备仓库锁定的两份 AOSP GKI，使用 GKI 的其他步骤在缓存缺失时也会向同一来源取数。整套运行需要较长时间并保留临时启动归档。仅当 4 KiB 组合存在失败时，额外运行 `python3 -B phase2/gki_combined.py --repeat`，保留首次结果，单独保存复测。没有失败不需要执行该命令。

### 如何解释一次重跑

报告引用固定构建和当时的测试。新的机器可能有不同的硬件、可用内存、编译器输出、临时时序、截图时间和偶发失败，所以上游实跑不能保证重新得到完全相同的文件散列。先将新文件和原始快照分开比较。`verify.py --work` 只略过清单核对，仍会对保存的计数、构建结论和已知失败做严格断言。`--write-manifest` 仅供维护者在审查新快照后生成清单。不要为了让验证通过而覆盖预期。
