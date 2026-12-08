# -*- coding: utf-8 -*-
"""Style Selector 自测：多标签分类下拉 + 旧工作流兼容。

用法：在插件目录下 `python selftest_style.py`
退出码非 0 表示有失败项。

2026-11-03：styles.json 42 条改为 clothing 式**多标签**体系（21 个标签分四组，
每条挂 1~4 个，平均 2.74 个），节点由单级下拉改为「分类 + 风格」两级。
本脚本覆盖三条主线：
1) 多标签：一条风格要在它挂的**每一个**分类下都选得到（这是标签体系的核心价值）
2) 基本逻辑：分类内随机、三种输出模式、兜底
3) 旧工作流：改造前的 6 项 widgets_values 按位置填充会整体错一位，需能识别还原
"""

import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from selector_nodes import StyleSelector  # noqa: E402

FAILS = []
PASSED = [0]


def ck(name, cond, extra=""):
    if cond:
        PASSED[0] += 1
        print("PASS " + name)
    else:
        FAILS.append(name)
        print("FAIL " + name + ((" | " + str(extra)) if extra else ""))


def clean(s):
    """节点输出末尾会自动补 ', '（视为提示词片段），比较前先剥掉。"""
    return s.strip().rstrip(",;").strip()


DATA = json.loads(open(os.path.join(HERE, "json", "styles.json"), "rb").read().decode("utf-8"))
KEYS = list(DATA.keys())
DESCS = [v["描述"] for v in DATA.values()]
DESC2KEY = {v["描述"]: k for k, v in DATA.items()}
DESC2TAGS = {v["描述"]: v["分类"] for v in DATA.values()}

GROUPS = {
    # v2.19 并入 CLIO 时新增 4 类；2026-12-04 CLIO 条目的 7 个一级分类统一加 -Clio 后缀，
    # 原 4 个纯 CLIO 标签（3D渲染/漫画连环/动画卡通/平面设计）已被 -Clio 版本替换
    "画面类型": ["电影影像", "摄影写实", "绘画艺术", "插画动漫", "场景设定", "商业画册",
                "绘画艺术-Clio", "插画动漫-Clio", "摄影写实-Clio", "3D渲染-Clio",
                "漫画连环-Clio", "动画卡通-Clio", "平面设计-Clio"],
    "风格取向": ["写实向", "复古", "未来科技", "暗黑哥特", "甜美梦幻", "优雅奢华"],
    "色调光影": ["高饱和", "低饱和柔光", "黑白高反差", "暖调", "冷调"],
    "地域文化": ["日系", "韩系", "港风", "东方美学"],
    "来源库": ["CLIO 风格库"],
}
ALL_TAGS = [t for g in GROUPS.values() for t in g]
N_TAGS = len(ALL_TAGS)
N_ITEMS = len(DATA)

node = StyleSelector()

def pt(*a, **kw):
    """process_text 现在正常路径返回 {"ui":..., "result":(...)}；这里统一取 result 元组。"""
    out = StyleSelector.process_text(node, *a, **kw)
    if isinstance(out, dict):
        return out.get("result", ("",))
    return out

spec = StyleSelector.INPUT_TYPES()
req = spec["required"]

# ---------- 1. 两级下拉结构 ----------
print("\n--- 两级下拉结构 ---")
ck("有 category_select", "category_select" in req)
ck("有 item_select", "item_select" in req)
ck("不再有旧的 style_select", "style_select" not in req)

cat_options = req["category_select"][0]
for c in ["无 (None)", "随机 (Random)", "自定义 (Custom)"] + ALL_TAGS:
    ck("分类选项含 " + c, c in cat_options)
ck("分类选项数 = 3 + %d 个标签" % N_TAGS, len(cat_options) == 3 + N_TAGS, len(cat_options))

item_options = req["item_select"][0]
missing = [d for d in DESCS if d not in item_options]
ck("item_select 覆盖全部 %d 条" % len(DESCS), not missing, missing[:3])
heads = [x for x in item_options if x.startswith("--- ")]
ck("分类标题行 %d 个" % N_TAGS, len(heads) == N_TAGS, len(heads))
ck("分类标题与实际标签集合一致",
   sorted(h.replace("--- ", "").replace(" ---", "") for h in heads) == sorted(ALL_TAGS), heads[:5])

