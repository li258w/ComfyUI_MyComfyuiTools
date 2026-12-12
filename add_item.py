#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
add_item.py — 从一张穿搭图收录进 JSON 库（clothing.json 为主）

设计依据：clothing_rules.md（30 标签封闭、首位必物品类、LF 换行、文本级追加、4 字段）

用法（用 ComfyUI 自带的 python_embeded 跑，它有 ultralytics）：
    set PY=D:\AI\ComfyUI_windows\V0.7.0\python_embeded\python.exe

    # 1) 试跑：只裁图 + 打印 JSON 片段，不写库（默认）
    %PY% add_item.py 图片.jpg

    # 2) 调本地模型写文案（需 llama-server 在 8080 跑着，且带视觉）
    %PY% add_item.py 图片.jpg --llm

    # 3) 确认无误后写入
    %PY% add_item.py 图片.jpg --llm --write

    # 4) 单品模式：列出检测到的单品供选择
    %PY% add_item.py 图片.jpg --item

    # 5) 手动指定 key / 跳过检测用整图
    %PY% add_item.py 图片.jpg --slug "black leather jacket, slim fit" --whole

说明：
  - 默认 dry-run，必须显式 --write 才动库；写入前自动备份 .bak
  - 文本级追加（不用 json.dump），保持 LF 与 2/4 空格缩进
  - 分类只能从 30 个标签里选，首位必须是物品类，否则拒绝写入
