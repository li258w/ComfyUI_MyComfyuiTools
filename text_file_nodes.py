# -*- coding: utf-8 -*-
"""文本行读取节点（v2.18 新增）

读一个 .txt / .md 等多行文本文件，按三种模式取其中一行输出：

* **随机**：在 [起始行, 结束行] 范围内随机取一行。
* **顺序**：从起始行往下逐行取，读到结束行后循环回起始行。
* **选择**：从前端下拉里固定挑一行（下拉用 DOM 做，值存 INT 行号）。

设计要点：

1. **行号一律是「文件里的原始行号」（1 起）**，不是过滤后的序号——
   这样打开文件看到第几行，节点里就填第几行，最直观。跳过空行 / 注释只决定
   「这行能不能被取到」，不改变编号。
2. **跳过规则可选**：空行、``#`` / ``//`` 开头的注释行，默认都跳过（写稿时空行分段不会抽到空串）。
3. **顺序模式要跨执行记忆**：状态存类级字典，用 ``unique_id`` 做 key，
   同一工作流多个实例互不干扰；文件或范围一变自动从起始行重来。
4. **必须打破 ComfyUI 执行缓存**：输入不变时 ComfyUI 会复用上次输出，
   顺序会永远停在第一行。所以随机/顺序的 IS_CHANGED 返回单调计数器，
   选择模式返回输入指纹（正常吃缓存）。
5. **选择模式不用原生 combo**：文件可能有上千行，combo 塞进去必然触发
   ``Value not in list``（姿势选择 Pro 踩过的坑）。改用 INT 存行号，
   前端用自定义下拉展示内容。
"""

from __future__ import annotations

import itertools
import os
import random
from pathlib import Path

# ── 取值模式 ────────────────────────────────────────────────
MODE_RANDOM = "随机 (Random)"
MODE_SEQUENCE = "顺序 (Sequential)"
MODE_SELECT = "选择 (Pick)"
MODE_OPTIONS = [MODE_RANDOM, MODE_SEQUENCE, MODE_SELECT]

# 文件大小与行数上限，防止误选巨型文件把 ComfyUI 卡死
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_LINES = 200_000
TEXT_EXTS = {".txt", ".md", ".markdown", ".csv", ".text", ".log", ".jsonl", ".yaml", ".yml"}


def _read_text(path: Path) -> str:
    """按常见编码依次尝试，中文 txt 经常是 GBK。"""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def _is_comment(line: str) -> bool:
    s = line.strip()
    return s.startswith("#") or s.startswith("//")


def load_lines(file_path, skip_empty: bool = True, skip_comments: bool = True):
    """读文件 → [(原始行号, 文本), ...]，已按规则过滤。

    带缓存：key 含路径、mtime、大小、过滤规则，文件改了会自动重读。
    """
    raw = str(file_path or "").strip().strip('"').strip("'")
    if not raw:
        raise ValueError("还没有选择文本文件（点节点上的「浏览文件」选一个）")

    path = Path(raw)
    if not path.is_file():
        raise ValueError(f"文件不存在：{path}")

    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise ValueError(f"文件太大（{size/1024/1024:.1f}MB，上限 32MB）：{path}")

    key = (str(path.resolve()), path.stat().st_mtime_ns, size, bool(skip_empty), bool(skip_comments))
    cached = _LINE_CACHE.get(key)
    if cached is not None:
        return cached

    text = _read_text(path)
    rows = []
    for i, line in enumerate(text.splitlines(), start=1):
        if i > MAX_LINES:
            break
        if skip_empty and not line.strip():
            continue
        if skip_comments and _is_comment(line):
            continue
        rows.append((i, line))

    # 只保留最近几个文件，避免长期运行内存一直涨
    if len(_LINE_CACHE) > 8:
        _LINE_CACHE.clear()
    _LINE_CACHE[key] = rows
    return rows


_LINE_CACHE: dict = {}


def _resolve_range(rows, start_line, end_line):
    """按原始行号裁出可用区间，返回该区间内的 [(行号, 文本)]。"""
    if not rows:
        raise ValueError("文件里没有可用的行（可能全被「跳过空行/注释」过滤了，或文件是空的）")
    lo = max(1, int(start_line or 1))
    hi = int(end_line or 0)
    pool = [r for r in rows if r[0] >= lo and (hi <= 0 or r[0] <= hi)]
    if not pool:
        raise ValueError(
            f"起始/结束行范围（{lo}~{hi if hi > 0 else '末尾'}）内没有可用的行；"
            f"文件有效行是 {rows[0][0]}~{rows[-1][0]}"
        )
    return pool


