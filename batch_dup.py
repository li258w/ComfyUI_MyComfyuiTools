#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
batch_dup.py — 批量盘点一批穿搭图：哪些是新增、哪些库里已有

用法：
    set PY=D:\AI\ComfyUI_windows\V0.7.0\python_embeded\python.exe
    %PY% batch_dup.py "G:\...\穿搭单品_19套逐张裁剪"

只读不写：不碰 clothing.json，不存缩略图，只输出判断表。
"""
import json
import pathlib
import sys
import time
from datetime import datetime

ROOT = pathlib.Path(r"D:\AI\ComfyUI_windows\V0.7.0\ComfyUI\custom_nodes\ComfyUI_MyComfyuiTools")
sys.path.insert(0, str(ROOT))

import add_item as A  # noqa: E402

EXT = {".jpg", ".jpeg", ".png", ".webp"}
OUT = ROOT / "_tmp_add_item"


def main():
    if len(sys.argv) < 2:
        print("用法: batch_dup.py <图片目录>")
        return
    src = pathlib.Path(sys.argv[1])
    if not src.is_dir():
        print(f"目录不存在: {src}")
        return

    files = sorted([p for p in src.iterdir() if p.suffix.lower() in EXT])
    print(f"待盘点 {len(files)} 张 -> {src}\n")

    A.load_thumb_hashes()          # 预热指纹缓存
    rows = []
    t_all = time.time()

    for i, f in enumerate(files, 1):
        t0 = time.time()
        line = f"[{i:>2}/{len(files)}] {f.name}"
        try:
            persons = A.detect_persons(f)
            bbox = persons[0] if persons else None
            im = A.crop_2x3(f, bbox, mode="crop")
            entry = A.llm_describe(im)
            key = entry.get("key", "")
            dups = A.find_whole_dups(im, key)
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


if __name__ == "__main__":
    main()
