# -*- coding: utf-8 -*-
"""姿势选择 Pro（两级体系 + 随机 + 悬停预览）

从 li258w/comfyui-aicg3d-PoseSwap fork 的 pose_data.py 派生，
只读复用原插件的 library/ 图库（128M，不复制、不修改原插件）。

节点 key: MyPoseGallerySelect — 独立新节点，不与原插件 PoseQwen21PoseSelect 冲突。
工作流里删掉旧的「姿势姿态控制」，换成这个即可，输出接口完全一致
（pose_image / pose_id / description），可直接接原换姿节点。

功能：
- 一级「姿势体系」：4 个体系 + 随机
- 二级「姿势选择」：1439 个具体姿势（含视角）+ 随机
- 随机在点运行时按 seed 抽取，同 seed 可复现；seed 设 randomize 则每次换
- 前端悬停二级选项弹出缩略图预览（js/pose_gallery_pro.js）
"""
from __future__ import annotations

import random
import re

import torch

from . import pose_gallery_data as data

RANDOM_CHOICE = "随机（每次运行抽）"
_ID_IN_LABEL = re.compile(r"\[([^\]]+)\]\s*$")


def _group_options():
    try:
        return [RANDOM_CHOICE] + data.systems()
    except Exception:
        return [RANDOM_CHOICE]


def _pose_label(row):
    """下拉显示 = 唯一字符串。ComfyUI 校验是 `值 in 选项列表`，
    所以不能传 (label, value) 二元组（会永远比不中报 Value not in list），
    只能把 ID 编进标签，后端再用正则取出来。"""
    return (f"{row.get('姿势编号', '')} {row.get('姿势名称', '')} · "
            f"{row.get('角度', '')}  [{row['id']}]")


def _pose_options():
    try:
        return [RANDOM_CHOICE] + [_pose_label(row) for row in data.records()]
    except Exception:
        return [RANDOM_CHOICE]


def _parse_pose_value(value):
    """把下拉标签 / 裸 ID / 随机串统一解析成 ID（或 RANDOM_CHOICE）。"""
    s = str(value or "").strip()
    if not s or s == RANDOM_CHOICE:
        return RANDOM_CHOICE
    m = _ID_IN_LABEL.search(s)
    if m:
        return m.group(1).strip()
    return s  # 旧工作流手填的裸 ID


class MyPoseGallerySelect:
    CATEGORY = "MyCustomNodes/Image"
    DESCRIPTION = (
        "姿势选择 Pro：一级体系 / 二级姿势两级下拉，都支持随机；"
        "输出与原「姿势姿态控制」一致，可直接换掉旧节点。"
    )

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "pose_group": (_group_options(), {
                    "default": RANDOM_CHOICE,
                    "tooltip": "一级：姿势体系。选随机则每次运行先抽体系。",
                }),
                "pose_id": (_pose_options(), {
                    "default": RANDOM_CHOICE,
                    "tooltip": "二级：具体姿势（含视角）。选随机则在所选体系内抽；悬停选项可看缩略图。",
                }),
            },
            "optional": {
                "seed": ("INT", {
                    "default": 0, "min": 0, "max": 4294967295,
                    "control_after_generate": True,
                    "tooltip": "随机种子。同 seed 抽到的姿势固定；设 randomize 每次运行换。仅随机模式生效。",
                }),
            },
        }

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("pose_image", "pose_id", "description")
    FUNCTION = "select_pose"

    @classmethod
    def IS_CHANGED(cls, pose_group, pose_id, seed=0):
        pid = _parse_pose_value(pose_id)
        # 二级选了具体姿势 → 结果已定死，一级随机/seed 都不该让它重算。
        # 只有二级也是「随机」时，才让 seed 参与签名（点运行抽新姿势、同 seed 可复现）。
        if pid != RANDOM_CHOICE:
            return f"fixed:{pid}"
        return f"random:{pose_group}|{pid}|{int(seed)}"

    @classmethod
    def VALIDATE_INPUTS(cls, **kwargs):
        # 图库文件不在时给出明确提示；值本身不再二元组校验（选项是纯字符串标签）
        missing = data.LIBRARY / "data" / "pose-zh.json"
        if not missing.is_file():
            return f"姿势图库缺失：{missing}（需要先安装 comfyui-aicg3d-PoseSwap 插件）"
        return True

    def select_pose(self, pose_group, pose_id, seed=0):
        library = data.LIBRARY
        pid = _parse_pose_value(pose_id)

        # 具体 ID：直接加载（兼容旧工作流 / 手工填裸 ID）
        if pid != RANDOM_CHOICE and data.find_pose(library, pid) is not None:
            return (data.load_pose_image(library, pid), pid,
                    data.pose_description(library, pid))

        # 随机模式：一级随机先抽体系，二级在该体系内抽具体姿势
        rng = random.Random(int(seed) & 0xFFFFFFFF)
        system = str(pose_group).strip()
        if system == RANDOM_CHOICE or not system:
            systems = data.systems()
            if not systems:
                raise ValueError("姿势图库里没有可用的体系")
            system = rng.choice(systems)
        pool = data.ids_in_system(system)
        if not pool:
            raise ValueError(f"体系「{system}」下没有姿势")
        chosen = rng.choice(pool)
        return (data.load_pose_image(library, chosen), chosen,
                data.pose_description(library, chosen))


NODE_CLASS_MAPPINGS = {"MyPoseGallerySelect": MyPoseGallerySelect}
NODE_DISPLAY_NAME_MAPPINGS = {"MyPoseGallerySelect": "姿势选择 Pro · 两级/随机/悬停预览"}
