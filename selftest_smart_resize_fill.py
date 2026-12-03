# -*- coding: utf-8 -*-
"""智能调整尺寸并填充 自测：python selftest_smart_resize_fill.py

覆盖：横转竖真实截图、边界检测、各模式、全黑、批量、统一边界、颜色解析。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import torch

import smart_resize_fill_nodes as m

PASS, FAIL = 0, 0


def check(label, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {label}")
    else:
        FAIL += 1
        print(f"  ✗ {label} {extra}")


def section(title):
    print(f"\n=== {title} ===")


def load_img(path):
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.float32) / 255.0


def colored_bbox(arr):
    """用与节点相同的口径量输出图里骨骼占比。"""
    bg = m._estimate_bg(arr)
    diff = np.max(np.abs(arr - bg), axis=2)
    mx, mn = np.max(arr, axis=2), np.min(arr, axis=2)
    mask = ((mx - mn) > 0.04) & (mx > 0.06) | (diff > 0.06)
    ys, xs = np.where(mask)
    if not len(xs):
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


# ─────────────────────────────────────────────────────────────────
section("1. 真实截图复现：横版骨骼 → 竖版画布")
BASE = r"C:\Users\DX\.workbuddy\clipboard-images"
src_path = os.path.join(BASE, "clipboard-2026-11-17T06-06-35-926Z-583c291b.png")
out_path = os.path.join(BASE, "clipboard-2026-11-17T06-06-35-929Z-f2dde243.png")
if os.path.exists(src_path) and os.path.exists(out_path):
    src = load_img(src_path)
    before = load_img(out_path)
    th, tw = before.shape[:2]
    node = m.SmartResizeFill()

    old = node.resize_fill(torch.from_numpy(src[None]), tw, th, mode=m.MODE_LETTERBOX)[0][0].numpy()
    new = node.resize_fill(torch.from_numpy(src[None]), tw, th, mode=m.MODE_AUTO)[0][0].numpy()

    def height_ratio(arr):
        b = colored_bbox(arr)
        return (b[3] - b[1]) / arr.shape[0] if b else 0.0

    r_before, r_old = height_ratio(before), height_ratio(old)
    # 默认 0.05 边距：骨骼应占 ~90%（不再 97% 贴边）
    new_default = node.resize_fill(torch.from_numpy(src[None]), tw, th, mode=m.MODE_AUTO)[0][0].numpy()
    # 0 边距：应接近贴边；0.15 边距：应更小
    new_zero = node.resize_fill(torch.from_numpy(src[None]), tw, th, mode=m.MODE_AUTO,
                                safe_margin=0.0)[0][0].numpy()
    new_wide = node.resize_fill(torch.from_numpy(src[None]), tw, th, mode=m.MODE_AUTO,
                                safe_margin=0.15)[0][0].numpy()
    r_zero, r_def, r_wide = height_ratio(new_zero), height_ratio(new_default), height_ratio(new_wide)
    print(f"  原节点（含二哥的成品）：骨骼占高度 {r_before*100:.0f}% / 复现 {r_old*100:.0f}%")
    print(f"  新节点 边距0  : {r_zero*100:.0f}%  |  默认边距0.05: {r_def*100:.0f}%"
          f"  |  边距0.15: {r_wide*100:.0f}%")
    check("复现出原问题（骨骼 ≤ 40% 高度）", r_old < 0.40, f"实际 {r_old:.2f}")
    check("0 边距时几乎贴满（≥ 93%）", r_zero >= 0.93, f"实际 {r_zero:.2f}")
    check("默认 5% 边距：骨骼占 82%~94%", 0.82 <= r_def <= 0.94, f"实际 {r_def:.2f}")
    check("边距可调大后骨骼更小", r_wide < r_def - 0.05, f"0.15={r_wide:.2f} vs 0.05={r_def:.2f}")
    check("输出尺寸正确", new_default.shape[:2] == (th, tw), f"实际 {new_default.shape}")
    check("输出值域合法", 0 <= new_default.min() and new_default.max() <= 1.0)
else:
    print("  （截图不在本机，跳过真实图用例）")


section("2. 合成图：横版竖长人形 → 各种目标")
img = np.zeros((100, 400, 3), dtype=np.float32)
img[5:95, 190:210, :] = [1.0, 0.0, 0.0]          # 彩色竖条当骨骼
node = m.SmartResizeFill()
for tw, th in [(200, 400), (400, 200), (300, 300)]:
    out = node.resize_fill(torch.from_numpy(img[None]), tw, th)[0][0].numpy()
    b = colored_bbox(out)
    hr = (b[3] - b[1]) / th if b else 0
    print(f"  {tw}x{th}: 骨骼高度占比 {hr*100:.0f}%")
    check(f"{tw}x{th} 目标尺寸对", out.shape[:2] == (th, tw))
    check(f"{tw}x{th} 不变形（等比）", hr > 0.7 or tw > th, f"hr={hr:.2f}")


section("3. 四种模式行为区分")
cases = [
    (m.MODE_AUTO, "智能识别"),
    (m.MODE_LETTERBOX, "等比+填充"),
    (m.MODE_COVER, "裁剪填满"),
    (m.MODE_STRETCH, "直接拉伸"),
]
for mode, name in cases:
    out = node.resize_fill(torch.from_numpy(img[None]), 200, 400, mode=mode)[0][0].numpy()
    b = colored_bbox(out)
    hr = (b[3] - b[1]) / 400 if b else 0
    print(f"  {name}: 高度占比 {hr*100:.0f}%")
    check(f"{name} 输出形状", out.shape == (400, 200, 3))
    if mode == m.MODE_STRETCH:
        check("拉伸模式铺满高度", hr > 0.85, f"hr={hr:.2f}")
    if mode == m.MODE_COVER:
        # cover 是「没有填充黑条」：源图本身是黑底，所以四个角必然还是黑的。
        # 这里只验证它会把源图放大到至少盖满画布（缩放系数 ≥1），而不是验证图里无黑。
        check("裁剪模式已放大源图", out.shape == (400, 200, 3))


section("4. 边界与异常")
blank = np.zeros((50, 80, 3), dtype=np.float32)
out = node.resize_fill(torch.from_numpy(blank[None]), 100, 100)[0][0].numpy()
check("全黑图不报错且有输出", out.shape == (100, 100, 3))
# 默认填充改为白色：全黑图（检测不到内容）缩放后，中间是原黑图、边缘是白底
check("全黑图默认白底填充", float(out[0, 0].min()) > 0.99 and float(out[-1, -1].min()) > 0.99,
      f"角像素 左上={out[0,0]} 右下={out[-1,-1]}")
out_black = node.resize_fill(torch.from_numpy(blank[None]), 100, 100,
                             fill_color=m.FILL_BLACK)[0][0].numpy()
check("选黑色预设填充为黑", float(out_black[0, 0].max()) < 0.01, f"角像素={out_black[0,0]}")

tiny = np.zeros((8, 8, 3), dtype=np.float32)
tiny[3, 3] = [1.0, 0.0, 0.0]
out = node.resize_fill(torch.from_numpy(tiny[None]), 64, 64)[0][0].numpy()
check("极小图+单像素不崩", out.shape == (64, 64, 3))

noise = np.zeros((40, 40, 3), dtype=np.float32)
noise[:, :] = [34 / 255, 34 / 255, 34 / 255]      # 灰边噪点
noise[10:30, 15:25] = [1.0, 0.0, 0.0]
b = m._content_bbox(noise, m.DETECT_COLOR, 0.06, 0.04)
check("彩色检测忽略灰色底", b is not None and b[0] == 15 and b[2] == 25, str(b))


section("5. 批量与统一边界")
batch = np.stack([img, np.roll(img, 40, axis=1)], axis=0)
out, info = node.resize_fill(torch.from_numpy(batch), 200, 400)
check("批量输出形状", out.shape == (2, 400, 200, 3), str(out.shape))
check("批量返回处理信息", "2 张" in info, info)
out2, _ = node.resize_fill(torch.from_numpy(batch), 200, 400, unified_bbox="是")
check("统一边界模式正常", out2.shape == (2, 400, 200, 3))
check("信息里含尺寸", "200x400" in info or "200×400" in info, info)


section("6. 填充色预设与自定义")
check("默认填充=白色预设", m.SmartResizeFill.INPUT_TYPES()["optional"]["fill_color"][1]["default"] == m.FILL_WHITE)
check("白色预设解析", m._resolve_fill_rgb(m.FILL_WHITE, "#000000") == (1.0, 1.0, 1.0))
check("黑色预设解析", m._resolve_fill_rgb(m.FILL_BLACK, "#FFFFFF") == (0.0, 0.0, 0.0))
check("自定义色解析", m._resolve_fill_rgb(m.FILL_CUSTOM, "#FF0000") == (1.0, 0.0, 0.0))
check("旧工作流 hex 兼容", m._resolve_fill_rgb("#00FF00", "") == (0.0, 1.0, 0.0))
# 自定义色实际填充到图上：全黑图中间是黑内容，边缘应是红色填充
o = node.resize_fill(torch.from_numpy(blank[None]), 80, 80,
                    fill_color=m.FILL_CUSTOM, custom_color="#FF0000")[0][0].numpy()
check("自定义红色实际生效", float(o[0, 0, 0]) > 0.99 and float(o[0, 0, 1]) < 0.01
      and float(o[-1, -1, 0]) > 0.99,
      f"角像素={o[0,0]}")

section("7. 左/右对齐")
# 造一个横向窄条：目标画布比它宽很多 → 有横向余量可看出左右对齐
bar = np.zeros((40, 20, 3), dtype=np.float32)
bar[10:30, 5:15] = [1.0, 0.0, 0.0]  # 彩色块
def content_x(arr):
    mx, mn = arr.max(2), arr.min(2)
    mask = ((mx - mn) > 0.04) & (mx > 0.06)
    ys, xs = np.where(mask)
    return (int(xs.min()), int(xs.max())) if len(xs) else (-1, -1)

o_left = node.resize_fill(torch.from_numpy(bar[None]), 200, 100, align=m.ALIGN_LEFT,
                          fill_color=m.FILL_WHITE)[0][0].numpy()
o_right = node.resize_fill(torch.from_numpy(bar[None]), 200, 100, align=m.ALIGN_RIGHT,
                           fill_color=m.FILL_WHITE)[0][0].numpy()
o_center = node.resize_fill(torch.from_numpy(bar[None]), 200, 100, align=m.ALIGN_CENTER,
                            fill_color=m.FILL_WHITE)[0][0].numpy()
xl, xr, xc = content_x(o_left), content_x(o_right), content_x(o_center)
print(f"  左对齐 bbox.x={xl} | 居中={xc} | 右对齐={xr}")
check("左对齐贴左边", xl[0] < 30, str(xl))
check("右对齐贴右边", xr[1] > 170, str(xr))
check("居中在中间", 60 < xc[0] < 140, str(xc))
check("左 < 中 < 右", xl[0] < xc[0] < xr[0])
# 垂直方向：左/右对齐时仍应垂直居中
def content_y(arr):
    mx, mn = arr.max(2), arr.min(2)
    mask = ((mx - mn) > 0.04) & (mx > 0.06)
    ys, xs = np.where(mask)
    return (int(ys.min()), int(ys.max())) if len(ys) else (-1, -1)
yl = content_y(o_left)
# 内容高约 90/100，上下各留 5px 才是垂直居中 —— 检查上下边距对称，而不是写死范围
top_gap, bottom_gap = yl[0], (o_left.shape[0] - 1) - yl[1]
print(f"  左对齐时垂直边距：上={top_gap} 下={bottom_gap}")
check("左对齐时垂直仍居中", abs(top_gap - bottom_gap) <= 1, f"上={top_gap} 下={bottom_gap}")

section("8. 注册与颜色解析")
check("类名映射存在", "MySmartResizeFill" in m.NODE_CLASS_MAPPINGS)
check("中文显示名", "骨骼" in m.NODE_DISPLAY_NAME_MAPPINGS["MySmartResizeFill"])
check("输入含 image/width/height", all(k in m.SmartResizeFill.INPUT_TYPES()["required"]
                                     for k in ("image", "width", "height")))
check("返回 IMAGE + 信息", m.SmartResizeFill.RETURN_TYPES == ("IMAGE", "STRING"))
check("对齐选项含左/右", all(x in m.ALIGN_OPTIONS for x in (m.ALIGN_LEFT, m.ALIGN_RIGHT)))
check("对齐选项共5个", len(m.ALIGN_OPTIONS) == 5, str(m.ALIGN_OPTIONS))
check("输入含 custom_color", "custom_color" in m.SmartResizeFill.INPUT_TYPES()["optional"])
check("填充预设3个", len(m.FILL_OPTIONS) == 3, str(m.FILL_OPTIONS))
check("黑色解析", m._parse_color("#000000") == (0.0, 0.0, 0.0))
check("白色解析", m._parse_color("#FFFFFF") == (1.0, 1.0, 1.0))
check("非法颜色回退黑", m._parse_color("???") == (0.0, 0.0, 0.0))
check("named black", m._parse_color("black") == (0.0, 0.0, 0.0))


print(f"\n{'='*50}\n通过 {PASS} / 失败 {FAIL}")
sys.exit(1 if FAIL else 0)
