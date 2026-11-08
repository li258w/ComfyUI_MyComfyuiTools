# -*- coding: utf-8 -*-
"""AQLoraStrengthTest 自测脚本（无需启动 ComfyUI、不加载任何模型）

只测纯逻辑与渲染：强度解析、短名、通道转换、余弦、客观指标、
宫格排版与角标分色、报告文本、CSV 结构、INPUT_TYPES 与 run 签名一致性。

运行：python selftest_lora_strength.py
"""

import inspect
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# ---- 打桩：把 ComfyUI 运行时依赖顶掉，只为能 import 模块本体 ----
_STUB_MODULES = [
    "folder_paths", "comfy", "comfy.utils", "comfy.sd", "comfy.sample",
    "comfy.samplers", "comfy.model_management", "comfy.lora", "comfy.lora_convert",
]
for _n in _STUB_MODULES:
    sys.modules.setdefault(_n, types.ModuleType(_n))
# 子模块必须挂到父模块属性上，否则 `comfy.samplers.KSampler` 这种写法会 AttributeError
for _n in _STUB_MODULES:
    if "." in _n:
        _parent, _child = _n.rsplit(".", 1)
        setattr(sys.modules[_parent], _child, sys.modules[_n])

sys.modules["folder_paths"].get_filename_list = lambda key: [
    "Krea2/人物/NANA/nana_Krea2_v1.safetensors",
    "Krea2/人物/NANA/nana_Krea2_v2_000007500.safetensors",
]
sys.modules["comfy.samplers"].KSampler = type("KSampler", (), {
    "SAMPLERS": ["euler", "dpmpp_2m"],
    "SCHEDULERS": ["simple", "normal"],
})

import numpy as np  # noqa: E402
import torch  # noqa: E402

import lora_strength_nodes as M  # noqa: E402

PASS = []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print(f"  [PASS] {name}")
    else:
        print(f"  [FAIL] {name} {detail}")
        sys.exit(1)


def grid_pixels(t):
    """(1,H,W,3) float 张量 -> (H,W,3) int 数组"""
    a = t[0].numpy()
    return (np.clip(a, 0, 1) * 255).astype(int)


NODE = M.AQLoraStrengthTest()


# =====================================================================
print("\n=== 1. 强度列表解析 ===")
cases = [
    ("0.0, 0.2, 0.4", [0.0, 0.2, 0.4]),
    ("0.0,0.2,0.4", [0.0, 0.2, 0.4]),
    ("0.0，0.5", [0.0, 0.5]),            # 中文逗号
    ("0.0、0.5", [0.0, 0.5]),            # 顿号
    ("  1  ", [1.0]),
    ("1,0.5,0", [1.0, 0.5, 0.0]),        # 保持书写顺序，不排序
    ("0.7,-0.5", [0.7, -0.5]),           # 负强度合法
    ("0.2,abc,0.4", [0.2, 0.4]),         # 非法项跳过
    ("0.2,,,0.4", [0.2, 0.4]),           # 空项跳过
]
for raw, expect in cases:
    got = [v for v, _ in M._parse_strengths(raw)]
    check(f"{raw!r} -> {expect}", got == expect, f"实际: {got}")

check("原始文本保留（用于标签）",
      [t for _, t in M._parse_strengths("0.30, 1")] == ["0.30", "1"],
      f"实际: {M._parse_strengths('0.30, 1')}")

for bad in ["", "   ", "abc", ",,,"]:
    try:
        M._parse_strengths(bad)
    except ValueError:
        check(f"{bad!r} 正确报错", True)
    else:
        check(f"{bad!r} 应该报错", False)


# =====================================================================
print("\n=== 2. 列标题短名 / 完整名 ===")
check("完整名不截断",
      M._full_name("Krea2/人物/NANA/nana_Krea2_v2_000007500.safetensors")
      == "nana_Krea2_v2_000007500",
      M._full_name("Krea2/人物/NANA/nana_Krea2_v2_000007500.safetensors"))
check("完整名去 .ckpt", M._full_name("a/b/abc.ckpt") == "abc")
check("完整名保留中间的点", M._full_name("a/v1.2_final.safetensors") == "v1.2_final",
      M._full_name("a/v1.2_final.safetensors"))
check("短名 = 完整名截断 + …",
      M._short_name("a/nana_Krea2_v2_000007500.safetensors") == "nana_Krea2_v2_0…",
      M._short_name("a/nana_Krea2_v2_000007500.safetensors"))
check("短名不超过 maxlen",
      len(M._short_name("a/very_long_lora_name_here.safetensors", 12)) == 12)
