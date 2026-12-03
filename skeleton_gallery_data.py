# -*- coding: utf-8 -*-
"""姿势骨架库数据访问层（G 盘 OpenPose 骨架图）。

数据来源：`batch_line2pose.py` 生成的骨架库，结构为

    姿势骨架库/
      全身单人・性感系/*.png
      全身单人・标准系/*.png
      上半身单人/*.png
      双人缠绵/*.png

文件名沿用原图库 id（如 `upper80v2_P001_front`），所以可以直接拿
`comfyui-aicg3d-PoseSwap/library/data/pose-zh.json` 里的中文名做显示标签。

根目录可用环境变量 `AICG3D_SKELETON_LIBRARY` 覆盖。
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from PIL import Image

_THIS = Path(__file__).resolve().parent
DEFAULT_ROOT = r"G:/Users/DX/Pictures/AI 图片素材/姿势/姿势骨架库"
ROOT = Path(os.environ.get("AICG3D_SKELETON_LIBRARY", DEFAULT_ROOT))

# 原图库的中文元数据（骨架图 id 与原图 id 完全一致）
_POSE_META = _THIS.parent / "comfyui-aicg3d-PoseSwap" / "library" / "data" / "pose-zh.json"


def root() -> Path:
    return ROOT


def set_root(path):
    """运行时切换库根目录（节点里用 STRING 输入覆盖时调用）。"""
    global ROOT
    p = Path(str(path).strip()).expanduser()
    if str(p) != str(ROOT):
        ROOT = p
        refresh()


def refresh():
    _scan.cache_clear()
    _meta.cache_clear()


@lru_cache(maxsize=1)
def _meta():
    """id -> 中文元数据（缺失时返回空字典，不影响骨架图本身可用）"""
    try:
        rows = json.loads(_POSE_META.read_text(encoding="utf-8"))
        return {r["id"]: r for r in rows if isinstance(r, dict) and "id" in r}
    except Exception:
        return {}


@lru_cache(maxsize=1)
def _scan():
    """返回 [(体系, 文件名, stem)]，扫描结果缓存到 refresh() 为止。"""
    items = []
    base = root()
    if not base.is_dir():
        return items
    for sysdir in sorted(base.iterdir(), key=lambda p: p.name):
        if not sysdir.is_dir() or sysdir.name.startswith(("_", ".")):
            continue
        for f in sorted(sysdir.glob("*.png")):
            # 骨架图都是几十~几百 KB。顺手画完存错的成品图会有几 MB，
            # 那样喂 ControlNet 只会捣乱，直接跳过（2026-11-27 遇到过一张 7MB 的 Krea2 出图）。
            try:
                if f.stat().st_size > 3 * 1024 * 1024:
                    continue
            except OSError:
                continue
            items.append((sysdir.name, f.name, f.stem))
    return items


def exists() -> bool:
    return root().is_dir()


@lru_cache(maxsize=1)
def systems():
    """一级：体系，按条目数从多到少稳定排序。"""
    counts = {}
    for system, _name, _stem in _scan():
        counts[system] = counts.get(system, 0) + 1
    return sorted(counts, key=lambda n: (-counts[n], n))


def counts() -> dict:
    out = {}
    for system, _name, _stem in _scan():
        out[system] = out.get(system, 0) + 1
    return out


def rel_id(system, stem) -> str:
    return f"{system}/{stem}"


def split_id(rid):
    s = str(rid or "").strip().replace("\\", "/")
    if "/" not in s:
        return "", s
    system, _, stem = s.rpartition("/")
    return system, stem


def label(rid) -> str:
    """下拉显示文本：中文名（若有）+ id。"""
    system, stem = split_id(rid)
    row = _meta().get(stem)
    if row:
        head = " ".join(x for x in (row.get("姿势编号", ""), row.get("姿势名称", ""),
                                    "· " + row["角度"] if row.get("角度") else "") if x)
        return f"{head.strip()} [{rid}]"
    return f"{stem} [{rid}]"


def description(rid) -> str:
    system, stem = split_id(rid)
    row = _meta().get(stem)
    if not row:
        return f"{system} / {stem}"
    return " / ".join(x for x in (row.get("体系", system), row.get("分类", ""),
                                  row.get("姿势名称", ""), row.get("角度", "")) if x)


def ids_in_system(system: str = ""):
    """某体系下的全部骨架 id（含体系前缀）；system 为空表示全部。"""
    out = []
    for sysname, _name, stem in _scan():
        if system and sysname != system:
            continue
        out.append(rel_id(sysname, stem))
    return out


def category_of(rid: str) -> str:
    """骨架 id -> 原图库的细分类（站姿/坐姿/可爱系/挤胸…）。"""
    _system, stem = split_id(rid)
    row = _meta().get(stem)
    if not row:
        return "未分类"
    return row.get("分类") or "未分类"


def category_counts(system: str = ""):
    """某体系下的细分类 -> 数量，按数量降序稳定排序。"""
    counts = {}
    for rid in ids_in_system(system):
        cat = category_of(rid)
        counts[cat] = counts.get(cat, 0) + 1
    ordered = sorted(counts, key=lambda n: (-counts[n], n))
    return ordered, counts


def categories(system: str = ""):
    return category_counts(system)[0]


def ids_in_category(system: str = "", category: str = ""):
    """体系 + 细分类 双重过滤；category 为空表示该体系全部。"""
    out = []
    for rid in ids_in_system(system):
        if category and category_of(rid) != category:
            continue
        out.append(rid)
    return out


def category_of_id(rid: str) -> str:
    return category_of(rid)


def index():
    return {rel_id(s, stem): (s, name, stem) for s, name, stem in _scan()}


def path_of(rid) -> Path:
    """id -> 绝对路径，带越界校验。"""
    system, stem = split_id(rid)
    if not system or not stem:
        raise ValueError(f"无效的骨架 id：{rid}")
    base = root().resolve()
    target = (base / system / (stem + ".png")).resolve()
    if not target.is_relative_to(base):
        raise ValueError("路径越界")
    if not target.is_file():
        raise FileNotFoundError(f"骨架图不存在：{target}")
    return target


def load_image(rid):
    """读成 ComfyUI IMAGE 张量 [1,H,W,3]（保持黑底，不做白底合成）。"""
    with Image.open(path_of(rid)) as src:
        img = src.convert("RGB")
        arr = np.asarray(img).astype(np.float32) / 255.0
    return torch.from_numpy(arr).unsqueeze(0)
