# -*- coding: utf-8 -*-
"""智能调整尺寸并填充（ControlNet 骨骼图优化）

解决原「调整尺寸并填充」节点的典型翻车场面：
    横版图里生成的 OpenPose / DWPose 骨骼是竖长人形（占满高度），
    等比缩放到竖版画布时，缩放系数由「宽度差」决定（min(目标宽/源宽, 目标高/源高)），
    于是同一个骨骼被缩到只剩一小坨，上下大片黑边。

本节点的核心思路：**先找骨骼本身，再缩放**。
    1. 用「彩色度 / 与背景色差异」识别骨骼线条的包围盒（灰色噪点、黑底自动忽略）
    2. 裁掉包围盒外的空白（可加 padding，避免贴边）
    3. 再按等比 contain 缩放进目标画布，按对齐方式贴边（居中/上下/左右），填充色可预设或自定义

这样横版 → 竖版时，骨骼优先吃满目标高度；横版画布里人形仍保持竖长比例，
不变形（变形会让 ControlNet 的控制线错位）。

设计约束：
- 输出仍是标准 IMAGE（BHWC, float32 0~1），可直接喂给 ControlNet 应用节点
- 默认「彩色线条」检测：OpenPose/DWPose 的骨架是彩色线，背景是纯黑/深灰，
  用 sat>0.04 能干净地滤掉 [34,34,34] 这类灰色边框噪点（实测两张截图）
- 检测不到内容（全黑图等）时自动退回普通 contain，绝不报错、绝不产出空图
- 不修改上游图，torch 运算全在 CPU 上做，不占显存
"""

from __future__ import annotations

import numpy as np
import torch
import torch.nn.functional as F

# ── 界面选项（用中文，跟本包其它节点一致）────────────────────────
MODE_AUTO = "智能识别内容（推荐）"
MODE_LETTERBOX = "等比缩放+填充（原节点行为）"
MODE_COVER = "裁剪填满（不留黑边）"
MODE_STRETCH = "直接拉伸（会变形）"

DETECT_COLOR = "彩色线条（骨骼推荐）"
DETECT_LUMA = "亮度差异（白色线条）"
DETECT_ANY = "彩色或亮度"

ALIGN_CENTER = "居中"
ALIGN_TOP = "顶部对齐"
ALIGN_BOTTOM = "底部对齐"
ALIGN_LEFT = "左对齐"
ALIGN_RIGHT = "右对齐"
ALIGN_OPTIONS = [ALIGN_CENTER, ALIGN_TOP, ALIGN_BOTTOM, ALIGN_LEFT, ALIGN_RIGHT]

# 填充色预设：图库姿势图（如 PoseSwap library/）是纯白底 #FFFFFF，
# 用白底填充才不会出现黑框；OpenPose/DWPose 骨骼图则用黑底。
FILL_WHITE = "白色 (#FFFFFF)"
FILL_BLACK = "黑色 (#000000)"
FILL_CUSTOM = "自定义（用下方颜色）"
FILL_OPTIONS = [FILL_WHITE, FILL_BLACK, FILL_CUSTOM]

INTERP_BICUBIC = "双三次"
INTERP_BILINEAR = "双线性"
INTERP_NEAREST = "最近邻"

_INTERP_MAP = {
    INTERP_BICUBIC: "bicubic",
    INTERP_BILINEAR: "bilinear",
    INTERP_NEAREST: "nearest",
}


def _resolve_fill_rgb(fill_choice, custom_color):
    """把下拉预设或自定义 hex 解析成 RGB 三元组（0~1）。

    兼容旧工作流：以前 fill_color 直接存 '#RRGGBB'，不在预设列表里时
    原样交给 _parse_color，所以老工作流打开仍按原色填充。
    """
    choice = str(fill_choice or "").strip()
    if choice == FILL_WHITE:
        return (1.0, 1.0, 1.0)
    if choice == FILL_BLACK:
        return (0.0, 0.0, 0.0)
    if choice == FILL_CUSTOM:
        return _parse_color(custom_color)
    return _parse_color(choice)  # 旧工作流直接写的 hex / named color