check("去掉了 .safetensors",
      M._short_name("Krea2/人物/NANA/nana_Krea2_v1.safetensors") == "nana_Krea2_v1",
      M._short_name("Krea2/人物/NANA/nana_Krea2_v1.safetensors"))
check("反斜杠路径也能取",
      M._short_name("Krea2\\人物\\NANA\\abc.safetensors") == "abc")
check("其他扩展名也去掉", M._short_name("a/b/abc.ckpt") == "abc")
long_name = "very_long_lora_name_here.safetensors"
check("超长截断并以 … 结尾",
      M._short_name(long_name, 16).endswith("…") and len(M._short_name(long_name, 16)) == 16,
      M._short_name(long_name, 16))


# =====================================================================
print("\n=== 3. 通道转换 _hwc3_to_bgr ===")
red = np.zeros((2, 2, 3), np.float32)
red[..., 0] = 1.0
bgr = M._hwc3_to_bgr(red)
check("RGB 红 -> BGR [0,0,255]",
      tuple(bgr[0, 0]) == (0, 0, 255), f"实际: {tuple(bgr[0, 0])}")
check("输出 dtype 为 uint8", bgr.dtype == np.uint8, bgr.dtype)

rgba = np.ones((2, 2, 4), np.float32) * 0.5
check("RGBA 降为 3 通道", M._hwc3_to_bgr(rgba).shape == (2, 2, 3),
      M._hwc3_to_bgr(rgba).shape)
gray = np.ones((2, 2), np.float32) * 0.5
check("灰度扩为 3 通道", M._hwc3_to_bgr(gray).shape == (2, 2, 3),
      M._hwc3_to_bgr(gray).shape)

over = np.ones((2, 2, 3), np.float32) * 3.0
check("超范围被 clamp 到 255",
      int(M._hwc3_to_bgr(over).max()) == 255, M._hwc3_to_bgr(over).max())


# =====================================================================
print("\n=== 4. 余弦相似度 ===")
a = np.array([1.0, 0.0, 0.0], np.float32)
check("同一向量 = 1", abs(M._cos(a, a) - 1.0) < 1e-6, M._cos(a, a))
check("正交向量 = 0", abs(M._cos(a, np.array([0.0, 1.0, 0.0], np.float32))) < 1e-6)
check("反向向量 = -1", abs(M._cos(a, -a) + 1.0) < 1e-6, M._cos(a, -a))
check("值域落在 [-1,1]",
      -1.000001 <= M._cos(np.array([0.3, 0.9, -0.2], np.float32), a) <= 1.000001)


# =====================================================================
print("\n=== 4b. 人脸检测多级兜底（大特写必须补边）===")


class _FakeApp:
    """按预定顺序返回检测结果，并记录每次收到的图尺寸与阈值。"""

    def __init__(self, seq):
        self.seq = list(seq)
        self.shapes = []
        self.thresh = []
        self.det_model = types.SimpleNamespace(det_thresh=0.5)

    def get(self, img):
        self.shapes.append(tuple(img.shape))
        self.thresh.append(self.det_model.det_thresh)
        return self.seq.pop(0) if self.seq else []


face = object()
bgr = np.zeros((640, 512, 3), np.uint8)   # H=640, W=512

app = _FakeApp([[face]])
got = M._detect_faces(app, bgr)
check("首轮命中：只调 1 次、原图尺寸", got[0] == [face] and app.shapes == [(640, 512, 3)],
      f"{app.shapes}")
check("首轮命中无偏移", got[1] == (0, 0), got[1])

app = _FakeApp([[], [], [face]])
got = M._detect_faces(app, bgr)
check("原图两轮都没有 -> 第三次用补边图", len(app.shapes) == 3 and app.shapes[2] == (1280, 1280, 3),
      app.shapes)
check("补边后命中返回结果", got[0] == [face])
check("补边命中带回原图偏移", got[1] == (384, 320), got[1])
check("补边图是居中的（尺寸翻倍取正方形）", app.shapes[2][0] == app.shapes[2][1])

app = _FakeApp([[], [], [], []])
got = M._detect_faces(app, bgr)
check("四级都没检出 -> 返回空", got[0] == [] and got[1] == (0, 0), got)
check("阈值恢复到调用前的值", app.det_model.det_thresh == 0.35,
      app.det_model.det_thresh)
check("四级尝试的阈值依次为 0.35 / 0.20 / 0.35 / 0.20",
      app.thresh == [0.35, 0.2, 0.35, 0.2], app.thresh)

