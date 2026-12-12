# AGENTS.md

This file provides guidance to Codex (codex.ai) when working with code in this repository.

## 项目概述

这是一个 ComfyUI 自定义节点插件，名为 "ComfyUI Style & Asset Selector"。它通过外部 JSON 文件管理和快速选择各种提示词（Prompt），支持样式、服装、姿势、构图等多种类目的独立选择。

## 架构设计

### 核心架构
- **基类模式**: 使用 `BaseJsonSelector` 基类，所有具体选择器节点都继承自此基类
- **分类基类**: `BaseCategorizedJsonSelector` 继承 `BaseJsonSelector`，提供双级下拉菜单（分类+项目）通用逻辑
- **模块化设计**: 每个节点对应一个 JSON 文件，互不干扰
- **热更新**: 修改 JSON 数据文件后，点击节点上的「🔄 刷新 JSON」按钮即可生效，无需重启 ComfyUI

### 文件结构
```text
ComfyUI_MyComfyuiTools/        # 插件根目录
├── __init__.py                 # 节点注册文件（含 WEB_DIRECTORY 与刷新路由）
├── selector_nodes.py           # 主要实现文件（约 540 行）
├── readme.md                   # 项目文档
├── AGENTS.md                   # 本文件
├── UPDATE_LOG.md               # 更新日志
├── json/                       # JSON数据文件目录（13个文件）
│   ├── styles.json
│   ├── clothing.json
│   ├── pose.json
│   ├── composition.json
│   ├── shoes.json
│   ├── hairstyles.json
│   ├── body_types.json
│   ├── background.json
│   ├── place.json
│   ├── eye_colors.json
│   ├── hair_color.json
│   ├── photo_type.json
│   └── expressions.json
├── js/                         # 前端JavaScript文件
│   ├── widgets.js              # 双下拉菜单联动逻辑
│   ├── image_loader.js         # 图片加载器：缩略图预览 / 文件夹浏览 / 重置进度
│   ├── random_int.js           # 随机整数节点：按 mode 显示/隐藏对应控件
│   └── resolution.js           # 分辨率节点：选自定义时才显示尺寸文本框
├── random_int_nodes.py         # 随机整数节点（随机 / 顺序带步长 / 固定）
├── resolution_nodes.py         # 分辨率选择节点（5 预设 + 自定义，输出宽高）
├── lora_strength_nodes.py      # LoRA 多列强度对比 + 人脸相似度（原 aq-lora-strength-test 并入）
├── selftest_random_int.py      # 随机整数节点自测脚本（无需启动 ComfyUI）
├── selftest_resolution.py      # 分辨率节点自测脚本（无需启动 ComfyUI）
├── selftest_lora_strength.py   # LoRA 强度对比自测脚本（打桩跑纯逻辑，113 项）
├── image_loader_core.py        # 图片加载器核心逻辑（扫描·排序·进度·删除）
├── image_loader_nodes.py       # 图片加载器节点定义（3 个节点）
├── selftest_image_loader.py    # 图片加载器自测脚本（无需启动 ComfyUI）
├── docs/                       # 文档
│   └── 图片加载器使用说明.md
├── backup/                     # 备份文件夹
│   ├── json/                   # JSON备份文件
│   ├── classify_clothing.py      # 自动分类脚本
│   └── preview_categories.py     # 分类预览脚本
└── .gitignore
```

### 节点注册机制
- 在 `__init__.py` 中注册所有节点类到 `NODE_CLASS_MAPPINGS`
- 节点显示名称在 `NODE_DISPLAY_NAME_MAPPINGS` 中定义
- 前端资源目录通过 `WEB_DIRECTORY = "./js"` 注册
- **节点分类结构**：
  - 提示词选择器节点分类为 "MyCustomNodes/prompt"（所有继承 `BaseJsonSelector` 的节点）
  - 工具节点分类为 "MyCustomNodes/Utils"（`StringJoiner` 节点）
  - 图片加载器节点分类为 "MyCustomNodes/Image"（`image_loader_nodes.py` 的 3 个节点）
- **节点合并方式**：`__init__.py` 里先定义选择器节点的 `NODE_CLASS_MAPPINGS`，
  再用 `NODE_CLASS_MAPPINGS.update(_IMAGE_LOADER_NODE_CLASS_MAPPINGS)` 合并图片加载器，
  避免两个模块各自的全量映射互相覆盖

### 热更新接口
- `__init__.py` 中的 `_register_refresh_route()` 注册了 `POST /mycomfyuitools/refresh`
- body 可选 `{node_class}`：清空 JSON 缓存，并返回该节点最新的 `INPUT_TYPES()` 结果
- 由 `serialize_input_types(node_class)` 负责序列化，元组 `(选项列表, 配置字典)` 会转成 `[值, 配置]`
- **为什么可行**：ComfyUI `server.py` 的 `node_info()` 每次 `/object_info` 请求都会重新调用
  `INPUT_TYPES()`，因此只要缓存会失效，新选项就能真正传到前端
- **注册时机的安全性**：`main.py` 中自定义节点导入（`init_extra_nodes`）早于
  `prompt_server.add_routes()`，因此在 `__init__.py` 里往 `PromptServer.instance.routes`
  添加路由是有效的

## JSON 数据格式

所有 JSON 文件使用统一格式：
```json
{
  "unique_key_name": {
    "描述": "下拉菜单中显示的中文描述",
    "提示词": "实际输出的中文提示词"
  }
}
```