"""

import argparse
import base64
import io
import json
import pathlib
import re
import shutil
import sys
import time
import urllib.request
from datetime import datetime

# ---------------- 配置 ----------------
ROOT = pathlib.Path(r"D:\AI\ComfyUI_windows\V0.7.0\ComfyUI\custom_nodes\ComfyUI_MyComfyuiTools")
THUMB_DIR = ROOT / "thumbs" / "outfits"
JSON_CLOTHING = ROOT / "json" / "clothing.json"
JSON_SHOES = ROOT / "json" / "shoes.json"
JSON_HAIR = ROOT / "json" / "hairstyles.json"
JSON_ACC = ROOT / "json" / "accessories.json"

COMFY_ROOT = ROOT.parent.parent  # ...\ComfyUI
DET_MODEL = COMFY_ROOT / "models" / "ultralytics" / "segm" / "person_yolov8m-seg.pt"
EXT = {".jpg", ".jpeg", ".png", ".webp"}      # 批量命令用的图片后缀
PENDING = ROOT / "_tmp_add_item" / "pending.json"   # 预览结果，供 commit 直接写入
OUT = ROOT / "_tmp_add_item"                   # 预览/审计输出目录
LLM_URL = "http://127.0.0.1:8080/v1/chat/completions"
LLM_KEY = "sk88888"

THUMB_W, THUMB_H = 360, 540          # 现有缩略图规格 2:3
THUMB_BG = (240, 233, 227)            # 留白底色

# ---- 30 个标签（clothing_rules.md 五、标签全集，固定不可增删）----
TAGS_ITEM = ["全身组合", "上装", "套装（有鞋）", "连衣裙", "泳装", "下装", "内衣"]
TAGS_STYLE = ["街头风", "优雅风格", "休闲风格", "秋冬", "运动风", "复古风格", "户外",
              "民族传统", "正式场合", "学院风", "甜美风", "哥特风格", "cosplay",
              "居家休闲", "职业装", "朋克风", "海滩度假"]
TAGS_MAT = ["牛仔材质", "丝绸材质", "皮革材质", "雪纺材质", "绸缎材质", "丝绒材质"]
ALL_TAGS = TAGS_ITEM + TAGS_STYLE + TAGS_MAT

DESC_MIN, DESC_MAX = 15, 45            # 描述 15~45 字（放宽：容许写全单品细节）
PROMPT_MIN, PROMPT_MAX = 30, 110       # 提示词 30~110 字（放宽：有穿法的可详写）


# ---------------- 工具 ----------------
def log(msg=""):
    print(msg, flush=True)


def die(msg, code=1):
    print(f"\n[错误] {msg}", file=sys.stderr, flush=True)
    sys.exit(code)


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def next_thumb_index():
    """扫现有缩略图三/四位编号，返回下一个。"""
    mx = 0
    if THUMB_DIR.is_dir():
        for p in THUMB_DIR.iterdir():
            m = re.match(r"^(\d{3,4})_", p.name)
            if m:
                mx = max(mx, int(m.group(1)))
    return mx + 1


def slugify(key, limit=88):
    """key -> 文件名 slug：小写、非字母数字转下划线；超长时在词边界截断（不切断单词）。

    现有库最长文件名 93 字符（含 .jpg），所以上限取 88 留出编号与后缀空间。
    """
    s = re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")
    if len(s) > limit:
        cut = s[:limit]
        s = cut.rsplit("_", 1)[0] if "_" in cut else cut
    return s


def _parse_pick(spec, total):
    """解析 --pick："all" / "1,3,5" / "2-6" -> [1,3,5]（1 起，越界报错）。"""
    spec = (spec or "").strip().lower()
    if spec in ("all", "*"):
        return list(range(1, total + 1))
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    bad = [n for n in out if not (1 <= n <= total)]
    if bad:
        die(f"--pick 里的编号越界：{bad}（共 {total} 个）")
    return out


# ---------------- 检测 ----------------
def llm_guess_grid(img_path, n_person):
    """脚本推断不出布局时，让模型看一眼回答行列（单点判断，不参与后续流程）。

    返回 (rows, cols) 或 None。模型只回一个 "RxC"，不进入多步循环。
    """
    from PIL import Image

    im = Image.open(img_path).convert("RGB")
    im.thumbnail((768, 768))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    b64 = base64.b64encode(buf.getvalue()).decode()

    ask = (
        f"这是一张服装穿搭图集，画面里大约有 {n_person} 个人物/格子。\n"
        "请只看排版，回答这张图是几行几列。\n"
        "只输出形如 2x4 或 3x3 的结果，不要任何解释、不要标点、不要换行。"
    )
    body = {
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": ask},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
        ]}],
        "max_tokens": 300,          # 思考型模型需要余量，否则 content 还没开始就被截断
        "temperature": 0.0,
    }
    req = urllib.request.Request(
        LLM_URL, json.dumps(body).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {LLM_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.load(r)
        msg = d["choices"][0]["message"]
        raw = ((msg.get("content") or "") + "\n" + (msg.get("reasoning_content") or "")).strip()
    except Exception as e:
        log(f"  [提示] 问模型布局失败（跳过）：{e}")
        return None

    m = re.search(r"(\d+)\s*[x×*]\s*(\d+)", raw)
    if not m:
        log(f"  [提示] 模型没给出 RxC（原文：{raw[:60]!r}）")
        return None
    rr, cc = int(m.group(1)), int(m.group(2))
    total = rr * cc
    # 合理性校验：格子数应与检测数相当（允许漏检 1~2 个），且不超过 12x12
    if rr < 1 or cc < 1 or rr > 12 or cc > 12:
        log(f"  [提示] 模型给的 {rr}x{cc} 超出合理范围，弃用")
        return None
    if total < n_person * 0.6 or total > max(n_person * 2.0, n_person + 4):
        log(f"  [提示] 模型给的 {rr}x{cc}={total} 与检测数 {n_person} 差距过大，弃用")
        return None
    log(f"  模型判定：{rr}行×{cc}列")
    return rr, cc


def infer_grid(boxes, img_w, img_h):
    """从检测框推断图集是几行几列。规整网格返回 (rows, cols)，否则 None。"""
    if len(boxes) < 4:
        return None
    cxs = sorted((b[0] + b[2]) / 2 for b in boxes)
    cys = sorted((b[1] + b[3]) / 2 for b in boxes)
    avg_w = sum(b[2] - b[0] for b in boxes) / len(boxes)
    avg_h = sum(b[3] - b[1] for b in boxes) / len(boxes)

    def n_clusters(vals, tol):
        groups = 1
        for a, b in zip(vals, vals[1:]):
            if b - a > tol:
                groups += 1
        return groups

    cols = n_clusters(cxs, avg_w * 0.6)
    rows = n_clusters(cys, avg_h * 0.6)
    if rows * cols == len(boxes) and rows * cols >= 4:
        return rows, cols
    return None


def grid_cells(img_w, img_h, rows, cols, margin=0.0):
    """把整图按 rows×cols 等分，返回每格的 bbox（含可选外边距内缩）。"""
    cw, ch = img_w / cols, img_h / rows
    cells = []
    for r in range(rows):
        for c in range(cols):
            x1, y1 = c * cw, r * ch
            cells.append((x1, y1, x1 + cw, y1 + ch))
    return cells


def cell_has_person(cell, persons):
    """格子中心 1/3 区域内是否落有人物框中心——用来剔除空白格。"""
    for p in persons:
        px, py = (p[0] + p[2]) / 2, (p[1] + p[3]) / 2
        if cell[0] <= px <= cell[2] and cell[1] <= py <= cell[3]:
            return True
    return False


def _order_by_position(boxes):
    """把一堆 bbox 按“先分行、行内从左到右”排好（适配 2×4、3×3、5×6 这类图集）。"""
    if not boxes:
        return []
    items = sorted(boxes, key=lambda b: (b[1] + b[3]) / 2)

    rows = []  # [{'cy': float, 'boxes': [bbox,...]}]
    for b in items:
        cy = (b[1] + b[3]) / 2
        bh = b[3] - b[1]
        for row in rows:
            if abs(cy - row["cy"]) < bh * 0.5:      # 高度一半以内算同一行
                row["boxes"].append(b)
                row["cy"] = sum((x[1] + x[3]) / 2 for x in row["boxes"]) / len(row["boxes"])
                break
        else:
            rows.append({"cy": cy, "boxes": [b]})

    rows.sort(key=lambda r: r["cy"])
    out = []
    for r in rows:
        r["boxes"].sort(key=lambda b: b[0])
        out.extend(r["boxes"])
    return out


_YOLO_CACHE = {}


def _yolo(path_str):
    """缓存 YOLO 实例（批量处理时只加载一次，省 5 秒/张）。"""
    from ultralytics import YOLO
    if path_str not in _YOLO_CACHE:
        _YOLO_CACHE[path_str] = YOLO(path_str)
    return _YOLO_CACHE[path_str]


def detect_persons(img_path, conf=0.25):
    """返回全部人物 bbox，按阅读顺序（先上后下、同行左→右）排列。数量不限。"""
    try:
        from ultralytics import YOLO
    except ImportError:
        log("[提示] 没装 ultralytics，跳过检测，用整图")
        return []
    if not DET_MODEL.is_file():
        log(f"[提示] 检测模型不存在：{DET_MODEL}，用整图")
        return []

    model = _yolo(str(DET_MODEL))
    r = model(str(img_path), conf=conf, verbose=False)[0]
    if r.boxes is None or len(r.boxes) == 0:
        return []

    boxes = []
    for b in r.boxes:
        cls = int(b.cls[0]) if b.cls is not None else 0
        if cls != 0:                      # COCO: person = 0
            continue
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
        if (x2 - x1) < 12 or (y2 - y1) < 12:   # 太小的框多半是误检
            continue
        boxes.append((x1, y1, x2, y2))
    return _order_by_position(boxes)


def detect_items(img_path):
    """用 deepfashion2 检测服装单品，返回 [(label, bbox, conf)]。"""
    try:
        from ultralytics import YOLO
    except ImportError:
        return []
    p = COMFY_ROOT / "models" / "mmdets" / "bbox" / "deepfashion2_yolov8s-seg.pt"
    if not p.is_file():
        return []
    model = _yolo(str(p))
    r = model(str(img_path), verbose=False)[0]
    out = []
    if r.boxes is None:
        return out
    names = r.names or {}
    for b in r.boxes:
        cls = int(b.cls[0])
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
        out.append((names.get(cls, str(cls)), (x1, y1, x2, y2), float(b.conf[0])))
    out.sort(key=lambda t: -(t[1][2] - t[1][0]) * (t[1][3] - t[1][1]))
    return out


# ---------------- 裁图 ----------------
def fit_thumb(im):
    """等比缩放完整放进 360×540 画布，居中，四周补背景——不裁掉任何内容，也不会串格。"""
    from PIL import Image

    im = im.convert("RGB").copy()
    im.thumbnail((THUMB_W, THUMB_H), Image.LANCZOS)
    canvas = Image.new("RGB", (THUMB_W, THUMB_H), THUMB_BG)
    canvas.paste(im, ((THUMB_W - im.width) // 2, (THUMB_H - im.height) // 2))
    return canvas


def open_rgb(path):
    """打开图片并转 RGB；透明背景垫 THUMB_BG 而不是变黑（否则哈希、缩略图全错）。"""
    from PIL import Image

    im = Image.open(path)
    has_alpha = (im.mode in ("RGBA", "LA")) or (im.mode == "P" and "transparency" in im.info)
    if has_alpha:
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, THUMB_BG)
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def crop_2x3(img_path, bbox, pad=0.10, mode="crop"):
    """从原图裁出 bbox 区域并做缩略图。

    mode="crop"：单人照用。按 2:3 扩框后裁切缩放（会向外扩，可能带入周边背景）
    mode="fit" ：图集格用。严格按格子边界裁，等比缩放完整放进画布，【绝不左右扩】
                 ——规则要求防左右串格，扩宽会把隔壁模特带进来
    """
    from PIL import Image

    im = open_rgb(img_path)
    W, H = im.size
    if bbox:
        x1, y1, x2, y2 = bbox
    else:
        x1, y1, x2, y2 = 0, 0, W, H

    if mode == "fit":
        # 格子严格裁，不外扩
        sx1, sy1 = max(0, int(round(x1))), max(0, int(round(y1)))
        sx2, sy2 = min(W, int(round(x2))), min(H, int(round(y2)))
        if sx2 <= sx1 or sy2 <= sy1:
            die(f"裁剪区域无效：{bbox}")
        return fit_thumb(im.crop((sx1, sy1, sx2, sy2)))

    bw, bh = x2 - x1, y2 - y1
    x1 -= bw * pad
    x2 += bw * pad
    y1 -= bh * pad
    y2 += bh * pad
    bw, bh = x2 - x1, y2 - y1

    # 调整到 2:3（宽:高 = 360:540）
    # 纵向扩边时向上偏置 70%：头顶比脚底重要，避免切掉头发
    target = THUMB_W / THUMB_H
    if bw / bh < target:
        nw = bh * target
        cx = (x1 + x2) / 2
        x1, x2 = cx - nw / 2, cx + nw / 2
    else:
        nh = bw / target
        extra = nh - bh
        y1 -= extra * 0.70
        y2 += extra * 0.30

    # 先钳制到图内，再用背景补齐（避免超出边界后 resize 变形）
    cw, ch = x2 - x1, y2 - y1
    canvas = Image.new("RGB", (int(round(cw)), int(round(ch))), THUMB_BG)
    sx1, sy1 = max(0, int(round(x1))), max(0, int(round(y1)))
    sx2, sy2 = min(W, int(round(x2))), min(H, int(round(y2)))
    if sx2 > sx1 and sy2 > sy1:
        patch = im.crop((sx1, sy1, sx2, sy2))
        canvas.paste(patch, (sx1 - int(round(x1)), sy1 - int(round(y1))))
    return canvas.resize((THUMB_W, THUMB_H), Image.LANCZOS)


# ---------------- 整套查重（感知哈希） ----------------
HASH_CACHE = ROOT / "json" / "_thumbhash.json"


def _dhash(img, size=8):
    """dhash：缩到 (size+1)×size 灰度，比较相邻像素得 64 位指纹。"""
    from PIL import Image
    im = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    px = list(im.getdata())
    bits = 0
    for r in range(size):
        for c in range(size):
            bits = (bits << 1) | (1 if px[r * (size + 1) + c] > px[r * (size + 1) + c + 1] else 0)
    return bits


def _phash(img, hash_size=8, img_size=32):
    """DCT 感知哈希：对缩放、轻微裁剪、背景差异比 dhash 鲁棒得多。"""
    import numpy as np
    from PIL import Image

    im = img.convert("L").resize((img_size, img_size), Image.LANCZOS)
    a = np.asarray(im, dtype=np.float64)
    n = img_size
    k = np.arange(n).reshape(-1, 1)
    i = np.arange(n)
    M = np.cos(np.pi * (2 * i + 1) * k / (2 * n)) * np.sqrt(2.0 / n)
    M[0, :] *= 1 / np.sqrt(2)
    d = M @ a @ M.T
    low = d[:hash_size, :hash_size]
    med = np.median(low[1:].flatten()) if low.size > 1 else np.median(low)
    v = 0
    for b in (low > med).flatten():
        v = (v << 1) | int(b)
    return v


def load_thumb_hashes(refresh=False):
    """加载/构建缩略图指纹缓存（文件名 -> 64 位整数）。增量更新，新图才计算。"""
    cache = {}
    if HASH_CACHE.is_file() and not refresh:
        try:
            cache = json.loads(HASH_CACHE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    changed = False
    if THUMB_DIR.is_dir():
        for f in THUMB_DIR.iterdir():
            if not f.is_file() or f.suffix.lower() not in (".jpg", ".png", ".jpeg", ".webp"):
                continue
            ent = cache.get(f.name)
            if isinstance(ent, dict) and "p" in ent:
                continue
            try:
                from PIL import Image
                with Image.open(f) as im:
                    cache[f.name] = {"d": _dhash(im), "p": _phash(im)}
                changed = True
            except Exception:
                continue
    if changed or refresh:
        HASH_CACHE.write_text(json.dumps(cache), encoding="utf-8")
    return cache


def find_whole_dups(im, key="", limit=3, max_dist=20, key_sim=0.45):
    """整套查重：感知哈希 + key 字面相似，双重判定。

    同一套衣服换裁剪/换构图，dhash 距离可能到 15-20，光靠哈希会漏；
    所以距离 <=8 直接判重，8~20 之间还要求 key 相似度 >= key_sim 才算。
    """
    h = _dhash(im)
    cache = load_thumb_hashes()
    lib = json.loads(JSON_CLOTHING.read_text(encoding="utf-8"))
    by_thumb = {v.get("缩略图"): (k, v.get("描述", "")) for k, v in lib.items() if v.get("缩略图")}
    kg = _grams(key) if key else set()

    out = []
    for fname, hv in cache.items():
        dist = bin(h ^ hv).count("1")
        if dist > max_dist:
            continue
        k2, desc = by_thumb.get(fname, ("", ""))
        sim = 0.0
        if kg and k2:
            g2 = _grams(k2)
            sim = len(kg & g2) / max(1, len(kg | g2))
        # 有 key → 双重判定；没 key（--dup 快速模式）→ 只认更严的图像距离
        if dist <= 8 or (kg and sim >= key_sim) or (not kg and dist <= 12):
            out.append({"dist": dist, "sim": sim, "thumb": fname,
                        "key": k2 or "（未入库）", "描述": desc})
    out.sort(key=lambda x: (x["dist"], -x["sim"]))
    return out[:limit]


def find_similar_any(im, max_dist=20, limit=3):
    """只按感知哈希取候选（不做任何文本筛选），供模型做二次确认。"""
    hd, hp = _dhash(im), _phash(im)
    cache = load_thumb_hashes()
    lib = json.loads(JSON_CLOTHING.read_text(encoding="utf-8"))
    by_thumb = {v.get("缩略图"): (k, v.get("描述", "")) for k, v in lib.items() if v.get("缩略图")}
    scored = []
    for fname, hv in cache.items():
        if isinstance(hv, dict):
            dd = bin(hd ^ hv.get("d", 0)).count("1")
            dp = bin(hp ^ hv.get("p", 0)).count("1")
        else:
            dd, dp = bin(hd ^ hv).count("1"), 64
        dist = min(dd, dp)          # 任一哈希接近就算接近
        if dist <= max_dist:
            k, desc = by_thumb.get(fname, ("（未入库）", ""))
            scored.append({"dist": dist, "d": dd, "p": dp, "thumb": fname, "key": k, "描述": desc})
    scored.sort(key=lambda x: x["dist"])
    return scored[:limit]


def llm_same_outfit(im_a, im_b):
    """把两张缩略图并排给模型，问“是不是同一套衣服”。返回 True/False/None。"""
    from PIL import Image

    ia = im_a.convert("RGB").resize((300, 450))
    ib = im_b.convert("RGB").resize((300, 450))
    canvas = Image.new("RGB", (620, 450), (255, 255, 255))
    canvas.paste(ia, (0, 0))
    canvas.paste(ib, (320, 0))

    buf = io.BytesIO()
    canvas.save(buf, "JPEG", quality=88)
    b64 = base64.b64encode(buf.getvalue()).decode()

    ask = ("左图和右图是两个穿搭。判断它们是不是【同一套衣服】。\n"
           "只看服装本身：上衣、下装、鞋、帽/配饰的款式与颜色。\n"
           "以下都不算差异，不要因此判为不同：背景颜色、底色、模特姿势、画面大小、裁剪范围、清晰度。\n"
           "完全同一套 → 回答：是\n"
           "有任何一件衣服不同（款式或颜色） → 回答：否\n"
           "实在看不清 → 回答：不确定\n"
           "只回答上面三个词之一，不要解释。")
    body = {"messages": [{"role": "user", "content": [
        {"type": "text", "text": ask},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
    ]}], "max_tokens": 300, "temperature": 0.0}
    req = urllib.request.Request(
        LLM_URL, json.dumps(body).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {LLM_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.load(r)
        m = d["choices"][0]["message"]
        raw = ((m.get("content") or "") + " " + (m.get("reasoning_content") or "")).strip()
    except Exception as e:
        log(f"  [提示] 同套判断调用失败：{e}")
        return None

    tail = raw[-100:]
    if "不确定" in tail or "无法判断" in tail or re.search(r"unsure|uncertain", tail, re.I):
        return None
    has_yes = ("是" in tail) or re.search(r"\byes\b|same outfit|identical", tail, re.I)
    has_no = ("否" in tail) or re.search(r"\bno\b|different", tail, re.I)
    if has_yes and not has_no:
        return True
    if has_no and not has_yes:
        return False
    return None


def _split_key(key):
    """英文 key 按逗号拆成单品列表。"""
    return [x.strip().lower() for x in (key or "").split(",") if x.strip()]


def _item_sim(a, b):
    """Dice 系数：2|交集|/(|A|+|B|)。

    用 Jaccard 时，单品名一长（"black wool coat with grey fur trim"）
    分母被撑大，同款也会掉到 0.4 以下；Dice 对长度差更宽容。
    """
    ga, gb = _grams(a), _grams(b)
    if not ga or not gb:
        return 0.0
    return 2 * len(ga & gb) / (len(ga) + len(gb))


def _key_cover(ka, kb, th=0.5):
    """双向单品覆盖率：本次每个单品能否在库里找到同款，反之亦然，取较小值。"""
    ia, ib = _split_key(ka), _split_key(kb)
    if not ia or not ib:
        return 0.0
    f = sum(1 for x in ia if any(_item_sim(x, y) >= th for y in ib)) / len(ia)
    r = sum(1 for y in ib if any(_item_sim(x, y) >= th for x in ia)) / len(ib)
    return min(f, r)


def find_by_key(key, limit=5):
    """按 key 做语义检索：单品重合度高的排前面。这是主判据，哈希只是辅助。"""
    if not key:
        return []
    lib = json.loads(JSON_CLOTHING.read_text(encoding="utf-8"))
    by_thumb = {v.get("缩略图"): (k, v.get("描述", "")) for k, v in lib.items() if v.get("缩略图")}
    scored = []
    for k, v in lib.items():
        cov = _key_cover(key, k)
        if cov >= 0.4:
            t = v.get("缩略图") or ""
            scored.append({"cov": cov, "key": k, "thumb": t, "描述": v.get("描述", "")})
    scored.sort(key=lambda x: -x["cov"])
    return [x for x in scored if x["thumb"]][:limit]


def find_dup_vlm(im, max_dist=20, limit=3, quiet=False, with_suspects=False):
    """整套查重（模型终审）：哈希取候选 → 逐张问模型“同不同套”。

    返回确认重复的候选；with_suspects=True 时返回 (重复, 疑似列表)。
    """
    cands = find_similar_any(im, max_dist=max_dist, limit=limit)
    suspects = []
    if not cands:
        return (None, suspects) if with_suspects else None
    from PIL import Image
    for c in cands:
        p = THUMB_DIR / c["thumb"]
        if not p.is_file():
            continue
        # 距离极近（<=8）：同一张图/同套同构图，直接判重复
        # 9~12：高度疑似（同套不同裁切），也拦
        # 为什么不再信模型：它同一张图两次分别答"不确定"和"不同"，不可靠
        if c["dist"] <= 8:
            if not quiet:
                log(f"    比对 {c['thumb'][:44]} (距离{c['dist']}) → 确认重复")
            return (c, suspects) if with_suspects else c
        if c["dist"] <= 12:
            if not quiet:
                log(f"    比对 {c['thumb'][:44]} (距离{c['dist']}) → 疑似（图像高度接近）")
            suspects.append(c)
            continue
        try:
            with Image.open(p) as t:
                verdict = llm_same_outfit(im, t.convert("RGB"))
        except Exception:
            continue
        if not quiet:
            log(f"    比对 {c['thumb'][:44]} (距离{c['dist']}) → "
                + ("同一套" if verdict is True else "不同" if verdict is False else "不确定"))
        if verdict is True:
            return (c, suspects) if with_suspects else c
        if verdict is None:
            suspects.append(c)
    return (None, suspects) if with_suspects else None


# ---------------- 模型写文案 ----------------
LLM_SYS = """你是服装数据录入助手。看一张穿搭图，输出严格 JSON（不要 markdown 代码块）：
{"key": "英文小写短语, 逗号分隔", "描述": "中文短句", "提示词": "中文连贯文案", "分类": ["标签", "标签"]}