# 正方形大脸图也要能走补边（side 按长边算）
app = _FakeApp([[], [], [face]])
M._detect_faces(app, np.zeros((512, 512, 3), np.uint8))
check("512x512 补边到 1024", app.shapes[2] == (1024, 1024, 3), app.shapes)


print("\n=== 4c. 小脸裁切放大（半身图的关键）===")
_canvas = np.zeros((832, 640, 3), np.uint8)

out = M._crop_face(_canvas, (100, 100, 160, 160))
check("60px 小脸会被裁出来放大", out is not None and min(out.shape[:2]) >= 600,
      None if out is None else out.shape)

out = M._crop_face(_canvas, (100, 100, 500, 500))
check("400px 大脸不裁（原特征已够好）", out is None,
      None if out is None else out.shape)

check("小于 20px 的框不当脸", M._crop_face(_canvas, (100, 100, 110, 110)) is None)

out = M._crop_face(_canvas, (-50, -50, 30, 30))
check("越界框不崩（夹到图内）", out is None or out.ndim == 3,
      None if out is None else out.shape)

out = M._crop_face(_canvas, (0, 0, 50, 50))
check("贴左边的脸也能裁", out is not None and out.ndim == 3,
      None if out is None else out.shape)


print("\n=== 5. 客观指标 _metrics ===")
H, W = 64, 64
flat = np.ones((H, W, 3), np.float32) * 0.5
m = NODE._metrics(flat, flat, True, "0.0")
check("纯灰亮度 ≈ 0.5", abs(m["brightness"] - 0.5) < 1e-5, m["brightness"])
check("纯灰对比度 = 0", m["contrast"] < 1e-6, m["contrast"])
check("纯灰饱和度 = 0", m["saturation"] < 1e-6, m["saturation"])
check("纯灰锐度 = 0", m["sharpness"] < 1e-9, m["sharpness"])
check("与自己比差值为 0", m["diff_mad"] < 1e-9 and m["diff_pct"] < 1e-9)

other = np.ones((H, W, 3), np.float32) * 0.9
m2 = NODE._metrics(other, flat, False, "1.0")
check("亮度变化被识别", abs(m2["brightness"] - 0.9) < 1e-5, m2["brightness"])
check("与基准差异 >0", m2["diff_mad"] > 0.3 and m2["diff_pct"] > 0.99,
      (m2["diff_mad"], m2["diff_pct"]))
check("is_base 标记正确", m["is_base"] is True and m2["is_base"] is False)

rng = np.random.default_rng(0)
noisy = np.clip(0.5 + rng.normal(0, 0.1, (H, W, 3)), 0, 1).astype(np.float32)
check("噪声图锐度远高于纯色",
      NODE._metrics(noisy, flat, False, "x")["sharpness"] > 1e-4,
      NODE._metrics(noisy, flat, False, "x")["sharpness"])

tiny = np.ones((8, 8, 3), np.float32) * 0.5
mt = NODE._metrics(tiny, flat, False, "x")
check("尺寸不同时不给像素差异", mt["diff_mad"] == 0.0 and mt["diff_pct"] == 0.0)


# =====================================================================
print("\n=== 6. 宫格排版与角标分色 ===")


def fake_cell(sim, nface, val, label, shape=(64, 48, 3)):
    h, w, _ = shape
    return {
        "label": label, "val": val,
        "arr": np.ones(shape, np.float32) * 0.5,
        "sim": sim, "nface": nface,
        "metrics": NODE._metrics(np.ones(shape, np.float32) * 0.5,
                                 np.ones(shape, np.float32) * 0.5, val == 0, label),
    }


# 两列 × 三档；第 2 列少一档，验证补灰块
col_results = [
    [fake_cell(None, 0, 0.0, "0.0"), fake_cell(0.45, 1, 0.5, "0.5"),
     fake_cell(0.90, 2, 1.0, "1.0")],
    [fake_cell(0.10, 1, 0.0, "0.0"), fake_cell(0.60, 1, 0.5, "0.5")],
]
cols = [{"short": "nana_v1", "full": "nana_Krea2_v1", "name": "p/nana_Krea2_v1.safetensors"},
        {"short": "nana_v2_0…", "full": "nana_Krea2_v2_000007500",
         "name": "p/nana_Krea2_v2_000007500.safetensors"}]
THR = 0.55

g = NODE._make_grid(cols, col_results, THR, True)
check("返回 (1,H,W,3) 张量", tuple(g.shape)[0] == 1 and tuple(g.shape)[-1] == 3,
      tuple(g.shape))