**支持分类的JSON文件特殊字段**（clothing.json、pose.json、composition.json、shoes.json、hairstyles.json、body_types.json、background.json）：
```json
{
  "unique_key_name": {
    "描述": "下拉菜单中显示的中文描述",
    "提示词": "实际输出的中文提示词",
    "分类": ["上装（日常）", "街头", "运动休闲"]  // 可选字段，支持多分类标签
  }
}
```

## 节点功能特性

### 输入参数
**所有选择器节点的通用参数**：
- `prefix`: 前置文本（如 "masterpiece, best quality"）
- `style_select`（非分类节点）或 `category_select` + `item_select`（分类节点）: 选择菜单
- `output_mode`: 输出模式（"Key"、"提示词"、"描述+提示词"）；旧值 "关键词"/"描述+关键词" 自动兼容
- `random_filter`: 随机筛选词（逗号分隔）。匹配 **key + 描述 + 提示词 + 分类标签**，
  英文大小写不敏感，多个词之间是「任一命中」（OR）语义
- `custom_text`: 自定义模式下的输入文本
- `seed`: 随机种子（支持 Fixed/Randomize/Increment）

**支持分类系统的选择器特殊参数**（ClothingSelector、PoseSelector、CompositionSelector、ShoesSelector、HairstylesSelector、BodyTypesSelector、BackgroundSelector）：
- `category_select`: 分类选择菜单（包含"无"、"随机"、"自定义"和所有分类）
- `item_select`: 项目选择菜单，根据 `category_select` 动态过滤
  - 包含特殊选项 `*全部* (随机)`：在所选分类内随机选择，**同样遵循 `random_filter`**

### 输出逻辑
**通用输出逻辑**：
1. **无 (None)**: 仅输出前置文本
2. **自定义 (Custom)**: 输出 `custom_text` 内容
3. **随机 (Random)**: 从JSON中随机选择，支持关键词筛选
4. **具体选项**: 输出对应JSON条目的内容（通过 `get_desc_index()` 索引反查 Key）

### BaseJsonSelector 主要工具方法
| 方法 | 作用 |
| --- | --- |
| `_json_file_path()` | 返回本节点 JSON 文件的绝对路径 |
| `_file_signature(path)` | 生成 (mtime, size) 指纹，用于缓存失效判定 |
| `get_json_data(path)` | 读取 JSON，文件变更自动重载 |
| `get_desc_index(path)` | `{描述: Key}` 索引，重复描述保留首个；随缓存自动失效 |
| `_as_text(value)` | 字段值规整为字符串，数组会被 `", "` 拼接 |
| `_collect_search_text(key, content)` | 收集可被筛选命中的文本：key + 描述 + 提示词 + 分类 |
| `_match_filter(key, content, terms)` | 判断条目是否命中筛选词（OR 语义，大小写不敏感） |
| `clear_json_cache(path=None)` | 手动清缓存（正常情况下缓存会自动失效） |

### 数据字段约定
* `描述`：下拉菜单显示的中文描述
* `提示词`：实际输出的提示词（原名 `关键词`，2026-10-11 全库改名）。**本插件数据中该字段多为中文**，英文写在 JSON 的 `key` 上
* `分类`：字符串数组，一个条目可挂多个分类标签；缺失时归入自动生成的「其他」
* ⚠️ 已知个别条目把 `提示词` 写成数组（`json/styles.json` 的 `ForestCinematicSoftLight`），
  代码已通过 `_as_text()` 兼容，但建议统一改成字符串

**支持分类的系统选择器特殊输出逻辑**（所有 `BaseCategorizedJsonSelector` 子类）：
1. **分类选择流程**：
   - `category_select` 和 `item_select` 共同决定最终选择的项目
   - 当 `item_select` 为 `*全部* (随机)` 时，在 `category_select` 指定的分类内随机选择
   - 当 `item_select` 为空或为分类标题时，选择该分类下的第一个项目
2. **分类到项目的映射**：
   - 使用类属性 `_category_items_map` 存储分类到项目的映射，**声明为类属性 `{}` 作兜底**，
     避免 JSON 加载失败时 `process_text` 抛 `AttributeError`
   - 通过 `_ensure_category_items_map()` 访问，该方法以 `(文件路径, id(数据对象))` 为来源指纹，
     JSON 重载后自动重建映射
   - `_category_options_and_items()` 由同一份映射派生两级下拉选项，
     保证选项与映射结构上永远一致（避免 `Value not in list` 验证错误）

### 文本处理
- `check_and_add_comma` 方法自动检查并添加末尾标点符号
- 自动处理中英文标点集合：`.,;!?:。，；！？：`
- 支持前置文本拼接

## 包含的节点

插件包含以下 13 个选择器节点 + 4 个工具节点（另见图片加载器 3 个）：

1. **JsonStyleSelector** - 风格 (`json/styles.json`) | 基类: `BaseJsonSelector`
2. **JsonClothingSelector** - 服装 (`json/clothing.json`) | 基类: `BaseCategorizedJsonSelector`
   - **特殊功能**：支持多分类，双级下拉菜单界面
   - **分类系统**：使用 `classify_clothing.py` 脚本自动分类，支持多标签
   - **前端联动**：通过 `js/widgets.js` 实现分类到项目的动态过滤
   - **随机选项**：支持分类内随机选择（`*全部* (随机)` 选项）
