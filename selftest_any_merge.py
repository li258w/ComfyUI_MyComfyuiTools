"""Any Merge 后端单元测试（无需启动 ComfyUI）

运行：python selftest_any_merge.py
"""
import os
import sys

# 便携版内嵌 Python 的 sys.path 指向 ComfyUI 根目录，不含本插件目录
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import any_merge_nodes as m


def check(name, cond, detail=""):
    if cond:
        print("  [PASS] " + name)
        return True
    print("  [FAIL] " + name + (" → " + detail if detail else ""))
    return False


def main():
    print("\n=== Any Merge 后端 · 单元测试 ===\n")
    ok = True
    spec = m.AnyMerge.INPUT_TYPES()

    print("[用例1] INPUT_TYPES 结构")
    ok &= check("required 为空", spec.get("required") == {}, str(spec.get("required")))
    opt = spec.get("optional", {})
    ok &= check("optional 恰好 8 个口", len(opt) == 8, "实际: " + str(len(opt)))
    ok &= check("端口名是 any_1..any_8",
                list(opt.keys()) == ["any_%d" % i for i in range(1, 9)],
                str(list(opt.keys())))
    ok &= check("每个口都是 forceInput",
                all(v[1].get("forceInput") is True for v in opt.values()))
    ok &= check("每个口的类型都是通配 ANY",
                all(v[0] == m.ANY for v in opt.values()))

    print("\n[用例2] 通配类型行为")
    ok &= check("ANY == '*'", m.ANY == "*")
    ok &= check("ANY 与任意类型比较都不等失败（__ne__ 恒 False）",
                (m.ANY != "IMAGE") is False and (m.ANY != "LATENT") is False)
    ok &= check("VALIDATE_INPUTS 放行", m.AnyMerge.VALIDATE_INPUTS(a=1) is True)
    ok &= check("RETURN_TYPES 是 (ANY,)", m.AnyMerge.RETURN_TYPES == (m.ANY,))
    ok &= check("FUNCTION / CATEGORY 正确",
                m.AnyMerge.FUNCTION == "merge" and m.AnyMerge.CATEGORY == "MyCustomNodes/Utils")

    print("\n[用例3] 透传语义：按端口顺序取第一个非 None")
    n = m.AnyMerge()
    a, b, c = object(), object(), object()
    ok &= check("只有 any_1 有值 → 返回它", n.merge(any_1=a)[0] is a)
    ok &= check("any_1 有值时不看后面的", n.merge(any_1=a, any_2=b)[0] is a)
    ok &= check("跳号：any_1 空、any_3 有值 → 返回 any_3",
                n.merge(any_1=None, any_3=c)[0] is c)
    ok &= check("值原样透传（不复制不转换）",
                n.merge(any_2=b)[0] is b)

    print("\n[用例4] 常见数据类型都能透传")
    ok &= check("字符串", n.merge(any_1="提示词")[0] == "提示词")
    ok &= check("列表（模拟 IMAGE batch）", n.merge(any_1=[1, 2, 3])[0] == [1, 2, 3])
    ok &= check("字典（模拟 LATENT）", n.merge(any_1={"samples": 1})[0] == {"samples": 1})
    ok &= check("0 / False / 空串 也算有效值（只排除 None）",
                n.merge(any_1=0)[0] == 0 and n.merge(any_1=False)[0] is False
                and n.merge(any_1="")[0] == "")

    print("\n[用例5] 全空时给出明确报错")
    try:
        n.merge()
        ok &= check("应该抛 ValueError", False, "没抛异常")
    except ValueError as e:
        ok &= check("抛 ValueError 且信息可读", "至少需要接一路输入" in str(e), str(e))

    print("\n[用例6] 注册映射")
    ok &= check("NODE_CLASS_MAPPINGS 有 AnyMerge",
                m.NODE_CLASS_MAPPINGS.get("AnyMerge") is m.AnyMerge)
    ok &= check("显示名已设置", "AnyMerge" in m.NODE_DISPLAY_NAME_MAPPINGS)

    print("\n=== 结果 ===")
    print("全部通过 ✅" if ok else "有用例失败 ❌")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