h, w = 64, 48
header_h = max(34, int(h * 0.075))
label_h = max(28, int(h * 0.085))
pad = 6
n_rows, n_cols = 3, 2
exp_w = n_cols * w + (n_cols + 1) * pad
exp_h = header_h + n_rows * (h + label_h) + (n_rows + 1) * pad
check(f"画布尺寸 = {exp_w}x{exp_h}",
      (g.shape[2], g.shape[1]) == (exp_w, exp_h), (g.shape[2], g.shape[1]))

px = grid_pixels(g)
R, G, B = px[..., 0], px[..., 1], px[..., 2]
green = (G > 100) & (R < 90) & (B < 100)
amber = (R > 140) & (G > 100) & (B < 80)
red = (R > 120) & (G < 80) & (B < 80)
gray = (R > 90) & (R < 135) & (abs(R - G) < 14) & (abs(G - B) < 14)

check("有绿色角标（0.90 ≥ 及格线）", int(green.sum()) > 50, int(green.sum()))
check("有黄色角标（0.45 接近及格线）", int(amber.sum()) > 50, int(amber.sum()))
check("有红色角标（0.10 明显不像）", int(red.sum()) > 50, int(red.sum()))
check("有灰色角标（无脸）", int(gray.sum()) > 50, int(gray.sum()))

# 角标必须落在每格左上角，而不是画布左上角
cell_x = pad + 0 * (w + pad)
cell_y = pad + header_h + 1 * (h + label_h + pad)
box = px[cell_y:cell_y + 26, cell_x:cell_x + 70]
sub_g = (box[..., 1] > 100) & (box[..., 0] < 90) & (box[..., 2] < 100)
check("角标画在格内左上角（第 2 行第 1 格为绿）", int(sub_g.sum()) > 50, int(sub_g.sum()))

g2 = NODE._make_grid(cols, col_results, THR, False)
px2 = grid_pixels(g2)
R2, G2, B2 = px2[..., 0], px2[..., 1], px2[..., 2]
no_badge = ~(((G2 > 100) & (R2 < 90) & (B2 < 100))
             | ((R2 > 140) & (G2 > 100) & (B2 < 80))
             | ((R2 > 120) & (G2 < 80) & (B2 < 80)))
check("不接参考图时不画角标", bool(no_badge.all()))


# =====================================================================
print("\n=== 7. 测评报告文本 ===")
# 单列：0.0 / 0.5 / 1.0，相似度先升后降 -> 应触发过饱和
over_col = [
    fake_cell(0.17, 1, 0.0, "0.0"),
    fake_cell(0.86, 1, 0.5, "0.5"),
    fake_cell(0.74, 1, 1.0, "1.0"),
]
rep = NODE._make_report([cols[0]], [over_col], 12345, 8, 1.0, "euler", "simple",
                        1.0, True, 1, None, THR, 0, True)
check("含报告标题", "LoRA 多列强度对比测评报告" in rep)
check("含相似度矩阵", "【人脸相似度矩阵】" in rep)
check("含采样参数行", "seed=12345" in rep and "steps=8" in rep)
check("标出相似度峰位 0.5", "相似度最高        : 0.5" in rep, rep[:400])
check("标出过饱和回落", "⚠ 过饱和" in rep)
check("给出建议强度区间", "建议强度区间" in rep)
check("单列时不输出横向对比", "【横向对比】" not in rep)

rep2 = NODE._make_report(cols, col_results, 1, 8, 1.0, "euler", "simple",
                         1.0, True, 2, None, THR, 0, True)
check("两列时输出横向对比", "【横向对比】" in rep2)
check("横向对比给出峰值最高者", "峰值相似度最高" in rep2)
check("报告用完整文件名、不截断",
      "nana_Krea2_v2_000007500" in rep2 and "…" not in rep2, rep2[:300])
check("列清单逐列列出完整名",
      "[2] nana_Krea2_v2_000007500" in rep2, rep2[:400])
check("横向对比里也是完整名（本组数据 v1 峰值最高）",
      "· 峰值相似度最高    : nana_Krea2_v1（" in rep2, rep2[-600:])
check("相似度矩阵表头用编号对齐",
      "强度" in rep2 and "[2]" in rep2)

rep3 = NODE._make_report(cols, col_results, 1, 8, 1.0, "euler", "simple",
                         1.0, False, 0, None, THR, 0, True)
check("无参考图时提示跳过评分", "未接参考图" in rep3 and "跳过相似度评分" in rep3, rep3[200:600])
check("无参考图时不输出矩阵标题", "【人脸相似度矩阵】" not in rep3)