3. **JsonPoseSelector** - 姿势 (`json/pose.json`) | 基类: `BaseCategorizedJsonSelector`
   - **特殊功能**：支持多姿势类型分类，双级下拉菜单界面
   - **分类系统**：为所有姿势条目添加分类标签，支持多标签
   - **前端联动**：通过 `js/widgets.js` 实现分类到项目的动态过滤
   - **随机选项**：支持分类内随机选择（`*全部* (随机)` 选项）
4. **JsonCompositionSelector** - 构图 (`json/composition.json`) | 基类: `BaseCategorizedJsonSelector`
   - **特殊功能**：支持多构图风格分类，双级下拉菜单界面
   - **分类系统**：使用 `classify_composition.py` 脚本自动分类，支持多标签
   - **前端联动**：通过 `js/widgets.js` 实现分类到项目的动态过滤
   - **随机选项**：支持分类内随机选择（`*全部* (随机)` 选项）
5. **JsonShoesSelector** - 鞋子 (`json/shoes.json`) | 基类: `BaseCategorizedJsonSelector`
   - **特殊功能**：支持多鞋子类型分类，双级下拉菜单界面
   - **前端联动**：通过 `js/widgets.js` 实现动态过滤
   - **随机选项**：支持分类内随机选择（`*全部* (随机)` 选项）
6. **JsonHairstylesSelector** - 发型 (`json/hairstyles.json`) | 基类: `BaseCategorizedJsonSelector`
   - **特殊功能**：支持多发型分类，双级下拉菜单界面
   - **前端联动**：通过 `js/widgets.js` 实现动态过滤
   - **随机选项**：支持分类内随机选择（`*全部* (随机)` 选项）
7. **JsonBodyTypesSelector** - 体型 (`json/body_types.json`) | 基类: `BaseCategorizedJsonSelector`
   - **特殊功能**：支持多体型分类，双级下拉菜单界面
   - **前端联动**：通过 `js/widgets.js` 实现动态过滤
   - **随机选项**：支持分类内随机选择（`*全部* (随机)` 选项）
8. **JsonBackgroundSelector** - 背景 (`json/background.json`) | 基类: `BaseCategorizedJsonSelector`
   - **特殊功能**：支持2层简化分类系统（环境基调 + 场景类型），双级下拉菜单界面
   - **分类系统**：环境基调（室内/室外）+ 场景类型（科幻/奇幻/日常·生活/娱乐·活动/运动/人群/自然景观）
   - **设计理念**：极度简化、聚焦核心、高效率分组
9. **JsonExpressionSelector** - 表情 (`json/expressions.json`) | 基类: `BaseJsonSelector`
10. **JsonEyeColorsSelector** - 眼睛颜色 (`json/eye_colors.json`) | 基类: `BaseJsonSelector`
11. **JsonPlaceSelector** - 地点 (`json/place.json`) | 基类: `BaseJsonSelector`
12. **JsonHairColorSelector** - 头发颜色 (`json/hair_color.json`) | 基类: `BaseJsonSelector`
13. **JsonPhotoTypeSelector** - 照片类型 (`json/photo_type.json`) | 基类: `BaseJsonSelector`

### 工具节点
- **Style Selector 数据规模（v2.19）**：`json/styles.json` 共 **440 条 / 26 个标签**，
  其中原有 43 条 + **CLIO 风格库 397 条**（来自 `clio-style-node`，
  key 前缀 `clio_`，英文长散文提示词 289~1230 字符，挂「画面类型」+「CLIO 风格库」两个标签）。
  画面类型组扩到 10 类（新增 3D渲染 / 漫画连环 / 动画卡通 / 平面设计），
  新增第 5 组「来源库」。改数据后同步更新 `selftest_style.py` 的 GROUPS 定义
  （条目数/标签数已改为数据驱动，不再硬编码）。
- **MyTextLineSelector** (`文本行读取 (随机/顺序/选择)`，v2.18 新增，
  `text_file_nodes.py` + `js/text_file_selector.js`，分类 `MyCustomNodes/Utils`)
  - 读 .txt / .md / .csv 等多行文件，按三种模式取一行：**随机**（范围内任取）、
    **顺序**（起始行往下走、到结束行循环回起始）、**选择**（下拉固定挑一行）
  - **行号一律是文件原始行号（1 起）**，跳过规则只决定"能不能被取到"，不改编号
  - 可选跳过**空行**、**# / // 注释行**（默认都开）
  - 顺序进度存类级字典（unique_id 隔离）；文件/范围变化自动从头；
    随机/顺序的 IS_CHANGED 返回计数器以打破执行缓存，选择模式吃缓存
  - **选择模式不用原生 combo**（行数多必踩 Value not in list），改用 INT 存行号 +
    自定义下拉展示内容（受 pose_gallery_pro 教训影响）
  - 前端：浏览文件（后端 `/mycomfyuitools/textfile/entries` 列盘符/目录/文件）、
    行列表（`/textfile/lines`，带搜索、最多显示前 3000 行）、按模式显隐控件
  - 编码依次尝试 utf-8-sig / utf-8 / gb18030 / gbk；上限 32MB / 20 万行
  - 自测：`selftest_text_file_selector.py`（35 项全过）
