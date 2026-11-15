# -*- coding: utf-8 -*-
"""Qwen llama TE Skill加载器（分组版）

两级下拉：第一级「skill分组」选分组，第二级「skill选择」只列该组内的 Skill，
解决 31 个条目一拉到底的问题。

设计约定（动手前先读）：
1. 数据 100% 复用 comfyUI-llama-TE/skill_loader.py —— 用 importlib 按文件路径
   加载（目录名带连字符无法常规 import），对原插件只读不改。SKILLS_DIR 由该
   模块内部按自身位置推算，加载后仍指向 comfyUI-llama-TE/skills，天然正确。
2. 输出结构与原 QwenTE_SkillLoader 逐字段一致：
       {"selected": "<skill_id 或 空>", "skills": [发现skills() 原样列表], "inline_file": {...}|None}
   下游 QwenTE_ImageInfer / QwenTE_MultiTurnChat 消费的正是这个 dict，且
   「自动选择」依赖 skills 列表里的 id 字段 —— 所以分组只改前端浏览方式，
   绝不改数据结构。
3. skill id 映射：目录型 skill 的 id 是目录名，单文件型是文件名（含扩展名），
   与 groups.json 里的键必须精确一致；未在分组表里的自动归入「未分类」。
4. 前端二级联动约定抄自本包 widgets.js 的分类选择器（JsonStyleSelector 同款）：
   全量选项（含 "--- 组名 ---" 标题行）必须出现在后端 choices 里，否则前端
   动态过滤后提交队列会报 "Value not in list"。
5. 原插件缺失时本模块降级（不抛异常），避免拖垮整个 MyComfyuiTools 包。
"""

import importlib.util
import json
import os

_THIS_DIR = os.path.dirname(os.path.realpath(__file__))
_ORIGINAL_LOADER = os.path.join(
    os.path.dirname(_THIS_DIR), "comfyUI-llama-TE", "skill_loader.py"
)
_GROUPS_FILE = os.path.join(_THIS_DIR, "qwen_skill_groups.json")

AUTO = "自动选择（按提示词匹配）"
UNCATEGORIZED = "未分类"
GROUP_HEAD_PREFIX = "--- "


