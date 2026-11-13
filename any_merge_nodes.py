# Any Merge —— 任意类型（同类）多路汇聚节点
#
# 需求（2026-11-13 二哥确认）：
#   * 参照 StringJoiner 的「按需追加空输入口」交互，但不是拼字符串，
#     而是把多路**同一类型**的输入汇聚成一个输出。
#   * 「统一输出」语义 = D：按端口顺序取第一个有值的输入，原样透传。
#     这不是拼接、不是合成 batch、不是打包列表。
#   * 「同一类」由前端强校验保证：第一个连上的类型把整组口锁死，
#     之后不同类型的线直接拒绝；断光所有连线才解锁。
#
# ⚠️ 语义提醒（写进文档也写给使用者）：
#   普通多路直连时 ComfyUI 会执行所有已连线的上游，本节点只「取第一个值」、
#   丢掉其余结果；若上游本身是 lazy / 条件分支，未选中的分支不会被调度。
#   省不省算力取决于上游怎么搭，不取决于本节点。
#   它适合「多路来源选一路 / 分支汇聚」，不负责条件调度。

MAX_SLOTS = 8


class AnyType(str):
    """ComfyUI 通配类型：让后端类型比对永远放行。

    这是社区通用做法（ComfyLiterals / pysssss custom-scripts / easy-use 都这么写）。
    str 子类所以能直接放进 INPUT_TYPES / RETURN_TYPES 的元组里。
    """

    def __ne__(self, __value: object) -> bool:
        return False


ANY = AnyType("*")


class AnyMerge:
    """多路同类型输入 → 一个同类型输出（取第一个非空值）。"""

    @classmethod
    def INPUT_TYPES(cls):
        # 全部放 optional：前端改成「按需追加空端口」后，用户可能只连 any_3
        # 而跳过 any_1；只要有一个口留在 required，后端就会报
        # required_input_missing 把整个节点挂起。
        optional = {
            "any_%d" % i: (ANY, {"forceInput": True})
            for i in range(1, MAX_SLOTS + 1)
        }
        return {"required": {}, "optional": optional}

    @classmethod
    def VALIDATE_INPUTS(cls, **kwargs):
        # 通配类型必须显式放行，否则 ComfyUI 会用返回值的具体类型去反查校验。
        return True

    RETURN_TYPES = (ANY,)
    RETURN_NAMES = ("value",)
    FUNCTION = "merge"
    CATEGORY = "MyCustomNodes/Utils"

    def merge(self, **kwargs):
        # 按端口名字顺序（any_1..any_8）取第一个「不是空值」的输入，原样透传。
        # 不复制、不转换、不合并 —— 类型由上游决定。
        #
        # 「空值」的口径 = is not None。已在 ComfyUI 0.43 执行链路上核实：
        #   · optional 口没连线 → get_input_data() 根本不会把它放进 kwargs，
        #     kwargs.get() 得到 None；
        #   · 连了线但上游没产出 / 被标 missing → 传进来的就是 None；
        #   两种情况都会跳过，继续往后找。
        # ⚠️ 空字符串 ""、0、False、空容器都算**有效值**，不会被跳过：
        #    它们在 STRING / INT / BOOLEAN 类型里是正常输出，跳过反而反直觉。
        #    若以后要改成「空字符串也算空、继续往下找」，在这个判断里加条件即可。
        for i in range(1, MAX_SLOTS + 1):
            value = kwargs.get("any_%d" % i)
            if value is not None:
                return (value,)
        raise ValueError(
            "Any Merge：至少需要接一路输入（当前 8 个口都没连）。"
        )


NODE_CLASS_MAPPINGS = {
    "AnyMerge": AnyMerge,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "AnyMerge": "Any Merge (同类汇聚)",
}