- **MyPoseGallerySelect** (`姿势选择 Pro · 两级/随机/悬停预览`，v2.17 新增，
  `pose_gallery_pro.py` + `pose_gallery_data.py` + `js/pose_gallery_pro.js`，
  分类 `MyCustomNodes/Image`)
  - 解决原 `PoseQwen21PoseSelect` 只有一个文本框 + 弹窗、选姿势要翻 1439 张的问题
  - **两级下拉**：一级「姿势体系」（上半身单人 400 / 全身单人・性感系 399 /
    全身单人・标准系 365 / 双人缠绵 275）+ 随机；二级「姿势选择」1439 个具体姿势
    （姿势名 + 视角）+ 随机
  - **随机在点运行时抽**：seed 控件参与 IS_CHANGED，同 seed 可复现、设 randomize 每次换；
    一级随机先抽体系，二级随机在该体系内抽
  - **悬停缩略图**：`js/pose_gallery_pro.js` 自定义 DOM 面板，悬停二级条目 160ms 后
    弹出 `/aicg3d_pose/assets/thumbs/*.jpg` 预览；原生 combo 保留用于序列化
  - **只读复用原插件图库**：`pose_gallery_data.py` 来自 `li258w/comfyui-aicg3d-PoseSwap`
    的 fork（`github.com/li258w/...`），`LIBRARY` 指向原插件 `library/`（128M），
    不复制图库、不修改原插件；复用原插件的 `/aicg3d_pose/catalog` 和 assets 路由
  - 输出与原节点完全一致（`pose_image`/`pose_id`/`description`），直接换掉旧节点即可；
    兼容旧工作流里手填的裸 ID；`label≠value`  combo 传元组也能解析
  - 自测：`selftest_pose_gallery_pro.py`（29 项全过）
- **MySmartResizeFill** (`智能调整尺寸并填充（骨骼优化）`，v2.16 新增，
  `smart_resize_fill_nodes.py`，分类 `MyCustomNodes/Image`)
  - **解决什么**：ControlNet 骨骼图在横版里是人形竖条（占高度 ~90%），
    用原「调整尺寸并填充」等比缩放到竖版时，缩放系数由宽度差决定
    （`min(目标宽/源宽, 目标高/源高)`），同一个骨骼被缩到只剩 **26% 高度**，
    上下全黑、缩在正中间一小坨
  - **怎么做**：先用「彩色线条 + 亮度」识别骨架包围盒（四角 median 估背景，
    `sat>0.04` 滤掉 `[34,34,34]` 灰边噪点），裁掉空白（padding 避免贴边），
    再等比缩放进目标画布；**只裁空白 + 等比，绝不拉伸变形**（变形会让 ControlNet 控制线错位）
  - 四种模式：`智能识别内容（推荐）` / `等比缩放+填充（原节点行为）` /
    `裁剪填满（cover）` / `直接拉伸（会变形）`；另有检测方式 / 阈值 / padding /
    对齐 / 填充色 / 插值 / 批量统一边界（视频防抖）
  - **安全边距 `safe_margin`（默认 0.05）**：智能模式下先把有效画布按每边 margin
    缩小再缩放，骨骼四周留白，避免头顶脚底贴边。实测边距 0→骨骼占高度 97%（贴边）、
    0.05→88%、0.15→68%；二哥反馈贴边后加的（v2.16 内修订）
  - `padding` 与安全边距区别：padding 是**裁切时**包围盒多留的余量，
    safe_margin 是**缩放后**画布每边留白，两者独立
  - **填充色预设（v2.16 修订）**：`fill_color` 改下拉 `白色 (#FFFFFF)` /
    `黑色 (#000000)` / `自定义（用下方颜色）`，**默认白色**——PoseSwap 等图库姿势图
    是纯白底（实测 RGB 255,255,255），白底填充才无黑框；OpenPose/DWPose 黑底骨骼选黑色。
    选自定义时前端才显示 `custom_color` 输入框（`js/smart_resize_fill.js`，照 resolution.js
    的联动模式）。`_resolve_fill_rgb` 兼容旧工作流直接存的 `#RRGGBB` 值。
  - **对齐 5 选项**：居中 / 顶部 / 底部 / **左对齐 / 右对齐**（垂直、水平两轴独立计算：
    选左/右时垂直仍居中，选上/下时水平仍居中）。左/右需要图比画布窄才有可见位移；
    cover 填满画布时无效
  - 全黑图或检测不到内容时自动退回普通 contain，不报错；输出前 `np.clip(0,1)`
    防止 bicubic 振铃过冲让像素越界
- **StringJoiner**: 多字符串联结工具，支持多种分隔符（逗号、句号、竖线、换行、自定义），最多8个输入
- **AnyMerge** (`Any Merge (同类汇聚)`，v2.14 新增，`any_merge_nodes.py` + `js/any_merge.js`)
  - 任意类型多路汇聚：多个 `*` 输入口 → 一个 `*` 输出口，按 `any_1..any_8` 顺序
    **取第一个非 None 的值原样透传**（二哥 2026-11-13 选的 D 语义，不是合成 batch、不是打包列表）
  - 前端照搬 StringJoiner 的动态输入口（初始 1 个空口、连上追加、只留 1 个空位、上限 8）
  - **类型强校验**：用 LiteGraph 的 `onConnectInput(slot, type, ...)` 拦截，
    第一个连上的实际类型锁死整组口，异类连线返回 `false` 取消；断光所有线解锁
  - ⚠️ **端口 `type` 恒为 `*`，绝不动态改**：改了会被 `configure()` 按名字映射 /
    `realignInputLinkSlots()` 覆盖，旧工作流连线会错位。锁定状态只存内存，不写 properties
  - ⚠️ 加载工作流时连线是 configure 直接恢复的，**不走** `onConnectInput`，
    所以锁定类型必须在 `onConfigure` 里从已有连线推断 + 双 rAF 兜底
  - ⚠️ **语义限制**：普通多路直连时 ComfyUI 仍会执行所有已连线的上游，
    本节点只丢弃其余结果；若上游是 lazy / 条件分支，未选中的分支不会被调度。
    省不省算力取决于上游怎么搭，不取决于本节点