def _load_original_loader():
    """按文件路径加载原插件的 skill_loader 模块；失败返回 None（降级运行）。"""
    if not os.path.isfile(_ORIGINAL_LOADER):
        return None
    try:
        spec = importlib.util.spec_from_file_location(
            "_qwen_te_skill_loader", _ORIGINAL_LOADER
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:  # 原包结构变化等
        print(f"[ComfyUI_MyComfyuiTools] 加载 comfyUI-llama-TE/skill_loader.py 失败: {exc}")
        return None


_ql = _load_original_loader()
if _ql is not None:
    发现skills = _ql.发现skills
else:
    def 发现skills():
        return []


def _load_groups():
    """读分组表：{组名: [skill_id, ...]}。读不到返回空表（全部归未分类）。"""
    try:
        with open(_GROUPS_FILE, "r", encoding="utf-8-sig") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            return {}
        return {
            str(name): [str(item) for item in ids]
            for name, ids in data.items()
            if isinstance(ids, list)
        }
    except Exception as exc:
        print(f"[ComfyUI_MyComfyuiTools] 分组表 {qwen_skill_groups_name()} 读取失败: {exc}")
        return {}


def qwen_skill_groups_name():
    return os.path.basename(_GROUPS_FILE)


class QwenTESkill加载器分组版:
    """与原 QwenTE_SkillLoader 等价的加载器，仅把选择方式改成两级下拉。"""

    @classmethod
    def _grouped_skills(cls):
        """返回 (有序组名列表, {组名: [skill记录]})。组序按 groups.json 键序，未分类垫底。"""
        if _ql is None:
            return [], {}
        skills = 发现skills()
        id_to_group = {}
        for group_name, ids in _load_groups().items():
            for skill_id in ids:
                # 同一 id 出现在多个组时以先出现的为准
                id_to_group.setdefault(skill_id, group_name)
        buckets = {}
        for skill in skills:
            group_name = id_to_group.get(skill["id"], UNCATEGORIZED)
            buckets.setdefault(group_name, []).append(skill)
        ordered = [name for name in _load_groups().keys() if name in buckets]
        if UNCATEGORIZED in buckets and UNCATEGORIZED not in ordered:
            ordered.append(UNCATEGORIZED)
        return ordered, buckets

    @classmethod
    def INPUT_TYPES(cls):
        if _ql is None:
            # 降级：原插件不在，给出明确提示而不是让整包崩掉
            return {
                "required": {
                    "skill分组": ([AUTO], {"default": AUTO}),
                    "skill选择": ([AUTO], {"default": AUTO}),
                },
                "hidden": {"skill_folder_path": ("STRING", {"default": ""})},
                "optional": {
                    "加载文件名": ("STRING", {"default": "", "multiline": False}),
                    "加载文件内容": ("STRING", {"default": "", "multiline": True}),
                },
            }

        ordered, buckets = cls._grouped_skills()
        group_options = [AUTO] + ordered
        all_items = [AUTO]
        for group_name in ordered:
            all_items.append(f"{GROUP_HEAD_PREFIX}{group_name} ---")
            for skill in buckets[group_name]:
                all_items.append(skill["label"])

        return {
            "required": {
                "skill分组": (
                    group_options,
                    {"default": AUTO, "tooltip": "先选分组；选「自动选择」则由下游按提示词匹配 Skill"},
                ),
                "skill选择": (
                    all_items,
                    {"default": AUTO, "tooltip": "组内 Skill；--- 开头的行是分组标题，不可选"},
                ),
            },
            "hidden": {"skill_folder_path": _ql.SKILLS_DIR},
            "optional": {
                "加载文件名": ("STRING", {"default": "", "multiline": False}),
                "加载文件内容": ("STRING", {"default": "", "multiline": True}),
            },
        }

    RETURN_TYPES = ("QWEN_TE_SKILL",)
    RETURN_NAMES = ("skill加载器",)
    FUNCTION = "run"
    CATEGORY = "MyCustomNodes/Utils"

    @classmethod
    def _resolve_selected(cls, skill_select):
        """把下拉值解析回 skill id；自动选择/标题行/失效值统一返回空串。

        与原节点一致：既匹配 label（"中文名 [路径]"），也兼容直接给 id。
        值失效（skill 被删、分组表改动后残留）时回退自动选择并打印提示，
        不让队列直接报错。
        """
        value = str(skill_select or "").strip()
        if not value or value == AUTO or value.startswith(GROUP_HEAD_PREFIX):
            return ""
        for skill in 发现skills():
            if skill["label"] == value or skill["id"] == value:
                return skill["id"]
        print(
            f"[ComfyUI_MyComfyuiTools] 未找到 Skill「{value[:80]}」，本次按自动选择处理"
        )
        return ""

    def run(self, skill分组, skill选择="", 加载文件名="", 加载文件内容="", **kwargs):
        # skill分组只影响前端浏览；真正决定 selected 的是 skill选择。
        if _ql is None:
            raise ValueError(
                "分组版 Skill 加载器依赖 comfyUI-llama-TE 插件，"
                f"未找到其 skill_loader.py（期望路径：{_ORIGINAL_LOADER}）"
            )
        inline_file = _ql._规范化内联文件(加载文件名, 加载文件内容)
        selected = self._resolve_selected(skill选择)
        return (
            {
                "selected": selected,
                "skills": 发现skills(),
                "inline_file": inline_file,
            },
        )


NODE_CLASS_MAPPINGS = {
    "MyQwenTESkillLoaderGrouped": QwenTESkill加载器分组版,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "MyQwenTESkillLoaderGrouped": "Qwen llama TE Skill加载器（分组版）",
}