# ---------- 2. 多标签：归属映射 ----------
print("\n--- 多标签归属 ---")
cat_map = node._ensure_category_items_map()
ck("映射含 %d 类" % N_TAGS, len(cat_map) == N_TAGS, len(cat_map))
ck("映射类别与标签集合一致", set(cat_map.keys()) == set(ALL_TAGS))

# 每条风格都要出现在它挂的每一个分类里
missing_in_cat = []
for desc, tags in DESC2TAGS.items():
    for t in tags:
        if desc not in cat_map.get(t, []):
            missing_in_cat.append((desc[:12], t))
ck("每条风格都在它的每个分类下", not missing_in_cat, missing_in_cat[:3])

# 反向：分类里的每一条都必须确实挂了这个标签
bad_owner = []
for cat, items in cat_map.items():
    for d in items:
        if cat not in DESC2TAGS.get(d, []):
            bad_owner.append((d[:12], cat))
ck("分类内无错挂条目", not bad_owner, bad_owner[:3])

ck("引用总数 = 标签引用数", sum(len(v) for v in cat_map.values()) == sum(len(t) for t in DESC2TAGS.values()),
   sum(len(v) for v in cat_map.values()))

# 多标签的核心场景：同一条风格从不同分类都能选到，输出一致
print("\n   多入口验证（王家卫挂在 4 个分类下）：")
WONG_DESC = "王家卫电影风格，霓虹夜色、抽帧动态模糊、高饱和红绿蓝、潮湿孤独的九十年代香港氛围"
WONG_KEY = "wong_kar_wai_style"
for entry_cat in DESC2TAGS[WONG_DESC]:
    out = pt("", entry_cat, WONG_DESC, "Key", "", "", 0)
    ck("从「%s」进入选中王家卫" % entry_cat, clean(out[0]) == WONG_KEY, repr(out[0]))

# ---------- 3. 具体条目 / 三种输出模式 ----------
print("\n--- 输出模式 ---")
INK_DESC = "照片级写实漫画水墨混合风，锐利墨线结构叠照片级写实渲染"

out = pt("", "绘画艺术", INK_DESC, "Key", "", "", 0)
ck("Key 模式输出 key", clean(out[0]) == "photorealistic_comic_inkwash_hybrid", repr(out[0]))

out = pt("", "绘画艺术", INK_DESC, "提示词", "", "", 0)
ck("提示词模式输出英文", "comic-illustration" in out[0], out[0][:70])
ck("提示词模式不含中文描述", "锐利墨线结构叠" not in out[0], out[0][:70])

out = pt("", "绘画艺术", INK_DESC, "描述+提示词", "", "", 0)
ck("描述+提示词模式两者都有",
   "锐利墨线结构叠" in out[0] and "comic-illustration" in out[0], out[0][:80])

# ---------- 4. 无 / 随机 / 自定义 ----------
print("\n--- 无 / 随机 / 自定义 ---")
out = pt("前置测试", "无 (None)", "[隐藏]", "Key", "", "", 0)
ck("无 → 只输出前置文本", out[0] == "前置测试, ", repr(out[0]))

out = pt("", "自定义 (Custom)", "[隐藏]", "Key", "", "手写的风格文本", 0)
ck("自定义 → 透传文本", "手写的风格文本" in out[0], repr(out[0]))

a = pt("", "随机 (Random)", "[隐藏]", "Key", "", "", 123)[0]
b = pt("", "随机 (Random)", "[隐藏]", "Key", "", "", 123)[0]
ck("全库随机同 seed 稳定", a == b, (a, b))
ck("全库随机结果在库内", clean(a) in DATA, repr(a))

# ---------- 5. 分类内随机 ----------
print("\n--- 分类内随机 ---")
for cat in ["商业画册", "港风", "黑白高反差"]:
    expect = {DESC2KEY[d] for d in cat_map[cat]}
    ok = True
    for s in range(1, 12):
        o = clean(pt("", cat, "*全部* (随机)", "Key", "", "", s)[0])
        if o not in expect:
            ok = False
            print("  「%s」越界: %r" % (cat, o))
    ck("「%s」分类内随机只落本类（%d 条）" % (cat, len(expect)), ok)

a = pt("", "商业画册", "*全部* (随机)", "Key", "", "", 99)[0]
b = pt("", "商业画册", "*全部* (随机)", "Key", "", "", 99)[0]
ck("分类内随机同 seed 稳定", a == b, (a, b))

