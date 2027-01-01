# Editing a file across suspend and resume

[简体中文](desktop.zh-CN.md) · [Stable evidence](evidence/desktop-stable.json) · [Edge evidence](evidence/desktop-edge.json) · [Graphics comparison](../comparison/README.md)

**Both ARM64 guest runs preserved edits across suspend.** A practical fallback to test on the tablet is foot. It opened the saved file and kept editing after the lab stopped the Venus proxy.

| Steps in one Hyprland session | Observed on both tracks |
| --- | --- |
| Start Alacritty using Zink over Venus with the default presentation path | Alacritty identified the renderer, then Wayland rejected `wl_surface.attach`. The process exited with status 1. |
| Add only `MESA_VK_WSI_DEBUG=sw` to that client | A single Vim window retained unsaved edits through three lock and `s2idle` cycles. The staged file contained `print(6*7)`. Python printed `42`. |
| After saving and closing Alacritty, stop the Venus service and open the file in foot | The first digit seen was `7`. After another three cycles the staged file contained `print(6*8)`. Python printed `48`. |
| Leave the service stopped and reopen with Alacritty using local llvmpipe | A new process saw `8`. The background colour, file, Git index and output `48` agreed. |

Each run recorded six successful suspends and no increase in the failure counter. This run stopped the proxy after a save. A separate test below covers unsaved changes. Rendering used the CPU. Physical O3 acceleration, frame rates, lid behaviour, battery life and persistence across a power cycle all require a tablet.

## What counts as a pass

- [The guest](guest/edit.py) types replacement commands and `ZZ` into real Vim using a virtual keyboard. Each edit must retain the window identity, focus and Vim process. The observer checks buffer contents, the modified flag and the previous version on disk until the final save.
- [Vim](guest/work.vim) changes its background in response to the digit. While unlocked, the guest samples the output with `grim`. At least 128 of 768 samples must match within six units per colour channel. Each wake checks the existing colour before typing and the changed colour afterwards. No screenshots are published.
- `r9` must work while unlocked first. During each lock the guest sends `r9` once before suspend and once after wake. None of the twelve attempts per run changed Vim. Missing lock notifications, missing release acknowledgements and delayed edits fail the check.
- [Kernel counters, RTC interrupts and a separate heartbeat](../mobile/clockcheck.py) corroborate the resume. Checks include logind notifications, the frozen user slice, display power events and a clean compositor exit. The [guest fixture](../mobile/sleep-init.sh) models the backlight, radios and touch controller.

## Losing the graphics connection during editing

The [recovery test](guest/recovery.py) runs six cases on [stable](evidence/desktop-recovery-stable.json) and [edge](evidence/desktop-recovery-edge.json). Each shows the unsaved draft `print(6*7)` in Alacritty, stops the guest Venus service and requests a redraw with `Ctrl-L` if the terminal still has focus. Alacritty received `SIGABRT` each time. Hyprland remained available. Here `.swp` means Vim’s temporary recovery file.

| Protection | Result |
| --- | --- |
| Swap disabled, no explicit save | The original file still contained `0`. No swap file remained. |
| Swap disabled, `:w` after changing the digit to `5`, then edit to `7` | The disk retained the last explicit save, `5`. |
| Normal swap timing, manual `:preserve` or faster updates | After terminal loss, `vim -r` recovered `7` to a separate file in all three cases. The original still contained `0`. |
| Edit inside tmux with swap disabled | Reattaching from foot kept the same Vim process and unsaved `7`. After one more lock and suspend cycle, editing to `8` and saving produced `48`. |

**The existence of a swap file does not establish that the draft is safe.** The test waits 400 ms after the last operation and copies the swap file before stopping Venus. With `updatecount=200` and `updatetime=4000`, recovery from the early copy failed with a missing block (`E309`). The copy after `:preserve` and the one with `updatecount=1` and `updatetime=250` both yielded `7`. This used tiny files. The cost of frequent writes on battery and speed remains unmeasured.

For an experiment, start the editor inside `tmux new -s code`. If the terminal closes but Linux and the desktop are still running, try `tmux attach -t code` from foot. Save the project with `:w` before switching systems and back up important work separately. A tmux session cannot survive a reboot. See the [tmux guide](https://github.com/tmux/tmux/wiki/Getting-Started).

Keep Vim’s `swapfile` enabled. Use `:preserve` to update it without replacing the original file. Once the old editor has exited, recover your own trusted draft with `vim -r demo.py`. Use `:write recovered.py` to save a separate copy and compare it before replacing anything. Swap files may contain private text and should stay out of public repositories. See [Vim recovery](https://vimhelp.org/recover.txt.html).

## Reproduce

From the repository root, verify the saved records offline with Python 3.9 or later.

```sh
python3 -m continuity.desktop
python3 -m continuity.desktop_recovery
python3 -m unittest discover -s tests -p test_workbench.py
```

For fresh runs, prepare the [comparison guest](../comparison/README.md#rebuilding-the-linux-tests) with both desktop package sets. Point `--pool` at a directory containing the pinned `alacritty-0.17.0-1-aarch64.pkg.tar.xz` from the [Linux cache](../deploy/lab/README.md#linux-transaction). The recovery run also needs the `tmux-3.8_b-1` and `libutempter-1.2.3-1` ARM64 archives from the same cache. Each run checks the SHA-256 values and creates a new directory under `.work/results/`. Never run the guest scripts directly on a host or tablet.

```sh
python3 -m continuity.desktop --track stable --pool .work/deploy/linux-cache
python3 -m continuity.desktop --track edge --pool .work/deploy/linux-cache
python3 -m continuity.desktop_recovery --track stable --pool .work/deploy/linux-cache
python3 -m continuity.desktop_recovery --track edge --pool .work/deploy/linux-cache
```

Both tracks use [BoomJY’s client settings](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-drm-session#L278-L307) and Omarchy’s [tablet](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/lib/systemd/system-sleep/loa-sleep.sh) and [SoC](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xring-o3/usr/lib/systemd/system-sleep/xring-sleep.sh) sleep hooks. They keep the compositor on local llvmpipe. Stable uses Mesa and virtio clients `26.3.1-1` with the [release compatibility link](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/build-rootfs-inner.sh#L167-L170). Edge uses `26.3.1-8`. `LIBGL_ALWAYS_SOFTWARE=1` enables the CPU-only comparison. All inputs and storage are synthetic or temporary. Android service takeover and the retail tablet remain untested.
