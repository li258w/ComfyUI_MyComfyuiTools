/**
 * StringJoiner 动态输入口 · 单元测试
 *
 * 运行：node selftest_joiner_slots.js
 *
 * 这个测试的重点不是「跑通代码」，而是**忠实复现 ComfyUI 0.43 前端的真实语义**，
 * 因为这套逻辑的每一处坑都来自对前端机制的误解：
 *
 *   1. input.link 已废弃。真实前端里它是 store 派生出来的只读值：
 *        - getter 会 warnDeprecated；
 *        - setter 收到非 null 值时直接 return（空操作）。
 *      所以 mock 里的 link 只能由「连线动作」赋值，外部写 input.link = 123 无效。
 *      如果生产代码偷偷用 input.link 写值，这里会立刻暴露。
 *
 *   2. configure() 是按「端口名」映射的。
 *      加载工作流时 litegraphService 用 inputByName 把 data.inputs 依节点定义
 *      顺序重排，随后 realignInputLinkSlots() 再按名字把连线指回端口。
 *      → 端口名一旦被重命名/重排，旧工作流连线就错位。
 *
 *   3. 加载期间也会触发 onConnectionsChange。
 *      所以代码必须用 app.configuringGraph 挡住「自动追加输入口」。
 *
 *   4. removeInput(index) 内部走 replaceNodeInputs，会重算剩余连线的 target_slot。
 *      mock 同步复刻了这一步。
 */

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const WIDGETS_JS = path.join(__dirname, "js", "widgets.js");

// ── 抽出被测代码 ─────────────────────────────────────────────────
const src = fs.readFileSync(WIDGETS_JS, "utf8");

function extractBlock(text, startMarker, endMarker) {
    const s = text.indexOf(startMarker);
    if (s < 0) throw new Error("找不到起始标记: " + startMarker);
    const e = text.indexOf(endMarker, s);
    if (e < 0) throw new Error("找不到结束标记: " + endMarker);
    return text.slice(s, e);
}

const codeUnderTest = extractBlock(src, "// ── StringJoiner 接入点名", "app.registerExtension({");

const INPUT_TYPE = 1;

// ── Mock：模拟新版 NodeInputSlot（link 只读、setter 空操作）────────
class MockInputSlot {
    constructor(name, type, extra) {
        Object.assign(this, extra || {});
        this.name = name;
        this.type = type;
        this.label = name;
        this._link = null; // 真实连线只存在于 graph 的 link 表里
        this._node = null;
    }

    // 复刻 NodeInputSlot.link 的废弃语义
    get link() {
        return this._link ? this._link.id : null;
    }

    set link(_v) {
        // deprecated：非 null 赋值是空操作（这里一律忽略，跟真实前端一致）
    }
}

class MockNode {
    constructor(opts = {}) {
        this.title = opts.title || "StringJoiner";
        this.inputs = [];
        this.widgets = opts.widgets || [];
        this.graph = opts.graph || null;
        this.type = "StringJoiner";
        this._nextLinkId = 1;
        // 节点创建时，后端 INPUT_TYPES 会建出 string_1..string_8 共 8 个口。
        // 这些口在 INPUT_TYPES 里是 optional，前端 addInputSocket 会给它们
        // shape = RenderShape.HollowCircle(7)（空心圆）。
        // 另外真实 node.inputs 后面还跟着 3 个 widget 端口
        // （separator_select / custom_separator / slot_labels），这里一并用
        // widgetInputs 模拟，确保被测代码不会把「最后一个 input」当成最后一个 socket。
        const defInputs = opts.defInputs == null ? 8 : opts.defInputs;
        for (let i = 1; i <= defInputs; i++) {
            this.addInput("string_" + i, "STRING", {
                localized_name: "string_" + i,
                shape: 7, // RenderShape.HollowCircle
            });
        }
        for (const name of opts.widgetInputs || []) {
            this.addInput(name, "COMBO", {
                localized_name: name,
                widget: { name },
            });
        }
    }

    // 复刻 LGraphNode.addInput：push 到 inputs 末尾
    addInput(name, type, extra) {
        const slot = new MockInputSlot(name, type || "STRING", extra);
        slot._node = this;
        this.inputs.push(slot);
        return slot;
    }

    // 复刻 LGraphNode.removeInput：删口 + 重算剩余连线的 target_slot
    removeInput(index) {
        if (index < 0 || index >= this.inputs.length) return;
        this.inputs.splice(index, 1);
        this.inputs.forEach((s, i) => {
            if (s._link) s._link.target_slot = i;
        });
    }

