// ComfyUI自定义widget
// 1) 分类选择器的双级下拉菜单联动（分类 -> 项目）
// 2) 所有选择器节点的"刷新"按钮：拉取服务端最新的 JSON 选项，实现热更新（无需重启 ComfyUI）
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

// 支持双级下拉菜单（分类+项目）的节点
const CATEGORIZED_NODES = [
    "JsonClothingSelector",
    "JsonCompositionSelector",
    "JsonPoseSelector",
    "JsonShoesSelector",
    "JsonHairstylesSelector",
    "JsonBodyTypesSelector",
    "JsonBackgroundSelector",
    // 2026-11-03：风格改为分类版（6 大类：影视风格/摄影写实/绘画艺术/
    // 插画动漫/场景氛围/商业时尚），从下方的单级列表移到此处
    "JsonStyleSelector",
];

// 单级下拉菜单的选择器节点
const PLAIN_NODES = [
    "JsonEyeColorsSelector",
    "JsonPlaceSelector",
    "JsonHairColorSelector",
    "JsonPhotoTypeSelector",
    "JsonExpressionSelector",
    "JsonAccessorySelector",
];

// 所有带"刷新"按钮的节点（不含 StringJoiner，它没有 JSON 选项）
const ALL_SELECTOR_NODES = CATEGORIZED_NODES.concat(PLAIN_NODES);

// 从 item_select 的完整选项列表里解析出 "分类 -> 项目列表" 映射
// 选项格式: ["[隐藏]", "--- 分类A ---", "*全部* (随机)", "项目1", ...]
function buildCategoryItemMap(itemValues) {
    const map = {};
    let currentCategory = null;
    for (const option of itemValues) {
        if (typeof option === "string" && option.startsWith("--- ")) {
            currentCategory = option.replace("--- ", "").replace(" ---", "");
            map[currentCategory] = [];
        } else if (currentCategory) {
            // "*全部* (随机)" 是特殊选项，不参与随机池
            if (option === "*全部* (随机)") continue;
            map[currentCategory].push(option);
        }
    }
    return map;
}

// 取某个 widget 的当前值（找不到返回 undefined）
function widgetValue(node, name) {
    const w = (node.widgets || []).find((x) => x.name === name);
    return w ? w.value : undefined;
}

// Style Selector 旧工作流的参数迁移
//
// 2026-11-03 之前风格节点是单级下拉，widgets_values 为
//   [prefix, style_select, output_mode, random_filter, custom_text, seed, (control)]
// 改成「分类 + 风格」两级后变成
//   [prefix, category_select, item_select, output_mode, random_filter, custom_text, seed, (control)]
// 旧工作流按位置填充会整体错一位（旧 style_select 落进 category_select）。
// 这里在 onConfigure 里检测并摆正：从 item_select 的完整选项反推出该风格
// 所属分类，再用磁盘上的原始数组 info.widgets_values 还原其余字段。
function migrateLegacyStyleWidgets(node, info) {
    const catW = (node.widgets || []).find((w) => w.name === "category_select");
    const itemW = (node.widgets || []).find((w) => w.name === "item_select");
    if (!catW || !itemW) return;

    const catValues = (catW.options && catW.options.values) || [];
    const catValue = catW.value;

    // 已在合法分类值（分类名或 无/随机/自定义）→ 已是新格式，无需迁移
    if (!catValue || catValues.includes(catValue)) return;

    // 反查该风格描述归属的分类
    const map = buildCategoryItemMap((itemW.options && itemW.options.values) || []);
    let targetCat = null;
    for (const [cat, items] of Object.entries(map)) {
        if (items.includes(catValue)) {
            targetCat = cat;
            break;
        }
    }
    // 反查不到（条目可能已被删）→ 保持原样，交给后端兜底逻辑
    if (!targetCat) return;

    const vals = Array.isArray(info && info.widgets_values) ? info.widgets_values : null;
    const prefix = vals ? vals[0] : widgetValue(node, "prefix");
    // 错位后各 widget 上的「旧值」就是磁盘数组里的下一位；优先用原始数组
    const mode = vals ? vals[2] : widgetValue(node, "item_select");
    const filter = vals ? vals[3] : widgetValue(node, "output_mode");
    const custom = vals ? vals[4] : widgetValue(node, "random_filter");
    const seed = vals ? vals[5] : widgetValue(node, "custom_text");

    const setW = (name, v) => {
        const w = (node.widgets || []).find((x) => x.name === name);
        if (w && v !== undefined) w.value = v;
    };

    setW("prefix", prefix);
    setW("category_select", targetCat);
    // 先让分类回调把第二级选项收敛到该分类，再写入具体风格，
    // 否则 item_select 的值会被回调判为「不在列表里」而重置成 *全部*
    if (typeof catW.callback === "function") {
        try {
            catW.callback(targetCat);
        } catch (e) {
            console.warn("[ComfyUI_MyComfyuiTools] 分类回调执行失败:", e);
        }
    }
    setW("item_select", catValue);
    setW("output_mode", mode);
    setW("random_filter", filter);
    setW("custom_text", custom);
    setW("seed", seed);

    console.log(
        "[ComfyUI_MyComfyuiTools] Style Selector 旧工作流已迁移：",
        JSON.stringify(catValue), "->", targetCat
    );
}