硬规则：
1. key：全小写英文，多个单品用 ", " 分隔；有鞋必须写出 sneakers/boots/heels/sandals 等鞋款。
2. 描述：15~45 字，只列单品（颜色+材质+工艺+版型），【禁止】风格词、场合词、氛围词、穿法。
3. 提示词：30~110 字，一段连贯中文文案，写清整体搭配 → 面料质感 → 配饰细节 → 氛围；
   有穿法的整套可以写详细（每个单品的穿法都可以展开），不要为了凑字数而啰嗦；
   必须如实写出图中看到的【穿法】（敞开、塞进裤腰、披在肩上、袖口挽起等）；
   若首位分类是「套装（有鞋）」或「全身组合」，提示词【必须】写出至少一处具体穿法
   （外套敞开/衬衫塞进裤腰/外套披在肩上/袖口挽起/袜子堆叠/裤腰拉低等），没写就是不合格；
   但**只能写看到的**：袖子穿在手臂上就不要写"披在肩上"，不要凭想象编造穿法；
   只描述衣服与穿法，【禁止】描述模特本人（身高体重三围、容貌、妆容、发型、肤色、气质）。
4. 分类：只能从下面 30 个标签里选 2~3 个，第一个必须是物品类，不得自创：
   物品类：全身组合 / 上装 / 套装（有鞋）/ 连衣裙 / 泳装 / 下装 / 内衣
   风格场景：街头风 / 优雅风格 / 休闲风格 / 秋冬 / 运动风 / 复古风格 / 户外 / 民族传统 / 正式场合 / 学院风 / 甜美风 / 哥特风格 / cosplay / 居家休闲 / 职业装 / 朋克风 / 海滩度假
   材质：牛仔材质 / 丝绸材质 / 皮革材质 / 雪纺材质 / 绸缎材质 / 丝绒材质