class MyTextLineSelector:
    """从多行文本 / MD 文件里按 随机 / 顺序 / 选择 取一行。"""

    _SEQ_STATE = {}   # {节点key: 下一个要输出的行号}
    _SEQ_SPEC = {}    # {节点key: (文件, 起, 止, 跳过规则)}，变了就从头开始
    _COUNTER = itertools.count()

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "file_path": ("STRING", {
                    "default": "",
                    "multiline": False,
                    "tooltip": "文本/MD 文件路径。点节点上的「浏览文件」选择，也可直接粘贴路径。",
                }),
                "mode": (MODE_OPTIONS, {
                    "default": MODE_RANDOM,
                    "tooltip": "随机：范围内任取一行；顺序：从起始行往下走，到头循环；选择：下拉固定挑一行。",
                }),
                "start_line": ("INT", {
                    "default": 1, "min": 0, "max": MAX_LINES, "step": 1,
                    "tooltip": "起始行（文件里的原始行号，从 1 数）。随机和顺序都从这里开始算。",
                }),
                "end_line": ("INT", {
                    "default": 0, "min": 0, "max": MAX_LINES, "step": 1,
                    "tooltip": "结束行（原始行号）。填 0 = 一直到文件末尾。",
                }),
                "line_index": ("INT", {
                    "default": 1, "min": 0, "max": MAX_LINES, "step": 1,
                    "tooltip": "选择模式专用：要取哪一行（原始行号）。用节点上的下拉挑更方便。",
                }),
                "skip_empty": ("BOOLEAN", {
                    "default": True,
                    "tooltip": "跳过空行（写稿时的空行不会抽到空白）。",
                }),
                "skip_comments": ("BOOLEAN", {
                    "default": True,
                    "tooltip": "跳过以 # 或 // 开头的注释行。",
                }),
            },
            "optional": {
                "seed": ("INT", {
                    "default": 0, "min": 0, "max": 0xffffffffffffffff,
                    "control_after_generate": True,
                    "tooltip": "随机种子：0 = 每次运行都换；固定值 = 可复现。",
                }),
                "reset_sequence": ("BOOLEAN", {
                    "default": False,
                    "tooltip": "勾上后本次从起始行重来（只影响顺序模式）。",
                }),
            },
            "hidden": {"unique_id": "UNIQUE_ID"},
        }

    RETURN_TYPES = ("STRING", "INT")
    RETURN_NAMES = ("text", "line_no")
    FUNCTION = "get_line"
    CATEGORY = "MyCustomNodes/Utils"
    DESCRIPTION = "从多行文本/MD 文件里按 随机/顺序/选择 取一行，输出该行文本和行号。"

    # ---------- 顺序模式 ----------
    def _seq_next(self, key, pool, spec, reset):
        valid = [r[0] for r in pool]
        first, last = valid[0], valid[-1]
        if reset or key not in self._SEQ_STATE or self._SEQ_SPEC.get(key) != spec:
            nxt = first
        else:
            nxt = self._SEQ_STATE.get(key, first)
            if nxt not in valid:  # 文件变了，指针可能落到不存在的行
                nxt = first
        value = nxt
        # 找当前行在池里的位置，往下一个
        idx = valid.index(value) if value in valid else 0
        if idx + 1 < len(valid):
            nxt = valid[idx + 1]
        else:
            nxt = first  # 到头循环回起始
        self._SEQ_STATE[key] = nxt
        self._SEQ_SPEC[key] = spec
        return value

    # ---------- 主逻辑 ----------
    def get_line(self, file_path, mode, start_line=1, end_line=0, line_index=1,
                 skip_empty=True, skip_comments=True, seed=0,
                 reset_sequence=False, unique_id=None):
        rows = load_lines(file_path, bool(skip_empty), bool(skip_comments))
        if not rows:
            raise ValueError(
                "文件里没有可用的行（空文件，或全部被「跳过空行/注释」过滤了）"
            )
        key = str(unique_id) if unique_id is not None else "_global"

        if mode == MODE_SELECT:
            want = int(line_index or 0)
            match = next((r for r in rows if r[0] == want), None)
            if match is None:
                # 指定的行不存在或被过滤 → 给出可用范围，别静默取错行
                raise ValueError(
                    f"选择模式：第 {want} 行不存在或被跳过（可用行 {rows[0][0]}~{rows[-1][0]}）"
                )
            return {"ui": {"text": [match[1]]}, "result": (match[1], match[0])}

        pool = _resolve_range(rows, start_line, end_line)

        if mode == MODE_SEQUENCE:
            spec = (str(Path(str(file_path)).resolve()) if file_path else "",
                    int(start_line or 1), int(end_line or 0),
                    bool(skip_empty), bool(skip_comments))
            line_no = self._seq_next(key, pool, spec, bool(reset_sequence))
            text = next(t for n, t in pool if n == line_no)
            return {"ui": {"text": [text]}, "result": (text, line_no)}

        # 随机
        rng = random.Random(seed) if seed else random
        line_no, text = rng.choice(pool)
        return {"ui": {"text": [text]}, "result": (text, line_no)}

    @classmethod
    def IS_CHANGED(cls, mode=None, **kwargs):
        # 选择模式：固定行 → 正常吃缓存
        if mode == MODE_SELECT:
            try:
                return repr(sorted(kwargs.items(), key=lambda kv: kv[0]))
            except Exception:
                return True
        # 随机 / 顺序：签名每次不同，强制真执行
        return next(cls._COUNTER)


NODE_CLASS_MAPPINGS = {"MyTextLineSelector": MyTextLineSelector}
NODE_DISPLAY_NAME_MAPPINGS = {"MyTextLineSelector": "文本行读取 (随机/顺序/选择)"}