// 把服务端返回的最新选项写回 widget
function applyFreshOptions(node, required) {
    for (const w of node.widgets) {
        const spec = required ? required[w.name] : null;
        if (!spec || !Array.isArray(spec[0])) continue; // 只处理下拉菜单（选项为数组）
        const values = spec[0];
        const prev = w.value;
        w.options.values = values;
        if (!values.includes(prev)) {
            w.value = values.length > 0 ? values[0] : undefined;
        }
    }
}

async function fetchFreshInput(nodeClass) {
    const resp = await api.fetchApi("/mycomfyuitools/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ node_class: nodeClass }),
    });
    const data = await resp.json();
    if (!data || !data.ok || !data.input) {
        throw new Error((data && data.error) || "server returned no input");
    }
    return data.input;
}

// ── custom_text 加高 2 行 ──────────────────────────────────
// ComfyUI 给多行文本框预留固定高度（computeLayoutSize 约 60px ≈ 3 行）。
// 要让 custom_text 多显示 2 行，正确做法是告诉框架「我这个 widget 需要更高」，
// 由框架在布局时把节点一起撑开。
// 注意：只声明一次高度即可，不要在事件里反复 node.setSize()，
// 那会和框架的 computeSize 抢布局控制权，导致高度来回跳。
const EXTRA_LINES = 2;                 // custom_text 比默认多显示几行
const BASE_LINE_HEIGHT = 11 * 1.35;    // 与下面 CSS 的 font-size/line-height 保持一致
const FRAME_SPACING = 4;               // 框架在每个 widget 高度外还会加的间距（y += t + 4）
const VISUAL_GAP = 10;                 // 元素与下一个控件之间保留的空隙，对齐 prefix 的观感

// 元素实际渲染高度（用户看到的框高）
const CUSTOM_TEXT_BOX = Math.round(60 + EXTRA_LINES * BASE_LINE_HEIGHT);
// 报给框架的槽位高度 = 框高 + 框架间距 + 视觉空隙
// 两者分开算，框才不会把间距吃掉、压住下方控件。
const CUSTOM_TEXT_SLOT = CUSTOM_TEXT_BOX + FRAME_SPACING + VISUAL_GAP;

// 只对 custom_text 这个 widget 生效。
//
// 关键：框架的布局代码是
//     if (e.computeSize)            t += e.computeSize(width)[1]
//     else if (e.computeLayoutSize) { ... }
// 只要 widget 上存在 computeSize，computeLayoutSize 就永远不会被调用，
// 所以必须覆盖 computeSize（它返回 [宽, 高]）。
function makeCustomTextTaller(node, widget) {
    if (widget.__myTallerPatched) return;
    widget.__myTallerPatched = true;

    const origLayout = widget.computeLayoutSize?.bind(widget);
    const origCompute = widget.computeSize?.bind(widget);

    widget.computeLayoutSize = function (n) {
        const r = origLayout ? origLayout(n) : { minWidth: 20, maxWidth: 1e6 };
        return { ...r, minHeight: CUSTOM_TEXT_SLOT, maxHeight: CUSTOM_TEXT_SLOT };
    };

    widget.computeSize = function (width) {
        const sz = origCompute ? origCompute(width) : [width ?? 0, CUSTOM_TEXT_SLOT];
        return [sz[0], CUSTOM_TEXT_SLOT];
    };

    // 给元素打标记，便于排查（element 缺失时从节点 DOM 里找）
    const el =
        widget.element ||
        (typeof widget.querySelector === "function" ? widget.querySelector("textarea") : null);
    if (el && el.tagName === "TEXTAREA") {
        el.classList.add("my-myct-textarea");
    }
}

