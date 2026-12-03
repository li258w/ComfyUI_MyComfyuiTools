# -*- coding: utf-8 -*-
"""姿势选择 Pro 自测：python selftest_pose_gallery_pro.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import importlib

m = importlib.import_module("ComfyUI_MyComfyuiTools.pose_gallery_pro")
d = importlib.import_module("ComfyUI_MyComfyuiTools.pose_gallery_data")

PASS, FAIL = 0, 0
R = m.RANDOM_CHOICE


def check(label, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {label}")
    else:
        FAIL += 1
        print(f"  ✗ {label} {extra}")


print("=== 1. 图库数据只读复用 ===")
print("  路径:", d.LIBRARY)
check("图库目录存在", d.LIBRARY.is_dir())
check("记录数 1439", len(d.records()) == 1439, str(len(d.records())))
systems = d.systems()
print("  体系:", systems)
check("体系恰好 4 类", len(systems) == 4, str(systems))
check("四类都在", set(systems) == {"上半身单人", "全身单人・性感系", "全身单人・标准系", "双人缠绵"})
check("未复制图库到咱们包", not (os.path.dirname(d.__file__) + "/library" and os.path.isdir(os.path.join(os.path.dirname(d.__file__), "library"))))

print("\n=== 2. 选项构造（必须是纯字符串，ComfyUI 校验要求值 in 列表）===")
groups = m._group_options()
poses = m._pose_options()
check("体系选项 = 随机 + 4", len(groups) == 5 and groups[0] == R, str(groups))
check("姿势选项 = 随机 + 1439", len(poses) == 1440 and poses[0] == R, str(len(poses)))
check("选项全是字符串", all(isinstance(x, str) for x in poses))
check("随机值在选项里", R in poses)
check("标签里含 ID", any("[" in x and "]" in x for x in poses[1:]))
check("标签能解析回 ID", m._parse_pose_value(poses[1]) in d.index())
check("裸 ID 能解析", m._parse_pose_value("full_sexy_P002_front") == "full_sexy_P002_front")
check("随机串能解析", m._parse_pose_value(R) == R)

print("\n=== 3. 随机确定性 ===")
n = m.MyPoseGallerySelect()
a = n.select_pose(R, R, 42)[1]
b = n.select_pose(R, R, 42)[1]
c = n.select_pose(R, R, 43)[1]
print(f"  seed42={a} / seed42={b} / seed43={c}")
check("同 seed 结果一致", a == b)
check("seed 变化会换姿势", c != a)
check("抽到的是图库真实 ID", a in d.index())

print("\n=== 4. 体系内随机不越界 ===")
for s in systems:
    picked = n.select_pose(s, R, 7)[1]
    row = d.index()[picked]
    check(f"[{s}] seed7 → {picked}", row["体系"] == s, f"实际 {row['体系']}")
    check(f"[{s}] 该体系计数正确", len(d.ids_in_system(s)) > 0)

print("\n=== 5. 新旧兼容 ===")
old = "full_sexy_P002_front"
img, pid, desc = n.select_pose(R, old, 0)
check("旧工作流裸 ID 直接加载", pid == old and img.shape[0] == 1 and desc)
check("输出三元组", isinstance(img, object) and isinstance(pid, str) and isinstance(desc, str))
# 已选具体姿势时 IS_CHANGED 稳定
check("具体姿势 IS_CHANGED 稳定", n.IS_CHANGED(R, old, 1) == n.IS_CHANGED(R, old, 999))
check("随机模式 IS_CHANGED 含 seed", n.IS_CHANGED(R, R, 1) != n.IS_CHANGED(R, R, 2))
# 用标签形式（前端实际写入的值）也要能解析
label = [x for x in poses if x.endswith(f"[{old}]")][0]
check("标签形式 ID 能解析", n.select_pose(R, label, 0)[1] == old)
check("标签形式 IS_CHANGED 稳定", n.IS_CHANGED(R, label, 1) == n.IS_CHANGED(R, label, 999))

print("\n=== 6. 注册 ===")
check("节点 key 独立不冲突", "MyPoseGallerySelect" in m.NODE_CLASS_MAPPINGS)
check("中文显示名", "姿势选择" in m.NODE_DISPLAY_NAME_MAPPINGS["MyPoseGallerySelect"])
it = m.MyPoseGallerySelect.INPUT_TYPES()
check("输入含 pose_group/pose_id/seed",
      "pose_group" in it["required"] and "pose_id" in it["required"] and "seed" in it["optional"])
check("输出与原节点一致",
      m.MyPoseGallerySelect.RETURN_TYPES == ("IMAGE", "STRING", "STRING"))

print(f"\n{'='*50}\n通过 {PASS} / 失败 {FAIL}")
sys.exit(1 if FAIL else 0)