    isInputConnected(index) {
        const s = this.inputs[index];
        return !!(s && s._link);
    }

    getInputLink(index) {
        const s = this.inputs[index];
        return (s && s._link) || null;
    }
}

class MockGraph {
    constructor() {
        this.links = new Map(); // 新版 graph.links 已是 Map，不是对象
        this._nodes = new Map();
    }
    getNodeById(id) {
        return this._nodes.get(id) || null;
    }
}

// ── 连线 / 断线（模拟用户拖线，是唯一能建立 link 的途径）──────────
function connect(node, name, originTitle = "SomeNode") {
    const input = node.inputs.find((i) => i.name === name);
    if (!input) throw new Error("找不到输入口: " + name);
    const originId = 9000 + node._nextLinkId;
    node.graph._nodes.set(originId, { id: originId, title: originTitle });
    const link = {
        id: node._nextLinkId++,
        origin_id: originId,
        origin_slot: 0,
        target_id: 1,
        target_slot: node.inputs.indexOf(input),
        type: "STRING",
    };
    node.graph.links.set(link.id, link);
    input._link = link;
    return input;
}

function disconnect(node, name) {
    const input = node.inputs.find((i) => i.name === name);
    if (!input) throw new Error("找不到输入口: " + name);
    if (input._link) node.graph.links.delete(input._link.id);
    input._link = null;
}

// ── 沙箱 ─────────────────────────────────────────────────────────
const rafQueue = [];
let sandbox = null;

function makeSandbox() {
    rafQueue.length = 0;
    const ctx = {
        console,
        LiteGraph: { INPUT: INPUT_TYPE },
        // 真实的 rAF 是「当前任务结束后」才跑，这里排队，由 drain() 手动推平
        requestAnimationFrame: (fn) => {
            rafQueue.push(fn);
            return rafQueue.length;
        },
        app: { configuringGraph: false },
    };
    vm.createContext(ctx);
    vm.runInContext(codeUnderTest + "\n;globalThis.__setup = setupStringJoiner;", ctx);
    sandbox = ctx;
    return ctx;
}

// 推平排队的 requestAnimationFrame 回调（含嵌套）
function drainRaf() {
    let guard = 0;
    while (rafQueue.length) {
        if (++guard > 20) throw new Error("rAF 递归过深");
        const fn = rafQueue.shift();
        fn();
    }
}

// ── 构建节点 ─────────────────────────────────────────────────────
// StringJoiner 的 widget 端口：真实 node.inputs 里排在 string_1..8 之后
const JOINER_WIDGET_INPUTS = ["separator_select", "custom_separator", "slot_labels"];

async function buildNode(opts = {}) {
    const ctx = makeSandbox();
    const graph = new MockGraph();
    const node = new MockNode({
        graph,
        widgets: opts.widgets || [],
        defInputs: opts.defInputs,
        widgetInputs: JOINER_WIDGET_INPUTS,
    });

    const nodeType = {
        prototype: {
            onConnectionsChange: null,
            onConfigure: null,
            onNodeCreated: null,
        },
    };
    ctx.__setup(nodeType);

    node.onConnectionsChange = nodeType.prototype.onConnectionsChange;
    node.onConfigure = nodeType.prototype.onConfigure;
    node.onNodeCreated = nodeType.prototype.onNodeCreated;

    node.onNodeCreated();

    if (opts.load) {
        loadWorkflow(node, opts.load);
    } else {
        // 新建节点：没有 configure，等微任务里的裁剪跑完
        await Promise.resolve();
        await Promise.resolve();
        drainRaf();
    }
    return node;
}

/**
 * 复刻 ComfyUI 0.43 的加载流程：
 *   createNode()（已建出 8 个口）
 *     → configure(data)：按「名字」把 data.inputs 映射回端口
 *     → realignInputLinkSlots()：按名字把连线指回端口（同时触发 onConnectionsChange）
 *     → onConfigure()
 * 整个过程 app.configuringGraph === true。
 */
function loadWorkflow(node, { connected = [] } = {}) {
    const dataInputs = node.inputs.map((s) => ({ name: s.name, type: s.type, link: null }));
    for (const name of connected) {
        const item = dataInputs.find((d) => d.name === name);
        if (!item) throw new Error("序列化数据里没有这个端口: " + name);
        item.link = "pending";
    }

    sandbox.app.configuringGraph = true;
    try {
        // realign：按名字把连线指回端口
        for (const item of dataInputs) {
            if (item.link == null) continue;
            const slot = node.inputs.find((s) => s.name === item.name);
            connect(node, slot.name);
            // 真实前端恢复连线时同样会触发 onConnectionsChange
            node.onConnectionsChange(INPUT_TYPE, node.inputs.indexOf(slot), true, slot._link);
        }
        node.onConfigure({ inputs: dataInputs });
    } finally {
        sandbox.app.configuringGraph = false;
    }
    return node;
}