// ── 多行文本框样式 ──────────────────────────────────────────
// ComfyUI 的 .comfy-multiline-input 默认按 placeholder 决定视觉高度，
// 而我们的 placeholder 较长会折行，导致第二行压住下方控件。
// 这里给一个与框架预留高度一致的固定高度，超出部分用滚动条。
const MULTILINE_CSS = `
/* 只作用于本插件的三个字段，避免影响其他插件的文本框 */
textarea.comfy-multiline-input {
    font-size: 11px !important;
    line-height: 1.35 !important;
    white-space: pre-wrap;
    word-break: break-word;
    overflow-y: auto !important;
}
/* custom_text 比其他两个多显示 2 行 */
textarea.comfy-multiline-input.my-myct-textarea {
    height: ${CUSTOM_TEXT_BOX}px !important;
    min-height: ${CUSTOM_TEXT_BOX}px !important;
}
`;
if (typeof document !== "undefined" && !document.getElementById("mycomfyuitools-style")) {
    const st = document.createElement("style");
    st.id = "mycomfyuitools-style";
    st.textContent = MULTILINE_CSS;
    document.head.appendChild(st);
}

// ── StringJoiner 接入点名 + 动态输入口 ────────────────────────────
//
// 【标签规则】（与动态输入口互不影响）
// 1) 输入口连上节点 → 标签显示所连节点的标题（过长截断），断开后恢复
// 2) slot_labels 每行一个自定义名（第 1 行对应 string_1），未连线的口显示自定义名
// 3) 优先级：已连接 → 源节点标题；未连接 → 自定义名；都没有 → 默认 string_N
// 4) label 只是前端展示，不参与序列化传值——旧工作流打开不受影响
//
// 【动态输入口规则】（思路同 rgthree 的 Fast Bypasser）
//   · 初始只显示 1 个空口；
//   · 末尾空口被连接后，在末尾追加 1 个新的空口；
//   · 始终只保留 1 个待连接的空位；
//   · 已建立的连接及其顺序永不改动。
//
// ⚠️ ComfyUI 0.43 前端机制约束（改这里之前先读一遍，全是踩过的坑）
//   (a) 端口名不能改，端口顺序不能重排。
//       litegraphService 的 configure() 会按 inputByName 把 data.inputs
//       依「节点定义顺序」重排，随后 realignInputLinkSlots() 再按「名字」
//       把连线重新指回端口。一旦重命名或交换端口名，旧工作流连线就会
//       错位甚至丢失。→ 这里永不重命名，只用 string_1..string_8 中
//       下一个没用过的编号，且只往末尾追加，绝不在中间插入。
//   (b) 端口在数组里的顺序 = 后端取值顺序。
//       graphToPrompt() 按 input.name 写 inputs[name] = [origin_id, origin_slot]，
//       后端 join_strings 按 string_1..string_8 的名字顺序拼接。
//       所以「数组顺序 ≡ 名字升序 ≡ 拼接顺序」必须恒成立。
//   (c) input.link 已废弃：getter 会 warnDeprecated，setter 收到非 null 值
//       时是空操作。判断连接一律用 node.isInputConnected(idx) /
//       node.getInputLink(idx)；graph.links 也已是 Map，旧写法
//       node.graph.links[linkId] 取不到东西。
//   (d) 删端口用 node.removeInput(index)，它内部走 replaceNodeInputs 会重算
//       后续端口的 target_slot，从后往前删不会让剩余端口错位。
//   (e) 加载工作流同样会触发 onConnectionsChange，必须用 app.configuringGraph
//       区分「加载中」和「用户操作」，否则打开旧图会被反复追加空口。
const JOINER_NODES = ["StringJoiner"];
const SLOT_LABEL_MAX = 8;
const INPUT_TYPE = (typeof LiteGraph !== "undefined" && LiteGraph.INPUT) || 1;
// 后端 INPUT_TYPES 声明的接入点上限（string_1 ~ string_8）
const JOINER_MAX_SLOTS = 8;
// 是否处于「加载工作流」阶段（此时禁止自动追加输入口）
const joinerIsConfiguring = () => {
    try {
        if (!app) return false;
        if (typeof app.configuringGraph === "boolean") return app.configuringGraph;
        if (typeof app.configuringGraphLevel === "number") return app.configuringGraphLevel > 0;
        return false;
    } catch (e) {
        return false;
    }
};

