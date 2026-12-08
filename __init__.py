from .selector_nodes import (
    StyleSelector, ClothingSelector, PoseSelector,
    HairstylesSelector, EyeColorsSelector, BackgroundSelector,
    BodyTypesSelector, PlaceSelector, HairColorSelector, PhotoTypeSelector,
    CompositionSelector,
    ShoesSelector,
    ExpressionSelector,
    AccessorySelector,
    StringJoiner,
    serialize_input_types
)

# --- 图片加载器模块（v2.5 新增）：文件夹队列读图 + 确认后删除 ---
from .image_loader_nodes import (
    NODE_CLASS_MAPPINGS as _IMAGE_LOADER_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _IMAGE_LOADER_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- 随机整数模块（v2.6 新增）：随机 / 顺序(带步长) / 固定 ---
from .random_int_nodes import (
    NODE_CLASS_MAPPINGS as _RANDOM_INT_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _RANDOM_INT_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- 分辨率选择模块（v2.7 新增）：预设 / 自定义 宽高 ---
from .resolution_nodes import (
    NODE_CLASS_MAPPINGS as _RESOLUTION_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _RESOLUTION_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- LoRA 多列强度对比 + 人脸相似度模块（v2.11 从 aq-lora-strength-test 并入）---
from .lora_strength_nodes import (
    NODE_CLASS_MAPPINGS as _LORA_STRENGTH_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _LORA_STRENGTH_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- Any Merge（v2.14）：任意类型（同类）多路汇聚，取第一个非空值透传 ---
from .any_merge_nodes import (
    NODE_CLASS_MAPPINGS as _ANY_MERGE_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _ANY_MERGE_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- Qwen llama TE Skill 加载器（分组版）（v2.15）：
#     两级下拉按分组选择 comfyUI-llama-TE/skills 里的 skill，
#     数据按文件路径加载自原插件（只读不改），输出结构与原节点逐字段一致 ---
from .qwen_skill_menu_nodes import (
    NODE_CLASS_MAPPINGS as _QWEN_SKILL_MENU_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _QWEN_SKILL_MENU_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- 智能调整尺寸并填充（v2.16）：骨骼图先裁空白再等比缩放，横转竖不缩成一小坨 ---
from .smart_resize_fill_nodes import (
    NODE_CLASS_MAPPINGS as _SMART_RESIZE_FILL_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _SMART_RESIZE_FILL_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- 姿势选择 Pro（v2.17）：两级体系 + 随机 + 悬停预览，只读复用 PoseSwap 图库 ---
from .pose_gallery_pro import (
    NODE_CLASS_MAPPINGS as _POSE_GALLERY_PRO_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _POSE_GALLERY_PRO_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- 姿势骨架选择 Pro（v2.19）：读 G 盘 OpenPose 骨架库，两级 + 随机 + 悬停预览 ---
from .skeleton_gallery import (
    NODE_CLASS_MAPPINGS as _SKELETON_GALLERY_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _SKELETON_GALLERY_NODE_DISPLAY_NAME_MAPPINGS,
)

# --- 文本行读取（v2.18）：随机/顺序/选择三种取行方式 ---
from .text_file_nodes import (
    NODE_CLASS_MAPPINGS as _TEXTFILE_NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _TEXTFILE_NODE_DISPLAY_NAME_MAPPINGS,
)

WEB_DIRECTORY = "./js"

# 注册所有节点类
NODE_CLASS_MAPPINGS = {
    "JsonStyleSelector": StyleSelector,
    "JsonClothingSelector": ClothingSelector,
    "JsonPoseSelector": PoseSelector,
    "JsonHairstylesSelector": HairstylesSelector,
    "JsonEyeColorsSelector": EyeColorsSelector,
    "JsonBackgroundSelector": BackgroundSelector,
    "JsonBodyTypesSelector": BodyTypesSelector,
    "JsonPlaceSelector": PlaceSelector,
    "JsonHairColorSelector": HairColorSelector,
    "JsonPhotoTypeSelector": PhotoTypeSelector,
    "JsonCompositionSelector": CompositionSelector,
    "JsonShoesSelector": ShoesSelector,
    "JsonExpressionSelector": ExpressionSelector,
    "JsonAccessorySelector": AccessorySelector,
    "StringJoiner": StringJoiner,
}

# 注册节点的显示名称
NODE_DISPLAY_NAME_MAPPINGS = {
    "JsonStyleSelector": "Style Selector",
    "JsonClothingSelector": "Clothing Selector",
    "JsonPoseSelector": "Pose Selector",
    "JsonHairstylesSelector": "Hairstyles Selector",
    "JsonEyeColorsSelector": "Eye Colors Selector",
    "JsonBackgroundSelector": "Background Selector",
    "JsonBodyTypesSelector": "Body Types Selector",
    "JsonPlaceSelector": "Place Selector",
    "JsonHairColorSelector": "Hair Color Selector",
    "JsonPhotoTypeSelector": "Photo Type Selector",
    "JsonCompositionSelector": "Composition Selector",
    "JsonShoesSelector": "Shoes Selector",
    "JsonExpressionSelector": "Expression Selector",
    "JsonAccessorySelector": "Accessory Selector",
    "StringJoiner": "String Joiner",
}

# 合并图片加载器的节点（加载图片·文件夹队列 / 确认删除图片 / 图片队列进度查询）
NODE_CLASS_MAPPINGS.update(_IMAGE_LOADER_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_IMAGE_LOADER_NODE_DISPLAY_NAME_MAPPINGS)

# 合并随机整数节点（Random Int (随机整数)）
NODE_CLASS_MAPPINGS.update(_RANDOM_INT_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_RANDOM_INT_NODE_DISPLAY_NAME_MAPPINGS)

# 合并分辨率选择节点（Resolution (分辨率)）
NODE_CLASS_MAPPINGS.update(_RESOLUTION_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_RESOLUTION_NODE_DISPLAY_NAME_MAPPINGS)

# 合并 LoRA 多列强度对比节点（AQLoraStrengthTest）
NODE_CLASS_MAPPINGS.update(_LORA_STRENGTH_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_LORA_STRENGTH_NODE_DISPLAY_NAME_MAPPINGS)

# 合并 Any Merge（任意类型同类汇聚）
NODE_CLASS_MAPPINGS.update(_ANY_MERGE_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_ANY_MERGE_NODE_DISPLAY_NAME_MAPPINGS)

# 合并 Qwen TE Skill 加载器（分组版）
NODE_CLASS_MAPPINGS.update(_QWEN_SKILL_MENU_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_QWEN_SKILL_MENU_NODE_DISPLAY_NAME_MAPPINGS)

# 合并 姿势选择 Pro
NODE_CLASS_MAPPINGS.update(_POSE_GALLERY_PRO_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_POSE_GALLERY_PRO_NODE_DISPLAY_NAME_MAPPINGS)

# 合并 文本行读取
NODE_CLASS_MAPPINGS.update(_TEXTFILE_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_TEXTFILE_NODE_DISPLAY_NAME_MAPPINGS)

# 合并 姿势骨架选择 Pro
NODE_CLASS_MAPPINGS.update(_SKELETON_GALLERY_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_SKELETON_GALLERY_NODE_DISPLAY_NAME_MAPPINGS)

# 合并 智能调整尺寸并填充
NODE_CLASS_MAPPINGS.update(_SMART_RESIZE_FILL_NODE_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(_SMART_RESIZE_FILL_NODE_DISPLAY_NAME_MAPPINGS)


# --- 热更新接口 ---
# 前端"刷新"按钮会调用此接口：清空 JSON 缓存，并返回该节点最新的下拉菜单选项。
# 由于 INPUT_TYPES() 会重新读取（带 mtime 指纹校验的）JSON，
# 修改 json/ 下的文件后点一下刷新即可生效，无需重启 ComfyUI。
def _register_refresh_route():
    try:
        from server import PromptServer
        from aiohttp import web
    except Exception as e:
        print(f"[ComfyUI_MyComfyuiTools] 热更新接口未启用（依赖缺失）: {e}")
        return

    server = getattr(PromptServer, "instance", None)
    if server is None:
        print("[ComfyUI_MyComfyuiTools] 热更新接口未启用（PromptServer 未就绪）")
        return

    @server.routes.post("/mycomfyuitools/refresh")
    async def refresh_json_cache(request):
        from .selector_nodes import BaseJsonSelector

        node_class_name = None
        try:
            payload = await request.json()
            if isinstance(payload, dict):
                node_class_name = payload.get("node_class")
        except Exception:
            pass

        # 清空缓存：下一次读取会按文件指纹自动重新加载最新内容
        BaseJsonSelector.clear_json_cache()

        result = {"ok": True}
        if node_class_name:
            cls = NODE_CLASS_MAPPINGS.get(node_class_name)
            if cls is None:
                result["ok"] = False
                result["error"] = f"unknown node_class: {node_class_name}"
            else:
                try:
                    result["input"] = serialize_input_types(cls)
                except Exception as e:
                    result["ok"] = False
                    result["error"] = str(e)
        return web.json_response(result)


# --- 图片加载器的 HTTP 接口 ---
# 供 js/image_loader.js 使用：
#   GET  /mycomfyuitools/imageloader/list_dirs   浏览文件夹
#   GET  /mycomfyuitools/imageloader/next_info   下一张信息 + 队列进度
#   GET  /mycomfyuitools/imageloader/preview     读磁盘图片（节点缩略图）
#   POST /mycomfyuitools/imageloader/reset       清空已读进度
#   GET  /mycomfyuitools/imageloader/open_folder 在资源管理器中打开
def _register_image_loader_routes():
    try:
        import mimetypes
        import os
        import subprocess
        from pathlib import Path

        from aiohttp import web
        from server import PromptServer

        from . import image_loader_core as core
    except Exception as e:
        print(f"[ComfyUI_MyComfyuiTools] 图片加载器接口未启用（依赖缺失）: {e}")
        return

    server = getattr(PromptServer, "instance", None)
    if server is None:
        print("[ComfyUI_MyComfyuiTools] 图片加载器接口未启用（PromptServer 未就绪）")
        return

    routes = server.routes

    def _json(data, status=200):
        return web.json_response(data, status=status)

    def _clean_path(v, default=""):
        if v is None:
            return default
        return str(v).strip().strip('"').strip("'").strip()

    @routes.get("/mycomfyuitools/imageloader/list_dirs")
    async def api_list_dirs(request):
        """列出子目录，供前端文件夹浏览按钮使用"""
        raw = _clean_path(request.query.get("path", ""))

        try:
            if not raw:
                drives = []
                for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                    d = f"{c}:\\"
                    if os.path.exists(d):
                        drives.append({"name": d, "path": d, "images": None})
                return _json({"ok": True, "path": "", "parent": None, "dirs": drives})

            root = Path(raw)
            if not root.exists():
                return _json({"ok": False, "error": f"路径不存在: {root}"})
            if not root.is_dir():
                root = root.parent

            dirs = []
            try:
                for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
                    if not entry.is_dir():
                        continue
                    name = entry.name
                    if name.startswith(".") or name in ("$Recycle.Bin", "System Volume Information"):
                        continue
                    try:
                        n = sum(
                            1 for f in entry.iterdir()
                            if f.is_file() and f.suffix.lower() in core.IMAGE_EXTS
                        )
                    except Exception:
                        n = None
                    dirs.append({"name": name, "path": str(entry), "images": n})
            except Exception as e:
                return _json({"ok": False, "error": f"无法读取目录: {e}"})

            parent = str(root.parent) if root.parent != root else None
            return _json({"ok": True, "path": str(root), "parent": parent, "dirs": dirs})
        except Exception as e:
            return _json({"ok": False, "error": str(e)})

    @routes.post("/mycomfyuitools/imageloader/reset")
    async def api_reset(request):
        """清空某个目录的已读进度"""
        try:
            data = await request.json()
        except Exception:
            data = {}
        raw = _clean_path(data.get("directory", ""))
        if not raw:
            return _json({"ok": False, "error": "directory 为空"})
        try:
            root = core.normalize_dir(raw)
            removed = core.reset_state(root)
            return _json({"ok": True, "reset": removed, "directory": str(root)})
        except Exception as e:
            return _json({"ok": False, "error": str(e)})

    @routes.get("/mycomfyuitools/imageloader/next_info")
    async def api_next_info(request):
        """返回「下一张会读到的图片」信息 + 队列进度"""
        raw = _clean_path(request.query.get("directory", ""))
        sort_by = request.query.get("sort_by", "name")
        recursive = request.query.get("recursive", "false").lower() in ("1", "true", "yes")
        try:
            seed = int(request.query.get("seed", 0) or 0)
        except Exception:
            seed = 0

        if not raw:
            return _json({"ok": False, "error": "directory 为空"})

        try:
            root = core.normalize_dir(raw)
            files = core.scan_images(root, recursive, sort_by, seed)
            state = core.load_state(root)
            pending = core.pending_files(root, files, state)
            if not pending:
                return _json({
                    "ok": True,
                    "path": "",
                    "filename": "",
                    "total": len(files),
                    "remaining": 0,
                    "done": True,
                })
            nxt = pending[0]
            return _json({
                "ok": True,
                "path": str(nxt),
                "filename": nxt.name,
                "total": len(files),
                "remaining": len(pending),
                "index": len(files) - len(pending) + 1,
                "done": False,
            })
        except Exception as e:
            return _json({"ok": False, "error": str(e)})

    @routes.get("/mycomfyuitools/imageloader/open_folder")
    async def api_open_folder(request):
        """在 Windows 资源管理器中打开该目录"""
        raw = _clean_path(request.query.get("path", ""))
        if not raw:
            return _json({"ok": False, "error": "path 为空"})
        try:
            p = Path(raw)
            target = str(p if p.is_dir() else p.parent)
            if os.name == "nt":
                os.startfile(target)  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", target])
            return _json({"ok": True, "opened": target})
        except Exception as e:
            return _json({"ok": False, "error": str(e)})

    @routes.get("/mycomfyuitools/imageloader/preview")
    async def api_preview(request):
        """返回磁盘上任意路径的图片（用于节点缩略图）"""
        raw = _clean_path(request.query.get("path", ""))
        if not raw:
            return web.Response(status=404)
        p = Path(raw)
        if not p.is_file():
            return web.Response(status=404)
        try:
            ctype = mimetypes.guess_type(p.name)[0] or "image/png"
            data = p.read_bytes()
            return web.Response(body=data, content_type=ctype,
                                headers={"Cache-Control": "no-store"})
        except Exception:
            return web.Response(status=500)


def _register_skeleton_routes():
    """姿势骨架库接口：目录清单 + 悬停预览图 + 重新扫描。

    骨架库在 G 盘（不在 ComfyUI 的 input/output 下），所以不能走 LoadImage，
    必须自己开接口给前端拉缩略图。
    """
    try:
        from server import PromptServer
        from aiohttp import web
    except Exception as e:
        print(f"[ComfyUI_MyComfyuiTools] 骨架库接口未启用（依赖缺失）: {e}")
        return

    server = getattr(PromptServer, "instance", None)
    if server is None:
        print("[ComfyUI_MyComfyuiTools] 骨架库接口未启用（PromptServer 未就绪）")
        return

    routes = server.routes

    @routes.get("/mycomfyuitools/skeleton/catalog")
    async def skeleton_catalog(request):
        from . import skeleton_gallery_data as d

        try:
            if request.query.get("refresh") == "1":
                d.refresh()
            items = [{"id": i, "system": d.split_id(i)[0], "category": d.category_of(i),
                      "label": d.label(i)}
                     for i in d.ids_in_system()]
            return web.json_response({
                "ok": True, "root": str(d.root()),
                "systems": d.systems(), "counts": d.counts(),
                "total": len(items), "items": items,
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e), "items": []})

    @routes.get("/mycomfyuitools/skeleton/preview")
    async def skeleton_preview(request):
        from . import skeleton_gallery_data as d

        rid = request.query.get("id", "")
        try:
            p = d.path_of(rid)
        except Exception:
            return web.Response(status=404)
        try:
            return web.Response(body=p.read_bytes(), content_type="image/png",
                                headers={"Cache-Control": "max-age=3600"})
        except Exception:
            return web.Response(status=500)

    @routes.post("/mycomfyuitools/skeleton/refresh")
    async def skeleton_refresh(request):
        from . import skeleton_gallery_data as d

        try:
            d.refresh()
            return web.json_response({"ok": True, "systems": d.systems(),
                                      "counts": d.counts(),
                                      "total": len(d.ids_in_system())})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)})


def _register_textfile_routes():
    """文本行读取节点的文件浏览 + 行列表接口。

    GET /mycomfyuitools/textfile/entries?path=   列盘符/目录/文本文件
    GET /mycomfyuitools/textfile/lines?path=...  返回文件的行（含原始行号）
    """
    try:
        import os
        from pathlib import Path

        from aiohttp import web
        from server import PromptServer

        from . import text_file_nodes as tf
    except Exception as e:
        print(f"[ComfyUI_MyComfyuiTools] 文本文件接口未启用（依赖缺失）: {e}")
        return

    server = getattr(PromptServer, "instance", None)
    if server is None:
        print("[ComfyUI_MyComfyuiTools] 文本文件接口未启用（PromptServer 未就绪）")
        return

    routes = server.routes

    def _clean(v):
        return str(v or "").strip().strip('"').strip("'").strip()

    @routes.get("/mycomfyuitools/textfile/entries")
    async def textfile_entries(request):
        """列盘符 → 目录 → 文本文件，供前端文件浏览器用。"""
        raw = _clean(request.query.get("path", ""))
        try:
            if not raw:
                drives = [{"name": f"{c}:\\", "path": f"{c}:\\", "type": "dir"}
                          for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
                return web.json_response({"ok": True, "path": "", "parent": None,
                                          "entries": drives})

            p = Path(raw)
            current = None
            if p.is_file():
                current = str(p)
                p = p.parent
            if not p.exists():
                return web.json_response({"ok": False, "error": f"路径不存在：{p}"})
            if not p.is_dir():
                p = p.parent

            dirs, files = [], []
            try:
                for entry in sorted(p.iterdir(), key=lambda x: x.name.lower()):
                    name = entry.name
                    if name.startswith(".") or name in ("$Recycle.Bin", "System Volume Information"):
                        continue
                    try:
                        if entry.is_dir():
                            dirs.append({"name": name, "path": str(entry), "type": "dir"})
                        elif entry.suffix.lower() in tf.TEXT_EXTS:
                            files.append({"name": name, "path": str(entry), "type": "file",
                                          "size": entry.stat().st_size})
                    except OSError:
                        continue
            except Exception as e:
                return web.json_response({"ok": False, "error": f"无法读取目录：{e}"})

            return web.json_response({
                "ok": True, "path": str(p),
                "parent": str(p.parent) if p.parent != p else None,
                "current": current, "entries": dirs + files,
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)})

    @routes.get("/mycomfyuitools/textfile/lines")
    async def textfile_lines(request):
        """返回文件的行（原始行号 + 文本），前端用于渲染行下拉。"""
        raw = _clean(request.query.get("path", ""))
        skip_empty = request.query.get("skip_empty", "1") not in ("0", "false", "False")
        skip_comments = request.query.get("skip_comments", "1") not in ("0", "false", "False")
        try:
            rows = tf.load_lines(raw, skip_empty, skip_comments)
            limit = 3000  # 前端只渲染前 3000 行，避免塞爆 DOM
            items = [{"no": n, "text": t} for n, t in rows[:limit]]
            return web.json_response({
                "ok": True, "count": len(rows), "shown": len(items),
                "truncated": len(rows) > limit, "items": items,
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e), "items": []})


def _register_style_thumb_routes():
    """Style Selector 的缩略图接口（v2.19 接入 CLIO 缩略图）。

    GET /mycomfyuitools/style/thumb?desc=<风格描述>
    → 按 styles.json 里该条目的 `缩略图` 字段，读 clio-style-node 的 gallery 缩略图。
    """
    try:
        import json as _json
        from pathlib import Path

        from aiohttp import web
        from server import PromptServer
    except Exception as e:
        print(f"[ComfyUI_MyComfyuiTools] 风格缩略图接口未启用（依赖缺失）: {e}")
        return

    server = getattr(PromptServer, "instance", None)
    if server is None:
        print("[ComfyUI_MyComfyuiTools] 风格缩略图接口未启用（PromptServer 未就绪）")
        return

    routes = server.routes
    ROOT = Path(__file__).resolve().parent
    THUMB_DIR = ROOT.parent / "clio-style-node" / "gallery" / "krea2" / "thumbs"
    _cache = {"sig": None, "map": {}}

    def _desc_to_file():
        p = ROOT / "json" / "styles.json"
        try:
            sig = p.stat().st_mtime_ns
        except OSError:
            return {}
        if _cache["sig"] != sig:
            try:
                data = _json.loads(p.read_text(encoding="utf-8"))
                _cache["map"] = {
                    v["描述"]: v["缩略图"]
                    for v in data.values()
                    if isinstance(v, dict) and v.get("缩略图")
                }
                _cache["sig"] = sig
            except Exception as e:
                print(f"[ComfyUI_MyComfyuiTools] 读取 styles.json 失败: {e}")
                return {}
        return _cache["map"]

    @routes.get("/mycomfyuitools/style/thumb")
    async def style_thumb(request):
        desc = request.query.get("desc", "")
        fn = _desc_to_file().get(desc)
        if not fn:
            raise web.HTTPNotFound()
        # 安全：只接受纯文件名，禁止路径穿越
        if Path(fn).name != fn or not fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            raise web.HTTPNotFound()
        target = THUMB_DIR / fn
        if not target.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(target, headers={"Cache-Control": "private, max-age=3600"})


def _register_selector_thumb_routes():
    """选择器悬浮示例图接口（v2.20，给下拉菜单的悬浮预览用）。

    GET /mycomfyuitools/selector/thumb?json=clothing&desc=<条目描述>
    → 按对应 JSON 条目的 `缩略图` 字段返回图片；404 表示该条目没有配图。
    图片目录按 json 名限定，描述只作查表键，不接受任何路径参数，避免穿越。
    """
    try:
        import json as _json
        from pathlib import Path

        from aiohttp import web
        from server import PromptServer
    except Exception as e:
        print(f"[ComfyUI_MyComfyuiTools] 悬浮示例图接口未启用（依赖缺失）: {e}")
        return

    server = getattr(PromptServer, "instance", None)
    if server is None:
        print("[ComfyUI_MyComfyuiTools] 悬浮示例图接口未启用（PromptServer 未就绪）")
        return

    routes = server.routes
    ROOT = Path(__file__).resolve().parent
    # 白名单：json 名 → 该库配图所在目录。新增类目配图时在这里加一行即可。
    THUMB_DIRS = {
        "clothing": ROOT / "thumbs" / "outfits",
        "styles": ROOT.parent / "clio-style-node" / "gallery" / "krea2" / "thumbs",
        "shoes": ROOT / "thumbs" / "shoes",
    }
    _caches = {name: {"sig": None, "map": {}} for name in THUMB_DIRS}

    def _desc_to_file(name):
        src = ROOT / "json" / (name + ".json")
        try:
            sig = src.stat().st_mtime_ns
        except OSError:
            return {}
        cache = _caches[name]
        if cache["sig"] != sig:
            try:
                data = _json.loads(src.read_text(encoding="utf-8"))
                cache["map"] = {
                    v["描述"]: v["缩略图"]
                    for v in data.values()
                    if isinstance(v, dict) and v.get("缩略图")
                }
                # 有序清单（JSON 原顺序 + 首位分类），给图库面板分组用
                cache["list"] = [
                    (v["描述"], v["缩略图"], (v.get("分类") or [""])[0])
                    for v in data.values()
                    if isinstance(v, dict) and v.get("缩略图")
                ]
                cache["sig"] = sig
            except Exception as e:
                print(f"[ComfyUI_MyComfyuiTools] 读取 {name}.json 失败: {e}")
                return {}
        return cache["map"]

    @routes.get("/mycomfyuitools/selector/thumbs")
    async def selector_thumbs(request):
        """列出该库所有带配图的条目，供前端图库面板使用（按库内原顺序，带首位分类）。"""
        name = request.query.get("json", "")
        if name not in THUMB_DIRS:
            raise web.HTTPNotFound()
        _desc_to_file(name)
        rows = _caches[name].get("list") or []
        items = [{"desc": d, "thumb": fn, "cat": cat} for d, fn, cat in rows]
        return web.json_response({"ok": True, "count": len(items), "items": items})

    @routes.get("/mycomfyuitools/selector/thumb")
    async def selector_thumb(request):
        name = request.query.get("json", "")
        desc = request.query.get("desc", "")
        if name not in THUMB_DIRS:
            raise web.HTTPNotFound()
        fn = _desc_to_file(name).get(desc)
        if not fn:
            raise web.HTTPNotFound()
        # 安全：只接受纯文件名和已知图片后缀
        if Path(fn).name != fn or not fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            raise web.HTTPNotFound()
        target = THUMB_DIRS[name] / fn
        if not target.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(target, headers={"Cache-Control": "private, max-age=3600"})


def _register_skeleton_random_routes():
    """骨架随机预览接口（v2.21 补，不依赖 WebSocket 时序）。

    GET /mycomfyuitools/skeleton/random?group=&category=&seed=&root=
    → 用与 MySkeletonGallerySelect.select_skeleton **完全相同**的随机算法，
      算出这一轮会抽中哪张骨架，返回 {id, label, category}。
      前端在随机模式下主动拉取，保证预览和实际出图一致
      （random.Random(seed) 即使 seed=0 也是确定性的）。
    """
    try:
        import random as _random

        from aiohttp import web
        from server import PromptServer

        from . import skeleton_gallery as _sg
        from . import skeleton_gallery_data as _sd
    except Exception as e:
        print(f"[ComfyUI_MyComfyuiTools] 骨架随机预览接口未启用: {e}")
        return

    server = getattr(PromptServer, "instance", None)
    if server is None:
        print("[ComfyUI_MyComfyuiTools] 骨架随机预览接口未启用（PromptServer 未就绪）")
        return

    @server.routes.get("/mycomfyuitools/skeleton/random")
    async def skeleton_random(request):
        group = request.query.get("group", "")
        category = request.query.get("category", "")
        root = request.query.get("root", "")
        try:
            seed = int(request.query.get("seed", "0")) & 0xFFFFFFFF
        except (TypeError, ValueError):
            seed = 0
        try:
            if root:
                _sd.set_root(root)
            # 与 select_skeleton 的随机分支逐行一致
            rng = _random.Random(seed)
            system = _sg._group_to_system(group)
            cat = _sg._category_to_name(category)
            if not system:
                if cat:
                    pool = _sd.ids_in_category("", cat)
                    if not pool:
                        pool = _sd.ids_in_system()
                else:
                    systems = _sd.systems()
                    if not systems:
                        raise ValueError("骨架库里没有可用的体系")
                    pool = _sd.ids_in_system(rng.choice(systems))
            else:
                pool = _sd.ids_in_category(system, cat) if cat else _sd.ids_in_system(system)
                if not pool:
                    pool = _sd.ids_in_system(system)
            if not pool:
                raise ValueError("骨架库里没有可用的骨架图")
            chosen = rng.choice(pool)
            system_name = _sd.split_id(chosen)[0]
            return web.json_response({
                "ok": True, "id": chosen,
                # index() 的值是 (system, name, stem) 元组，不是 dict；
                # label/category_of 是数据层现成的取法，别自己拆
                "label": _sd.label(chosen),
                "category": _sd.category_of(chosen),
                "system": system_name,
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)})


def _register_selector_random_routes():
    """分类选择器的随机预览接口（v2.21，替代失效的 WebSocket 事件）。

    GET /mycomfyuitools/selector/random?json=clothing&category_select=&item_select=&seed=&random_filter=
    → 直接调用该选择器自己的 process_text（Key 模式），拿到这一轮会选中的条目 key，
      再转成描述返回。复用现成逻辑，不另写一套抽取，避免与节点行为漂移。
      前提：随机已改为确定性（seed=0 也用 Random(0)），见 selector_nodes 的改动。
    """
    try:
        from aiohttp import web
        from server import PromptServer

        from . import selector_nodes as sn
    except Exception as e:
        print(f"[ComfyUI_MyComfyuiTools] 选择器随机预览接口未启用: {e}")
        return

    server = getattr(PromptServer, "instance", None)
    if server is None:
        print("[ComfyUI_MyComfyuiTools] 选择器随机预览接口未启用（PromptServer 未就绪）")
        return

    def _find_cls(name):
        want = f"json/{name}.json"
        for obj in vars(sn).values():
            if isinstance(obj, type) and issubclass(obj, sn.BaseCategorizedJsonSelector) \
                    and getattr(obj, "TARGET_JSON_FILE", "") == want:
                return obj
        return None

    @server.routes.get("/mycomfyuitools/selector/random")
    async def selector_random(request):
        name = request.query.get("json", "")
        cat = request.query.get("category_select", "")
        item = request.query.get("item_select", "")
        filt = request.query.get("random_filter", "")
        try:
            seed = int(request.query.get("seed", "0")) & 0xFFFFFFFF
        except (TypeError, ValueError):
            seed = 0
        cls = _find_cls(name)
        if cls is None:
            return web.json_response({"ok": False, "error": f"未知选择器：{name}"})
        try:
            node = cls()
            # Key 模式 + 空 prefix → 返回选中条目的 key。
            # 注意 process_text 末尾会调 check_and_add_comma，key 尾部可能带 ", "
            # （服装的 key 本身就是含逗号的英文描述，只能去掉"末尾"的逗号/空格）
            out = node.process_text("", cat, item, "Key", filt, "", seed)
            key = str(out[0]) if out else ""
            key = key.strip().rstrip(",").strip()
            data = node.get_json_data(node._json_file_path()) or {}
            desc = ""
            if isinstance(data.get(key), dict):
                desc = data[key].get("描述", "")
            return web.json_response({
                "ok": True, "key": key, "desc": desc,
                "has_thumb": bool(desc),
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)})


_register_refresh_route()
_register_image_loader_routes()
_register_skeleton_routes()
_register_textfile_routes()
_register_style_thumb_routes()
_register_selector_thumb_routes()
_register_skeleton_random_routes()
_register_selector_random_routes()

__all__ = ['NODE_CLASS_MAPPINGS', 'NODE_DISPLAY_NAME_MAPPINGS', 'WEB_DIRECTORY']
