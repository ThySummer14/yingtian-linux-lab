# MilinConsole 1.0.1 能从公开代码重建到哪一步

在 Apple Silicon 的 macOS 上重编 [MilinOS 固定提交](https://github.com/Ginhui/MilinOS/tree/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/console-android) 的六个 Java 文件。解压后，[v1.0.1](https://github.com/Ginhui/MilinOS/releases/tag/v1.0.1) 官方 APK 的 11 个条目中有 **10 个逐字节一致**，含完整 `classes.dex`、Android 清单、全部资源和两份脚本。[从发布标签到该提交](https://github.com/Ginhui/MilinOS/compare/c30aec53052957349f3ce625525fff22d657637a...817ca748d4f0e8cfbce370f33eede49b8b4c4e31) 仅更新了构建文档。

缺失的一项是 `assets/milin-release.json`，即安装时查找系统包的清单。两个发布版中此文件的系统版本都写着 1.0，逐字段对照只有一项分享链接改变。源码单独打包无法复现该清单或发布签名。此处没有取用清单中的下载地址，也没有检验另行下载的软件、安装成功率或桌面性能。

| 编译环境 | 与官方相同的条目 | DEX 字节数和类定义数 | 仍有差异 |
| --- | ---: | ---: | --- |
| JDK 21、API 37.0、D8 9.2.4-dev | 8 | 114936 / 76 | DEX、Android 清单中的构建平台版本 |
| JDK 17.0.2、API 36、D8 8.6.2-dev | 9 | 110168 / 73 | DEX |
| 上一组加 `-XDdeduplicateLambdas=false` | 10 | 110800 / 75 | 已重建条目全部一致 |

最后一组是控制变量实验，无法反推发布者当时的精确参数。三组均用 Build Tools 37.0.0 处理资源、对齐和验签。两份官方 APK 的 [v2、v3 验签](https://developer.android.com/tools/apksigner) 通过，只有一个签名者，证书指纹相同。1.0.1 的文件摘要与发布页和 [SHA256SUMS](https://github.com/Ginhui/MilinOS/releases/download/v1.0.1/SHA256SUMS) 一致。这些检查能确认发布内容的一致性，无法保证安装行为安全。

## 对平板的实际含义

- [Android 清单](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/console-android/AndroidManifest.xml) 的包名是 `org.milin.console`，版本码从 4 升到 5。最低 API 26，目标 API 35，声明联网和悬浮窗两项权限。官方包中没有原生共享库。
- [安装器](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/console-android/InstallerActivity.java#L350-L386) 检查 M367FC、arm64、root 授权和厂商图形库是否可读。通过检查仍需验证 Linux 的实际绘图路径。两份脚本与官方 1.0.1 逐字节一致，[会话更新](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/console-android/assets/session-update.sh#L26-L48) 涉及会话内的 DRM 设备和 KWin 默认窗口行为。
- [控制台](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/console-android/MainActivity.java#L252-L267) 会请求悬浮窗授权。核对的六个 Java 文件和两份脚本中未见要求改 USB 调试或 SELinux 模式的步骤。[构建文档](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/BUILD.md) 将 USB 调试用于单独的设备检查。安装仍需高权限并会修改设备状态，不能把此结论外推至下载包或特定系统版本。

## 复现

仓库根目录执行 `python3 -B -m continuity.milin_console` 即可离线核对[记录](observed.json)。它不会启动工具或重新验签。完整重编需另备以下五份本地普通文件，工具先检查记录中的 SHA-256。

| 文件名 | 来源 |
| --- | --- |
| `relay-milinos.tgz` | [固定提交 tar.gz](https://codeload.github.com/Ginhui/MilinOS/tar.gz/817ca748d4f0e8cfbce370f33eede49b8b4c4e31) |
| `MilinConsole.apk` | [1.0.1 控制台](https://github.com/Ginhui/MilinOS/releases/download/v1.0.1/MilinConsole.apk) |
| `MilinConsole-1.0.apk` | [1.0 控制台](https://github.com/Ginhui/MilinOS/releases/download/v1.0/MilinConsole.apk) |
| `android-36.jar` | [API 36 rev 2](https://dl.google.com/android/repository/platform-36_r02.zip) 内的 `android-36/android.jar` |
| `d8-35.jar` | [Build Tools 35.0.0](https://dl.google.com/android/repository/build-tools_r35_macosx.zip) 内的 `android-15/lib/d8.jar` |

本次使用 [OpenJDK 17.0.2](https://jdk.java.net/archive/) 和 JDK 21.0.12.1 的 `Contents/Home`，Android SDK 需包含 API 37.0 rev 2 和 Build Tools 37.0.0。测试仅用旧 JDK 在隔离目录中编译，不改系统默认 JDK。将文件放入 `.work/milin-console/` 并指定本机工具路径，输出文件需为新文件。

```sh
python3 -B -m continuity.milin_console --inputs .work/milin-console \
    --sdk "$ANDROID_HOME" --jdk17 "$JDK17" --jdk21 "$JDK21" \
    --output .work/milin-check.json
python3 -B -m continuity.milin_console --verify .work/milin-check.json
python3 -B -m unittest discover -s tests -p test_milin_console.py
```

程序禁用 Java 注解处理，直接调用编译器和 Android SDK，不联网、不调用上游脚本、不连接设备、不运行 APK。临时的未签名包随编译目录释放。报告仅保留公开元数据、摘要和比较结果。