- **MyQwenTESkillLoaderGrouped** (`Qwen llama TE Skill加载器（分组版）`，v2.15 新增，
  `qwen_skill_menu_nodes.py` + `qwen_skill_groups.json` + `js/qwen_skill_menu.js`)
  - 解决原 `comfyUI-llama-TE` 的 `QwenTE_SkillLoader` 把 31 个 Skill 一拉到底的问题：
    两级下拉，先选「skill分组」再选组内「skill选择」（9 分组 / 31 项）
  - **对原插件只读不改**：用 importlib 按文件路径加载
    `comfyUI-llama-TE/skill_loader.py`（目录名带连字符，常规 import 不行）；
    原插件不在时 `INPUT_TYPES()` 走降级分支，不让整个包崩掉
  - **输出结构与原节点逐字段一致**：`{"selected", "skills", "inline_file"}`，
    下游 `QwenTE_ImageInfer` / `QwenTE_MultiTurnChat` 无需改动；分组只改浏览方式
  - ⚠️ 后端 `skill选择` 的 choices 必须是**全量列表**（含 `--- 组名 ---` 标题行），
    前端只是过滤成短列表；否则提交队列报 `Value not in list`
  - ⚠️ 前端要把这份原始全量列表存进 `node.__qwenSkillMenuAllItems` 再过滤：
    `options.values` 会被反复覆盖，从它解析分组会永远只剩「自动选择」
  - `onConfigure` 以 `skill选择` 的值反查所属分组（不信 `skill分组` 的存档值），
    分组表改动后旧工作流不错位；值失效回退「自动选择」并打印提示
- **RandomIntSelector** (`Random Int (随机整数)`，v2.7 新增，`random_int_nodes.py`)
  - 给 `min_value` / `max_value` 一个整数范围，按 `mode` 取一个整数：
    **随机**（`seed=0` 每次换，固定 seed 可复现）／**顺序**（从最小值起按 `step` 递增）／**固定**（`fixed_value`，越界自动夹到边界）
  - 输出三路同值不同类型：`INT` / `FLOAT` / `STRING`；并把当前值显示在节点上
  - 顺序模式进度存在类级字典 `_SEQ_STATE`，用 hidden 的 `unique_id` 做 key → 多实例互不干扰；
    参数组合变化或 `reset_sequence=True` 时自动从头开始；`on_end` 控制到尾后循环还是停住
  - **不走执行缓存**：`IS_CHANGED` 对随机/顺序返回单调递增计数器（`_COUNTER`），
    否则 ComfyUI 会因「输入没变」复用旧输出，顺序就永远停在第一个数
- **ResolutionPresetSelector** (`Resolution Preset (分辨率预设)`，v2.9 新增，`resolution_nodes.py`)
  - ⚠️ **key 必须是 `MyResolutionPresetSelector`**：ComfyUI 0.43.0 核心
    `comfy_extras/nodes_resolution.py` 已占用 `ResolutionSelector`，
    重名会被 `load_custom_node` 静默跳过（API 仍返回核心那个节点，极易误判成"没装上"）。
  - 下拉选预设（竖版 1440×2560 / 1080×1920，横版 1920×1080 / 2560×1440 / 3440×1440）或「自定义 (Custom)」
  - 自定义走 `custom_size` 文本框，`parse_size()` 用正则 `^(\d+)\s*(?:[xX×*＊]|[,，、]|\s)\s*(\d+)$` 解析，
    **分隔符必须存在**——否则 `14402560` 会被误拆成两段；格式错直接抛 ValueError，不静默兜底
  - 输出四路 `width`(INT) / `height`(INT) / `size`(STRING `"1440x2560"`) /
    `orientation`(STRING 画幅标签，v2.27 新增)，并把 `1440 × 2560` 显示在节点上
  - `orientation_label()` 在 `swap_wh` / `align_to` **之后**按最终宽高判定：
    `3440×1440`→`21:9横版宽幅`；`1920×1080` / `2560×1440` / 手填 `2540×1440`→`16:9横版`；
    其余非横版→`9:16竖版`。自定义横版兜底：宽>高且比例<2:1 归横版，≥2:1 归宽幅。
    二哥口述的 `2540×1440` 与实际预设 `2560×1440` 两个都认
  - `align_to` 默认 8：`align_value()` 四舍五入到倍数，极小值兜底成 align 本身；五个预设都整除 8 不受影响
  - `swap_wh` 交换宽高；前端 `js/resolution.js` 只在选「自定义」时显示 `custom_size`
