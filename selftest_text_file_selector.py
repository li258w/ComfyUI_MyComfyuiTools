# -*- coding: utf-8 -*-
"""文本行读取节点自测：python selftest_text_file_selector.py"""
import importlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
m = importlib.import_module("ComfyUI_MyComfyuiTools.text_file_nodes")

PASS, FAIL = 0, 0


def check(label, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {label}")
    else:
        FAIL += 1
        print(f"  ✗ {label} {extra}")


tmp = tempfile.mkdtemp()
# 1..8 行：1,2 正文；3 空；4 #注释；5 //注释；6,7,8 正文
p = os.path.join(tmp, "a.txt")
with open(p, "w", encoding="utf-8") as f:
    f.write("第一行\n第二行\n\n# 注释\n// 注释\n第五行\n第六行\n第七行\n")

n = m.MyTextLineSelector()

print("=== 1. 读文件与跳过规则 ===")
rows = m.load_lines(p, True, True)
check("跳过空行+注释后是 1,2,6,7,8", [r[0] for r in rows] == [1, 2, 6, 7, 8], str([r[0] for r in rows]))
check("全不跳 = 8 行", len(m.load_lines(p, False, False)) == 8)
check("只跳空行 = 7 行", len(m.load_lines(p, True, False)) == 7)
check("只跳注释 = 6 行", len(m.load_lines(p, False, True)) == 6)
check("行文本正确", rows[2][1] == "第五行", rows[2][1])

print("\n=== 2. 选择模式 ===")
for want, expect in [(1, "第一行"), (2, "第二行"), (6, "第五行"), (8, "第七行")]:
    t, no = n.get_line(p, m.MODE_SELECT, line_index=want)["result"]
    check(f"第{want}行 → {t}", t == expect and no == want)
for bad in (3, 4, 5):
    try:
        n.get_line(p, m.MODE_SELECT, line_index=bad)
        check(f"第{bad}行应报错", False)
    except ValueError:
        check(f"第{bad}行（空/注释）正确报错", True)

print("\n=== 3. 随机模式 ===")
picks = {n.get_line(p, m.MODE_RANDOM, seed=s)["result"][1] for s in range(60)}
check("随机只在有效行里取", picks <= {1, 2, 6, 7, 8}, str(picks))
check("随机确实在变", len(picks) >= 3, str(picks))
same = n.get_line(p, m.MODE_RANDOM, seed=7)["result"][1] == n.get_line(p, m.MODE_RANDOM, seed=7)["result"][1]
check("同 seed 可复现", same)

print("\n=== 4. 顺序模式 ===")
seq = [n.get_line(p, m.MODE_SEQUENCE, unique_id="A")["result"][1] for _ in range(6)]
check("全范围循环 1,2,6,7,8,1", seq == [1, 2, 6, 7, 8, 1], str(seq))
seq2 = [n.get_line(p, m.MODE_SEQUENCE, start_line=6, end_line=8, unique_id="B")["result"][1] for _ in range(4)]
check("范围 6-8 循环", seq2 == [6, 7, 8, 6], str(seq2))
n.get_line(p, m.MODE_SEQUENCE, unique_id="C")
n.get_line(p, m.MODE_SEQUENCE, unique_id="C")
r = n.get_line(p, m.MODE_SEQUENCE, reset_sequence=True, unique_id="C")["result"][1]
check("重置回到起始行", r == 1, str(r))
check("不同节点互不干扰", n.get_line(p, m.MODE_SEQUENCE, unique_id="D")["result"][1] == 1)

print("\n=== 5. 边界与异常 ===")
try:
    m.load_lines("", True, True); check("空路径应报错", False)
except ValueError: check("空路径正确报错", True)
try:
    m.load_lines(os.path.join(tmp, "nope.txt"), True, True); check("不存在应报错", False)
except ValueError: check("文件不存在正确报错", True)
empty = os.path.join(tmp, "empty.txt")
open(empty, "w", encoding="utf-8").close()
only_comment = os.path.join(tmp, "c.txt")
open(only_comment, "w", encoding="utf-8").write("# a\n\n# b\n")
# 空文件 / 全被过滤：get_line 要在三种模式下都给友好报错（不能 IndexError）
for label, path in [("空文件", empty), ("全被过滤", only_comment)]:
    for mode in (m.MODE_SELECT, m.MODE_RANDOM, m.MODE_SEQUENCE):
        try:
            n.get_line(path, mode, line_index=1)
            check(f"{label}+{mode} 应报错", False)
        except ValueError as e:
            check(f"{label}+{mode[:4]} 正确报错", "没有可用的行" in str(e), str(e)[:50])
try:
    n.get_line(p, m.MODE_RANDOM, start_line=100, end_line=200); check("范围无行应报错", False)
except ValueError: check("范围无行正确报错", True)

print("\n=== 6. 编码兼容（GBK 中文）===")
gbk = os.path.join(tmp, "gbk.txt")
with open(gbk, "w", encoding="gbk") as f:
    f.write("中文一行\n中文二行\n")
try:
    rr = m.load_lines(gbk, True, True)
    check("GBK 能正确读", len(rr) == 2 and rr[0][1] == "中文一行", str(rr))
except Exception as e:
    check("GBK 能正确读", False, str(e))

print("\n=== 7. 注册与输出 ===")
check("节点注册", "MyTextLineSelector" in m.NODE_CLASS_MAPPINGS)
check("中文显示名", "文本行读取" in m.NODE_DISPLAY_NAME_MAPPINGS["MyTextLineSelector"])
check("输出 STRING+INT", m.MyTextLineSelector.RETURN_TYPES == ("STRING", "INT"))
it = m.MyTextLineSelector.INPUT_TYPES()
check("三模式选项", list(it["required"]["mode"][0]) == [m.MODE_RANDOM, m.MODE_SEQUENCE, m.MODE_SELECT])
check("有起止行", "start_line" in it["required"] and "end_line" in it["required"])
check("有 skip_empty/skip_comments", "skip_empty" in it["required"] and "skip_comments" in it["required"])

print(f"\n{'='*50}\n通过 {PASS} / 失败 {FAIL}")
sys.exit(1 if FAIL else 0)
