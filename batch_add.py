#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
batch_add.py — 批量把指定的穿搭图入库（整套级）

用法：
    set PY=D:\AI\ComfyUI_windows\V0.7.0\python_embeded\python.exe
    %PY% batch_add.py "G:\...\目录" 02 03 04 05

参数是文件名里的编号（穿搭_02.jpg → 02）。不带编号则处理目录下全部。
每条：检测 → 裁图 → 模型写文案 → 校验(含穿法) → 整套查重 → 写入(自动备份)
"""
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(r"D:\AI\ComfyUI_windows\V0.7.0\ComfyUI\custom_nodes\ComfyUI_MyComfyuiTools")
sys.path.insert(0, str(ROOT))
import add_item as A  # noqa: E402

EXT = {".jpg", ".jpeg", ".png", ".webp"}


def main():
    if len(sys.argv) < 2:
        print("用法: batch_add.py <目录> [编号...]")
        return
    src = pathlib.Path(sys.argv[1])
    if not src.is_dir():
        print(f"目录不存在: {src}")
        return

    want = [x.zfill(2) for x in sys.argv[2:]]
    files = sorted([p for p in src.iterdir() if p.suffix.lower() in EXT])
    if want:
        files = [f for f in files if any(w in f.stem for w in want)]
    print(f"待入库 {len(files)} 张\n")

    A.load_thumb_hashes()
    done, skipped = [], []
    t0_all = time.time()

    for i, f in enumerate(files, 1):
        t0 = time.time()
        head = f"[{i:>2}/{len(files)}] {f.name}"
        try:
            persons = A.detect_persons(f)
            bbox = persons[0] if persons else None
            im = A.crop_2x3(f, bbox, mode="crop")
            entry, ok, errs, warns = A.llm_describe_checked(im)

            if not ok:
                skipped.append((f.name, "校验不通过: " + "；".join(errs)))
                print(f"{head}  跳过（校验不通过）{errs}", flush=True)
                continue

            # 整套查重：哈希取候选 → 模型终审"是不是同一套"
            print(f"{head}  查重中…", flush=True)
            dup = A.find_dup_vlm(im)
            if dup:
                skipped.append((f.name, f"整套重复→{dup['thumb']}"))
                print(f"{head}  跳过（模型判定同一套→{dup['thumb'][:36]}）", flush=True)
                continue

            idx = A.next_thumb_index()
            thumb = f"{idx:03d}_{A.slugify(entry['key'])}.jpg"
            A.THUMB_DIR.mkdir(parents=True, exist_ok=True)
            im.save(A.THUMB_DIR / thumb, "JPEG", quality=88, optimize=True)
            A.append_entry(A.JSON_CLOTHING, entry["key"], entry, thumb)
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
    lib = json.loads(A.JSON_CLOTHING.read_text(encoding="utf-8"))
    print(f"\n库现共 {len(lib)} 条，下一编号 {A.next_thumb_index()}")


if __name__ == "__main__":
    main()
