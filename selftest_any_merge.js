/**
 * Any Merge 前端 · 动态输入口 + 类型强校验 单元测试
 *
 * 运行：node selftest_any_merge.js
 *
 * mock 忠实复现 ComfyUI 0.43 前端语义（这些是上一轮踩坑换来的）：
 *   · input.link 是只读派生值，setter 对非 null 赋值是空操作
 *   · 连接状态用 node.isInputConnected(idx) / node.getInputLink(idx)
 *   · onConnectInput(slot, type, output, srcNode, srcSlot) 返回 false 可取消连接
 *   · configure() 按「端口名」恢复数据，加载期会触发 onConnectionsChange
 *   · removeInput(idx) 会重算剩余连线的 target_slot
 */

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = path.join(__dirname, "js", "any_merge.js");
const text = fs.readFileSync(SRC, "utf8");

function extractBlock(s, startMarker, endMarker) {
    const a = s.indexOf(startMarker);
    if (a < 0) throw new Error("找不到起始标记: " + startMarker);
    const b = s.indexOf(endMarker, a);
    if (b < 0) throw new Error("找不到结束标记: " + endMarker);
    return s.slice(a, b);
}

const code = extractBlock(text, 'const ANY_MERGE_NODES = ["AnyMerge"]', "app.registerExtension({");
const INPUT_TYPE = 1;

// ── Mock ─────────────────────────────────────────────────────────
class MockInputSlot {
    constructor(name, type, extra) {
        Object.assign(this, extra || {});
        this.name = name;
        this.type = type;
        this.label = name;
        this._link = null;
    }
    get link() { return this._link ? this._link.id : null; }
    set link(_v) { /* 废弃：非 null 赋值是空操作 */ }
}

class MockNode {
    constructor(opts = {}) {
        this.title = "Any Merge";
        this.inputs = [];
        this.outputs = [{ name: "value", type: "*" }];
        this.graph = opts.graph || null;
        this.type = "AnyMerge";
        this._nextLinkId = 1;
        for (let i = 1; i <= 8; i++) {
            this.addInput("any_" + i, "*", { localized_name: "any_" + i, shape: 7 });
        }
    }
    addInput(name, type, extra) {
        const slot = new MockInputSlot(name, type, extra);
        this.inputs.push(slot);
        return slot;
    }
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
        this.links = new Map();
        this._nodes = new Map();
    }
    getNodeById(id) { return this._nodes.get(id) || null; }
}

const rafQueue = [];
let sandbox = null;

function makeSandbox() {
    rafQueue.length = 0;
    const ctx = {
        console,
        LiteGraph: { INPUT: INPUT_TYPE },
        app: { configuringGraph: false },
        requestAnimationFrame: (fn) => { rafQueue.push(fn); return rafQueue.length; },
    };
    // 故意不提供 document → amShowHint 走 typeof document === "undefined" 分支
    vm.createContext(ctx);
    vm.runInContext(code + "\n;globalThis.__setup = setupAnyMerge;", ctx);
    sandbox = ctx;
    return ctx;
}

function drainRaf() {
    let guard = 0;
    while (rafQueue.length) {
        if (++guard > 20) throw new Error("rAF 递归过深");
        rafQueue.shift()();
    }
}

async function buildNode() {
    const ctx = makeSandbox();
    const node = new MockNode({ graph: new MockGraph() });
    const nodeType = {
        prototype: {
            onConnectInput: null, onConnectionsChange: null,
            onConfigure: null, onNodeCreated: null,
        },
    };
    ctx.__setup(nodeType);
    const p = nodeType.prototype;
    for (const k of ["onConnectInput", "onConnectionsChange", "onConfigure", "onNodeCreated"]) {
        node[k] = p[k];
    }
    node.onNodeCreated();
    await Promise.resolve();
    await Promise.resolve();
    drainRaf();
    return node;
}

// 模拟「加载工作流」的建节点阶段：createNode() 会先建出全部 8 个口，
// 裁剪被排在微任务里且会被 onConfigure 的 __amConfigured 标志跳过。
// 所以这里同步返回、不 flush 微任务，交给 loadWorkflow 接着跑。
function buildRawNode() {
    const ctx = makeSandbox();
    const node = new MockNode({ graph: new MockGraph() });
    const nodeType = {
        prototype: {
            onConnectInput: null, onConnectionsChange: null,
            onConfigure: null, onNodeCreated: null,
        },
    };
    ctx.__setup(nodeType);
    const p = nodeType.prototype;
    for (const k of ["onConnectInput", "onConnectionsChange", "onConfigure", "onNodeCreated"]) {
        node[k] = p[k];
    }
    node.onNodeCreated();
    return node;
}

