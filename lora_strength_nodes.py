"""
LoRA 多列强度对比 + 人脸相似度测评节点

原为独立节点包 aq-lora-strength-test，2026-11-08 并入 ComfyUI_MyComfyuiTools。
节点注册名仍是 AQLoraStrengthTest（不改名，保证已有工作流直接打开仍可用），
菜单分类跟随本包规范改为 MyCustomNodes/Utils。
作者：阿七 (aqi)

功能：
  一次跑多个 LoRA（每列一个 LoRA），每个 LoRA 各自遍历一串强度值，
  固定 seed 采样，输出
    1) 矩阵宫格图（列 = LoRA，行 = 强度档，带列标题与每格相似度角标）
    2) 全部单图（IMAGE batch）
    3) 文本测评报告（含每列相似度曲线、建议强度区间、横向对比）
    4) 相似度/指标 CSV（方便丢进 Excel）

  若接了「参考图」，会用 InsightFace(buffalo_l) 提取人脸 embedding，
  对每张生成图算 cosine 相似度，衡量「像不像参考图里的那个人」。

设计要点：
  - 每个 LoRA 权重只解析一次（patch 预加载），各强度仅做 clone + add_patches，
    避免反复读盘；每次从原始 model 重新 clone，patch 不累积
  - 所有格子共用同一份 noise（同 seed），唯一变量是 LoRA 与强度
  - 强度 0.0 的结果在全列之间完全相同，做一次全局缓存复用
  - 人脸模块懒加载 + 全局单例；初始化失败只在报告里降级提示，绝不中断出图
"""

import os
import csv
import io
import math

import folder_paths
import comfy.utils
import comfy.sd
import comfy.sample
import comfy.samplers
import comfy.model_management
import comfy.lora
import comfy.lora_convert

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

# 中文标签需要的字体候选（Windows 自带）
_FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/arial.ttf",
]

# 下拉框里代表「这一列不启用」的占位值
LORA_NONE = "无"
NONE_VALUES = {"", "无", "none", "None", "null", "跳过"}

MAX_LORA_COLS = 4


