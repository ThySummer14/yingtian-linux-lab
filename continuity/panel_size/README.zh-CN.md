# 手动改 macOS 分辨率后，GPU 收到的尺寸对吗？

**在 3408 × 2272 的内屏样例中，两版自动模式都选 2560 × 1706。** [iDroid v0.15.2](https://github.com/tiann/iDroid/tree/416b5ad430f1c04372f9f898c2e93a744d14bb53) 接受手动设置后，图形服务仍使用原来的模式。[#6278 合并版本](https://github.com/tiann/iDroid/commit/88c51a0dbc2a5cef32290933f65245e374158ada) 同步了图形服务的尺寸和窗口初始宽高比。这项改动保留了自动模式的长边上限。

| 设置 | macOS 有效面板 | 正式版 GPU 模式 | 合并版 GPU 模式 |
|---|---|---|---|
| 自动 | 2560×1706 | 2560×1706 | 2560×1706 |
| 自动，偏好竖屏 | 1706×2560 | 1706×2560 | 1706×2560 |
| 横屏手动设满 | 3408×2272 | 2560×1706 | 3408×2272 |
| 从横屏手动改竖屏 | 2272×3408 | 2560×1706 | 2272×3408 |
| 手动设为 16∶9 | 1920×1080 | 2560×1706 | 1920×1080 |
| 高度越界为 4097 | 2560×1706 | 2560×1706 | 2560×1706 |

两版各跑 [18 组输入](__main__.py)。[记录](evidence.json)中的 GPU 模式与有效面板尺寸不一致的情况从 10 组减到 0 组。样例特意集中在手动设置，不能用这个比例估算故障率。竖屏重连还模拟了已启动的会话与下次启动的设置不同。合并版的窗口优先采用当前会话的宽高比。

**HiDPI**　合成输入的 Android 密度为 320 dpi。还测了面板参数 `@189`、`@190` 和无效的 `@1001`。前两者传给 GPU 的像素尺寸相同，最后一种保留原密度。[fwprep 的默认缩放目标](https://github.com/tiann/iDroid/blob/88c51a0dbc2a5cef32290933f65245e374158ada/tools/fwprep/macos.go#L3121-L3141)在 190 ppi 处分界。若选择 2 倍 HiDPI，3408 × 2272 像素对应 1704 × 1136 逻辑点。这里只核对该分界的源码和 Java 传参，没执行 fwprep 或观察到苹果桌面实际选择的缩放模式。

**Android 方向**　[#4783](https://github.com/tiann/iDroid/pull/4783) 将设置和初始配置页从强制竖屏改为由系统决定。两版主界面都声明 `unspecified`。这里只读取清单，未验证屏幕旋转动画。

## 复现

在仓库根目录用 Python 3.9 及以上核对现有记录，无需网络或 JDK。

```sh
python3 -B -m continuity.panel_size
python3 -B -m unittest discover -s tests -p test_panel_size.py
```

重新执行时使用 JDK 21 的 `java` 和 `javac`，将两个官方源码归档放在本地。输出必须是新文件。

```sh
work=$(mktemp -d)
url=https://codeload.github.com/tiann/iDroid/tar.gz
curl -fL "$url/416b5ad430f1c04372f9f898c2e93a744d14bb53" -o "$work/release.tar.gz"
curl -fL "$url/88c51a0dbc2a5cef32290933f65245e374158ada" -o "$work/merged.tar.gz"
python3 -B -m continuity.panel_size --run "$work/release.tar.gz" "$work/merged.tar.gz" --output "$work/panel.json"
python3 -B -m continuity.panel_size --verify "$work/panel.json"
```

[运行器](replay.py)先核对两份归档的 SHA-256。它运行两版原有的 `BootStatsTest`、`DesktopShapeTest` 和 `MacDesktopTest`，再把 `Kernel`、`Gpu` 和 `PanelView` 对应的代码片段放入[测试程序](PanelProbe.java)。合并版还执行 `GpuDriverTest` 中针对空值、无效值和有效模式的新增断言。测试程序模拟内屏、设置和已连接会话，调用原有几何计算及参数解析代码。它没有启动完整 APK、GPU 进程或苹果系统，无法判断玄戒上的清晰度、帧率、黑屏或触控表现。