- **AQLoraStrengthTest** (`AQ LoRA 多列强度对比 + 人脸相似度`，v2.11 并入，`lora_strength_nodes.py`)
  - 原为独立节点包 `aq-lora-strength-test`，2026-11-08 整体并入本包；
    **节点注册名刻意保持 `AQLoraStrengthTest` 不变**，这样并入前存的工作流打开仍能直接跑
  - 分类 `MyCustomNodes/Utils`（并包时从原来的 `阿七/LoRA测试` 改过来）
  - 输入：`model` / `clip` / `vae` / `latent_image` 四个连线口 + `positive_text` / `negative_text`，
    `lora_1..lora_4` 四个槽位各配 `strengths_1..4`（选「无」即跳过该列；
    `strengths_2..4` 留空自动沿用第 1 列），末尾是采样参数与 `face_threshold` 等；
    可选 `reference_image`（可 batch，多张取平均特征）
  - 输出四路：宫格图(IMAGE) / 全部单图(IMAGE batch) / 测评报告(STRING) / 指标CSV(STRING)
  - 内部要点：
    - 每个 LoRA 只 `load_lora` 解析一次，各档位 `clone + add_patches`，每档都从原始 model 重新 clone，patch 不累积
    - 全格共用同一份 noise（同 seed），唯一变量是 LoRA 与强度；强度 0.0 的图在全列之间缓存复用
    - Krea2 是 4 通道 latent → 必须过 `comfy.sample.fix_empty_latent_channels()`
    - VAE 解码可能给 5D / RGBA，`_to_hwc3()` 统一收敛成 (H,W,3)
    - `_hwc3_to_bgr()` 也自带通道收敛（1/2/4 通道都能吃），否则 InsightFace 只是静默检不到脸
  - 人脸评分：本机 `insightface 0.7.3` + `buffalo_l`，ArcFace cosine。
    **检测走 `_detect_faces()` 四级兜底**：原图 0.35 → 原图 0.20 → **补黑边到 2 倍边长** 0.35 → 补边 0.20。
    原因见下：retinaface 在 640 输入下最大 anchor 只覆盖约 128px 的脸，
    **脸占画面 70% 的大特写会一张都检不出来**（现象是角标全写「无脸」，看着像评分坏了）。
    缩图 / 放大 / 降阈值都无效（`detect()` 内部会把短边重新放大到 640），只有补边有效。
    补边图的 bbox 是补边坐标，只用来挑最大脸，不做裁剪换算。
  - 名字：`_full_name()` 不截断（报告、日志用），`_short_name()` 截断 16 字符（宫格/CSV 用）。
    报告里 `【列 N】` 与横向对比都是完整名；相似度矩阵表头用 `[1] [2]` 编号对齐，
    对照表印在矩阵上方——长名字直接当表头会把表格挤歪
  - 宫格：列 = LoRA，行 = 强度档，带列标题条 + 每格左上角相似度角标
    （绿=过线 / 黄=接近 / 红=不像 / 灰=无脸），档数少的列补灰格「—」
  - 跑 Krea2 批量时 **CLIP 必须用 `qwen3vl_4b_int8`(4.6G)**：BF16 版 8.4G 会和 12.5G 主模型互挤，
    单张从 ~90s 掉到 GPU 25%、100s+
  - 自测：`python selftest_lora_strength.py`（打桩顶掉 comfy 依赖，113 项全过）

### 图片加载器节点（v2.5 新增，分类 `MyCustomNodes/Image`）

| 节点类 | 显示名 | 说明 |
| --- | --- | --- |
| `LoadImageFromFolderQueue` | 加载图片·文件夹队列 (读完可删除) | 逐张读图，`after_load` 选 `keep` / `delete` |
| `ConfirmDeleteImage` | 确认删除图片 (收尾) | **OUTPUT_NODE**，确认产物生成后才删源文件 |
| `ImageQueueStatus` | 图片队列进度查询 | 只输出进度，不读图 |

要点（详见 `docs/图片加载器使用说明.md` 与 `UPDATE_LOG.md` 的 v2.5 条目）：

- **两种删除模式互斥**：读完即删 → `after_load=delete`（不需要收尾节点）；
  确认后删 → `after_load=keep` **且**必须接收尾节点
- **删除走系统回收站**，非 NTFS 卷自动降级为移到 `<源目录>/_trash/`
- 进度记在 `<源目录>/.comfy_imageloader_state.json`（存相对路径，中途加图/换排序不错位）
- 路由前缀统一为 `/mycomfyuitools/imageloader/*`（`__init__.py` 的 `_register_image_loader_routes()`）
- 依赖 `send2trash`（装在 portable 的 `python_embeded`）

## 开发注意事项

### 版本管理
- `selector_nodes.py` 是当前主版本（v2.4）
- **v2.17 新增功能**：
  - 新增 `MyPoseGallerySelect`（姿势选择 Pro）：两级体系/姿势下拉 + 两级随机 + 悬停缩略图
  - 数据层 `pose_gallery_data.py` 来自二哥 fork 的 `li258w/comfyui-aicg3d-PoseSwap`，
    只读复用原插件 library/；前端 `js/pose_gallery_pro.js`
  - **不修改原插件**：原 `PoseQwen21PoseSelect` 保持原样，新节点 key 独立、两者可共存
  - `__init__.py` 按既有模式 `update()` 合并映射
- **v2.16 新增功能**：
  - 新增 `MySmartResizeFill`（智能调整尺寸并填充，骨骼图优化）+
    `smart_resize_fill_nodes.py`，分类 `MyCustomNodes/Image`
  - 先识别彩色骨架边界、裁空白，再等比缩放；解决横版骨骼转竖版缩成一小坨的问题
  - 实测二哥的两张截图：原行为骨骼占高度 29%，新节点 97%（32 项自测全过）
  - `__init__.py` 按既有模式 `update()` 合并映射