def _parse_color(value):
    """'#RRGGBB' / 'black' / 'white' → 三个 0~1 的 float。解析失败回退黑色。"""
    s = str(value or "").strip()
    named = {
        "black": (0.0, 0.0, 0.0),
        "white": (1.0, 1.0, 1.0),
        "gray": (0.5, 0.5, 0.5),
        "红": (1.0, 0.0, 0.0),
        "绿": (0.0, 1.0, 0.0),
        "蓝": (0.0, 0.0, 1.0),
    }
    if s.lower() in named:
        return named[s.lower()]
    h = s[1:] if s.startswith("#") else s
    if len(h) == 6:
        try:
            return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
        except ValueError:
            pass
    return (0.0, 0.0, 0.0)


def _estimate_bg(arr):
    """从四角小块的 median 估背景色，比固定假设纯黑稳（深灰底也能处理）。"""
    h, w, _ = arr.shape
    k = max(1, min(4, h // 8, w // 8))
    corners = np.concatenate([
        arr[:k, :k].reshape(-1, 3),
        arr[:k, -k:].reshape(-1, 3),
        arr[-k:, :k].reshape(-1, 3),
        arr[-k:, -k:].reshape(-1, 3),
    ], axis=0)
    return np.median(corners, axis=0)


def _content_bbox(arr, detect, threshold, sat_threshold):
    """返回 (x0, y0, x1, y1) 或 None。arr: HWC float 0~1。"""
    bg = _estimate_bg(arr)
    diff = np.max(np.abs(arr - bg), axis=2)
    mx = np.max(arr, axis=2)
    mn = np.min(arr, axis=2)
    sat = mx - mn

    # 彩色线条：饱和 + 有一定亮度。实测能滤掉 [34,34,34] 灰边和 [14,14,14] 噪点
    color_mask = (sat > sat_threshold) & (mx > 0.06)
    # 亮度差：与背景色不同即可，适合白色/灰色线条
    luma_mask = diff > threshold

    if detect == DETECT_COLOR:
        mask = color_mask
    elif detect == DETECT_LUMA:
        mask = luma_mask
    else:
        mask = color_mask | luma_mask

    ys, xs = np.where(mask)
    if len(xs) < 3:  # 几乎没有内容 → 视为全空，交给调用方退回 contain
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def _pad_bbox(box, shape, padding):
    x0, y0, x1, y1 = box
    h, w = shape[:2]
    pw = int(round((x1 - x0) * padding))
    ph = int(round((y1 - y0) * padding))
    return (
        max(0, x0 - pw),
        max(0, y0 - ph),
        min(w, x1 + pw),
        min(h, y1 + ph),
    )


def _resize_one(arr, target_w, target_h, mode, detect, threshold,
                sat_threshold, padding, align, fill_rgb, interp, box=None,
                safe_margin=0.05):
    """处理单张 HWC 图，返回 (H', W', 3) float32。"""
    sh, sw = arr.shape[:2]
    src = arr

    # ① 只有「智能识别内容」才裁剪；其它模式保留整图行为
    if mode == MODE_AUTO:
        if box is None:
            box = _content_bbox(arr, detect, threshold, sat_threshold)
        if box is not None:
            x0, y0, x1, y1 = _pad_bbox(box, arr.shape, padding)
            if x1 > x0 and y1 > y0:
                src = arr[y0:y1, x0:x1]
    sh, sw = src.shape[:2]

    # ② 计算缩放尺寸：contain 用 min（不变形、完整），cover 用 max（填满、要裁）
    if mode == MODE_STRETCH:
        new_w, new_h = target_w, target_h
    else:
        factor = max if mode == MODE_COVER else min
        # 安全边距只在智能模式生效：先把「有效画布」按每边 margin 缩小，
        # 骨骼缩放后最大只能占满有效画布，再按 align 放回目标画布 → 四周留出空白。
        # 只夹到 [0, 0.45]：每边最多留 45%，再多就没意义了。
        avail_w, avail_h = target_w, target_h
        if mode == MODE_AUTO:
            m = min(0.45, max(0.0, float(safe_margin)))
            avail_w = max(1, int(round(target_w * (1 - 2 * m))))
            avail_h = max(1, int(round(target_h * (1 - 2 * m))))
        scale = factor(avail_w / sw, avail_h / sh)
        new_w = max(1, int(round(sw * scale)))
        new_h = max(1, int(round(sh * scale)))

    # ③ torch resize（nearest 不接受 align_corners）
    tensor = torch.from_numpy(np.ascontiguousarray(src)).permute(2, 0, 1)[None]  # 1,C,H,W
    method = _INTERP_MAP.get(interp, "bicubic")
    kwargs = {} if method == "nearest" else {"align_corners": False}
    resized = F.interpolate(tensor, size=(new_h, new_w), mode=method, **kwargs)

    # ④ cover：居中裁到目标尺寸；其余：贴到目标画布，四周填背景色
    if mode == MODE_COVER:
        left = (new_w - target_w) // 2
        top = (new_h - target_h) // 2
        out = resized[:, :, top:top + target_h, left:left + target_w]
    else:
        out = torch.empty((1, 3, target_h, target_w), dtype=resized.dtype)
        for c, value in enumerate(fill_rgb):
            out[:, c, :, :] = value
        # 垂直方向：顶部/底部对齐，其余（居中/左/右）垂直居中
        if align == ALIGN_TOP:
            y = 0
        elif align == ALIGN_BOTTOM:
            y = max(0, target_h - new_h)
        else:
            y = max(0, (target_h - new_h) // 2)
        # 水平方向：左/右对齐，其余（居中/上/下）水平居中。两轴独立，互不干扰。
        if align == ALIGN_LEFT:
            x = 0
        elif align == ALIGN_RIGHT:
            x = max(0, target_w - new_w)
        else:
            x = max(0, (target_w - new_w) // 2)
        y2, x2 = min(target_h, y + new_h), min(target_w, x + new_w)
        out[:, :, y:y2, x:x2] = resized[:, :, :y2 - y, :x2 - x]

    # bicubic 在彩色线条边缘会有振铃过冲，像素可能微超 0~1；
    # ComfyUI IMAGE 约定 0~1，越界会让显示和下游 ControlNet 预处理出怪色，必须夹回。
    result = out.permute(0, 2, 3, 1)[0].cpu().numpy()
    return np.clip(result, 0.0, 1.0)


class SmartResizeFill:
    """骨骼图专用的「调整尺寸并填充」：先裁空白，再等比缩放，不让人形缩成一坨。"""

    CATEGORY = "MyCustomNodes/Image"
    DESCRIPTION = (
        "ControlNet 骨骼图优化版调整尺寸并填充：自动识别彩色骨架边界、裁掉空白后"
        "等比缩放，横版转竖版时人形不会被缩到画布中心变成一小坨。"
    )

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": ("IMAGE", {"tooltip": "输入图像（支持批量，逐张检测边界）"}),
                "width": ("INT", {"default": 768, "min": 16, "max": 8192, "step": 8,
                                  "tooltip": "目标宽度"}),
                "height": ("INT", {"default": 1344, "min": 16, "max": 8192, "step": 8,
                                   "tooltip": "目标高度"}),
            },
            "optional": {
                "mode": ([MODE_AUTO, MODE_LETTERBOX, MODE_COVER, MODE_STRETCH],
                         {"default": MODE_AUTO,
                          "tooltip": "智能识别内容=先裁空白再缩放（骨骼推荐）；其它三种是常规做法"}),
                "detect": ([DETECT_COLOR, DETECT_LUMA, DETECT_ANY],
                           {"default": DETECT_COLOR,
                            "tooltip": "彩色线条适合 OpenPose/DWPose；白色线条用亮度差异"}),
                "threshold": ("FLOAT", {"default": 0.06, "min": 0.0, "max": 1.0, "step": 0.01,
                                        "tooltip": "亮度检测阈值（0~1），仅亮度/混合模式生效"}),
                "padding": ("FLOAT", {"default": 0.02, "min": 0.0, "max": 0.5, "step": 0.01,
                                      "tooltip": "裁切时包围盒四周多留的比例，避免骨骼贴着裁切边"}),
                "safe_margin": ("FLOAT", {"default": 0.05, "min": 0.0, "max": 0.45, "step": 0.01,
                                          "tooltip": "安全边距：画布每条边留白占比。0.05=每边留 5%，人物最大占 90%；头脚容易出框就调大"}),
                "align": (ALIGN_OPTIONS,
                          {"default": ALIGN_CENTER,
                           "tooltip": "缩放后贴哪边：左/右对齐需要图比画布窄才有空位（智能模式和等比+填充都满足）；cover 填满画布时无效"}),
                "fill_color": (FILL_OPTIONS,
                               {"default": FILL_WHITE,
                                "tooltip": "填充色预设。图库白底线稿选白色；OpenPose/DWPose 黑底骨骼选黑色；要别的色选自定义"}),
                "custom_color": ("STRING", {"default": "#FFFFFF",
                                             "tooltip": "仅当填充色选「自定义」时生效，填 #RRGGBB，如 #FF0000"}),
                "interpolation": ([INTERP_BICUBIC, INTERP_BILINEAR, INTERP_NEAREST],
                                  {"default": INTERP_BICUBIC,
                                   "tooltip": "骨骼线条建议双三次或最近邻，避免糊线"}),
                "unified_bbox": (["否", "是"],
                                 {"default": "否",
                                  "tooltip": "批量时是否所有图共用同一个边界（视频防抖，静态图无所谓）"}),
            },
        }

    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("image", "处理信息")
    FUNCTION = "resize_fill"

    def resize_fill(self, image, width, height, mode=MODE_AUTO,
                    detect=DETECT_COLOR, threshold=0.06, padding=0.02, safe_margin=0.05,
                    align=ALIGN_CENTER, fill_color=FILL_WHITE, custom_color="#FFFFFF",
                    interpolation=INTERP_BICUBIC, unified_bbox="否"):
        """ComfyUI 执行入口；所有参数按名字传入，与 INPUT_TYPES 顺序一一对应。"""
        target_w = max(16, int(width))
        target_h = max(16, int(height))
        fill_rgb = _resolve_fill_rgb(fill_color, custom_color)
        mode = str(mode)
        detect = str(detect)
        align = str(align)
        interp = str(interpolation)

        images = image.detach().cpu().numpy().astype(np.float32)
        was_single = images.ndim == 3
        if was_single:
            images = images[None]

        # 批量统一边界：取所有帧 bbox 的并集，避免视频逐帧缩放抖动
        boxes = [None] * len(images)
        if mode == MODE_AUTO and str(unified_bbox) == "是":
            found = []
            for i in range(len(images)):
                b = _content_bbox(images[i], detect, float(threshold), 0.04)
                if b:
                    found.append(b)
            if found:
                union = (
                    min(b[0] for b in found), min(b[1] for b in found),
                    max(b[2] for b in found), max(b[3] for b in found),
                )
                boxes = [union] * len(images)

        results = []
        notes = []
        for i in range(len(images)):
            out = _resize_one(
                images[i], target_w, target_h, mode, detect, float(threshold), 0.04,
                float(padding), align, fill_rgb, interp, boxes[i], float(safe_margin),
            )
            results.append(out)
            if i == 0:
                box = boxes[i] or (_content_bbox(images[i], detect, float(threshold), 0.04)
                                   if mode == MODE_AUTO else None)
                if box and mode == MODE_AUTO:
                    notes.append(f"检测到内容 {box[2]-box[0]}×{box[3]-box[1]}，已裁空白后等比缩放")
                else:
                    notes.append(f"整图缩放（{mode}）")
        stacked = np.stack(results, axis=0)
        if was_single:
            stacked = stacked[0]
        info = (f"{len(results)} 张 → {target_w}×{target_h}；"
                f"填充={tuple(round(v, 2) for v in fill_rgb)}，对齐={align}；" + "；".join(notes))
        return (torch.from_numpy(stacked), info)


NODE_CLASS_MAPPINGS = {
    "MySmartResizeFill": SmartResizeFill,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MySmartResizeFill": "智能调整尺寸并填充（骨骼优化）",
}
