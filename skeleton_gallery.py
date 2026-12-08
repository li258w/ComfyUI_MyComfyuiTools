# -*- coding: utf-8 -*-
"""姿势骨架选择 Pro（两级体系 + 随机 + 悬停预览）

与 `MyPoseGallerySelect` 的区别：那个读的是 3D mannequin 原图（白底线稿），
这个读的是 `batch_line2pose.py` 生成的 **OpenPose 骨架图**（黑底彩线），
可以直接喂给任何 pose ControlNet。

节点 key: MySkeletonGallerySelect
输出：skeleton_image / skeleton_id / description
前端悬停预览：js/skeleton_gallery.js（走 /mycomfyuitools/skeleton/preview）
"""
from __future__ import annotations

import random
import re

from . import skeleton_gallery_data as data

RANDOM_CHOICE = "随机（每次运行抽）"
ALL_CATEGORIES = "全部分类"
_ID_IN_LABEL = re.compile(r"\[([^\]]+)\]\s*$")
_COUNT_SUFFIX = re.compile(r"（\d+）\s*$")


def _unavailable_label():
    return f"（骨架库为空）{data.root()}"


def _group_options():
    try:
        systems = data.systems()
        if systems:
            c = data.counts()
            return [RANDOM_CHOICE] + [f"{s}（{c.get(s, 0)}）" for s in systems]
    except Exception:
        pass
    return [RANDOM_CHOICE, _unavailable_label()]


def _category_options():
    """细分类是跨体系的（站姿/坐姿/趴卧 在多个体系里都有），所以选项用全库并集。"""
    try:
        ordered, counts = data.category_counts()
        if ordered:
            return [ALL_CATEGORIES] + [f"{c}（{counts[c]}）" for c in ordered]
    except Exception:
        pass
    return [ALL_CATEGORIES]


def _strip_count(value, default=""):
    s = str(value or "").strip()
    if not s or s == RANDOM_CHOICE or s.startswith("（骨架库为空）"):
        return default
    return _COUNT_SUFFIX.sub("", s).strip()


def _group_to_system(value):
    """把「上半身单人（400）」这类带数量的标签还原成裸体系名。"""
    return _strip_count(value, default="")


def _category_to_name(value):
    """把「可爱系（125）」还原成「可爱系」；「全部分类」返回空串。"""
    name = _strip_count(value, default="")
    if name == ALL_CATEGORIES:
        return ""
    return name


def _parse_id(value):
    s = str(value or "").strip()
    if not s or s == RANDOM_CHOICE or s.startswith("（骨架库为空）"):
        return RANDOM_CHOICE
    m = _ID_IN_LABEL.search(s)
    if m:
        return m.group(1).strip()
    return s  # 兼容手填裸 id