- **v2.15 新增功能**：
  - 新增 `MyQwenTESkillLoaderGrouped`（Qwen TE Skill 加载器分组版）：
    `qwen_skill_menu_nodes.py` / `qwen_skill_groups.json` / `js/qwen_skill_menu.js`
  - 两级下拉（9 分组 / 31 个 Skill）；数据按**文件路径**复用
    `comfyUI-llama-TE/skill_loader.py`，对原插件只读不改；
    输出结构与原 `QwenTE_SkillLoader` 逐字段一致，下游节点无需改动
  - `__init__.py` 按既有模式 `update()` 合并映射；`WEB_DIRECTORY` 自动加载 JS
  - 校验：`py_compile` / `node --check` / JSON 解析通过（本版无单独自测脚本）
- **v2.14 新增功能**：
  - 新增 `AnyMerge`（任意类型同类汇聚）+ `any_merge_nodes.py` / `js/any_merge.js`
  - 前端动态输入口逻辑沿用 StringJoiner，但新增 `onConnectInput` 类型强校验；
    端口 type 保持 `*`，锁定状态只存内存，不污染序列化
  - `__init__.py` 按既有模式 `update()` 合并映射；`WEB_DIRECTORY` 会自动加载 `js/any_merge.js`
  - 新增 `selftest_any_merge.py`（21 项）与 `selftest_any_merge.js`（46 项），全部通过
- **v2.11 新增功能**：
  - 并入原独立包 `aq-lora-strength-test` → `lora_strength_nodes.py`，
    节点 `AQLoraStrengthTest`（注册名不变，旧工作流兼容），分类改为 `MyCustomNodes/Utils`
  - `__init__.py` 按既有模式用 `update()` 合并其映射
  - 新增自测脚本 `selftest_lora_strength.py`（10 节 113 项，含灰度/RGBA 通道收敛与宫格角标分色回归）
- **v2.5 新增功能**：
  - 新增图片加载器模块（`image_loader_core.py` + `image_loader_nodes.py` + `js/image_loader.js`）
  - 3 个节点：`LoadImageFromFolderQueue` / `ConfirmDeleteImage` / `ImageQueueStatus`
  - `__init__.py` 新增 `_register_image_loader_routes()`，路由前缀 `/mycomfyuitools/imageloader/*`
  - 新增自测脚本 `selftest_image_loader.py`（10 节，全部通过）
- **v2.4 新增功能**：
  - `random_filter` 匹配范围从「描述」扩展到 **key + 描述 + 提示词 + 分类标签**，
    英文大小写不敏感；纳入 key 是因为本插件数据约定是「英文写在 key 上」
  - 分类节点的 `*全部* (随机)` 现在也遵循 `random_filter`（此前被静默忽略）
  - 新增 `get_desc_index()`，用 `{描述: Key}` 索引替代 O(n) 全表扫描（实测快约 460倍）
  - 新增 `_as_text()`，修复数组型「提示词」字段导致的 `AttributeError` 崩溃
  - `_json_file_path()` 上提到 `BaseJsonSelector`，单级节点也能复用
  - `random_filter` 的 placeholder 提取为模块级常量 `FILTER_PLACEHOLDER`
- **v2.3 新增功能**：
  - **JSON 热更新**：`get_json_data()` 改用「修改时间 + 文件大小」指纹判定缓存失效，文件变更自动重载
  - 新增 `POST /mycomfyuitools/refresh` 接口与 `serialize_input_types()` 辅助函数
  - `js/widgets.js` 给 13 个选择器节点新增「🔄 刷新 JSON」按钮
  - `_category_items_map` 增加类属性默认值 `{}` 兜底，修复 `AttributeError`
  - 分类映射构建逻辑抽成 `_build_category_items_map()` / `_category_options_and_items()` /
    `_ensure_category_items_map()` / `_json_file_path()` 四个方法
  - 移除未使用的 `import folder_paths`，插件可脱离 ComfyUI 环境直接导入测试
- **v2.2 新增功能**：
  - 新增 `ShoesSelector` 节点（鞋子选择器，BaseCategorizedJsonSelector）
  - 新增 `ExpressionSelector` 节点（表情选择器，BaseJsonSelector）
  - `HairstylesSelector` 升级为分类选择器（BaseCategorizedJsonSelector）
  - JSON 数据文件迁移至 `json/` 子目录
  - BaseCategorizedJsonSelector 内置 `*全部* (随机)` 选项，消除前后端验证不一致
  - 新增 `clear_json_cache()` 缓存清除方法
- **v2.1 新增功能**：背景分类系统、双级下拉菜单、分类内随机选择
  - 简化分类系统：2层标签（环境基调 + 场景类型）
- **v2.0 新增功能**：BodyTypes Selector 分类系统
- **v1.9 新增功能**：Pose Selector 分类系统
- **v1.8 新增功能**：Composition Selector 分类系统
- **v1.7 新增功能**：Clothing 分类系统、双级下拉菜单联动
- **v1.6 新增功能**：随机筛选器、自定义模式、描述+关键词输出模式

