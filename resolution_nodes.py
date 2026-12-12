# -*- coding: utf-8 -*-
"""分辨率选择节点（v2.9 新增）

一个下拉选预设，输出宽度 / 高度两个整数 + 尺寸字符串 + 画幅标签字符串，
宽高直接接 Empty Latent Image 之类的节点，画幅标签可直接进提示词 / 下游选择器。

* **5 个常用预设**：竖版 1440×2560 / 1080×1920，横版 1920×1080 / 2560×1440 / 3440×1440
* **自定义**：文本框里随意填，``x`` / ``×`` / ``*`` / 逗号 / 空格 都认
* **交换宽高**：勾一下竖横对调（1440×2560 → 2560×1440）
* **对齐**：默认把数值对齐到 8 的倍数——潜在空间的硬要求。
  预设值本来就都整除 8，所以只对自定义填的数起作用（1023 → 1024）。

⚠️ **命名**：ComfyUI 0.43.0 核心自带一个 `ResolutionSelector`
（`comfy_extras/nodes_resolution.py`，按「宽高比 + 百万像素」估算尺寸）。
同名注册会被核心拒绝（Cannot register duplicate），所以这里用
`MyResolutionPresetSelector` + 显示名「Resolution Preset (分辨率预设)」区分开。
两者能力不同：核心那个是估算，这个是**精确固定尺寸**。
"""

import re

# --- 预设 ---
# 名字里直接带上方向，下拉里一眼能分清竖横
PRESETS = [
    ("竖版 1440×2560", 1440, 2560),
    ("竖版 1080×1920", 1080, 1920),
    ("横版 1920×1080", 1920, 1080),
    ("横版 2560×1440", 2560, 1440),
    ("横版 3440×1440", 3440, 1440),
]
PRESET_OPTIONS = [p[0] for p in PRESETS]
PRESET_MAP = {name: (w, h) for name, w, h in PRESETS}

CUSTOM_OPTION = "自定义 (Custom)"

# 自定义尺寸的写法：1440x2560 / 1440×2560 / 1440*2560 / 1440,2560 / 1440 2560
# 分隔符必须存在，否则 "14402560" 这样的数字会被误拆成两段
_SIZE_PATTERN = re.compile(r"^(\d+)\s*(?:[xX×*＊]|[,，、]|\s)\s*(\d+)$")

DEFAULT_CUSTOM = "1024x1536"

# --- 画幅标签（v2.27 新增，第 4 路字符串输出）---
LABEL_LANDSCAPE = "16:9横版"
LABEL_PORTRAIT = "9:16竖版"
LABEL_ULTRAWIDE = "21:9横版宽幅"