5. 判断首位标签：整套含鞋 → 套装（有鞋）；整套无鞋 → 全身组合；单件上衣 → 上装；
   单件下装 → 下装；连体长衣（长袍/和服/浴袍）→ 连衣裙；比基尼/泳衣 → 泳装；贴身内衣 → 内衣。
6. 另外输出 "items" 数组，把整套拆成单品（用于查重，不上架）。每个单品字段：
   {"类":"上装|下装|鞋|连衣裙|配饰", "形制":"百褶迷你裙", "材质":"皮革", "颜色":"黑色",
    "长度":"迷你|及膝|中长|长|超长|不适用", "版型":"百褶|A字|修身|宽松|直筒|喇叭|鱼尾|常规",
    "底型":"厚底|平底|高跟|粗跟|细跟|不适用"}
   长度：裙/连衣裙/短裤看裙长裤长（迷你/及膝/中长/长），靴看筒高（踝/中筒/及膝/过膝）；
   版型：上装下装写核心剪裁（百褶、A字、修身、宽松、直筒、喇叭…），没有就写"常规"；
   底型：仅鞋类填（厚底/平底/高跟/粗跟/细跟），其他写"不适用"。
   颜色单独放"颜色"字段——查重忽略颜色；材质不同可并存。
   单件为一套时 items 也照写。