// 建立一条连线：先走拦截钩子，被拒绝就返回 false
function connect(node, name, outType, title = "Source") {
    const idx = node.inputs.findIndex((i) => i.name === name);
    if (idx < 0) throw new Error("找不到输入口: " + name);
    const input = node.inputs[idx];
    const srcId = 9000 + node._nextLinkId;
    const src = { id: srcId, title, outputs: [{ name: "out", type: outType }] };
    const allowed = node.onConnectInput(idx, outType, src.outputs[0], src, 0);
    if (allowed === false) return false;

    node.graph._nodes.set(srcId, src);
    const link = {
        id: node._nextLinkId++, origin_id: srcId, origin_slot: 0,
        target_id: 1, target_slot: idx, type: outType,
    };
    node.graph.links.set(link.id, link);
    input._link = link;
    node.onConnectionsChange(INPUT_TYPE, idx, true, link);
    drainRaf();
    return true;
}

function disconnect(node, name) {
    const idx = node.inputs.findIndex((i) => i.name === name);
    if (idx < 0) throw new Error("找不到输入口: " + name);
    const input = node.inputs[idx];
    if (input._link) node.graph.links.delete(input._link.id);
    input._link = null;
    node.onConnectionsChange(INPUT_TYPE, idx, false, null);
    drainRaf();
}

// 模拟 workflow 加载：configure 期间恢复连线 → onConfigure
function loadWorkflow(node, connected) {
    const data = node.inputs.map((s) => ({ name: s.name, type: s.type, link: null }));
    sandbox.app.configuringGraph = true;
    try {
        for (const [name, outType] of connected) {
            const idx = node.inputs.findIndex((s) => s.name === name);
            const input = node.inputs[idx];
            const srcId = 9000 + node._nextLinkId;
            const src = { id: srcId, title: "Source", outputs: [{ name: "out", type: outType }] };
            node.graph._nodes.set(srcId, src);
            const link = {
                id: node._nextLinkId++, origin_id: srcId, origin_slot: 0,
                target_slot: idx, type: outType,
            };
            node.graph.links.set(link.id, link);
            input._link = link;
            // 真实前端 configure 会对每个 input 触发一次 connected=true
            node.onConnectionsChange(INPUT_TYPE, idx, true, link);
        }
        node.onConfigure({ inputs: data });
    } finally {
        sandbox.app.configuringGraph = false;
    }
    drainRaf();
}

// ── 断言 ────────────────────────────────────────────────────────
let passed = 0, failed = 0;
const failures = [];
function check(name, cond, detail = "") {
    if (cond) { passed++; console.log("  [PASS] " + name); }
    else {
        failed++;
        failures.push(name + (detail ? " → " + detail : ""));
        console.log("  [FAIL] " + name + (detail ? " → " + detail : ""));
    }
}
const names = (n) => n.inputs.filter((i) => /^any_\d+$/.test(i.name)).map((i) => i.name);
const emptyNames = (n) => n.inputs.filter((i) => /^any_\d+$/.test(i.name) && !i._link).map((i) => i.name);
const connectedNames = (n) => n.inputs.filter((i) => /^any_\d+$/.test(i.name) && i._link).map((i) => i.name);
const ascending = (a) => JSON.stringify(a) === JSON.stringify([...a].sort((x, y) => Number(x.slice(4)) - Number(y.slice(4))));
const J = (v) => JSON.stringify(v);