class ResolutionPresetSelector:
    """预设 / 自定义 的分辨率选择器，输出宽高 + 画幅标签"""

    @classmethod
    def INPUT_TYPES(s):
        return {
            "required": {
                "preset": (PRESET_OPTIONS + [CUSTOM_OPTION], {"default": PRESET_OPTIONS[0]}),
                # 只有选中「自定义」时才用得到，前端会把它藏起来
                "custom_size": ("STRING", {
                    "multiline": True,
                    "default": DEFAULT_CUSTOM,
                    "placeholder": "宽x高 例: 1024x1536（x / × / * / 逗号 / 空格 都认）",
                }),
            },
            "optional": {
                # 竖横对调：1440×2560 → 2560×1440
                "swap_wh": ("BOOLEAN", {"default": False}),
                # 对齐步长：8 是潜在空间的硬要求；填 1 表示不对齐
                "align_to": ("INT", {"default": 8, "min": 1, "max": 256, "step": 1}),
            },
        }

    RETURN_TYPES = ("INT", "INT", "STRING", "STRING")
    RETURN_NAMES = ("width", "height", "size", "orientation")
    FUNCTION = "get_resolution"
    CATEGORY = "MyCustomNodes/Utils"

    # ---------- 解析 ----------

    @staticmethod
    def parse_size(text):
        """把 "1024x1536" 之类解析成 (宽, 高)；格式不对抛 ValueError。

        这里选择直接报错而不是悄悄兜底：填错了能立刻在节点上看到红字，
        比闷头出一张尺寸不对的图要省事。
        """
        raw = (text or "").strip()
        if not raw:
            raise ValueError("自定义尺寸为空，请填写「宽x高」，例：1024x1536")

        # 只取第一行，避免多行文本框里粘进多余内容
        raw = raw.splitlines()[0].strip()

        m = _SIZE_PATTERN.match(raw)
        if not m:
            raise ValueError(
                f"自定义尺寸格式无法识别：「{raw}」。"
                f"请填「宽x高」，例：1024x1536（支持 x / × / * / 逗号 / 空格 分隔）"
            )

        width, height = int(m.group(1)), int(m.group(2))
        if width <= 0 or height <= 0:
            raise ValueError(f"自定义尺寸必须是正整数，当前填的是 {width}×{height}")
        return width, height

    # ---------- 对齐 ----------

    @staticmethod
    def align_value(value, align):
        """把数值取整到 align 的倍数（四舍五入），且至少为 align 本身。"""
        align = max(1, int(align))
        if align == 1:
            return max(1, int(value))
        aligned = int(round(int(value) / align)) * align
        # 极小的数（比如 3、对齐到 8）会被舍成 0，兜底成最小合法值
        return max(align, aligned)

    # ---------- 画幅标签 ----------

    @staticmethod
    def orientation_label(width, height):
        """按**最终**宽高给出画幅标签，供下游节点 / 提示词直接接字符串。

        * 3440×1440（≈21:9）→ `21:9横版宽幅`
        * 1920×1080、2560×1440（二哥写的 2540×1440 同样收）→ `16:9横版`
        * 其余（竖版，以及自定义里非横版的尺寸）→ `9:16竖版`

        判定放在 `swap_wh` / `align_to` **之后**：勾选交换宽高时标签会跟着翻，
        例如 `横版 3440×1440` 交换后真的变成 1440×3440，就不能还叫横版宽幅。
        自定义横版（3:2、4:3 等）按宽>高归入横版：比例≥2:1 算宽幅，否则算 16:9。
        """
        w, h = int(width), int(height)

        # 先认点名的具体尺寸，命中即返回，不受对齐带来的 ±8 影响
        if (w, h) == (3440, 1440):
            return LABEL_ULTRAWIDE
        if (w, h) in {(1920, 1080), (2560, 1440), (2540, 1440)}:
            return LABEL_LANDSCAPE

        if h <= 0 or w <= h:
            return LABEL_PORTRAIT
        if w / h >= 2.0:  # 21:9≈2.33、3440/1440≈2.39
            return LABEL_ULTRAWIDE
        return LABEL_LANDSCAPE

    # ---------- 主逻辑 ----------

    def get_resolution(self, preset, custom_size=DEFAULT_CUSTOM,
                       swap_wh=False, align_to=8):
        if preset in PRESET_MAP:
            width, height = PRESET_MAP[preset]
        elif preset == CUSTOM_OPTION:
            width, height = self.parse_size(custom_size)
        else:
            # 旧工作流里存的预设被改名/删掉时的兜底，不让节点直接崩
            raise ValueError(f"未知的预设：「{preset}」")

        if swap_wh:
            width, height = height, width

        width = self.align_value(width, align_to)
        height = self.align_value(height, align_to)

        label = self.orientation_label(width, height)

        return {
            "ui": {"text": [f"{width} × {height}"]},
            "result": (width, height, f"{width}x{height}", label),
        }


NODE_CLASS_MAPPINGS = {
    # 刻意不叫 ResolutionSelector：核心 comfy_extras/nodes_resolution.py 已占用该名字，
    # 重名会被 ComfyUI 拒绝注册（服务端仍返回核心那个节点，看起来像"插件没装上"）
    "MyResolutionPresetSelector": ResolutionPresetSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "MyResolutionPresetSelector": "Resolution Preset (分辨率预设)",
}