### 代码修改
1. **添加新节点**: 创建新的子类继承 `BaseJsonSelector`，设置 `TARGET_JSON_FILE` 和 `NODE_NAME`
2. **分类选择器**: 子类继承 `BaseCategorizedJsonSelector` 而非 `BaseJsonSelector`，自动获得双级下拉菜单
3. **修改基类**: 所有节点共享基类逻辑，修改会影响所有节点
4. **JSON文件**: 放在 `json/` 子目录（相对于 `selector_nodes.py`），使用UTF-8编码
5. **前端JS扩展**: 在 `js/widgets.js` 的节点名检查数组中添加新节点名来启用前端联动

### 错误处理
- JSON文件加载失败时打印错误信息但不中断
- 随机筛选无匹配项时优雅降级，仅输出前置文本
- 所有异常都有适当的错误消息返回

## 测试和调试

### 开发流程
1. 修改 Python 代码或 JS 代码后需要重启 ComfyUI 才能生效
2. **修改 JSON 数据文件不需要重启**——点击节点上的「🔄 刷新 JSON」按钮即可（刷新按节点生效）
3. JSON 缓存由文件指纹自动失效，正常情况下无需手动清缓存；
   如需强制清空可调用 `BaseJsonSelector.clear_json_cache()`
4. 单独导入 `selector_nodes.py` 做测试时无需 ComfyUI 环境（已移除 `folder_paths` 依赖）：
   `sys.path.insert(0, 插件目录)` 后 `from selector_nodes import ...` 即可
5. **图片加载器有独立自测脚本**（10 节：排序 / 逐张推进 / 删除 / 收尾节点各分支）：
   ```bash
   D:\AI\ComfyUI_windows\V0.7.0\python_embeded\python.exe selftest_image_loader.py
   ```
   必须用 portable 的 `python_embeded`（自带 torch / PIL / send2trash），系统 Python 缺依赖。
   脚本会把测试图送进**真实回收站**（图在临时目录下，无影响）
6. **LoRA 强度对比有独立自测脚本**（10 节 113 项：强度解析 / 通道收敛 / 指标 / 宫格角标分色 /
   报告文本 / CSV / `INPUT_TYPES` 与 `run` 签名一致性）：
   ```bash
   D:\AI\ComfyUI_windows\V0.7.0\python_embeded\python.exe selftest_lora_strength.py
   ```
   该脚本会在 `sys` 里给 `folder_paths` / `comfy.*` 打空桩，**不加载任何模型、不需要 ComfyUI 在跑**。
   注意桩模块必须 `setattr` 到父模块上，否则 `comfy.samplers.KSampler` 会 AttributeError

### 常见问题
- 确保 JSON 文件格式正确（UTF-8编码，正确的中文标点）
- 节点名称在 `__init__.py` 中正确注册
- 文件路径使用 `os.path.dirname(os.path.realpath(__file__))` 获取当前目录
- 分类节点 name 需添加到 `js/widgets.js` 的节点列表中
- 新的分类节点若没加进 `js/widgets.js` 的 `CATEGORIZED_NODES`，双级联动会静默失效
- ⚠️ **本机有「两套 custom_nodes」，插件必须放在 V0.7.0 那份下面才生效**：
  ```text
  V0.7.0\ComfyUI\custom_nodes                       ← 启动脚本用这个，实际生效
  ComfyUI_windows_portable\ComfyUI\custom_nodes     ← 不生效
  ```
  只有 `models` / `output` 是符号链接共享的，`custom_nodes` 各自独立
- 显卡 2026-10-29 起为 **RTX 3080 20GB**（此前是 2060 SUPER 8GB），启动用 `Start_ComfyUI_20G.bat`
  （`--reserve-vram 2.0`，不带 lowvram）；8G 时代那套 `--lowvram --async-offload` 已不再需要

## 扩展建议

### 添加新类别：
1. 创建新的 JSON 文件放入 `json/` 目录（如 `lighting.json`）
2. 在 `selector_nodes.py` 中添加新的选择器类（继承 `BaseJsonSelector` 或 `BaseCategorizedJsonSelector`）
3. 在 `__init__.py` 的 `NODE_CLASS_MAPPINGS` 和 `NODE_DISPLAY_NAME_MAPPINGS` 中注册
4. 在 `js/widgets.js` 中登记节点名：分类节点加进 `CATEGORIZED_NODES`，
   单级节点加进 `PLAIN_NODES`（两者都会自动获得「🔄 刷新 JSON」按钮）
5. 重启 ComfyUI 测试

### 为现有节点添加分类系统：
1. **JSON数据准备**：
   - 在JSON条目中添加 `"分类"` 字段，格式为字符串数组：`"分类": ["标签1", "标签2"]`
   - 可以使用类似 `backup/classify_clothing.py` 的脚本自动分类
2. **Python后端修改**：将基类改为 `BaseCategorizedJsonSelector`（无需重写 `INPUT_TYPES` 或 `process_text`）
3. **前端JavaScript修改**：
   - 把节点名加入 `js/widgets.js` 的 `CATEGORIZED_NODES` 数组
   - 注意保存原始 callback 避免无限递归
4. **注册前端资源**：确认 `__init__.py` 中已设置 `WEB_DIRECTORY = "./js"`

### 修改 JSON 数据后的验证清单
1. 点击该节点的「🔄 刷新 JSON」，确认下拉菜单里出现了新条目
2. 分类节点还要确认第二级菜单能正常联动过滤
3. 若条目带 `分类` 字段，检查它是否出现在预期的分类下（多标签条目会出现在多个分类里，这是预期行为）