async function main() {
    console.log("\n=== Any Merge 前端 · 单元测试 ===\n");

    console.log("[用例1] 新建节点：1 个空口、未锁定");
    {
        const n = await buildNode();
        check("只有 1 个输入口", names(n).length === 1, J(names(n)));
        check("是 any_1", names(n)[0] === "any_1", J(names(n)));
        check("未锁定类型", (n.__amLockedType || null) === null, String(n.__amLockedType));
        check("空口标签显示「任意」", n.inputs[0].label === "任意", n.inputs[0].label);
        check("端口 type 保持通配 *", n.inputs[0].type === "*", n.inputs[0].type);
    }

    console.log("\n[用例2] 第一路 IMAGE：锁定类型 + 追加空口");
    {
        const n = await buildNode();
        check("连接被允许", connect(n, "any_1", "IMAGE", "Load Image") === true);
        check("锁定为 IMAGE", n.__amLockedType === "IMAGE", String(n.__amLockedType));
        check("追加了 any_2", names(n).includes("any_2"), J(names(n)));
        check("仍只有 1 个空位", emptyNames(n).length === 1, J(emptyNames(n)));
        const s2 = n.inputs.find((i) => i.name === "any_2");
        check("空口标签显示 [IMAGE]", s2.label === "[IMAGE]", s2.label);
        check("新口继承空心圆 shape", s2.shape === 7, String(s2.shape));
        check("已连口显示源节点标题", n.inputs[0].label === "Load Image", n.inputs[0].label);
    }

    console.log("\n[用例3] 同类型继续接：放行，顺序稳定");
    {
        const n = await buildNode();
        connect(n, "any_1", "IMAGE", "A");
        check("第二路 IMAGE 被允许", connect(n, "any_2", "IMAGE", "B") === true);
        check("锁定不变", n.__amLockedType === "IMAGE", String(n.__amLockedType));
        check("追加 any_3", names(n).includes("any_3"), J(names(n)));
        check("顺序升序", ascending(names(n)), J(names(n)));
        check("仍只有 1 个空位", emptyNames(n).length === 1, J(emptyNames(n)));
        check("2 条连接都在", connectedNames(n).length === 2, J(connectedNames(n)));
    }

    console.log("\n[用例4] 强校验：异类连线被拒绝");
    {
        const n = await buildNode();
        connect(n, "any_1", "IMAGE");
        const before = names(n).length;
        const ok = connect(n, "any_2", "LATENT");
        check("LATENT 被 onConnectInput 拒绝", ok === false, "返回值: " + ok);
        check("没有建立连线", connectedNames(n).length === 1, J(connectedNames(n)));
        check("口数没变", names(n).length === before, J(names(n)));
        check("锁定仍为 IMAGE", n.__amLockedType === "IMAGE", String(n.__amLockedType));
        check("any_2 仍是空位", emptyNames(n).includes("any_2"), J(emptyNames(n)));
    }

    console.log("\n[用例5] 断光所有线 → 解锁，可换类型");
    {
        const n = await buildNode();
        connect(n, "any_1", "IMAGE");
        connect(n, "any_2", "IMAGE");
        disconnect(n, "any_1");
        check("还有连线时不解锁", n.__amLockedType === "IMAGE", String(n.__amLockedType));
        disconnect(n, "any_2");
        check("断光后解锁", (n.__amLockedType || null) === null, String(n.__amLockedType));
        check("空口标签回到「任意」", n.inputs[0].label === "任意", n.inputs[0].label);
        check("换 LATENT 可以连接", connect(n, "any_1", "LATENT") === true);
        check("重新锁定为 LATENT", n.__amLockedType === "LATENT", String(n.__amLockedType));
        check("所有空口标签刷新为 [LATENT]",
            emptyNames(n).every((nm) => n.inputs.find((i) => i.name === nm).label === "[LATENT]"),
            J(emptyNames(n).map((nm) => n.inputs.find((i) => i.name === nm).label)));
    }

    console.log("\n[用例6] 通配源放行且不改锁定");
    {
        const n = await buildNode();
        connect(n, "any_1", "IMAGE");
        check("通配 * 源放行", connect(n, "any_2", "*") === true);
        check("锁定没被 * 冲掉", n.__amLockedType === "IMAGE", String(n.__amLockedType));
    }

    console.log("\n[用例7] 连满 8 个不再追加");
    {
        const n = await buildNode();
        for (let i = 1; i <= 8; i++) {
            const last = emptyNames(n)[0];
            if (!last) break;
            connect(n, last, "IMAGE");
        }
        check("恰好 8 个口", names(n).length === 8, J(names(n)));
        check("没有 any_9", !names(n).includes("any_9"), J(names(n)));
        check("8 条连接都在", connectedNames(n).length === 8, String(connectedNames(n).length));
        check("顺序升序", ascending(names(n)), J(names(n)));
    }

    console.log("\n[用例8] 加载旧工作流：推断锁定 + 裁剪，连线不丢");
    {
        const n = buildRawNode();   // createNode 阶段：8 个口都还在
        loadWorkflow(n, [["any_1", "IMAGE"], ["any_3", "IMAGE"]]);
        check("推断出锁定 IMAGE", n.__amLockedType === "IMAGE", String(n.__amLockedType));
        check("2 条连接都在", connectedNames(n).length === 2, J(connectedNames(n)));
        check("连线口名字未被改写", J(connectedNames(n)) === J(["any_1", "any_3"]), J(connectedNames(n)));
        check("只剩 1 个空位", emptyNames(n).length === 1, J(emptyNames(n)));
        check("空位编号规范为 any_4", emptyNames(n)[0] === "any_4", J(emptyNames(n)));
        check("顺序升序", ascending(names(n)), J(names(n)));
        check("空口标签 [IMAGE]",
            n.inputs.find((i) => i.name === "any_4").label === "[IMAGE]");
    }

    console.log("\n[用例9] 加载期守卫：configure 期间不追加空口");
    {
        const n = await buildNode();
        sandbox.app.configuringGraph = true;
        n.onConnectionsChange(INPUT_TYPE, 0, true, null);
        check("加载期不追加", names(n).length === 1, J(names(n)));
        sandbox.app.configuringGraph = false;
        check("退出加载期后不误锁", (n.__amLockedType || null) === null, String(n.__amLockedType));
    }

    console.log("\n[用例10] 端口 type 永远不被改写（不污染序列化）");
    {
        const n = await buildNode();
        connect(n, "any_1", "IMAGE");
        connect(n, "any_2", "IMAGE");
        check("所有端口 type 仍是 *", n.inputs.every((i) => i.type === "*"),
            J(n.inputs.map((i) => i.type)));
        check("输出口 type 也没被改", n.outputs[0].type === "*", n.outputs[0].type);
    }

    console.log("\n=== 结果 ===");
    console.log("通过: " + passed + "  失败: " + failed);
    if (failed) {
        console.log("\n失败明细:");
        failures.forEach((f) => console.log("  - " + f));
        process.exit(1);
    }
    console.log("全部通过 ✅");
}

main().catch((e) => { console.error("测试异常:", e); process.exit(1); });