// ── 断言工具 ─────────────────────────────────────────────────────
let passed = 0;
let failed = 0;
const failures = [];

function check(name, cond, detail = "") {
    if (cond) {
        passed++;
        console.log("  [PASS] " + name);
    } else {
        failed++;
        failures.push(name + (detail ? " → " + detail : ""));
        console.log("  [FAIL] " + name + (detail ? " → " + detail : ""));
    }
}

const slotNames = (node) =>
    node.inputs.filter((i) => /^string_\d+$/.test(i.name)).map((i) => i.name);

const connectedNames = (node) =>
    node.inputs.filter((i) => /^string_\d+$/.test(i.name) && i._link).map((i) => i.name);

const emptyNames = (node) =>
    node.inputs.filter((i) => /^string_\d+$/.test(i.name) && !i._link).map((i) => i.name);

const isAscending = (names) => {
    const sorted = [...names].sort((a, b) => Number(a.slice(7)) - Number(b.slice(7)));
    return JSON.stringify(names) === JSON.stringify(sorted);
};

const J = (v) => JSON.stringify(v);

// ── 用例 ─────────────────────────────────────────────────────────
async function main() {
    console.log("\n=== StringJoiner 动态输入口 · 单元测试 ===\n");

    // 用例 1
    console.log("[用例1] 新建节点：只显示 1 个空口");
    {
        const node = await buildNode();
        check("只有 1 个输入口", slotNames(node).length === 1, "实际: " + J(slotNames(node)));
        check("保留的是 string_1", slotNames(node)[0] === "string_1", "实际: " + slotNames(node)[0]);
        check("有且仅有 1 个空位", emptyNames(node).length === 1, "实际: " + J(emptyNames(node)));
    }

    // 用例 2
    console.log("\n[用例2] 连上第 1 个：末尾追加第 2 个空口");
    {
        const node = await buildNode();
        connect(node, "string_1");
        node.onConnectionsChange(INPUT_TYPE, 0, true, null);
        drainRaf();
        check("变为 2 个输入口", slotNames(node).length === 2, "实际: " + J(slotNames(node)));
        check("顺序 string_1, string_2", J(slotNames(node)) === J(["string_1", "string_2"]),
            "实际: " + J(slotNames(node)));
        check("仍只有 1 个空位", emptyNames(node).length === 1, "实际: " + J(emptyNames(node)));
        check("空位是末尾 string_2", emptyNames(node)[0] === "string_2", "实际: " + J(emptyNames(node)));
    }

    // 用例 3
    console.log("\n[用例3] 连续连 3 个：依次追加，顺序稳定");
    {
        const node = await buildNode();
        connect(node, "string_1"); node.onConnectionsChange(INPUT_TYPE, 0, true, null);
        connect(node, "string_2"); node.onConnectionsChange(INPUT_TYPE, 1, true, null);
        connect(node, "string_3"); node.onConnectionsChange(INPUT_TYPE, 2, true, null);
        drainRaf();
        check("变为 4 个输入口", slotNames(node).length === 4, "实际: " + J(slotNames(node)));
        check("顺序 string_1..string_4",
            J(slotNames(node)) === J(["string_1", "string_2", "string_3", "string_4"]),
            "实际: " + J(slotNames(node)));
        check("始终只有 1 个空位", emptyNames(node).length === 1, "实际: " + J(emptyNames(node)));
        check("空位在末尾 string_4", emptyNames(node)[0] === "string_4", "实际: " + J(emptyNames(node)));
        check("3 个连接都还在", connectedNames(node).length === 3, "实际: " + J(connectedNames(node)));
    }

    // 用例 4 —— 旧工作流：string_1 与 string_3 已连线（跳号）
    console.log("\n[用例4] 加载旧工作流（string_1、string_3 已连）：连线不丢、端口不重命名");
    {
        const node = await buildNode({ load: { connected: ["string_1", "string_3"] } });
        check("保留了 2 个已连线口", connectedNames(node).length === 2, "实际: " + J(connectedNames(node)));
        check("连线口名字未被改写（不重命名）",
            J(connectedNames(node)) === J(["string_1", "string_3"]),
            "实际: " + J(connectedNames(node)));
        check("空位恰好 1 个", emptyNames(node).length === 1, "实际: " + J(emptyNames(node)));
        check("空位编号 = 已用最大编号+1（string_4）",
            emptyNames(node)[0] === "string_4", "实际: " + J(emptyNames(node)));
        check("数组顺序 == 名字升序（= 后端拼接顺序）", isAscending(slotNames(node)),
            "实际: " + J(slotNames(node)));
    }

    // 用例 5
    console.log("\n[用例5] 加载后继续往后连：编号接续，不跳号、不插队");
    {
        const node = await buildNode({ load: { connected: ["string_1", "string_3"] } });
        const idx = node.inputs.findIndex((i) => i.name === "string_4");
        connect(node, "string_4");
        node.onConnectionsChange(INPUT_TYPE, idx, true, null);
        drainRaf();
        check("追加了 string_5",
            slotNames(node).includes("string_5"), "实际: " + J(slotNames(node)));
        check("没有 string_6（只补 1 个空位）",
            !slotNames(node).includes("string_6"), "实际: " + J(slotNames(node)));
        check("数组顺序 == 名字升序", isAscending(slotNames(node)), "实际: " + J(slotNames(node)));
        check("仍只有 1 个空位", emptyNames(node).length === 1, "实际: " + J(emptyNames(node)));
    }

    // 用例 6 —— 上限
    console.log("\n[用例6] 8 个口全连满：不再追加");
    {
        const all = ["string_1", "string_2", "string_3", "string_4",
                     "string_5", "string_6", "string_7", "string_8"];
        const node = await buildNode({ load: { connected: all } });
        check("保留 8 个口", slotNames(node).length === 8, "实际: " + slotNames(node).length);
        check("没有第 9 个口", !slotNames(node).includes("string_9"), "实际: " + J(slotNames(node)));
        check("8 个连接全在", connectedNames(node).length === 8, "实际: " + connectedNames(node).length);
        // 再补一次事件也不该越界
        node.onConnectionsChange(INPUT_TYPE, 7, true, null);
        drainRaf();
        check("再次触发仍不超过 8", slotNames(node).length <= 8, "实际: " + slotNames(node).length);
    }

    // 用例 7 —— 断开中间口，重开工作流后空位回归 1 个
    console.log("\n[用例7] 断开中间口 → 重开工作流：空位回到 1 个且编号规范");
    {
        const node = await buildNode();
        connect(node, "string_1"); node.onConnectionsChange(INPUT_TYPE, 0, true, null);
        connect(node, "string_2"); node.onConnectionsChange(INPUT_TYPE, 1, true, null);
        drainRaf();
        check("准备态：3 个口、1 个空位", slotNames(node).length === 3 && emptyNames(node).length === 1,
            "实际: " + J(slotNames(node)));

        // 断开 string_1：只刷新标签，不删口
        disconnect(node, "string_1");
        node.onConnectionsChange(INPUT_TYPE, 0, false, null);
        drainRaf();
        check("断开不删口", slotNames(node).length === 3, "实际: " + J(slotNames(node)));
        check("断开后空位变 2 个（string_1 + 末尾）", emptyNames(node).length === 2,
            "实际: " + J(emptyNames(node)));

        // 保存再重开：应裁到「已连的 string_2」+ 1 个规范空位
        loadWorkflow(node, { connected: ["string_2"] });
        check("重开后只剩 2 个口", slotNames(node).length === 2, "实际: " + J(slotNames(node)));
        check("重开后只有 1 个空位", emptyNames(node).length === 1, "实际: " + J(emptyNames(node)));
        check("空位编号规范为 string_3", emptyNames(node)[0] === "string_3",
            "实际: " + J(emptyNames(node)));
    }

    // 用例 8 —— 加载期守卫
    console.log("\n[用例8] app.configuringGraph 守卫：加载期不自动追加");
    {
        const node = await buildNode();
        connect(node, "string_1");

        sandbox.app.configuringGraph = true;
        node.onConnectionsChange(INPUT_TYPE, 0, true, null);
        drainRaf();
        check("加载期连上末尾口也不追加", slotNames(node).length === 1,
            "实际: " + J(slotNames(node)));

        sandbox.app.configuringGraph = false;
        node.onConnectionsChange(INPUT_TYPE, 0, true, null);
        drainRaf();
        check("退出加载期后正常追加", slotNames(node).length === 2,
            "实际: " + J(slotNames(node)));
    }

    // 用例 9 —— 标签规则
    console.log("\n[用例9] 端口标签：已连显源标题（截断）/ 未连显自定义名");
    {
        const labels = { name: "slot_labels", type: "string", value: "提示词\n负面", callback: null };
        const node = await buildNode({ widgets: [labels] });
        connect(node, "string_1", "CLIP Text Encode");
        node.onConnectionsChange(INPUT_TYPE, 0, true, null);
        drainRaf();

        const s1 = node.inputs.find((i) => i.name === "string_1");
        const s2 = node.inputs.find((i) => i.name === "string_2");
        check("已连口显示源节点标题并截断", s1.label === "CLIP Tex…", "实际: " + s1.label);
        check("未连口显示 slot_labels 自定义名", s2.label === "负面", "实际: " + s2.label);

        disconnect(node, "string_1");
        node.onConnectionsChange(INPUT_TYPE, 0, false, null);
        check("断开后回落为自定义名", s1.label === "提示词", "实际: " + s1.label);

        labels.value = "新名字";
        if (labels.callback) labels.callback("新名字");
        check("改编 slot_labels 后即时刷新", s1.label === "新名字", "实际: " + s1.label);
    }

    // 用例 10 —— 端口名必须是连续编号，且永不重命名
    console.log("\n[用例10] 端口名恒在 string_1..string_8 之内，且从不被改写");
    {
        const node = await buildNode({ load: { connected: ["string_2"] } });
        const names = slotNames(node);
        check("所有端口名都在 1..8 范围内",
            names.every((n) => {
                const k = Number(n.slice(7));
                return k >= 1 && k <= 8;
            }), "实际: " + J(names));
        check("string_2 未被重命名为 string_1", names.includes("string_2") && !names.includes("string_1"),
            "实际: " + J(names));
    }

    // 用例 11 —— 加载期「裁剪后强制补位」
    // 构造一个没有尾部空位的序列化结果（所有已声明的口都连上了），
    // 验证 onConfigure 内的 force 补位能在 configuringGraph=true 时仍然生效。
    console.log("\n[用例11] 加载期裁剪后补位：force 路径在 configuringGraph 下依然生效");
    {
        const node = await buildNode({ defInputs: 2, load: { connected: ["string_1", "string_2"] } });
        check("末尾补出了 string_3", slotNames(node).includes("string_3"),
            "实际: " + J(slotNames(node)));
        check("空位恰好 1 个", emptyNames(node).length === 1, "实际: " + J(emptyNames(node)));
        check("原有两个连接都在", connectedNames(node).length === 2,
            "实际: " + J(connectedNames(node)));
        check("顺序仍为升序", isAscending(slotNames(node)), "实际: " + J(slotNames(node)));
    }

    // 用例 12 —— widget 端口混在 node.inputs 里也不影响判定
    // 真实 node.inputs = [string_1..8, separator_select, custom_separator, slot_labels]，
    // 新空口会被 append 到最后（在 widget 端口之后）。
    // 要求：① 仍被识别为「最后一个 socket」 ② 继承 optional 的空心圆样式。
    console.log("\n[用例12] widget 端口混排：新空口仍在 socket 末尾且继承样式");
    {
        const node = await buildNode();
        connect(node, "string_1");
        node.onConnectionsChange(INPUT_TYPE, 0, true, null);
        drainRaf();

        const names = slotNames(node);
        check("新增的 string_2 在 string 序列末尾", names[names.length - 1] === "string_2",
            "实际: " + J(names));

        const s2 = node.inputs.find((i) => i.name === "string_2");
        check("新空口继承了 optional 的 shape(7)", s2 && s2.shape === 7,
            "实际: " + (s2 ? s2.shape : "无此口"));

        const widgetSlots = node.inputs.filter((i) => i.widget);
        check("widget 端口未被误删/误动", widgetSlots.length === 3,
            "实际: " + widgetSlots.length);

        // 再连一个，确认仍按 string 序列递增（不受 widget 端口干扰）
        const idx2 = node.inputs.findIndex((i) => i.name === "string_2");
        connect(node, "string_2");
        node.onConnectionsChange(INPUT_TYPE, idx2, true, null);
        drainRaf();
        check("继续追加 string_3",
            slotNames(node).includes("string_3"), "实际: " + J(slotNames(node)));
        check("仍只有 1 个空位", emptyNames(node).length === 1, "实际: " + J(emptyNames(node)));
    }

    // ── 汇总 ────────────────────────────────────────────────────
    console.log("\n=== 结果 ===");
    console.log("通过: " + passed + "  失败: " + failed);
    if (failed > 0) {
        console.log("\n失败明细:");
        failures.forEach((f) => console.log("  - " + f));
        process.exit(1);
    }
    console.log("全部通过 ✅");
}

main().catch((e) => {
    console.error("测试异常:", e);
    process.exit(1);
});
