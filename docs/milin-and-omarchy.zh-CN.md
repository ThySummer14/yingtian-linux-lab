# 米粒和 Omarchy 到哪一步了

**保留 HyperOS 时，可以先把画画、建模和编程分开验收。** 米粒的 [1.0 先行版](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/README.md)明确列出小米平板 9 Pro Max。设备体检无需 root，[安装桌面需要已有的 KernelSU 授权](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/INSTALL.md)。本机运行、复用安卓内核和使用 GPU 可以同时成立。看到桌面不能判定独立内核启动或实际帧率。

| 路线 | 已核对 | 拿到平板后先试 |
| --- | --- | --- |
| 米粒 Ubuntu 和 KDE | [控制台重建](../continuity/milin_console/README.zh-CN.md)和[应用启动入口](../continuity/milin_launch/README.zh-CN.md)。两版 Blender 及 Krita 在[隔离的 ARM64 桌面](../continuity/milin_apps/README.zh-CN.md)通过软件渲染实验 | 记录具体入口，重开练习画稿，检查笔压、材质预览和待机返回 |
| BoomJY 的 Omarchy | [安卓切换器和 Arch Linux ARM 桌面](../comparison/README.zh-CN.md)，依赖已有的特权运行环境 | 保存文件，切回安卓，再打开原画稿和项目 |
| [DHH 的提案](https://github.com/omacom/omarchy/pull/22206) | 按安卓平台、芯片和机型适配。核对时仍在评审。虚拟机覆盖编辑、锁屏和唤醒 | 验证启动环境、合盖后的实际耗电与唤醒输入 |

米粒和 Portal 都使用 Anland 名称。[两版接收代码](../continuity/portal/README.zh-CN.md)与米粒的缓冲区记录长度和透明度语义不同。[触笔转换](../continuity/portal_input/README.zh-CN.md)及[显示转换](../continuity/portal_display/README.zh-CN.md)只验证合成输入。对于缺少同步凭据、格式不确定或可能跳帧的画面，原型拒绝交付。

[KWin 备用路径的参数差异](../continuity/milin_graphics/README.zh-CN.md)已通过[安卓模拟器对照](../continuity/native_buffer/README.zh-CN.md)复现。还需确认平板实际走哪条路。[MaliBridge 内存条件](../continuity/memory_types/README.zh-CN.md)和[逐资源探针](../continuity/maskprobe/README.zh-CN.md)同样需要真机对照。没有实测 120 FPS、零拷贝、硬件转码或 NPU 推理。助手只核对米粒文件，未提供安装和提权功能。