# ---------- 6. 旧工作流兼容（核心） ----------
print("\n--- 旧工作流兼容（6 项参数错位还原）---")
out = pt("", WONG_DESC, "Key", "", "", 0)
ck("旧格式·Key 模式还原", clean(out[0]) == WONG_KEY, repr(out[0]))

out = pt("", INK_DESC, "提示词", "", "", 0)
ck("旧格式·提示词模式还原", "comic-illustration" in out[0], out[0][:70])

out = pt("前缀", WONG_DESC, "Key", "", "", 0)
ck("旧格式·保留前置文本", out[0].startswith("前缀"), repr(out[0][:20]))

out = pt("旧前缀", "无 (None)", "[隐藏]", "Key", "", "", 0)
ck("旧格式·无 → 只输出前置", out[0] == "旧前缀, ", repr(out[0]))

# ---------- 7. 兜底 ----------
print("\n--- 兜底 ---")
out = pt("", "不存在的分类", "[隐藏]", "Key", "", "", 0)
ck("未知分类不崩溃", isinstance(out[0], str))

out = pt("", "电影影像", "已删除的风格描述", "Key", "", "", 0)
ck("分类内选了不存在的条目不崩溃", isinstance(out[0], str), repr(out[0]))

out = pt("", "电影影像", "[隐藏]", "Key", "", "", 0)
ck("item 为[隐藏]时取该分类首项", clean(out[0]) in DATA, repr(out[0]))

# ---------- 8. 数据卫生（多标签） ----------
print("\n--- 数据卫生 ---")
ck("条目数 = %d（数据驱动）" % N_ITEMS, len(DATA) == N_ITEMS, len(DATA))
ck("描述唯一", len(DESCS) == len(set(DESCS)))
ck("每条都有分类", all(v.get("分类") for v in DATA.values()))
ck("每条 1~4 个标签", all(1 <= len(v.get("分类", [])) <= 4 for v in DATA.values()),
   dict(collections.Counter(len(v["分类"]) for v in DATA.values())))
ck("无未知标签", all(t in ALL_TAGS for v in DATA.values() for t in v["分类"]),
   sorted({t for v in DATA.values() for t in v["分类"]} - set(ALL_TAGS)))
ck("无重复标签", all(len(set(v["分类"])) == len(v["分类"]) for v in DATA.values()))
ck("首标签必在画面类型组",
   all(v["分类"][0] in GROUPS["画面类型"] for v in DATA.values()))
ck("标签总数 %d 且全部用上" % N_TAGS,
   set(t for v in DATA.values() for t in v["分类"]) == set(ALL_TAGS),
   sorted(set(ALL_TAGS) - {t for v in DATA.values() for t in v["分类"]}))
# CLIO 条目描述不能有半角斜杠：ComfyUI combo 会把 `/` 当路径分隔、渲染成"文件夹"
# （原有 43 条里 dreamy_pastel_elegance 有一条含 `/`，但已被旧工作流引用，
#   改了会失配，且它实际没被分组，所以只检查 clio_ 条目）
_clio_all = {k: v for k, v in DATA.items() if k.startswith("clio_")}
_bad_slash = [v["描述"] for v in _clio_all.values() if "/" in v["描述"] or "\\" in v["描述"]]
ck("CLIO 描述无半角斜杠", not _bad_slash, _bad_slash[:3])
# CLIO 条目必须都挂上缩略图且文件真实存在
_thumbs = os.path.join(HERE, "..", "clio-style-node", "gallery", "krea2", "thumbs")
_missing_thumb = [k for k, v in _clio_all.items()
                  if not v.get("缩略图") or not os.path.isfile(os.path.join(_thumbs, v["缩略图"]))]
ck("CLIO 条目缩略图齐全且文件存在", not _missing_thumb, _missing_thumb[:3])
raw = open(os.path.join(HERE, "json", "styles.json"), "rb").read()
ck("CRLF 纯净", raw.count(b"\n") == raw.count(b"\r\n") and raw.count(b"\r\n") > 0)

print("\n" + "=" * 46)
print("RESULT: %d passed, %d failed" % (PASSED[0], len(FAILS)))
if FAILS:
    print("FAILED:", FAILS)
    sys.exit(1)
print("ALL PASS")