function setupStringJoiner(nodeType) {
    // onConnectionsChange 在 nodeType 级只包装一次（每次 onNodeCreated 再包会叠罗汉）
    const origOcc = nodeType.prototype.onConnectionsChange;
    nodeType.prototype.onConnectionsChange = function (type, index, connected, linkInfo) {
        if (origOcc) origOcc.apply(this, arguments);
        if (type !== INPUT_TYPE) return;
        const node = this;
        if (!node.__joinerRefreshInput) return;
        // 刷新被改动的那个口的显示名
        node.__joinerRefreshInput(index);
        // 末尾空口被占用 → 在其后补一个新的空位。
        // 加载工作流期间不追加（见约束 (e)），否则旧图会被撑出多余空位。
        if (connected && !joinerIsConfiguring()) {
            node.__joinerSyncSlots();
        }
    };

    // onConfigure 在 configure() 末尾调用。此时旧工作流的连线已按「名字」
    // 恢复并对齐完毕，裁剪空口就不会破坏连线（详见 __joinerTrimSlots 注释）。
    const origOnConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function (info) {
        if (origOnConfigure) origOnConfigure.apply(this, arguments);
        // 标记「本节点是带工作流数据加载出来的」，
        // 避免 onNodeCreated 里的即时裁剪抢先一步把连线口删掉。
        this.__joinerConfigured = true;
        if (this.__joinerTrimSlots) {
            this.__joinerTrimSlots();
        }
    };

    const origOnNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
        if (origOnNodeCreated) origOnNodeCreated.apply(this, arguments);

        const node = this;
        const labelWidget = (node.widgets || []).find((w) => w.name === "slot_labels");

        const truncate = (s) => {
            const t = String(s || "").trim();
            return t.length > SLOT_LABEL_MAX ? t.slice(0, SLOT_LABEL_MAX) + "…" : t;
        };

        // 当前已存在的 string_N 输入口，按编号升序（= 后端取值顺序）
        const slotInputs = () =>
            (node.inputs || [])
                .filter((i) => /^string_\d+$/.test(i.name || ""))
                .sort((a, b) => slotNumberOf(a) - slotNumberOf(b));

        // 端口名 → 编号；不是 string_N 返回 -1
        function slotNumberOf(input) {
            const n = input && input.name;
            return /^string_\d+$/.test(n || "") ? Number(n.slice(7)) : -1;
        }

        // 反查端口在 node.inputs 里的实时索引。
        // add/remove 之后 index 会变，所以每次都重新查，不能缓存（见约束 (d)）。
        const indexOfSlot = (input) => (node.inputs ? node.inputs.indexOf(input) : -1);

        // 连接状态：新前端用 isInputConnected，老版本退回 input.link（见约束 (c)）
        const isConnected = (input) => {
            const idx = indexOfSlot(input);
            if (idx < 0) return false;
            if (typeof node.isInputConnected === "function") {
                try {
                    return !!node.isInputConnected(idx);
                } catch (e) {
                    /* 落到下面的兜底 */
                }
            }
            return input.link != null;
        };

        // 当前已用到的最大编号
        const maxSlotNumber = () => slotInputs().reduce((m, i) => Math.max(m, slotNumberOf(i)), 0);

        // 取某端口所连源节点的标题（title 默认是节点显示名，用户改过则是自定义标题）
        const sourceTitleOf = (input) => {
            try {
                const idx = indexOfSlot(input);
                if (idx < 0) return "";
                const link =
                    typeof node.getInputLink === "function" ? node.getInputLink(idx) : null;
                if (!link || !node.graph) return "";
                const origin =
                    typeof node.graph.getNodeById === "function"
                        ? node.graph.getNodeById(link.origin_id)
                        : null;
                return origin ? truncate(origin.title) : "";
            } catch (e) {
                return "";
            }
        };

        // slot_labels 第 i 行 → 第 i 个输入口的自定义名
        const customLabelOf = (input) => {
            if (!labelWidget) return "";
            const lines = String(labelWidget.value || "").split("\n");
            const idx = slotInputs().indexOf(input);
            return idx >= 0 && idx < lines.length ? lines[idx].trim() : "";
        };

        // 刷新单个口的显示名。参数可以是端口对象，也可以是 node.inputs 的索引。
        node.__joinerRefreshInput = (indexOrInput) => {
            const input =
                typeof indexOrInput === "number"
                    ? (node.inputs || [])[indexOrInput]
                    : indexOrInput;
            if (!input || slotNumberOf(input) < 0) return;
            const custom = customLabelOf(input);
            input.label = isConnected(input)
                ? sourceTitleOf(input) || custom || input.name
                : custom || input.name;
        };

        const refreshAll = () => {
            for (const input of slotInputs()) node.__joinerRefreshInput(input);
        };
        node.__joinerRefreshAll = refreshAll;

        // ── 输入区按需追加 ──────────────────────────────────────
        //
        // 规则：只在「末尾那个口已经连上」时，往末尾补一个新空口。
        // 已建立的连接及其顺序永不改动 —— 不重命名、不交换、不插入到中间
        // （为什么要这么保守，见文件开头约束 (a)(b)）。
        //
        // force = true 时跳过「加载期不追加」的守卫。
        // 只有 __joinerTrimSlots 会在裁剪后用它：那个时机是 onConfigure 末尾，
        // 连线已经按名字落到端口上，末尾追加一个空口不会打乱任何映射，
        // 反而能保证「加载完就有一个可连接的空位」，不必等下一帧。
        node.__joinerSyncSlots = (force) => {
            if (!force && joinerIsConfiguring()) return; // 加载工作流期间不追加
            const slots = slotInputs();
            if (!slots.length) return;
            // 末尾还有空位 → 它就是当前待连接的位置，无需追加
            if (!isConnected(slots[slots.length - 1])) return;
            // 编号必须接在已用最大编号之后，且不能超出后端声明范围
            const nextNum = maxSlotNumber() + 1;
            if (nextNum > JOINER_MAX_SLOTS) return;
            const added = node.addInput("string_" + nextNum, "STRING", {
                localized_name: "string_" + nextNum,
                // 抄第一个 string 口的 shape：后端这些口是 optional，
                // 前端会把它们画成空心圆（RenderShape.HollowCircle）。
                // 不传的话新口是实心圆，跟旁边几个长得不一样。
                // 注意 node.inputs 里还混着 widget 端口
                // （separator_select / custom_separator / slot_labels，
                //   它们是第二个循环里 append 上去的），所以只能按名字取。
                shape: slots[0].shape,
            });
            // 新口同样走一遍标签规则（显示自定义名或默认名）
            if (added) node.__joinerRefreshInput(added);
        };

        // 裁剪输入区：只保留「所有已连线的口」+「末尾 1 个待连接的空口」。
        //
        // 为什么必须等 configure 跑完（onConfigure）再裁，而不是 onNodeCreated：
        //   ComfyUI 加载工作流时先用 createNode() 建出带全部 8 个口的节点，
        //   再调 configure() 按「名字」把 info.inputs 里的连线重新指回端口。
        //   提前删口会让名字/顺序与序列化数据对不上，旧工作流连线就会丢。
        //
        // 删除的都是「没有连线」的口，它们不携带任何连线，移除不影响取值。
        node.__joinerTrimSlots = () => {
            try {
                const slots = slotInputs();
                if (!slots.length) return;

                const connected = slots.filter((i) => isConnected(i));

                // 情况 A：一个都没连 → 只留编号最小的那个空口
                if (!connected.length) {
                    const keep = slots[0];
                    for (let i = slots.length - 1; i >= 0; i--) {
                        if (slots[i] === keep) continue;
                        const idx = indexOfSlot(slots[i]);
                        if (idx >= 0) node.removeInput(idx);
                    }
                    refreshAll();
                    return;
                }

                // 情况 B：有连线 → 保留全部已连线的口；空口只留末尾 1 个
                const lastConnectedNum = connected.reduce(
                    (m, i) => Math.max(m, slotNumberOf(i)), 0);
                // 末尾空口的期望编号 = 已用最大编号 + 1。
                // 只保留正好这个编号的空口，其余空口（中间断开的、编号更靠后的）
                // 全部删掉，再由 __joinerSyncSlots 在末尾补一个规范编号的新空位。
                // 这样编号不会因为历史断线越飘越高，把 string_8 的额度提前耗光。
                const wantedEmptyNum = lastConnectedNum + 1;
                let trailingEmpty = null;
                for (const s of slots) {
                    if (!isConnected(s) && slotNumberOf(s) === wantedEmptyNum) {
                        trailingEmpty = s;
                        break;
                    }
                }
                const keep = new Set(connected);
                if (trailingEmpty) keep.add(trailingEmpty);

                // 从后往前删，避免索引错位
                for (let i = slots.length - 1; i >= 0; i--) {
                    if (keep.has(slots[i])) continue;
                    const idx = indexOfSlot(slots[i]);
                    if (idx >= 0) node.removeInput(idx);
                }

                refreshAll();
                // 末尾没有空位（连线一直连到最后一个口，或原空位编号不对）→ 补一个。
                // 这里用 force 跳过加载期守卫：onConfigure 末尾的裁剪是安全时机。
                node.__joinerSyncSlots(true);
            } catch (e) {
                console.warn("[ComfyUI_MyComfyuiTools] StringJoiner 输入口裁剪异常:", e);
            }
        };

        if (labelWidget) {
            const origCb = labelWidget.callback;
            labelWidget.callback = function (v) {
                if (origCb) origCb.call(this, v);
                refreshAll();
            };
        }

        // 裁剪时机：
        //   新建节点 → createNode() 只调 onNodeCreated（不会调 configure），
        //             此时节点还没连任何线，可以安全裁剪。
        //   加载工作流 → createNode() 之后还会调 configure()，而 configure()
        //             是按「端口名」把序列化数据里的连线重新指回端口的，
        //             所以必须等它跑完（onConfigure）才能裁，否则连线会丢。
        //
        // 这里用微任务推迟到本轮同步代码之后：如果本节点是加载工作流来的，
        // configure() 会在同一轮同步流程里跑完并置 __joinerConfigured；
        // 若仍没有该标志，说明是新建节点，此时才裁剪。
        Promise.resolve().then(() => {
            if (!node.__joinerTrimSlots) return;
            if (node.__joinerConfigured) return; // 加载路径：交给 onConfigure 处理
            node.__joinerTrimSlots();
        });

        // 兜底：等节点挂上 graph 后补一次（重开工作流时连线事件可能已过）
        requestAnimationFrame(() => requestAnimationFrame(() => {
            if (node.__joinerRefreshAll) node.__joinerRefreshAll();
            if (node.__joinerSyncSlots && !joinerIsConfiguring()) node.__joinerSyncSlots();
        }));
    };
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.CategoryItemWidget",

    async beforeRegisterNodeDef(nodeType, nodeData, app) {
        // StringJoiner 有独立的接入点标签逻辑，不走选择器分支
        if (JOINER_NODES.includes(nodeData.name)) {
            setupStringJoiner(nodeType);
            return;
        }

        if (!ALL_SELECTOR_NODES.includes(nodeData.name)) {
            return;
        }

        const isCategorized = CATEGORIZED_NODES.includes(nodeData.name);

        // Style Selector 曾从单级下拉改为两级，加载旧工作流时需摆正参数位置
        // （beforeRegisterNodeDef 对每个节点类型只调用一次，不会重复包装）
        if (nodeData.name === "JsonStyleSelector") {
            const origOnConfigure = nodeType.prototype.onConfigure;
            nodeType.prototype.onConfigure = function (info) {
                if (origOnConfigure) {
                    origOnConfigure.apply(this, arguments);
                }
                try {
                    migrateLegacyStyleWidgets(this, info);
                } catch (e) {
                    console.warn("[ComfyUI_MyComfyuiTools] Style Selector 旧工作流迁移异常:", e);
                }
            };
        }

        // 保存原始的onNodeCreated
        const originalOnNodeCreated = nodeType.prototype.onNodeCreated;

        nodeType.prototype.onNodeCreated = function () {
            // 调用原始方法
            if (originalOnNodeCreated) {
                originalOnNodeCreated.apply(this);
            }

            const node = this;

            // custom_text 多显示 2 行：告知框架更高的布局高度。
            // DOM 可能尚未挂载，最多重试 30 帧。
            let tries = 0;
            const applyTaller = () => {
                const w = (node.widgets || []).find((x) => x.name === "custom_text");
                if (w && w.element) {
                    makeCustomTextTaller(node, w);
                    return;
                }
                if (tries++ < 30) requestAnimationFrame(applyTaller);
            };
            applyTaller();

            let categoryItemMap = {};
            let onCategoryChange = null;

            if (isCategorized) {
                const categoryWidget = this.widgets.find((w) => w.name === "category_select");
                const itemWidget = this.widgets.find((w) => w.name === "item_select");

                if (!categoryWidget || !itemWidget) {
                    return;
                }

                // 分类选择变化时的处理函数
                onCategoryChange = () => {
                    const selectedCategory = categoryWidget.value;

                    if (
                        selectedCategory &&
                        selectedCategory !== "无 (None)" &&
                        selectedCategory !== "随机 (Random)" &&
                        selectedCategory !== "自定义 (Custom)" &&
                        !selectedCategory.startsWith("--- ")
                    ) {
                        // 获取该分类下的原始项目列表
                        const originalItems = categoryItemMap[selectedCategory] || [];

                        // 在列表开头添加"全部"选项（用特殊格式标识）
                        const items = ["*全部* (随机)"].concat(originalItems);
                        itemWidget.options.values = items;

                        // 如果当前选中的项目不在新列表中，重置选择到"全部"
                        if (items.length > 0 && !items.includes(itemWidget.value)) {
                            itemWidget.value = items[0]; // "*全部* (随机)"
                        }

                        // 显示item_widget
                        if (itemWidget.parentEl) {
                            itemWidget.parentEl.style.display = "";
                        }
                    } else {
                        // 对于"无"、"随机"、"自定义"选项，隐藏item_widget
                        itemWidget.options.values = [];
                        itemWidget.value = "[隐藏]"; // 重置值避免验证错误

                        // 隐藏widget
                        if (itemWidget.parentEl) {
                            itemWidget.parentEl.style.display = "none";
                        }
                    }
                };

                // 初始构建分类 -> 项目映射
                categoryItemMap = buildCategoryItemMap(itemWidget.options.values);

                // 保存原始callback
                const originalCallback = categoryWidget.callback;

                // 监听category_widget变化 - 使用新的回调函数
                categoryWidget.callback = (value) => {
                    // 调用原始callback（如果有）
                    if (originalCallback) {
                        try {
                            originalCallback.call(categoryWidget, value);
                        } catch (e) {
                            // 忽略错误
                        }
                    }
                    onCategoryChange();
                };

                // 初始调用一次
                onCategoryChange();
            }

            // --- 热更新：刷新按钮 ---
            const refresh = async () => {
                try {
                    const input = await fetchFreshInput(nodeData.name);
                    applyFreshOptions(node, input.required);
                    if (isCategorized && onCategoryChange) {
                        // 选项已更新，重建分类映射并重算第二级菜单
                        const itemWidget = node.widgets.find((w) => w.name === "item_select");
                        if (itemWidget) {
                            categoryItemMap = buildCategoryItemMap(itemWidget.options.values);
                        }
                        onCategoryChange();
                    }
                    node.setDirtyCanvas(true, true);
                } catch (e) {
                    console.error("[ComfyUI_MyComfyuiTools] 刷新 JSON 失败:", e);
                }
            };

            this.addWidget("button", "🔄 刷新 JSON", null, () => {
                refresh();
            }, { serialize: false });
        };
    },
});