rep3b = NODE._make_report(cols, col_results, 1, 8, 1.0, "euler", "simple",
                          1.0, False, 0, "参考图里没有检测到人脸", THR, 0, True)
check("参考图检不到脸时如实说明", "未启用 —— 参考图里没有检测到人脸" in rep3b, rep3b[200:600])

rep4 = NODE._make_report(cols, col_results, 1, 8, 1.0, "euler", "simple",
                         1.0, False, 0, "insightface 未安装", THR, 0, False)
check("人脸模块不可用时说明原因", "人脸模块不可用" in rep4 and "insightface 未安装" in rep4)


# =====================================================================
print("\n=== 8. CSV 输出 ===")
csv_text = NODE._make_csv(cols, col_results)
check("以 BOM 开头（Excel 中文不乱码）", csv_text.startswith("\ufeff"), repr(csv_text[:5]))
lines = [ln for ln in csv_text.split("\n") if ln.strip()]
check("表头 12 列", len(lines[0].split(",")) == 12, len(lines[0].split(",")))
total_cells = sum(len(cr) for cr in col_results)
check(f"数据行数 = 总格数 {total_cells}", len(lines) - 1 == total_cells, len(lines) - 1)
check("无脸格的相似度留空",
      lines[1].split(",")[4] == "", lines[1].split(",")[4])
check("短名写入第 3 列", lines[1].split(",")[2] == "nana_v1", lines[1].split(",")[2])
check("多列编号从 1 开始",
      lines[1 + 3].split(",")[0] == "2", lines[1 + 3].split(",")[0])


# =====================================================================
print("\n=== 9. 节点接口与签名一致性 ===")
it = NODE.INPUT_TYPES()
req = list(it["required"].keys())
opt = list(it["optional"].keys())
sig = [p for p in inspect.signature(NODE.run).parameters if p != "self"]
check("required 顺序 = run 参数顺序（前 23 个）", req == sig[:len(req)], f"{req} != {sig[:len(req)]}")
check("optional 追加在 run 参数末尾", sig[len(req):] == opt, f"{sig[len(req):]} != {opt}")

for name in ["model", "clip", "vae", "latent_image"]:
    check(f"{name} 是必填连线口", it["required"][name][0] in ("MODEL", "CLIP", "VAE", "LATENT"),
          it["required"][name])
check("reference_image 为可选 IMAGE",
      it["optional"]["reference_image"][0] == "IMAGE", it["optional"]["reference_image"])

for i in range(1, 5):
    opts = it["required"][f"lora_{i}"][0]
    check(f"lora_{i} 下拉首项为「无」", opts[0] == M.LORA_NONE, opts[:2])
    check(f"lora_{i} 默认值为「无」",
          it["required"][f"lora_{i}"][1].get("default") == M.LORA_NONE)

check("strengths_2..4 默认为空（沿用第 1 列）",
      all(it["required"][f"strengths_{i}"][1].get("default") == "" for i in (2, 3, 4)))
check("strengths_1 默认含 0.0", "0.0" in it["required"]["strengths_1"][1]["default"])
check("返回 4 路：宫格/单图/报告/CSV",
      NODE.RETURN_TYPES == ("IMAGE", "IMAGE", "STRING", "STRING"), NODE.RETURN_TYPES)
check("返回名齐全", len(NODE.RETURN_NAMES) == 4, NODE.RETURN_NAMES)
check("FUNCTION 指向 run", NODE.FUNCTION == "run" and hasattr(NODE, "run"))
check("分类为 MyCustomNodes/Utils", NODE.CATEGORY == "MyCustomNodes/Utils", NODE.CATEGORY)
check("SAMPLERS 下拉非空", len(it["required"]["sampler_name"][0]) > 0)
check("SCHEDULERS 下拉非空", len(it["required"]["scheduler"][0]) > 0)

# 边界：baseline_index 超出档数时要有兜底（不在这里执行采样，仅检查范围声明）
check("baseline_index 有下限 0",
      it["required"]["baseline_index"][1]["min"] == 0)

print("\n=== 10. 「无」的各种写法都被识别为跳过 ===")
for v in ["", "无", "none", "None", "null", "跳过", "  无  "]:
    check(f"{v!r} 视为未选", str(v).strip() in M.NONE_VALUES)
check("真实文件名不会被误判",
      "nana_Krea2_v1.safetensors" not in M.NONE_VALUES)


print(f"\n{'=' * 46}")
print(f"全部 {len(PASS)} 项检查通过 ✓")
print(f"{'=' * 46}\n")
