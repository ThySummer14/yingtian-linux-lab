"""Adapt two O3 callback registrations in memory, retaining the vendor's separate s2idle interface."""

from deploy.common import require


def change_once(text, old, new):
    require(text.count(old) == 1, "原始接口无法唯一定位。")
    return text.replace(old, new, 1)


def adapt(data, o3):
    text = data.decode()
    label = "o3_clk" if o3 else "xr_clk"
    hooks = "clk_s2idle_ops" if o3 else "clk_pm_s2idle_ops"
    start = "static struct syscore_ops " + label + "_syscore_ops = {"
    before, sep, after = text.partition(start)
    require(sep and start not in after, "缺少唯一的 syscore_ops。")
    body, sep, tail = after.partition("\n};")
    require(sep, "缺少 syscore_ops 结尾。")

    # Linux's syscore callbacks receive a context. The same original
    # functions still serve callbacks in x_s2idle_ops without a context.
    wrappers = [
        f"static int {label}_sys_suspend(void *unused)",
        "{",
        f"\treturn {label}_suspend();",
        "}",
    ]
    body = change_once(body, ".suspend = " + label + "_suspend,", ".suspend = " + label + "_sys_suspend,")
    if o3:
        body = change_once(body, ".resume = o3_clk_resume,", ".resume = o3_clk_sys_resume,")
        wrappers = [
            "#ifdef CONFIG_PM_SLEEP",
            *wrappers,
            "",
            "static void o3_clk_sys_resume(void *unused)",
            "{",
            "\to3_clk_resume();",
            "}",
            "#endif",
        ]
    instance = "\n".join(
        [
            f"static struct syscore {label}_syscore = {{",
            f"\t.ops = &{label}_syscore_ops,",
            "};",
        ]
    )
    text = before + "\n".join(wrappers) + "\n\n" + start + body + "\n};\n" + instance + tail
    text = change_once(
        text, f"register_syscore_ops(&{label}_syscore_ops);", f"register_syscore(&{label}_syscore);"
    )
    # Match the two registrations in reverse order before the driver drops its state.
    anchor = "\txr_debug_clk_unregister();" if o3 else '\tclkinfo("clk pm monitor removed!\\n");'
    cleanup = f"\tunregister_s2idle_ops(&{hooks});\n\tunregister_syscore(&{label}_syscore);\n"
    text = change_once(text, anchor, cleanup + anchor)
    return text.encode()


def guard(data, header):
    include = "#include <" + header + ">"
    return change_once(data.decode(), include, f"#if __has_include(<{header}>)\n{include}\n#endif").encode()


def fix_softdep(data):
    return change_once(
        data.decode(),
        'MODULE_SOFTDEP("pre: xring_hwspinlock");',
        'MODULE_SOFTDEP("pre: xr_hwspinlock");',
    ).encode()


def replacements(vendor):
    root = "drivers/clk/"
    monitor = root + "xr-clk-pm-monitor.c"
    provider = root + "platform/xring_o3/clk-xring-cfg.c"
    power = "drivers/pm_comm/pm_comm.c"
    uart = "drivers/uart/xring_uart.c"
    return {
        monitor: adapt(vendor[monitor], False),
        provider: adapt(vendor[provider], True),
        power: guard(guard(vendor[power], "linux/wakeup_reason.h"), "trace/hooks/cpuidle_psci.h"),
        uart: fix_softdep(vendor[uart]),
    }
