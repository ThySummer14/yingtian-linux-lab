-- Guest-only bindings. The evdev helper must remain stopped for this comparison.
for _, direction in ipairs({"left", "right"}) do
    local offset = direction == "left" and "r+1" or "r-1"
    hl.plugin.hyprgrass.bind {
        pattern = {kind = "swipe", fingers = 3, direction = direction},
        action = hl.dsp.focus({workspace = offset}),
    }
    hl.plugin.hyprgrass.bind {
        pattern = {kind = "swipe", fingers = 4, direction = direction},
        action = hl.dsp.window.move({workspace = offset}),
    }
end