7. 只输出 JSON，不要任何解释。"""


def llm_describe(img, extra=""):
    """img 可以是文件路径，也可以是已裁好的 PIL Image（图集模式下只喂那一格）。"""
    from PIL import Image

    if isinstance(img, (str, pathlib.Path)):
        im = open_rgb(img)
    else:
        im = img.convert("RGB")
    im = im.copy()
    im.thumbnail((1024, 1024))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    b64 = base64.b64encode(buf.getvalue()).decode()

    user_text = "请按要求给这张穿搭图生成 JSON 条目。" + (f"\n补充：{extra}" if extra else "")
    body = {
        "messages": [
            {"role": "system", "content": LLM_SYS},
            {"role": "user", "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
            ]},
        ],
        "max_tokens": 6000,          # 思考型模型常写 5k+ 思考，正文要留足空间
        "temperature": 0.6,
    }
    req = urllib.request.Request(
        LLM_URL, json.dumps(body).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {LLM_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.load(r)
    except Exception as e:
        die(f"调用本地模型失败（确认 llama-server 在 8080 跑着）：{e}")

    msg = d["choices"][0]["message"]
    content = (msg.get("content") or "").strip()
    reason = (msg.get("reasoning_content") or "").strip()
    # 思考型模型正文常为空、答案落在 reasoning 里；优先用 content，空了再退 reasoning
    txt = content if content else reason
    txt = re.sub(r"^```(?:json)?|```$", "", txt, flags=re.M).strip()

    # 取最后一个完整 JSON 对象（思考过程里可能试过几版，最后一版才是结论）
    cands = re.findall(r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", txt)
    for c in reversed(cands):
        try:
            obj = json.loads(c)
            if isinstance(obj, dict) and ("key" in obj or "描述" in obj):
                return obj
        except Exception:
            continue
    die(f"模型没输出可解析的 JSON（content {len(content)} 字 / reasoning {len(reason)} 字）"
        f"\n尾部：{(txt or reason)[-300:]}")


# ---------------- 校验 ----------------
# 穿法动作词：套装/全身组合的提示词里必须至少出现一个
WEAR_WORDS = [
    "敞开", "解开", "拉开", "松开", "不系扣", "扣上", "塞进", "塞入", "塞到", "半塞", "掖进",
    "扎进", "挽起", "挽到", "卷起", "堆叠", "堆在", "披在", "搭在", "挂在", "垂落", "垂在",
    "绕", "系结", "打结", "系在", "滑落", "半脱", "翻折", "翻出", "外露", "露出", "压至",
    "拉至", "提至", "束", "收紧", "散开", "套在", "叠穿", "内搭", "外穿",
]


def has_wear(prompt):
    return any(w in (prompt or "") for w in WEAR_WORDS)


def validate(entry, is_item=False):
    """返回 (ok, errors[], warnings[])。"""
    errs, warns = [], []
    key = (entry.get("key") or "").strip()
    desc = (entry.get("描述") or "").strip()
    prompt = (entry.get("提示词") or "").strip()
    cats = entry.get("分类") or []

    if not key:
        errs.append("key 为空")
    elif not re.fullmatch(r"[a-z0-9][a-z0-9 ,_\-']*", key):
        errs.append(f"key 含非法字符（必须全小写英文/数字/逗号）：{key}")

    if not isinstance(cats, list) or not cats:
        errs.append("分类 为空或不是数组")
    else:
        bad = [c for c in cats if c not in ALL_TAGS]
        if bad:
            errs.append(f"分类含未定义标签（30 标签封闭）：{bad}")
        if cats and cats[0] not in TAGS_ITEM:
            errs.append(f"首位标签必须是物品类 7 个之一，当前是「{cats[0]}」")
        if len(cats) > 4:
            warns.append(f"分类 {len(cats)} 个，建议 2~3 个")
        if len(set(cats)) != len(cats):
            errs.append(f"分类有重复：{cats}")

    if not desc:
        errs.append("描述 为空")
    elif not (DESC_MIN <= len(desc) <= DESC_MAX):
        warns.append(f"描述 {len(desc)} 字，规范 15~45")
    if re.search(r"(简约|奢华|氛围|风格|场合|红毯|准备健身)", desc):
        warns.append("描述里疑似有风格/氛围词，规范要求只写单品")

    if not prompt:
        errs.append("提示词 为空")
    else:
        if not (PROMPT_MIN <= len(prompt) <= PROMPT_MAX):
            warns.append(f"提示词 {len(prompt)} 字，规范 30~110")
        # 整套穿搭必须写穿法（规则 一·五-3 / 七-10）
        if cats and cats[0] in ("套装（有鞋）", "全身组合") and not has_wear(prompt):
            warns.append("整套穿搭的提示词必须写出穿法（敞开/塞进/披在/挽起/堆叠等），"
                         "当前没写出任何穿法动作")

    items = entry.get("items")
    if items is not None and not isinstance(items, list):
        warns.append("items 不是数组，已忽略")

    return (not errs), errs, warns


# ---------------- 单品查重 ----------------
ITEM_LIB = {
    "上装": ("clothing", ["上装"]),
    "下装": ("clothing", ["下装"]),
    "连衣裙": ("clothing", ["连衣裙"]),
    "鞋": ("shoes", None),
    "配饰": ("accessories", None),
}


# 品类锚点：候选必须与目标至少共享一个，否则不许进候选池
# （防"项链"比到"手镯"、"迷你裙"比到"及膝裙"这类跨品类误判）
CAT_ANCHORS = [
    "连衣裙", "裙", "裤", "牛仔裤", "短裤", "衬衫", "T恤", "t恤", "背心", "吊带",
    "卫衣", "毛衣", "针织", "开衫", "夹克", "外套", "大衣", "风衣", "羽绒", "马甲",
    "西装", "束身", "连体", "紧身衣", "泳衣", "比基尼",
    "靴", "高跟", "凉鞋", "拖鞋", "乐福", "帆布", "运动鞋", "板鞋",
    "袜", "项链", "吊坠", "choker", "手镯", "手链", "耳环", "耳饰", "戒指",
    "帽", "包", "腰带", "皮带", "手套", "围巾", "丝巾", "墨镜", "眼镜",
]


def _cat_hits(text):
    t = text or ""
    low = t.lower()
    return {a for a in CAT_ANCHORS if a.lower() in low}


# ---- 结构化特征：长度 / 版型 / 底型（用于精确比对，不靠模型语义）----
LEN_WORDS = {
    "迷你": ["迷你", "超短", "mini", "micro", "短款裙", "短裙"],
    "及膝": ["及膝", "膝上", "knee"],
    "中长": ["中长", "midi", "及小腿"],
    "踝": ["踝靴", "脚踝", "短靴", "ankle"],
    "长": ["过膝", "及踝", "长款", "长筒", "及地", "拖地", "maxi", "长靴", "长裤", "长裙", "thigh"],
}
FIT_WORDS = {
    "百褶": ["百褶", "褶裥", "pleated", "pleat"],
    "A字": ["a字", "a-line", "伞摆"],
    "修身": ["修身", "紧身", "包臀", "bodycon", "收腰", "slim"],
    "宽松": ["宽松", "oversized", "oversize", "廓形", "loose", "baggy"],
    "直筒": ["直筒", "straight"],
    "喇叭": ["喇叭", "微喇", "flare", "bootcut"],
    "鱼尾": ["鱼尾", "mermaid"],
}
SOLE_WORDS = {
    "厚底": ["厚底", "松糕", "platform", "chunky"],
    "平底": ["平底", "flat"],
    "高跟": ["高跟", "细跟", "stiletto", "heel"],
    "粗跟": ["粗跟", "block"],
    "系带": ["系带", "lace-up", "lace_up", "绑带"],
}


MAT_WORDS = {
    "皮革": ["皮革", "皮质", "皮", "leather", "漆皮", "麂皮"],
    "针织": ["针织", "罗纹", "毛衣", "knit"],
    "棉": ["棉", "cotton", "帆布"],
    "丝": ["丝绸", "真丝", "丝质", "silk", "缎面", "绸缎", "satin"],
    "雪纺": ["雪纺", "薄纱", "网纱", "tulle", "chiffon", "mesh"],
    "牛仔": ["牛仔", "denim", "jean"],
    "尼龙": ["尼龙", "nylon", "莱卡", "弹力"],
    "毛呢": ["毛呢", "羊毛", "wool", "羊绒"],
    "丝绒": ["丝绒", "velvet"],
    "蕾丝": ["蕾丝", "lace"],
}


def _pick_dim(text, table):
    t = (text or "").lower()
    return {k for k, words in table.items() if any(w.lower() in t for w in words)}


def signature(text):
    """把一段描述/形制文本抽成 (品类, 长度, 版型, 底型) 四组特征。"""
    return {
        "cat": _cat_hits(text),
        "len": _pick_dim(text, LEN_WORDS),
        "fit": _pick_dim(text, FIT_WORDS),
        "sole": _pick_dim(text, SOLE_WORDS),
        "mat": _pick_dim(text, MAT_WORDS),
    }


def same_shape(a, b):
    """字段级同形制判定。

    品类必须相交；长度/版型/底型：双方都有值就必须相交。
    一方有值、另一方抽不出来（库描述没写长度）时**不算确定重复**，只算相近，
    避免"过膝靴"被"踝靴"糊弄过去。
    """
    if not (a["cat"] & b["cat"]):
        return False
    # 材质不同 → 不算重复（规则：同形制分材质可并存）
    if a.get("mat") and b.get("mat") and not (a["mat"] & b["mat"]):
        return False
    for dim in ("len", "fit", "sole"):
        av, bv = a[dim], b[dim]
        if av and bv:
            if not (av & bv):
                return False
        elif av or bv:
            return False        # 一边有、一边没有 → 不敢判定为同形制
    return True


def _grams(text, n=2):
    text = re.sub(r"[^\u4e00-\u9fa5a-z0-9]", "", (text or "").lower())
    return {text[i:i + n] for i in range(max(0, len(text) - n + 1))}


def _load_lib(name):
    path = {"clothing": JSON_CLOTHING, "shoes": JSON_SHOES,
            "accessories": JSON_ACC, "hairstyles": JSON_HAIR}[name]
    return json.loads(path.read_text(encoding="utf-8"))


def find_candidates(item, topn=5):
    """用形制+材质的 2-gram 在对应库里捞候选（纯脚本，快）。"""
    kind = item.get("类", "")
    if kind not in ITEM_LIB:
        return []
    lib_name, kinds = ITEM_LIB[kind]
    lib = _load_lib(lib_name)

    target = f"{item.get('形制','')}{item.get('材质','')}"
    tg = _grams(target)
    if not tg:
        return []

    tcats = _cat_hits(target)
    # 目标特征：优先用模型给的字段，缺失再从形制文本补抽
    sig_t = signature(f"{item.get('形制','')}{item.get('材质','')}")
    if item.get("长度") and item["长度"] not in ("不适用", ""):
        sig_t["len"] = {item["长度"]}
    if item.get("版型") and item["版型"] not in ("不适用", ""):
        sig_t["fit"] = {item["版型"]}
    if item.get("底型") and item["底型"] not in ("不适用", ""):
        sig_t["sole"] = {item["底型"]}
    if item.get("材质"):
        sig_t["mat"] = _pick_dim(item["材质"], MAT_WORDS) or sig_t["mat"]

    dups, near = [], []
    for key, val in lib.items():
        if kinds:
            cats = val.get("分类") or [""]
            # 只看单件条目（首位就是上装/下装/连衣裙）；整套（全身组合/套装）不参与单品查重
            if not cats or cats[0] not in kinds:
                continue
        desc = (val.get("描述") or "") + " " + key
        if tcats and not (tcats & _cat_hits(desc)):
            continue
        sig_c = signature(desc)
        overlap = len(tg & _grams(desc)) / max(1, len(tg))
        if same_shape(sig_t, sig_c):
            dups.append((1.0, key, val.get("描述", "")))
        elif overlap >= 0.62:
            # 字段缺漏但字面高度相似（如"皮革夹克" vs "皮革机车夹克"）→ 仍算重复
            dups.append((overlap, key, val.get("描述", "")))
        elif overlap >= 0.3:
            near.append((overlap, key, val.get("描述", "")))

    dups.sort(reverse=True)
    near.sort(reverse=True)
    return dups[:topn], near[:topn]


def judge_duplicate(item, cands):
    """让模型判断候选里有没有同形制（颜色忽略）。返回 (是否已存在, 命中的候选键, 理由)。"""
    if not cands:
        return False, None, "库里没有相近条目"
    lines = [f"{i}. {c[2]}  （原键：{c[1]}）" for i, c in enumerate(cands, 1)]
    parts = [
        f"目标单品：{item.get('形制','')}（材质：{item.get('材质','') or '未注明'}，"
        f"颜色：{item.get('颜色','') or '未注明'}）",
        "",
        "库里已有的相近条目：",
        "\n".join(lines),
        "",
        "判断：以上哪些条目与目标单品【同形制】（款式结构相同即算，颜色不同不算差异，材质不同可并存）。",
        "注意：候选只是字面相似，很可能与目标完全不是一类东西。不要勉强选择。",
        "只回答编号（多个用逗号），都不相同就回答 none。不要解释。",
    ]
    ask = "\n".join(parts)
    body = {"messages": [{"role": "user", "content": ask}],
            "max_tokens": 600, "temperature": 0.0}
    req = urllib.request.Request(
        LLM_URL, json.dumps(body).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {LLM_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            d = json.load(r)
        msg = d["choices"][0]["message"]
        raw = ((msg.get("content") or "") + " " + (msg.get("reasoning_content") or "")).strip()
    except Exception as e:
        return None, None, f"判断调用失败：{e}"

    if re.search(r"none|没有|无相同", raw, re.I):
        # 但也要防它先说 none 后又说编号，取最后的数字判断
        nums = re.findall(r"(?<![\d.])(\d{1,2})(?![\d.])", raw)
        if not nums:
            return False, None, "模型判为无同形制"
    nums = re.findall(r"(?<![\d.])(\d{1,2})(?![\d.])", raw)
    picks = []
    for n in nums:
        i = int(n)
        if 1 <= i <= len(cands):
            picks.append(cands[i - 1][1])
    if picks:
        return True, picks[0], f"模型判定与第 {picks.index(picks[0]) + 1} 条同形制"
    return False, None, "模型未给出有效编号"


def llm_describe_checked(img, note="", max_try=2):
    """生成文案并校验；不合格就把问题反馈给模型重写，最多 max_try 次。

    返回 (entry, ok, errs, warns)。重试用尽仍不合格时保留最后一版（调用方决定放不放行）。
    """
    last = None
    hint = note
    for attempt in range(1, max_try + 1):
        entry = llm_describe(img, hint)
        ok, errs, warns = validate(entry)
        last = (entry, ok, errs, warns)
        if ok and not warns:
            if attempt > 1:
                log(f"  第 {attempt} 次重写后通过校验")
            return last
        problems = errs + warns
        if attempt < max_try:
            log(f"  第 {attempt} 次不合格：{'；'.join(problems)}")
            log("  → 把问题回给模型重写")
            hint = ((note + "\n") if note else "") + \
                   "上一版存在以下问题，必须全部修正后重新输出完整 JSON（只输出 JSON）：" + \
                   "；".join(problems)
    log(f"  重试 {max_try} 次仍未达标，保留最后一版")
    return last


# ---------------- 写入（文本级追加） ----------------
def append_entry(json_path, key, entry, thumb_name):
    raw = json_path.read_bytes()
    if b"\r\n" in raw:
        die(f"{json_path.name} 含有 CRLF，规范要求纯 LF，已中止（请先转回 LF）")
    s = raw.decode("utf-8")

    data = json.loads(s)
    if key in data:
        die(f"key 已存在，拒绝重复录入：{key}")

    block = (
        f'  {json.dumps(key, ensure_ascii=False)}: {{\n'
        f'    "描述": {json.dumps(entry["描述"], ensure_ascii=False)},\n'
        f'    "提示词": {json.dumps(entry["提示词"], ensure_ascii=False)},\n'
        f'    "分类": [\n'
        + ",\n".join(f'      {json.dumps(c, ensure_ascii=False)}' for c in entry["分类"])
        + f'\n    ],\n'
        f'    "缩略图": {json.dumps(thumb_name, ensure_ascii=False)}\n'
        f'  }}'
    )

    body = s.rstrip()
    if not body.endswith("}"):
        die("文件结尾不是 }，格式异常，已中止")
    head = body[:-1].rstrip()          # 去掉最后一个 }
    if not head.endswith("{"):
        head += ",\n"                   # 非空库：补逗号
    else:
        head += "\n"                    # 空库
    new_s = head + block + "\n}"

    try:
        json.loads(new_s)
    except Exception as e:
        die(f"拼接后 JSON 校验失败，已中止：{e}")

    bak = json_path.with_suffix(json_path.suffix + f".bak-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(json_path, bak)
    json_path.write_bytes(new_s.encode("utf-8"))
    return bak


# ---------------- 主流程 ----------------
def cmd_add(argv=None):
    ap = argparse.ArgumentParser(description="从穿搭图收录 JSON 条目")
    ap.add_argument("image", help="图片路径")
    ap.add_argument("--type", default="clothing",
                    choices=["clothing", "shoes", "hairstyles", "accessories"])
    ap.add_argument("--llm", action="store_true", help="调本地模型生成文案")
    ap.add_argument("--write", action="store_true", help="真正写入（默认 dry-run）")
    ap.add_argument("--whole", action="store_true", help="不检测，直接用整图裁缩略图")
    ap.add_argument("--item", action="store_true", help="单品模式：列出候选供选择")
    ap.add_argument("--select", type=int, default=0, help="配合 --item，选第 N 个候选（从1起）")
    ap.add_argument("--slug", default="", help="手动指定 key，跳过模型")
    ap.add_argument("--note", default="", help="给模型的补充说明")
    ap.add_argument("--list", action="store_true", help="只列出检测到的人物供选择")
    ap.add_argument("--pick", default="", help="选哪几个：1,3,5 或 all（配合 --list 看编号）")
    ap.add_argument("--grid", default="", help="强制按网格切：2x3 / 4x4（行x列），覆盖自动推断")
    ap.add_argument("--box", action="store_true", help="强制用检测框裁，不用网格")
    ap.add_argument("--no-llm-grid", action="store_true", help="推断不出布局时不要问模型，直接退检测框")
    ap.add_argument("--items", action="store_true", help="额外拆单品并按形制查重（只报告，不入库）")
    ap.add_argument("--dup", action="store_true", help="只做整套查重（不调模型，快）")
    ap.add_argument("--force", action="store_true", help="整套查重命中时仍然写入")
    args = ap.parse_args(argv)

    img_path = pathlib.Path(args.image)
    if not img_path.is_file():
        die(f"图片不存在：{img_path}")
    if args.type != "clothing":
        die("目前只实现了 clothing 线；shoes/hairstyles/accessories 待规则确定后再加")

    json_path = JSON_CLOTHING
    log(f"图片：{img_path}")
    log(f"目标库：{json_path.name}（当前 {len(load_json(json_path))} 条）")

    # ---------- 1) 定候选框 ----------
    targets = []   # [(bbox or None, 标签, 裁剪模式)]
    if args.whole:
        targets = [(None, "整图", "crop")]
    elif args.item:
        cands = detect_items(img_path)
        if not cands:
            log("[提示] 没检测到服装单品，用整图")
            targets = [(None, "整图", "crop")]
        else:
            log(f"\n检测到 {len(cands)} 个服装单品：")
            for i, (name, bb, cf) in enumerate(cands, 1):
                log(f"  [{i}] {name:26s} conf={cf:.2f}  "
                    f"({bb[0]:.0f},{bb[1]:.0f})-({bb[2]:.0f},{bb[3]:.0f})")
            if args.select:
                if not (1 <= args.select <= len(cands)):
                    die(f"--select 超出范围 1~{len(cands)}")
                targets = [(cands[args.select - 1][1], cands[args.select - 1][0], "crop")]
            elif args.pick:
                for n in _parse_pick(args.pick, len(cands)):
                    targets.append((cands[n - 1][1], cands[n - 1][0], "crop"))
            else:
                log("\n用 --select N 选一个，或 --pick 1,3,5 选多个。")
                return
    else:
        persons = detect_persons(img_path)
        if not persons:
            log("[提示] 没检出人物，用整图")
            targets = [(None, "整图", "crop")]
        else:
            # 先试着按图集网格切（规整网格比检测框可靠，不会只裁到躯干）
            from PIL import Image as _I
            with _I.open(img_path) as _im:
                iw, ih = _im.size
            if args.grid:
                try:
                    rr, cc = [int(x) for x in args.grid.lower().replace("×", "x").split("x")]
                except Exception:
                    die("--grid 格式应为 行x列，比如 2x4")
                g = (rr, cc)
                log(f"\n按 --grid 指定的 {rr}行×{cc}列 切分")
            elif args.box:
                g = None
                log("\n按 --box 强制使用检测框")
            else:
                g = infer_grid(persons, iw, ih)
                if not g and not args.no_llm_grid and len(persons) >= 4:
                    log(f"\n自动推断失败（{len(persons)} 个主体排不成规整网格），让模型看布局…")
                    g = llm_guess_grid(img_path, len(persons))
            if g:
                rows, cols = g
                log(f"\n检测到 {len(persons)} 个主体，呈 {rows}行×{cols}列 网格 → 按格等分裁切")
                cells_all = grid_cells(iw, ih, rows, cols)
                cells = []
                empty = []
                for i, bb in enumerate(cells_all, 1):
                    if cell_has_person(bb, persons):
                        cells.append((i, bb))
                        log(f"  [{i:>2}] 第{i}格 ({bb[0]:.0f},{bb[1]:.0f})-({bb[2]:.0f},{bb[3]:.0f})")
                    else:
                        empty.append(i)
                if empty:
                    log(f"  跳过空白格：{empty}")
                if not cells:
                    log("[提示] 网格切分后没有有效格，退回检测框")
                    g = None
                if args.pick:
                    for n in _parse_pick(args.pick, len(cells)):
                        idx_orig, bb = cells[n - 1]
                        targets.append((bb, f"第{idx_orig}格", "fit"))
                elif len(cells) == 1:
                    targets = [(cells[0][1], f"第{cells[0][0]}格", "fit")]
                else:
                    log(f"\n加 --pick 处理：--pick all（全部 {len(cells)} 格）"
                        f" 或 --pick 1,3,5（指定）。")
                    return
            else:
                log(f"\n检测到 {len(persons)} 个主体（按上→下、同排左→右排序）：")
                for i, bb in enumerate(persons, 1):
                    w, h = bb[2] - bb[0], bb[3] - bb[1]
                    log(f"  [{i:>2}] ({bb[0]:.0f},{bb[1]:.0f})-({bb[2]:.0f},{bb[3]:.0f})  {w:.0f}×{h:.0f}")
                if args.pick:
                    for n in _parse_pick(args.pick, len(persons)):
                        targets.append((persons[n - 1], f"主体{n}", "crop"))
                elif len(persons) == 1:
                    targets = [(persons[0], "主体1", "crop")]
                else:
                    log(f"\n不是规整网格，按检测框裁。加 --pick 处理："
                        f"--pick all（全部 {len(persons)} 个）或 --pick 1,3,5。")
                    return

    # ---------- 2) 逐条处理 ----------
    # 预览不写库，若直接取 next_thumb_index() 会每次都是同一个号；
    # 把已排队待写入的数量算进去，连续处理才会 707/708/709
    _pending_n = 0
    if not args.write and PENDING.is_file():
        try:
            _pending_n = len(json.loads(PENDING.read_text(encoding="utf-8")))
        except Exception:
            _pending_n = 0
    next_idx = next_thumb_index() + _pending_n
    results = []
    for k, (bbox, label, mode) in enumerate(targets, 1):
        log(f"\n{'=' * 46}\n[{k}/{len(targets)}] {label}")
        im = crop_2x3(img_path, bbox, mode=mode)

        if args.slug and len(targets) == 1:
            entry = {"key": args.slug, "描述": "", "提示词": "", "分类": []}
        elif args.llm:
            log("  调用本地模型…")
            entry, ok, errs, warns = llm_describe_checked(im, args.note)
        else:
            entry = {"key": "", "描述": "", "提示词": "", "分类": []}
            ok, errs, warns = validate(entry)
        for e in errs:
            log(f"  [拒绝] {e}")
        for w in warns:
            log(f"  [警告] {w}")

        idx = next_idx + k - 1
        if entry.get("key"):
            thumb_name = f"{idx:03d}_{slugify(entry['key'])}.jpg"
        else:
            thumb_name = f"pending_{datetime.now():%Y%m%d_%H%M%S}_{k}.jpg"

        log(f"  编号 {idx}  文件 {thumb_name}")

        # 整套查重：哈希取候选 → 模型并排看两张图做终审（准确率高得多）
        dup, suspects = None, []
        if entry.get("key"):
            log("\n  整套查重：先按 key 搜同款，再看图确认…")
            # ① 语义检索（主判据）：单品重合度
            sem = find_by_key(entry["key"], limit=5)
            for c in sem[:5]:
                log(f"    关键词重合 {c['cov']*100:>4.0f}%  {c['thumb'][:44]}")
            if sem and sem[0]["cov"] >= 0.80:
                dup = sem[0]
                log(f"  ⛔ key 高度重合（{sem[0]['cov']*100:.0f}%），判为同一套")
            else:
                # ② 语义不够像时，才用图像哈希兜底（防 key 写法不同但其实是同一张）
                dup, suspects = find_dup_vlm(im, with_suspects=True)
                # 语义中等重合的也并入疑似
                for c in sem:
                    if 0.70 <= c["cov"] < 0.80 and all(c["thumb"] != x["thumb"] for x in suspects):
                        c2 = dict(c)
                        c2.setdefault("dist", -1)
                        suspects.append(c2)
        if dup:
            log(f"\n  ⛔ 整套重复！与库里这条图像几乎一致：")
            log(f"     {dup['thumb']}")
            log(f"     {dup['key'][:70]}")
            log("     要硬收录请加 --force")
        elif suspects:
            log(f"\n  ⚠️ 疑似重复 {len(suspects)} 条，模型看不准，请人工确认：")
            for c in suspects:
                log(f"     {c['thumb']}")
                log(f"        {c['key'][:66]}")
            log("     确认不是同一套再加 --force 写入")
        else:
            log("\n  整套查重：无重复 ✅")

        if args.dup:
            results.append({"entry": entry, "ok": False, "im": im, "thumb": thumb_name,
                            "idx": idx, "dup": bool(dup or suspects)})
            continue

        if entry.get("key"):
            log(json.dumps(entry, ensure_ascii=False, indent=2))

        # 单品查重（只报告，不上架）
        if args.items and entry.get("items"):
            log("\n  --- 单品查重（字段级：品类+长度+版型+底型）---")
            for it in entry["items"]:
                kind = it.get("类", "?")
                form = it.get("形制", "")
                mat = it.get("材质", "")
                dims = []
                for k in ("长度", "版型", "底型"):
                    v = it.get(k)
                    if v and v != "不适用":
                        dims.append(v)
                dups, near = find_candidates(it)
                if dups:
                    log(f"  [{kind}] {form}（{mat}｜{'/'.join(dims) or '—'}） → ✅ 已存在")
                    log(f"        命中：{dups[0][2]}")
                else:
                    log(f"  [{kind}] {form}（{mat}｜{'/'.join(dims) or '—'}） → ❌ 缺失")
                    if near:
                        log(f"        相近但不同形制：{near[0][2]}")

        results.append({"entry": entry, "ok": ok, "im": im, "thumb": thumb_name,
                        "idx": idx, "dup": bool(dup or suspects),
                        "preview": str(ROOT / "_tmp_add_item" / thumb_name),
                        # 确认重复时也要带图，否则卡片双击没对比可看
                        "suspects": ([{"thumb": dup["thumb"], "key": dup["key"],
                                       "dist": dup.get("dist", -1),
                                       "cov": dup.get("cov", 0)}] if dup else [])
                                    + [{"thumb": c["thumb"], "key": c["key"],
                                        "dist": c.get("dist", -1),
                                        "cov": c.get("cov", 0)} for c in suspects]})

    # ---------- 3) 落盘 ----------
    log(f"\n{'=' * 46}")
    if not args.write:
        tmp_dir = ROOT / "_tmp_add_item"
        tmp_dir.mkdir(exist_ok=True)
        # 存预览结果，commit 子命令可直接写入，无需重跑模型
        prev = []
        if PENDING.is_file():
            try:
                prev = json.loads(PENDING.read_text(encoding="utf-8"))
            except Exception:
                prev = []
        for r in results:
            if not r["ok"]:
                continue
            dry = tmp_dir / r["thumb"]
            r["im"].save(dry, "JPEG", quality=88, optimize=True)
            log(f"[dry-run] 预览：{dry}")
            prev.append({"entry": r["entry"], "img": str(dry), "thumb": r["thumb"],
                         "dup": bool(r.get("dup"))})
        PENDING.write_text(json.dumps(prev, ensure_ascii=False, indent=1), encoding="utf-8")
        okn = sum(1 for r in results if r["ok"])
        dupn = sum(1 for r in results if r["ok"] and r.get("dup"))
        log("__RESULT__" + json.dumps(
            [{"key": r["entry"].get("key", ""), "dup": bool(r.get("dup")),
              "ok": r["ok"], "thumb": r["thumb"],
              "preview": r.get("preview", ""),
              "suspects": r.get("suspects", [])} for r in results],
            ensure_ascii=False))
        log(f"\n[dry-run] {len(results)} 条未写库（{okn} 条已存为待写入"
            + (f"，其中 {dupn} 条疑似重复" if dupn else "") + "）。")
        log(f"        确认后可运行：add_item.py commit   —— 直接用预览结果写库，不重跑模型")
        return

    written, skipped = 0, []
    for r in results:
        if r.get("dup") and not args.force:
            skipped.append(r["thumb"])
            log(f"  [跳过·整套重复] {r['thumb']}（要硬写加 --force）")
            continue
        if not r["ok"]:
            skipped.append(r["thumb"])
            continue
        THUMB_DIR.mkdir(parents=True, exist_ok=True)
        r["im"].save(THUMB_DIR / r["thumb"], "JPEG", quality=88, optimize=True)
        try:
            append_entry(json_path, r["entry"]["key"], r["entry"], r["thumb"])
            written += 1
            log(f"  已写入：{r['entry']['key']}")
        except SystemExit:
            skipped.append(r["thumb"])
            log(f"  [跳过] {r['thumb']}")

    total = len(load_json(json_path))
    log(f"\n--- 完成 ---")
    log(f"  写入 {written} 条，跳过 {len(skipped)} 条，库现共 {total} 条")
    log(f"  下一编号：{next_thumb_index()}")


def cmd_dup(argv=None):
    if not argv:
        print("用法: batch_dup.py <图片目录>")
        return
    src = pathlib.Path(argv[0])
    if not src.is_dir():
        print(f"目录不存在: {src}")
        return

    files = sorted([p for p in src.iterdir() if p.suffix.lower() in EXT])
    print(f"待盘点 {len(files)} 张 -> {src}\n")

    load_thumb_hashes()          # 预热指纹缓存
    rows = []
    t_all = time.time()

    for i, f in enumerate(files, 1):
        t0 = time.time()
        line = f"[{i:>2}/{len(files)}] {f.name}"
        try:
            persons = detect_persons(f)
            bbox = persons[0] if persons else None
            im = crop_2x3(f, bbox, mode="crop")
            entry = llm_describe(im)
            key = entry.get("key", "")
            dups = find_whole_dups(im, key)
            if dups and (dups[0]["dist"] <= 8 or dups[0]["sim"] >= 0.45):
                d = dups[0]
                verdict = "重复" if d["dist"] <= 8 else "疑似重复"
                note = f'{verdict} → {d["thumb"][:40]} (距离{d["dist"]} 相似{d["sim"]:.2f})'
            else:
                note = "新增"
            rows.append({"file": f.name, "key": key, "note": note,
                         "cats": entry.get("分类", [])})
            print(f"{line}  {note}  [{time.time()-t0:.0f}s]", flush=True)
        except Exception as e:
            rows.append({"file": f.name, "key": "", "note": f"失败: {e}", "cats": []})
            print(f"{line}  失败: {e}", flush=True)

    # 汇总
    print("\n" + "=" * 78)
    print(f"{'文件':<14}{'结论':<10}分类")
    print("-" * 78)
    new_cnt = 0
    for r in rows:
        verdict = r["note"].split(" →")[0].split(" (")[0]
        if verdict == "新增":
            new_cnt += 1
        print(f"{r['file']:<14}{verdict:<10}{'/'.join(r['cats'])}")
        if r["note"] != "新增":
            print(f"    {r['note']}")
    print("-" * 78)
    print(f"共 {len(rows)} 张：新增 {new_cnt}，重复/疑似 {len(rows)-new_cnt}，用时 {time.time()-t_all:.0f}s")

    out = OUT / f"batch_dup_{datetime.now():%Y%m%d_%H%M%S}.json"
    OUT.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果已存：{out}")


def cmd_batch(argv=None):
    if not argv:
        print("用法: batch_add.py <目录> [编号...]")
        return
    src = pathlib.Path(argv[0])
    if not src.is_dir():
        print(f"目录不存在: {src}")
        return

    want = [x.zfill(2) for x in argv[2:]]
    files = sorted([p for p in src.iterdir() if p.suffix.lower() in EXT])
    if want:
        files = [f for f in files if any(w in f.stem for w in want)]
    print(f"待入库 {len(files)} 张\n")

    load_thumb_hashes()
    done, skipped = [], []
    t0_all = time.time()

    for i, f in enumerate(files, 1):
        t0 = time.time()
        head = f"[{i:>2}/{len(files)}] {f.name}"
        try:
            persons = detect_persons(f)
            bbox = persons[0] if persons else None
            im = crop_2x3(f, bbox, mode="crop")
            entry, ok, errs, warns = llm_describe_checked(im)

            if not ok:
                skipped.append((f.name, "校验不通过: " + "；".join(errs)))
                print(f"{head}  跳过（校验不通过）{errs}", flush=True)
                continue

            # 整套查重：哈希取候选 → 模型终审"是不是同一套"
            print(f"{head}  查重中…", flush=True)
            dup = find_dup_vlm(im)
            if dup:
                skipped.append((f.name, f"整套重复→{dup['thumb']}"))
                print(f"{head}  跳过（模型判定同一套→{dup['thumb'][:36]}）", flush=True)
                continue

            idx = next_thumb_index()
            thumb = f"{idx:03d}_{slugify(entry['key'])}.jpg"
            THUMB_DIR.mkdir(parents=True, exist_ok=True)
            im.save(THUMB_DIR / thumb, "JPEG", quality=88, optimize=True)
            append_entry(JSON_CLOTHING, entry["key"], entry, thumb)
            done.append((f.name, thumb, entry["key"], entry.get("描述", "")))
            print(f"{head}  ✅ {thumb}  [{time.time()-t0:.0f}s]", flush=True)
        except SystemExit:
            skipped.append((f.name, "key 已存在"))
            print(f"{head}  跳过（key 已存在）", flush=True)
        except Exception as e:
            skipped.append((f.name, str(e)))
            print(f"{head}  失败: {e}", flush=True)

    print("\n" + "=" * 76)
    print(f"入库 {len(done)}，跳过 {len(skipped)}，总用时 {time.time()-t0_all:.0f}s")
    for n, t, k, d in done:
        print(f"  ✅ {t[:56]}")
        print(f"     {k}")
    for n, why in skipped:
        print(f"  ⏭  {n}: {why}")
    lib = json.loads(JSON_CLOTHING.read_text(encoding="utf-8"))
    print(f"\n库现共 {len(lib)} 条，下一编号 {next_thumb_index()}")

def cmd_commit(argv=None):
    """把之前预览的结果直接写入库（不调模型、不重新裁图）。"""
    if not PENDING.is_file():
        print("没有待写入的预览结果（先跑一次不带 --write 的处理）")
        return
    items = json.loads(PENDING.read_text(encoding="utf-8"))
    if not items:
        print("待写入列表为空")
        return
    argv = argv or []
    force = "--force" in argv
    only = None
    if "--only" in argv:
        i = argv.index("--only")
        if i + 1 < len(argv):
            only = {x.strip() for x in argv[i + 1].split("||") if x.strip()}
    if only:
        items = [it for it in items if it["entry"].get("key") in only]
        if not items:
            print("指定的条目不在待写入列表里")
            return
    print(f"待写入 {len(items)} 条\n")
    written, skipped = 0, []
    for it in items:
        entry = it["entry"]
        key = entry.get("key", "")
        # 手动点名写入（--only）= 用户已确认，不再因"疑似重复"拦
        if it.get("dup") and not force and not only:
            skipped.append((key, "疑似/确认重复"))
            print(f"  ⏭ {key[:52]}（疑似重复，跳过；单独选中它再写即可）")
            continue
        src = pathlib.Path(it["img"])
        if not src.is_file():
            skipped.append((key, "预览图丢失"))
            print(f"  跳过 {key[:50]}（预览图丢失）")
            continue
        idx = next_thumb_index()
        thumb = f"{idx:03d}_{slugify(key)}.jpg"
        THUMB_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, THUMB_DIR / thumb)
        try:
            append_entry(JSON_CLOTHING, key, entry, thumb)
            written += 1
            print(f"  ✅ {thumb}")
        except SystemExit:
            skipped.append((key, "key 已存在"))
            print(f"  ⏭ {key[:50]}（已存在）")
            (THUMB_DIR / thumb).unlink(missing_ok=True)
    # 只移除本次处理过的，其余保留待用
    done_keys = {it["entry"].get("key") for it in items}
    rest = []
    try:
        rest = [x for x in json.loads(PENDING.read_text(encoding="utf-8"))
                if x["entry"].get("key") not in done_keys]
    except Exception:
        rest = []
    PENDING.write_text(json.dumps(rest, ensure_ascii=False, indent=1), encoding="utf-8")
    total = len(load_json(JSON_CLOTHING))
    print(f"\n写入 {written} 条，跳过 {len(skipped)} 条，库现共 {total} 条")
    print("__COMMIT__" + json.dumps(
        {"written": written, "skipped": len(skipped),
         "total": total,
         "skipped_items": [{"key": k, "why": w} for k, w in skipped]},
        ensure_ascii=False))


# ---------------- 子命令分发 ----------------
USAGE = """用法：
  add_item.py add  <图片> [选项]        单图/图集入库（默认，也可直接给图片路径）
  add_item.py dup  <目录>               批量盘点：哪些是新的、哪些重复（只读）
  add_item.py batch <目录> [编号...]    批量入库，如 batch 目录/ 02 03 04
  add_item.py commit                    把上次预览结果直接写库（不重跑模型）

add 的常用选项：
  --llm            调本地模型写文案（需 8080 有视觉模型）
  --write          真正写入（默认只预览）
  --pick all|1,3   图集选格
  --grid 2x4       手动指定行列
  --items          额外拆单品（实验性，仅供参考）
  --force          整套重复时仍写入
"""


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(USAGE)
        return
    cmd = sys.argv[1]
    rest = sys.argv[2:]
    if cmd == "add":
        cmd_add(rest)
    elif cmd == "dup":
        cmd_dup(rest)
    elif cmd == "batch":
        cmd_batch(rest)
    elif cmd == "commit":
        cmd_commit(rest)
    else:
        # 兼容老用法：直接给图片路径
        cmd_add(sys.argv[1:])


if __name__ == "__main__":
    main()
