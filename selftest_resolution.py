# -*- coding: utf-8 -*-
"""ResolutionPresetSelector 自测脚本（无需启动 ComfyUI）

运行：python selftest_resolution.py
"""

import sys

from resolution_nodes import (
    ResolutionPresetSelector,
    PRESET_OPTIONS,
    CUSTOM_OPTION,
    DEFAULT_CUSTOM,
)

PASS = []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print(f"  [PASS] {name}")
    else:
        print(f"  [FAIL] {name} {detail}")
        sys.exit(1)


def run(preset, **kw):
    node = ResolutionPresetSelector()
    return node.get_resolution(preset, **kw)["result"]


print("\n=== 1. 五个预设 ===")
expect = {
    "竖版 1440×2560": (1440, 2560),
    "竖版 1080×1920": (1080, 1920),
    "横版 1920×1080": (1920, 1080),
    "横版 2560×1440": (2560, 1440),
    "横版 3440×1440": (3440, 1440),
}
for name, wh in expect.items():
    got = run(name)
    check(f"{name} -> {wh}", (got[0], got[1]) == wh, f"实际: {got[:2]}")

check("下拉选项 = 5 预设 + 自定义",
      PRESET_OPTIONS + [CUSTOM_OPTION] == list(expect.keys()) + [CUSTOM_OPTION],
      f"实际: {PRESET_OPTIONS + [CUSTOM_OPTION]}")

print("\n=== 2. 预设值都是 8 的倍数（对齐不改变预设） ===")
for name, (w, h) in expect.items():
    check(f"{name} 能被 8 整除", w % 8 == 0 and h % 8 == 0, f"{w}%8={w%8}, {h}%8={h%8}")

print("\n=== 3. 自定义：各种分隔写法 ===")
cases = [
    ("1024x1536", (1024, 1536)),
    ("1024X1536", (1024, 1536)),
    ("1024×1536", (1024, 1536)),
    ("1024*1536", (1024, 1536)),
    ("1024,1536", (1024, 1536)),
    ("1024，1536", (1024, 1536)),
    ("1024 1536", (1024, 1536)),
    ("  1024 x 1536  ", (1024, 1536)),
    ("1024x1536\ngarbage", (1024, 1536)),  # 多行只取第一行
]
for text, wh in cases:
    got = run(CUSTOM_OPTION, custom_size=text)
    check(f"自定义 {text!r} -> {wh}", (got[0], got[1]) == wh, f"实际: {got[:2]}")

print("\n=== 4. 自定义：错误写法要报错 ===")
for bad in ["", "   ", "abc", "1024", "14402560", "0x0", "1024xabc"]:
    try:
        run(CUSTOM_OPTION, custom_size=bad)
    except ValueError:
        check(f"{bad!r} 正确报错", True)
    else:
        check(f"{bad!r} 应该报错", False)

print("\n=== 5. 8 倍数对齐 ===")
check("1023x1537 -> 1024x1536", run(CUSTOM_OPTION, custom_size="1023x1537")[:2] == (1024, 1536))
check("1020x1530 -> 1024x1528", run(CUSTOM_OPTION, custom_size="1020x1530")[:2] == (1024, 1528))
check("极小值 3x3 -> 8x8", run(CUSTOM_OPTION, custom_size="3x3")[:2] == (8, 8))
check("align_to=1 时原样输出", run(CUSTOM_OPTION, custom_size="1023x1537", align_to=1)[:2] == (1023, 1537))
check("align_to=64 时对齐到 64", run(CUSTOM_OPTION, custom_size="1000x1000", align_to=64)[:2] == (1024, 1024))

print("\n=== 6. 交换宽高 ===")
check("竖版预设交换后变横版",
      run("竖版 1440×2560", swap_wh=True)[:2] == (2560, 1440))
check("自定义交换",
      run(CUSTOM_OPTION, custom_size="1024x1536", swap_wh=True)[:2] == (1536, 1024))
check("不勾选时不交换",
      run("竖版 1080×1920", swap_wh=False)[:2] == (1080, 1920))

print("\n=== 7. 输出内容 ===")
r = run("竖版 1440×2560")
check("四路输出类型正确",
      isinstance(r[0], int) and isinstance(r[1], int)
      and isinstance(r[2], str) and isinstance(r[3], str),
      f"实际: {[type(x).__name__ for x in r]}")
check("size 字符串为 1440x2560", r[2] == "1440x2560", f"实际: {r[2]}")
check("RETURN_TYPES / RETURN_NAMES 都是 4 路",
      len(ResolutionPresetSelector.RETURN_TYPES) == 4
      and len(ResolutionPresetSelector.RETURN_NAMES) == 4
      and ResolutionPresetSelector.RETURN_TYPES[3] == "STRING",
      f"实际: {ResolutionPresetSelector.RETURN_TYPES} / {ResolutionPresetSelector.RETURN_NAMES}")
node = ResolutionPresetSelector()
out = node.get_resolution("横版 3440×1440")
check("ui.text 显示当前分辨率", out["ui"]["text"] == ["3440 × 1440"], f"实际: {out['ui']}")

print("\n=== 7b. 画幅标签（第 4 路输出）===")
label_cases = [
    ("竖版 1440×2560", {}, "9:16竖版"),
    ("竖版 1080×1920", {}, "9:16竖版"),
    ("横版 1920×1080", {}, "16:9横版"),
    ("横版 2560×1440", {}, "16:9横版"),
    ("横版 3440×1440", {}, "21:9横版宽幅"),
    # 二哥口述的 2540×1440（预设实际是 2560×1440），两个都要认
    (CUSTOM_OPTION, {"custom_size": "2540x1440"}, "16:9横版"),
    (CUSTOM_OPTION, {"custom_size": "1920x1080"}, "16:9横版"),
    (CUSTOM_OPTION, {"custom_size": "3440x1440"}, "21:9横版宽幅"),
    # 交换宽高后按**最终**尺寸判：3440×1440 交换成竖图，不能再叫横版宽幅
    ("横版 3440×1440", {"swap_wh": True}, "9:16竖版"),
    ("横版 2560×1440", {"swap_wh": True}, "9:16竖版"),
    # 自定义横版兜底：4:3 归横版，2:1 归宽幅
    (CUSTOM_OPTION, {"custom_size": "1024x768"}, "16:9横版"),
    (CUSTOM_OPTION, {"custom_size": "2048x1024"}, "21:9横版宽幅"),
]
for preset, kw, label in label_cases:
    got = run(preset, **kw)
    check(f"{preset} {kw or ''} -> {label}", got[3] == label, f"实际: {got[2]} / {got[3]}")

print("\n=== 8. 默认值 ===")
check("custom_size 默认可解析",
      ResolutionPresetSelector.parse_size(DEFAULT_CUSTOM) == (1024, 1536), DEFAULT_CUSTOM)

print(f"\n{'='*46}")
print(f"全部 {len(PASS)} 项检查通过 ✓")
print(f"{'='*46}\n")