def _load_font(size):
    size = max(10, int(size))
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _parse_strengths(raw):
    """把 '0.0, 0.3,0.5' 解析成 [(float值, 原始文本), ...]，保持用户书写顺序。"""
    out = []
    for chunk in str(raw).replace("，", ",").replace("、", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            out.append((float(chunk), chunk))
        except ValueError:
            continue
    if not out:
        raise ValueError(f"无法解析强度列表: {raw!r}")
    return out


def _text_len(draw, text, font, fs):
    """测文字像素宽度。老版 Pillow 没有 textlength 就按字符数粗估。"""
    try:
        return float(draw.textlength(text, font=font))
    except Exception:
        return len(text) * fs * 0.62


def _full_name(path):
    """完整文件名（只去扩展名，不截断）。

    报告是给人看的，「nana_Krea2_v2_0…」这种省略号看不出是哪一版，
    所以报告一律用这个；宫格列标题空间紧，用 _short_name。
    """
    base = os.path.basename(str(path).replace("\\", "/"))
    low = base.lower()
    for ext in (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".sft"):
        if low.endswith(ext):
            return base[: -len(ext)]
    return base.rsplit(".", 1)[0] if "." in base else base


def _short_name(path, maxlen=16):
    """从 LoRA 路径里取一个适合当列标题的短名字。"""
    base = _full_name(path)
    if len(base) > maxlen:
        base = base[: maxlen - 1] + "…"
    return base


# ---------------------------------------------------------------------------
# InsightFace 引擎（懒加载 + 缓存）
# ---------------------------------------------------------------------------
class _FaceEngine:
    _instances = {}
    _errors = {}

    @classmethod
    def get(cls, device="cpu"):
        """返回 (FaceAnalysis 实例, 错误信息)。失败时实例为 None。"""
        if device in cls._instances:
            return cls._instances[device], None
        if device in cls._errors:
            # 之前失败过，别每次都重试拖慢执行
            return None, cls._errors[device]
        try:
            import onnxruntime as ort
            from insightface.app import FaceAnalysis

            providers = ["CPUExecutionProvider"]
            ctx_id = -1
            if device == "cuda":
                avail = ort.get_available_providers()
                if "CUDAExecutionProvider" in avail:
                    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
                    ctx_id = 0
                else:
                    print("[AQ LoRA 测试] 未检测到 CUDA 执行器，人脸识别回退到 CPU")

            app = FaceAnalysis(name="buffalo_l", providers=providers, allowed_modules=["detection", "recognition"])
            app.prepare(ctx_id=ctx_id, det_size=(640, 640))
            # RetinaFace 默认 0.5 太狠：暗调 / 大特写人像经常整张漏检。
            # 0.35 基本够用，个别侧脸再兜底到 0.2（见 _face_sim）。
            app.det_model.det_thresh = 0.35
            cls._instances[device] = app
            print(f"[AQ LoRA 测试] InsightFace 就绪（buffalo_l / {providers[0]}）")
            return app, None
        except Exception as e:
            cls._errors[device] = f"{type(e).__name__}: {e}"
            print(f"[AQ LoRA 测试] InsightFace 初始化失败，人脸评分降级跳过 -> {cls._errors[device]}")
            return None, cls._errors[device]


def _hwc3_to_bgr(arr):
    """(H,W,C) float[0,1] RGB(A) -> (H,W,3) uint8 BGR（InsightFace 要 BGR）。

    通道数不固定：千问系的 VAE 解出来是 RGBA 4 通道，灰度图是单通道，
    直接 [..., ::-1] 会得到 4 通道，InsightFace 只会静默检不到脸。
    这里统一收敛成 3 通道再翻转。
    """
    rgb = np.clip(np.asarray(arr, dtype=np.float32), 0.0, 1.0)
    while rgb.ndim > 3 and rgb.shape[0] == 1:
        rgb = rgb[0]
    if rgb.ndim == 2:
        rgb = rgb[..., None]
    c = rgb.shape[-1]
    if c == 1:
        rgb = np.repeat(rgb, 3, axis=-1)
    elif c == 2:
        rgb = np.concatenate([rgb, rgb[..., :1]], axis=-1)
    elif c > 3:
        rgb = rgb[..., :3]
    bgr = (rgb[..., ::-1] * 255.0).astype(np.uint8)
    return np.ascontiguousarray(bgr)


def _detect_faces(app, bgr, thresh=0.35):
    """多级人脸检测：原图 -> 降阈值 -> 补黑边再试。

    retinaface 在 640 输入下最大的 anchor 只覆盖约 128px 的脸。
    特写人像（脸占画面 60% 以上）会**一张都检不出来** —— 图里明明是端正大脸，
    现象就是角标全写「无脸」。给图补一圈黑边，把脸在画面里的相对尺寸压下去，
    同样的脸立刻能检出（实测 score 0.8~0.9），embedding 质量不受影响。

    返回 ``(faces, (dx, dy))``：补边命中时 dx/dy 是补边图的左上偏移，
    调用方要用它把 bbox 换算回原图坐标（本节点只按 bbox 裁脸，不做别的变换）。
    """
    h, w = bgr.shape[:2]

    for th in (thresh, 0.20):
        app.det_model.det_thresh = th
        faces = app.get(bgr)
        if faces:
            return faces, (0, 0)

    side = int(max(h, w) * 2.0) // 2 * 2
    canvas = np.zeros((side, side, 3), np.uint8)
    y0, x0 = (side - h) // 2, (side - w) // 2
    canvas[y0:y0 + h, x0:x0 + w] = bgr
    for th in (thresh, 0.20):
        app.det_model.det_thresh = th
        faces = app.get(canvas)
        if faces:
            return faces, (x0, y0)
    app.det_model.det_thresh = thresh   # 别把放宽的阈值留给下一次调用
    return [], (0, 0)


def _crop_face(bgr, bbox, pad=0.5, out_short=640):
    """把检测到的脸裁出来放大，返回放大后的 BGR；脸本来就够大则返回 None。

    半身 / 全身构图里脸可能只有 40~60px，直接拿原图的 embedding 区分度很差
    （同一个人的不同图能差出 0.1 以上，比 LoRA 之间的真实差异还大）。
    裁出来用 LANCZOS 放大到 640 再识别一次，特征明显更稳。
    """
    h, w = bgr.shape[:2]
    try:
        x0, y0, x1, y1 = [float(v) for v in bbox]
    except Exception:
        return None
    bw, bh = x1 - x0, y1 - y0
    if bw < 20 or bh < 20:
        return None
    if min(bw, bh) >= out_short * 0.55:
        return None                     # 脸够大，原图特征已经很好

    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    half = max(bw, bh) * (1.0 + pad) / 2.0
    ix0, ix1 = int(max(0, round(cx - half))), int(min(w, round(cx + half)))
    iy0, iy1 = int(max(0, round(cy - half))), int(min(h, round(cy + half)))
    if ix1 - ix0 < 24 or iy1 - iy0 < 24:
        return None

    crop = bgr[iy0:iy1, ix0:ix1]
    scale = out_short / float(max(1, min(crop.shape[0], crop.shape[1])))
    if scale <= 1.05:
        return None                     # 裁出来也没变大，没意义

    pil = Image.fromarray(np.ascontiguousarray(crop[..., ::-1]))
    pil = pil.resize((max(1, int(pil.width * scale)), max(1, int(pil.height * scale))),
                     Image.LANCZOS)
    return np.ascontiguousarray(np.asarray(pil)[..., ::-1])


def _pick_face(faces, min_px=16):
    """从检测结果里挑面积最大的脸；太小的视为无效。"""
    if not faces:
        return None
    best = None
    best_area = -1.0
    for f in faces:
        x0, y0, x1, y1 = f.bbox
        w, h = max(0.0, x1 - x0), max(0.0, y1 - y0)
        if min(w, h) < min_px:
            continue
        area = w * h
        if area > best_area:
            best, best_area = f, area
    return best


def _cos(a, b):
    a = np.asarray(a, dtype=np.float32).ravel()
    b = np.asarray(b, dtype=np.float32).ravel()
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-8 or nb < 1e-8:
        return None
    return float(np.dot(a, b) / (na * nb))


# ---------------------------------------------------------------------------
class AQLoraStrengthTest:
    """多 LoRA × 多强度矩阵扫描，出宫格图 + 人脸相似度 + 测评报告。"""

    @classmethod
    def INPUT_TYPES(cls):
        lora_list = folder_paths.get_filename_list("loras")
        lora_combo = [LORA_NONE] + lora_list
        return {
            "required": {
                "model": ("MODEL",),
                "clip": ("CLIP",),
                "vae": ("VAE",),
                "positive_text": ("STRING", {
                    "default": ("close-up portrait photo of a woman, head and shoulders, "
                                "detailed face, looking at camera, natural skin texture, "
                                "soft cinematic lighting, shallow depth of field, 85mm"),
                    "multiline": True, "dynamicPrompts": True,
                    "tooltip": "正面提示词。在打过 LoRA 的 clip 上编码，LoRA 的触发词效果会被计入。"
                               "建议用特写、正脸，脸占画面大一些，人脸相似度才测得准。",
                }),
                "negative_text": ("STRING", {
                    "default": "", "multiline": True, "dynamicPrompts": True,
                    "tooltip": "负面提示词。",
                }),
                "latent_image": ("LATENT",),

                "lora_1": (lora_combo, {"default": LORA_NONE, "tooltip": "第 1 列 LoRA"}),
                "strengths_1": ("STRING", {
                    "default": "0.0, 0.2, 0.4, 0.6, 0.8, 1.0",
                    "multiline": False,
                    "tooltip": "第 1 列的强度档位，逗号分隔。这一栏也是后面几列留空时的默认值。",
                }),
                "lora_2": (lora_combo, {"default": LORA_NONE, "tooltip": "第 2 列 LoRA，选「无」则不启用"}),
                "strengths_2": ("STRING", {
                    "default": "", "multiline": False,
                    "tooltip": "第 2 列强度档位。留空 = 沿用第 1 列的强度列表。",
                }),
                "lora_3": (lora_combo, {"default": LORA_NONE, "tooltip": "第 3 列 LoRA，选「无」则不启用"}),
                "strengths_3": ("STRING", {
                    "default": "", "multiline": False,
                    "tooltip": "第 3 列强度档位。留空 = 沿用第 1 列。",
                }),
                "lora_4": (lora_combo, {"default": LORA_NONE, "tooltip": "第 4 列 LoRA，选「无」则不启用"}),
                "strengths_4": ("STRING", {
                    "default": "", "multiline": False,
                    "tooltip": "第 4 列强度档位。留空 = 沿用第 1 列。",
                }),

                "seed": ("INT", {"default": 12345, "min": 0, "max": 0xFFFFFFFF, "step": 1}),
                "steps": ("INT", {"default": 8, "min": 1, "max": 200, "step": 1}),
                "cfg": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 30.0, "step": 0.05}),
                "sampler_name": (comfy.samplers.KSampler.SAMPLERS, {"default": "euler"}),
                "scheduler": (comfy.samplers.KSampler.SCHEDULERS, {"default": "simple"}),
                "denoise": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 1.0, "step": 0.01}),

                "face_threshold": ("FLOAT", {
                    "default": 0.40, "min": 0.0, "max": 1.0, "step": 0.01,
                    "tooltip": "人脸相似度及格线。ArcFace 经验：≥0.55 很像同一人，0.40~0.55 明显相似，"
                               "<0.30 基本不像。低于此值在图上标红。",
                }),
                "face_device": (["cpu", "cuda"], {
                    "default": "cpu",
                    "tooltip": "人脸识别跑在 CPU 还是显卡。CPU 慢一点但不占显存，建议 cpu。",
                }),
                "baseline_index": ("INT", {
                    "default": 0, "min": 0, "max": 64, "step": 1,
                    "tooltip": "每列用第几档作为「像素差异」基准（一般填 0，即无 LoRA 的原图）",
                }),
            },
            "optional": {
                "reference_image": ("IMAGE", {
                    "tooltip": "人脸参考图。接上才会算相似度。支持多张（batch），会取平均特征。",
                }),
            },
        }

    RETURN_TYPES = ("IMAGE", "IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("宫格图", "全部单图", "测评报告", "指标CSV")
    FUNCTION = "run"
    CATEGORY = "MyCustomNodes/Utils"
    DESCRIPTION = ("一次扫描多个 LoRA（每个一列）× 多档强度；接参考图可用 InsightFace 自动打人脸相似度分，"
                   "输出带列标题和相似度角标的矩阵宫格图 + 测评报告 + CSV。")

    # ------------------------------------------------------------------
    def run(self, model, clip, vae, positive_text, negative_text, latent_image,
            lora_1, strengths_1, lora_2, strengths_2, lora_3, strengths_3,
            lora_4, strengths_4, seed, steps, cfg, sampler_name, scheduler,
            denoise, face_threshold, face_device, baseline_index,
            reference_image=None):

        # ---------------- 1. 解析列配置 ----------------
        cols = []
        for idx, (lname, sraw) in enumerate(
                [(lora_1, strengths_1), (lora_2, strengths_2),
                 (lora_3, strengths_3), (lora_4, strengths_4)], 1):
            if str(lname).strip() in NONE_VALUES:
                continue
            raw = str(sraw).strip() or str(strengths_1)
            slist = _parse_strengths(raw)
            cols.append({
                "slot": idx,
                "name": lname,
                "full": _full_name(lname),
                "short": _short_name(lname),
                "strengths": slist,
                "patches": None,
            })

        if not cols:
            raise ValueError("至少要在 lora_1 ~ lora_4 里选一个 LoRA。")

        print(f"[AQ LoRA 测试] 共 {len(cols)} 列：" +
              " | ".join(f"{c['full']}={[s for s, _ in c['strengths']]}" for c in cols))

        # ---------------- 2. 统一规整 latent（Krea2 要 16 通道） ----------------
        latent = latent_image["samples"]
        latent = comfy.sample.fix_empty_latent_channels(
            model, latent,
            latent_image.get("downscale_ratio_spacial", None),
            latent_image.get("downscale_ratio_temporal", None))
        noise = comfy.sample.prepare_noise(latent, seed)

        # ---------------- 3. 参考图人脸特征 ----------------
        ref_emb = None
        ref_error = None
        ref_faces = 0
        face_ok = True
        if reference_image is not None:
            app, err = _FaceEngine.get(face_device)
            if app is None:
                face_ok = False
                ref_error = err
            else:
                embs = []
                arr_batch = reference_image
                n_ref = int(arr_batch.shape[0]) if hasattr(arr_batch, "shape") else 1
                for i in range(min(n_ref, 16)):
                    a = arr_batch[i].cpu().float().numpy() if hasattr(arr_batch, "cpu") else np.asarray(arr_batch[i])
                    a = np.clip(a, 0.0, 1.0)
                    if a.ndim == 3 and a.shape[-1] >= 3:
                        a = a[..., :3]
                    # 参考图也可能是大特写，同样要走补边兜底
                    rfaces, _off = _detect_faces(app, _hwc3_to_bgr(a))
                    f = _pick_face(rfaces)
                    if f is not None:
                        embs.append(np.asarray(f.normed_embedding, dtype=np.float32))
                        ref_faces += 1
                if embs:
                    m = np.mean(np.stack(embs, axis=0), axis=0)
                    n = np.linalg.norm(m)
                    ref_emb = m / n if n > 1e-8 else None
                if ref_emb is None:
                    ref_error = "参考图里没有检测到人脸"
                    print("[AQ LoRA 测试] " + ref_error)

            if ref_emb is not None:
                print(f"[AQ LoRA 测试] 参考图人脸特征就绪（{ref_faces} 张脸参与平均）")

        # ---------------- 4. 逐列逐档采样 ----------------
        img_cache = {}     # (lora 名, 强度) -> HWC3 数组；0 强度全局复用
        col_results = []   # [[{label, val, arr, sim, nface}, ...], ...]

        # 无 LoRA 的原始文本编码，整轮只算一次
        base_pos = self._encode(clip, positive_text)
        base_neg = self._encode(clip, negative_text)

        for ci, col in enumerate(cols):
            patches = self._load_patches(model, clip, col["name"])
            col["patches"] = patches

            te_affected = self._clip_affected(clip, patches, positive_text, base_pos)
            col["te_affected"] = te_affected
            print(f"[AQ LoRA 测试] {col['full']} 影响文本编码："
                  f"{'是（每档单独编码）' if te_affected else '否（整列复用一份编码）'}")

            col_res = []
            for si, (s_val, s_text) in enumerate(col["strengths"]):
                is_zero = abs(s_val) < 1e-9
                key = ("__zero__",) if is_zero else (col["name"], round(s_val, 6))

                if key in img_cache:
                    arr = img_cache[key]
                    reused = True
                else:
                    if is_zero or not te_affected:
                        pos, neg = base_pos, base_neg
                    else:
                        c_p = clip.clone()
                        c_p.add_patches(patches, s_val)
                        pos = self._encode(c_p, positive_text)
                        neg = self._encode(c_p, negative_text)

                    arr = self._sample_one(model, vae, patches, s_val, pos, neg,
                                           latent, noise, steps, cfg, sampler_name,
                                           scheduler, denoise, seed)
                    img_cache[key] = arr
                    reused = False

                sim, nface = (None, 0)
                if ref_emb is not None:
                    sim, nface = self._face_sim(arr, ref_emb, face_device)

                col_res.append({
                    "label": s_text, "val": s_val, "arr": arr,
                    "sim": sim, "nface": nface,
                })
                tag = "（复用同强度结果）" if reused else ""
                sim_s = "无参考图" if ref_emb is None else (
                    "未检出人脸" if sim is None else f"相似度 {sim:.4f}")
                print(f"[AQ LoRA 测试] 列 {ci+1}/{len(cols)} {col['full']} | "
                      f"强度 {s_text} | {sim_s}{tag}")

            col_results.append(col_res)

        # ---------------- 5. 指标 ----------------
        for col, col_res in zip(cols, col_results):
            base_i = max(0, min(int(baseline_index), len(col_res) - 1))
            base = col_res[base_i]["arr"]
            for i, r in enumerate(col_res):
                r["metrics"] = self._metrics(r["arr"], base, i == base_i, r["label"])

        # ---------------- 6. 输出 ----------------
        grid = self._make_grid(cols, col_results, face_threshold, ref_emb is not None)

        flat = [r["arr"] for col_res in col_results for r in col_res]
        all_imgs = torch.from_numpy(
            np.ascontiguousarray(np.stack(flat, axis=0), dtype=np.float32))

        report = self._make_report(
            cols, col_results, seed, steps, cfg, sampler_name, scheduler, denoise,
            ref_emb is not None, ref_faces, ref_error, face_threshold,
            int(baseline_index), face_ok)
        csv_text = self._make_csv(cols, col_results)

        return (grid, all_imgs, report, csv_text)

    # ------------------------------------------------------------------
    def _load_patches(self, model, clip, lora_name):
        """解析一个 LoRA 的 patch，返回 patches 字典（供多次 add_patches 复用）。"""
        lora_path = folder_paths.get_full_path_or_raise("loras", lora_name)
        lora_sd, _meta = comfy.utils.load_torch_file(
            lora_path, safe_load=True, return_metadata=True)

        key_map = comfy.lora.model_lora_keys_unet(model.model, {})
        try:
            key_map = comfy.lora.model_lora_keys_clip(clip.cond_stage_model, key_map)
        except Exception:
            pass

        lora_conv = comfy.lora_convert.convert_lora(lora_sd)
        patches = comfy.lora.load_lora(lora_conv, key_map)
        print(f"[AQ LoRA 测试] 解析 {lora_name} -> 命中 {len(patches)} 个 patch 键")
        return patches

    # ------------------------------------------------------------------
    def _clip_affected(self, clip, patches, text, base_cond):
        """这个 LoRA 到底有没有改动文本编码器？

        大多数人物 LoRA 只训了 UNet，对文本编码毫无影响。判断出来后，
        整列就只需要编码一次，能省掉大量「CLIP 与 UNet 争显存、来回换入换出」的开销
        （实测每档都重编码会让 20G 卡在 19G 占用下反复 stage 8.4G 的文本模型）。
        """
        try:
            c2 = clip.clone()
            c2.add_patches(patches, 1.0)
            test = self._encode(c2, text)
            return self._cond_maxdiff(base_cond, test) > 1e-7
        except Exception as e:
            print(f"[AQ LoRA 测试] TE 影响判断失败，按受影响处理：{type(e).__name__}: {e}")
            return True

    @staticmethod
    def _cond_maxdiff(c1, c2):
        try:
            t1 = c1[0][0]
            t2 = c2[0][0]
            return float((t1 - t2).abs().max())
        except Exception:
            return 1.0

    # ------------------------------------------------------------------
    def _sample_one(self, model, vae, patches, strength, pos, neg,
                    latent, noise, steps, cfg, sampler_name, scheduler,
                    denoise, seed):
        """按给定强度采样一张图，返回 (H,W,3) float32。

        pos / neg 由调用方给：文本编码是否随强度变化，取决于该 LoRA 有没有
        文本编码器部分，已在上层判断并缓存。
        """
        if abs(strength) < 1e-9:
            m_patched = model
        else:
            m_patched = model.clone()
            m_patched.add_patches(patches, strength)

        samples = comfy.sample.sample(
            m_patched, noise, steps, cfg, sampler_name, scheduler,
            pos, neg, latent, denoise=denoise, seed=seed, disable_pbar=True)

        img = vae.decode(samples)
        if len(img.shape) == 5:
            img = img.reshape(-1, img.shape[-3], img.shape[-2], img.shape[-1])
        arr = img.cpu().float().numpy()
        if arr.ndim == 4:
            arr = arr[0]
        return self._to_hwc3(arr)

    # ------------------------------------------------------------------
    def _face_sim(self, arr, ref_emb, device):
        """返回 (相似度 or None, 脸部数量)。"""
        app, _err = _FaceEngine.get(device)
        if app is None:
            return None, 0
        try:
            bgr = _hwc3_to_bgr(arr)
            faces, (dx, dy) = _detect_faces(app, bgr)
        except Exception as e:
            print(f"[AQ LoRA 测试] 人脸检测异常（跳过该格）：{type(e).__name__}: {e}")
            return None, 0
        n = len(faces)
        f = _pick_face(faces)
        if f is None:
            return None, n
        emb = f.normed_embedding

        # 半身图里脸小，直接吃原图特征区分度不够：裁脸放大后再识别一次
        patch = _crop_face(bgr, (f.bbox[0] - dx, f.bbox[1] - dy,
                                 f.bbox[2] - dx, f.bbox[3] - dy))
        if patch is not None:
            try:
                faces2, _ = _detect_faces(app, patch)
                f2 = _pick_face(faces2)
                if f2 is not None and float(f2.det_score) >= 0.45:
                    emb = f2.normed_embedding
            except Exception as e:
                print(f"[AQ LoRA 测试] 小脸精检失败（用原特征）：{type(e).__name__}: {e}")

        return _cos(emb, ref_emb), n

    # ------------------------------------------------------------------
    def _encode(self, clip, text):
        """用给定的 clip 编码文本，返回 CONDITIONING。

        encode_from_tokens_scheduled() 返回的已经是 CONDITIONING 本体
        （形如 [[tensor, meta], ...]），这里绝不能再包一层 tuple。
        """
        tokens = clip.tokenize(text)
        cond = clip.encode_from_tokens_scheduled(tokens)
        if isinstance(cond, tuple) and len(cond) == 1:
            cond = cond[0]
        return cond

    # ------------------------------------------------------------------
    @staticmethod
    def _to_hwc3(arr):
        """把任意形状的解码结果规整成 (H, W, 3) 的 float32，值域 [0,1]。"""
        a = np.asarray(arr, dtype=np.float32)
        while a.ndim > 3 and a.shape[0] == 1:
            a = a[0]
        if a.ndim == 2:
            a = a[..., None]
        c = a.shape[-1]
        if c == 1:
            a = np.repeat(a, 3, axis=-1)
        elif c == 2:
            a = np.concatenate([a, a[..., :1]], axis=-1)
        elif c > 3:
            a = a[..., :3]
        return np.clip(a, 0.0, 1.0)

    # ------------------------------------------------------------------
    def _metrics(self, img, base, is_base, label):
        """算一张图的客观指标。img/base 是 HWC float [0,1]。"""
        x = np.clip(img, 0.0, 1.0)
        lum = 0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2]

        brightness = float(lum.mean())
        contrast = float(lum.std())
        sat = float((x.max(axis=-1) - x.min(axis=-1)).mean())
        lap = (lum[:-2, 1:-1] + lum[2:, 1:-1] + lum[1:-1, :-2] + lum[1:-1, 2:]
               - 4 * lum[1:-1, 1:-1])
        sharpness = float(lap.var())

        if x.shape == base.shape:
            diff = np.abs(x - base)
            mad = float(diff.mean())
            pct = float((diff.max(axis=-1) > 0.08).mean())
        else:
            mad, pct = 0.0, 0.0

        return {
            "label": label,
            "brightness": brightness,
            "contrast": contrast,
            "saturation": sat,
            "sharpness": sharpness,
            "diff_mad": mad,
            "diff_pct": pct,
            "is_base": is_base,
        }

    # ------------------------------------------------------------------
    def _make_grid(self, cols, col_results, threshold, has_ref):
        """列 = LoRA，行 = 强度档。带列标题条 + 每格相似度角标。"""
        n_cols = len(cols)
        n_rows = max(len(r) for r in col_results)

        h = col_results[0][0]["arr"].shape[0]
        w = col_results[0][0]["arr"].shape[1]

        header_h = max(34, int(h * 0.075))
        label_h = max(28, int(h * 0.085))
        pad = 6

        gw = n_cols * w + (n_cols + 1) * pad
        gh = header_h + n_rows * (h + label_h) + (n_rows + 1) * pad

        canvas = Image.new("RGB", (gw, gh), (26, 26, 32))
        draw = ImageDraw.Draw(canvas)

        f_head = _load_font(header_h * 0.52)
        f_label = _load_font(label_h * 0.56)
        f_badge = _load_font(max(13, int(h * 0.042)))

        # ---- 列标题条 ----
        for c, col in enumerate(cols):
            x0 = pad + c * (w + pad)
            draw.rectangle([x0, pad, x0 + w, pad + header_h - 4], fill=(48, 52, 70))
            # 用完整文件名，别让标题出现省略号；放不下先缩字号，实在放不下才截断
            title = f"{c+1}. {col['full']}"
            fs = header_h * 0.52
            font = _load_font(fs)
            tw = _text_len(draw, title, font, fs)
            if tw > w - 16:
                fs = max(11.0, fs * (w - 16) / tw)
                font = _load_font(fs)
                tw = _text_len(draw, title, font, fs)
                guard = 0
                while tw > w - 16 and len(title) > 6 and guard < 40:
                    title = title[:-2] + "…"
                    tw = _text_len(draw, title, font, fs)
                    guard += 1
            draw.text((x0 + w // 2, pad + (header_h - 4) // 2), title,
                      fill=(240, 240, 246), font=font, anchor="mm")

        # ---- 格子 ----
        for c, col_res in enumerate(col_results):
            x0 = pad + c * (w + pad)
            for r in range(n_rows):
                y0 = pad + header_h + r * (h + label_h + pad)

                if r >= len(col_res):
                    # 该列档位比别的列少，留空位
                    draw.rectangle([x0, y0, x0 + w, y0 + h + label_h], fill=(34, 34, 40))
                    draw.text((x0 + w // 2, y0 + h // 2), "—",
                              fill=(90, 90, 100), font=f_head, anchor="mm")
                    continue

                cell = col_res[r]
                pil = Image.fromarray(
                    (self._to_hwc3(cell["arr"]) * 255).astype(np.uint8)).convert("RGBA")
                canvas.paste(pil.convert("RGB"), (x0, y0))

                # 相似度角标（左上角）
                if has_ref:
                    if cell["sim"] is None:
                        text, bg = "无脸", (110, 110, 118, 205)
                    else:
                        s = cell["sim"]
                        if s >= threshold:
                            bg = (26, 140, 74, 205)
                        elif s >= threshold - 0.12:
                            bg = (176, 132, 18, 205)
                        else:
                            bg = (168, 44, 44, 205)
                        text = f"{s:.3f}"
                        if cell["nface"] > 1:
                            text += f" ×{cell['nface']}"
                    bd = ImageDraw.Draw(pil, "RGBA")
                    tw, th, off_y = len(text) * 9, 16, 2
                    try:
                        bb = bd.textbbox((0, 0), text, font=f_badge)
                        tw, th, off_y = bb[2] - bb[0], bb[3] - bb[1], bb[1]
                    except Exception:
                        pass
                    # 注意：bd 画在单格 pil 上，坐标是格内相对坐标，不能用画布坐标
                    bx, by = 8, 8
                    bd.rounded_rectangle(
                        [bx, by, bx + tw + 14, by + th + 12], radius=6, fill=bg)
                    bd.text((bx + 7, by + 6 - off_y), text,
                            fill=(255, 255, 255, 255), font=f_badge)
                    canvas.paste(pil.convert("RGB"), (x0, y0))

                # 底部标签：强度 + 相似度
                ty = y0 + h
                draw.rectangle([x0, ty, x0 + w, ty + label_h], fill=(16, 16, 20))
                lab = f"强度 {cell['label']}"
                if has_ref and cell["sim"] is not None:
                    lab += f"   ·   {cell['sim']:.3f}"
                draw.text((x0 + w // 2, ty + label_h // 2), lab,
                          fill=(232, 232, 240), font=f_label, anchor="mm")

        return torch.from_numpy(
            (np.asarray(canvas).astype(np.float32) / 255.0)).unsqueeze(0)

    # ------------------------------------------------------------------
    def _column_summary(self, col, col_res, threshold):
        """单列结论：相似度峰位、拐点、细节峰位、建议区间。"""
        out = []
        valid = [(r["val"], r["sim"], r["label"]) for r in col_res if r["sim"] is not None]

        if valid:
            peak_val, peak_sim, peak_lab = max(valid, key=lambda t: t[1])
            out.append(f"· 相似度最高        : {peak_lab} → {peak_sim:.4f}"
                       + ("  ✓ 过及格线" if peak_sim >= threshold else "  ✗ 未过及格线"))

            # 拐点：达到峰值 95% 的最小强度，之后加码收益很小
            thr95 = peak_sim * 0.95
            knees = [v for v, s, _ in valid if s >= thr95]
            if knees:
                knee = min(knees)
                out.append(f"· 收益拐点(95%峰值): 强度约 {knee:g}，再往上加基本不再更像")

            if len(valid) >= 2:
                chain = " → ".join(f"{l}:{s:.3f}" for _, s, l in valid)
                out.append(f"· 相似度曲线        : {chain}")

                # 过饱和：峰值之后肉眼可见的回落
                after = [(v, s) for v, s, _ in valid if v > peak_val]
                if after:
                    drop = peak_sim - after[-1][1]
                    if drop > 0.02:
                        out.append(f"· ⚠ 过饱和          : 强度 {after[-1][0]:g} 处相似度回落 "
                                   f"{drop:.3f}，脸开始不像了")

            lo = [v for v, s, _ in valid if s >= thr95]
            if lo:
                a, b = min(lo), peak_val
                out.append(f"· 建议强度区间      : "
                           + (f"{a:g} 附近" if abs(a - b) < 1e-9 else f"{a:g} ~ {b:g}"))
        else:
            out.append("· 相似度            : 无数据（未接参考图 / 全部未检出人脸 / 人脸模块不可用）")

        non_base = [r for r in col_res if not r["metrics"]["is_base"]]
        if non_base:
            sharp = max(non_base, key=lambda r: r["metrics"]["sharpness"])
            diff = max(non_base, key=lambda r: r["metrics"]["diff_pct"])
            out.append(f"· 细节最锐          : {sharp['label']}（锐度 {sharp['metrics']['sharpness']:.5f}）")
            out.append(f"· 变化最大          : {diff['label']}（{diff['metrics']['diff_pct']*100:.1f}% 像素明显改变）")
            dead = [r["label"] for r in non_base if r["metrics"]["diff_pct"] < 0.005]
            if dead:
                out.append(f"· 几乎无效果        : {', '.join(dead)}（该档 LoRA 等于没开）")
        return out

    # ------------------------------------------------------------------
    def _make_report(self, cols, col_results, seed, steps, cfg, sampler_name,
                     scheduler, denoise, has_ref, ref_faces, ref_error,
                     threshold, base_i, face_ok):
        L = []
        L.append("=" * 88)
        L.append("LoRA 多列强度对比测评报告")
        L.append("=" * 88)
        L.append("LoRA 列   :")
        for i, (c, cr) in enumerate(zip(cols, col_results), 1):
            L.append(f"  [{i}] {c['full']}")
            L.append(f"      强度档: {', '.join(r['label'] for r in cr)}")
        L.append(f"采样参数  : seed={seed}  steps={steps}  cfg={cfg}  "
                 f"{sampler_name}/{scheduler}  denoise={denoise}")
        L.append(f"像素基准  : 每列第 {base_i+1} 档")
        if has_ref:
            L.append(f"参考人脸  : 已提供（{ref_faces} 张脸参与平均特征）  及格线 {threshold:.2f}")
        elif not face_ok:
            L.append(f"参考人脸  : 未启用 —— 人脸模块不可用（{ref_error}）")
        elif ref_error:
            L.append(f"参考人脸  : 未启用 —— {ref_error}")
        else:
            L.append("参考人脸  : 未接参考图，跳过相似度评分")
        L.append("")

        # ---- 相似度矩阵 ----
        if has_ref and any(r["sim"] is not None for cr in col_results for r in cr):
            L.append("-" * 88)
            L.append("【人脸相似度矩阵】行 = 强度档，列 = LoRA（越接近 1 越像参考图）")
            L.append("-" * 88)
            n_rows = max(len(cr) for cr in col_results)
            # 列名可能很长（nana_Krea2_v2_000007500），直接当表头会把表格挤歪，
            # 所以表头只放编号，编号对应的完整文件名列在表格上方
            col_w = 12
            for i, c in enumerate(cols, 1):
                L.append(f"  [{i}] {c['full']}")
            L.append("")
            head = "强度".ljust(10) + "".join(
                f"[{i+1}]".rjust(col_w) for i in range(len(cols)))
            L.append(head)
            for r in range(n_rows):
                row = (col_results[0][r]["label"] if r < len(col_results[0]) else "—").ljust(10)
                for cr in col_results:
                    if r < len(cr) and cr[r]["sim"] is not None:
                        cell = f"{cr[r]['sim']:.4f}"
                        if cr[r]["nface"] > 1:
                            cell += f"({cr[r]['nface']}脸)"
                        row += cell.rjust(col_w)
                    elif r < len(cr):
                        row += ("无脸" if has_ref else "-").rjust(col_w)
                    else:
                        row += "-".rjust(col_w)
                L.append(row)
            L.append("")

        # ---- 每列结论 ----
        for i, (c, cr) in enumerate(zip(cols, col_results)):
            L.append("-" * 88)
            L.append(f"【列 {i+1}】{c['full']}")
            L.append(f"    文件: {c['name']}")
            L.append("-" * 88)
            for line in self._column_summary(c, cr, threshold):
                L.append("  " + line)
            L.append("")

        # ---- 横向对比 ----
        if len(cols) >= 2:
            L.append("-" * 88)
            L.append("【横向对比】")
            L.append("-" * 88)
            stats = []
            for c, cr in zip(cols, col_results):
                sims = [r["sim"] for r in cr if r["sim"] is not None]
                stats.append({
                    "name": c["full"],
                    "avg": (sum(sims) / len(sims)) if sims else None,
                    "peak": max(sims) if sims else None,
                })
            sim_stats = [s for s in stats if s["peak"] is not None]
            if sim_stats:
                best_peak = max(sim_stats, key=lambda s: s["peak"])
                best_avg = max(sim_stats, key=lambda s: s["avg"])
                L.append(f"  · 峰值相似度最高    : {best_peak['name']}（{best_peak['peak']:.4f}）")
                L.append(f"  · 全程平均最像      : {best_avg['name']}（{best_avg['avg']:.4f}）")
                gap = best_peak["peak"] - sorted(s["peak"] for s in sim_stats)[-2]
                if gap < 0.02:
                    L.append(f"  · 两列差距很小（{gap:.4f}），实际观感可能难分高下，建议看宫格图定夺")
            else:
                L.append("  · 无相似度数据，只能比像素指标")
            L.append("")
            L.append("")
            L.append("  说明：同一 seed / 同一提示词下，不同 LoRA 的构图理应接近，")
            L.append("        差异主要来自 LoRA 本身对脸部特征的影响，横向可比。")

        L.append("")
        L.append("指标说明：相似度 = ArcFace(buffalo_l) cosine，同人经验参考 ≥0.55 很像、"
                 "0.40~0.55 明显相似、<0.30 基本不像；")
        L.append("          锐度 = 拉普拉斯方差，越大越锐；变化 = 与同列基准档差异超阈值的像素占比。")
        L.append("          客观分数只描述「像不像 / 变没变」，好不好看、崩没崩仍需肉眼看宫格图。")
        return "\n".join(L)

    # ------------------------------------------------------------------
    def _make_csv(self, cols, col_results):
        buf = io.StringIO()
        buf.write("\ufeff")  # BOM：Excel 直接双击打开才不会中文乱码
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["列", "LoRA", "简短名", "强度", "人脸相似度", "检出脸数",
                    "亮度", "对比度", "饱和度", "锐度", "与基准平均差", "变化像素占比"])
        for i, (c, cr) in enumerate(zip(cols, col_results), 1):
            for r in cr:
                m = r["metrics"]
                w.writerow([
                    i, c["name"], c["short"], r["label"],
                    "" if r["sim"] is None else f"{r['sim']:.4f}",
                    r["nface"],
                    f"{m['brightness']:.4f}", f"{m['contrast']:.4f}",
                    f"{m['saturation']:.4f}", f"{m['sharpness']:.5f}",
                    f"{m['diff_mad']:.5f}", f"{m['diff_pct']:.4f}",
                ])
        return buf.getvalue()


NODE_CLASS_MAPPINGS = {
    "AQLoraStrengthTest": AQLoraStrengthTest,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "AQLoraStrengthTest": "AQ LoRA 多列强度对比 + 人脸相似度",
}