class MySkeletonGallerySelect:
    CATEGORY = "MyCustomNodes/Image"
    DESCRIPTION = (
        "姿势骨架选择 Pro：一级体系 / 二级具体骨架，都支持随机；"
        "输出黑底 OpenPose 骨架图，可直接接 pose ControlNet。"
    )

    @classmethod
    def INPUT_TYPES(cls):
        # 三个参数全部用 STRING 而不是 COMBO —— 骨架库是分批增量的
        # （上半身 393 / 标准系 365 / 性感系 399…），COMBO 的选项在服务启动时
        # 固化进节点定义，新增的图不重启就选不到，而且前端面板写回的值会校验失败。
        # 交互全部由前端三栏面板承担（js/skeleton_gallery.js），这里的值只是载体。
        return {
            "required": {
                "skeleton_group": ("STRING", {
                    "default": "",
                    "multiline": False,
                    "tooltip": "体系名（如「全身单人・标准系」）。留空=每次随机一个体系。"
                               "点节点上的「选择骨架」按钮选更省事。",
                }),
                "skeleton_category": ("STRING", {
                    "default": "",
                    "multiline": False,
                    "tooltip": "细分类（如「可爱系」）。留空或填「全部分类」= 不限；"
                               "随机时在该分类内抽。",
                }),
                "skeleton_id": ("STRING", {
                    "default": "",
                    "multiline": False,
                    "tooltip": "具体骨架 id（体系/文件名）。留空=按 体系→分类 逐级随机。",
                }),
            },
            "optional": {
                "seed": ("INT", {
                    "default": 0, "min": 0, "max": 4294967295,
                    "control_after_generate": True,
                    "tooltip": "随机种子。同 seed 抽到的骨架固定；设 randomize 每次运行换。仅随机模式生效。",
                }),
                "library_root": ("STRING", {
                    "default": "",
                    "tooltip": "留空用默认 G 盘骨架库；填其它路径可临时切换。",
                }),
            },
            # 用来隔离画布上多个骨架节点的随机预览广播
            "hidden": {"unique_id": "UNIQUE_ID"},
        }

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("skeleton_image", "skeleton_id", "description")
    FUNCTION = "select_skeleton"

    @classmethod
    def IS_CHANGED(cls, skeleton_group, skeleton_category=ALL_CATEGORIES,
                   skeleton_id="", seed=0, library_root="", unique_id=None):
        sid = _parse_id(skeleton_id)
        if sid != RANDOM_CHOICE:
            return f"fixed:{sid}|{library_root}"
        return f"random:{skeleton_group}|{skeleton_category}|{sid}|{int(seed)}|{library_root}"

    @classmethod
    def VALIDATE_INPUTS(cls, skeleton_group="", skeleton_category=ALL_CATEGORIES,
                        skeleton_id="", seed=0, library_root="", unique_id=None):
        if library_root:
            data.set_root(library_root)
        if not data.exists():
            return (f"骨架库目录不存在：{data.root()}\n"
                    "请先用 batch_line2pose.py 生成，或在 library_root 里填正确路径。")
        if not data.ids_in_system():
            return f"骨架库里还没有骨架图：{data.root()}（四个体系目录都是空的）"
        return True

    @staticmethod
    def _notify_selected(chosen, unique_id=None):
        """（已停用）原用于把抽中的骨架广播给前端。

        实测：ComfyUI 新版前端对后端 send_sync 的自定义事件会报
        "Unknown message type mycomfyuitools.selected" 并直接丢弃，
        api.addEventListener 收不到。因此随机预览改由前端主动请求
        /mycomfyuitools/skeleton/random 接口实现，这里不再发送，避免日志刷噪音。
        方法保留（签名不变），以防将来要恢复事件通道。
        """
        return

    def select_skeleton(self, skeleton_group, skeleton_category=ALL_CATEGORIES,
                        skeleton_id="", seed=0, library_root="", unique_id=None):
        if library_root:
            data.set_root(library_root)

        sid = _parse_id(skeleton_id)
        if sid != RANDOM_CHOICE and sid in data.index():
            return {"ui": {"skeleton_id": [sid]},
                    "result": (data.load_image(sid), sid, data.description(sid))}

        rng = random.Random(int(seed) & 0xFFFFFFFF)

        system = _group_to_system(skeleton_group)
        category = _category_to_name(skeleton_category)

        if not system:
            # 体系随机。注意：指定了分类时要在**全库该分类**里抽（跨体系），
            # 不能先随机体系再求交集——那样抽到不含该分类的体系就会退化成"该体系全部"，
            # 跟用户选「可爱系」的意图不符（2026-11-28 修）。
            if category:
                pool = data.ids_in_category("", category)
                if not pool:
                    pool = data.ids_in_system()
            else:
                systems = data.systems()
                if not systems:
                    raise ValueError(f"骨架库里没有可用的体系：{data.root()}")
                pool = data.ids_in_system(rng.choice(systems))
        else:
            pool = data.ids_in_category(system, category) if category else data.ids_in_system(system)
            if not pool:
                # 该体系下没有这个分类 → 退化为该体系全部
                pool = data.ids_in_system(system)

        if not pool:
            raise ValueError(f"骨架库里没有可用的骨架图：{data.root()}")

        chosen = rng.choice(pool)
        # 把真正抽中的 id 通过 ui 回传前端（官方 executed 事件通道）。
        # 前端据此把预览换成"本次实际抽中"的那张——不受 seed 是否被
        # control_after_generate 改动的影响，永远和输出一致。
        return {"ui": {"skeleton_id": [chosen]},
                "result": (data.load_image(chosen), chosen, data.description(chosen))}


NODE_CLASS_MAPPINGS = {"MySkeletonGallerySelect": MySkeletonGallerySelect}
NODE_DISPLAY_NAME_MAPPINGS = {"MySkeletonGallerySelect": "姿势骨架选择 Pro · 三级/随机/悬停预览"}
