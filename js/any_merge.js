// ComfyUI_MyComfyuiTools · Any Merge 前端
//
// 复用 StringJoiner 的「按需追加空端口」交互，但换成任意类型 + 同类型强校验。
//
// 【交互规则】
//   · 初始只显示 1 个空口（any_1）；末尾空口被连上 → 在末尾追加 1 个新空口；
//     始终只留 1 个待连接空位；上限 any_8。
//   · 已建立的连接与顺序永不改动（只末尾追加，绝不重命名/重排/中间插入）。
//
// 【类型强校验】（二哥 2026-11-13 要求）
//   · 第一个连上的实际类型把整组口锁死，之后不同类型的线直接拒绝；
//   · 断光所有连线 → 解锁，可以重新接别的类型。
//
// ⚠️ 实现上的关键选择（都是上一轮踩坑换来的）：
//   (a) 输入口的 type 恒为 `*`，**绝不动态改**。
//       改了会被 ComfyUI 的 configure() 按名字映射 / realign 覆盖，
//       旧工作流的连线就会错位。类型约束纯靠 onConnectInput 拦截。
//   (b) `onConnectInput(slot, type, output, node, outSlot)` 是 LiteGraph 的
//       连接前钩子，第二个参数就是源输出的实际类型，返回 false 直接取消连接。
//       官方 autogrow 也用这个钩子，是正规路径。
//       注意：加载工作流时连线是 configure() 直接恢复的，**不走**这个钩子，
//       所以锁定类型必须在 onConfigure 里从已有连线重新推断 + 双 rAF 兜底。
//   (c) 锁定类型只存在内存里，不写 properties、不写端口 type，
//       因此完全不污染工作流序列化数据。
//   (d) 连接状态用 node.isInputConnected(idx) / node.getInputLink(idx)，
//       input.link 在新版前端已废弃；graph.links 是 Map。
//   (e) 删端口用 node.removeInput(idx)，它会重算后续连线的 target_slot。
//   (f) 加载期用 app.configuringGraph 挡住自动追加，否则旧图会被撑出多余空口。

import { app } from "../../../scripts/app.js";

const ANY_MERGE_NODES = ["AnyMerge"];
const AM_MAX_SLOTS = 8;
const AM_TITLE_MAX = 10;
const INPUT_TYPE = (typeof LiteGraph !== "undefined" && LiteGraph.INPUT) || 1;

const amIsConfiguring = () => {
    try {
        if (!app) return false;
        if (typeof app.configuringGraph === "boolean") return app.configuringGraph;
        if (typeof app.configuringGraphLevel === "number") return app.configuringGraphLevel > 0;
        return false;
    } catch (e) {
        return false;
    }
};

// COMFY_MATCHTYPE_V3 在前端输出口上等价于通配 `*`
const normalizeType = (t) => {
    const s = String(t || "").trim();
    return s === "" || s === "*" || s === "COMFY_MATCHTYPE_V3" ? "*" : s;
};

// 不依赖 UI 框架的轻量提示：拒绝了连线得让人知道为什么
let amToastEl = null;
let amToastTimer = null;
function amShowHint(message) {
    if (typeof document === "undefined") return;
    try {
        if (!amToastEl) {
            amToastEl = document.createElement("div");
            amToastEl.id = "mycomfyuitools-any-merge-hint";
            Object.assign(amToastEl.style, {
                position: "fixed", right: "24px", bottom: "24px", zIndex: "99999",
                maxWidth: "380px", padding: "10px 14px", borderRadius: "6px",
                background: "#7a2b2b", color: "#fff", fontSize: "13px",
                lineHeight: "1.5", boxShadow: "0 4px 16px rgba(0,0,0,.4)",
                pointerEvents: "none", opacity: "0", transition: "opacity .18s",
            });
            document.body.appendChild(amToastEl);
        }
        amToastEl.textContent = message;
        amToastEl.style.opacity = "1";
        clearTimeout(amToastTimer);
        amToastTimer = setTimeout(() => {
            if (amToastEl) amToastEl.style.opacity = "0";
        }, 2800);
    } catch (e) {
        console.warn("[ComfyUI_MyComfyuiTools] Any Merge 提示显示失败:", e);
    }
}

function setupAnyMerge(nodeType) {
    // ── 连接前拦截：类型强校验 ────────────────────────────────
    const origOnConnectInput = nodeType.prototype.onConnectInput;
    nodeType.prototype.onConnectInput = function (targetSlot, type, output, sourceNode, sourceSlot) {
        const node = this;
        const input = node.inputs && node.inputs[targetSlot];
        const isAnySlot = input && /^any_\d+$/.test(input.name || "");
        if (!isAnySlot || amIsConfiguring()) {
            return origOnConnectInput ? origOnConnectInput.apply(this, arguments) : true;
        }

        const incoming = normalizeType(type);
        const locked = node.__amLockedType || null;
        // 通配源（比如另一个 Any Merge 的输出）放行，不参与锁定判定
        if (locked && incoming !== "*" && incoming !== locked) {
            amShowHint("Any Merge 已锁定为 [" + locked + "]，不能接 [" + incoming + "]。\n断掉所有输入线可重新选类型。");
            console.warn("[ComfyUI_MyComfyuiTools] Any Merge 拒绝连接:", incoming, "≠ 锁定类型", locked);
            return false;
        }

        const result = origOnConnectInput ? origOnConnectInput.apply(this, arguments) : true;
        return result === false ? false : true;
    };

    // ── 连接变化：刷新标签 + 更新锁定 + 按需追加 ────────────────
    const origOcc = nodeType.prototype.onConnectionsChange;
    nodeType.prototype.onConnectionsChange = function (type, index, connected, linkInfo) {
        if (origOcc) origOcc.apply(this, arguments);
        if (type !== INPUT_TYPE) return;
        const node = this;
        if (!node.__amRefreshInput) return;
        node.__amRefreshInput(index);
        if (!amIsConfiguring()) {
            node.__amUpdateLock();
            if (connected) node.__amSyncSlots();
        }
    };

    // ── configure 末尾：裁剪空口 + 从已有连线推断锁定类型 ───────
    const origOnConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function (info) {
        if (origOnConfigure) origOnConfigure.apply(this, arguments);
        this.__amConfigured = true;
        if (this.__amTrimSlots) this.__amTrimSlots();
        if (this.__amUpdateLock) this.__amUpdateLock();
    };

    const origOnNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
        if (origOnNodeCreated) origOnNodeCreated.apply(this, arguments);

        const node = this;

        const truncate = (s) => {
            const t = String(s || "").trim();
            return t.length > AM_TITLE_MAX ? t.slice(0, AM_TITLE_MAX) + "…" : t;
        };

        // 当前已存在的 any_N 输入口，按编号升序（= 后端取值顺序）
        const slotInputs = () =>
            (node.inputs || [])
                .filter((i) => /^any_\d+$/.test(i.name || ""))
                .sort((a, b) => slotNumberOf(a) - slotNumberOf(b));

        function slotNumberOf(input) {
            const n = input && input.name;
            return /^any_\d+$/.test(n || "") ? Number(n.slice(4)) : -1;
        }

        // add/remove 之后索引会变，每次实时反查，不能缓存
        const indexOfSlot = (input) => (node.inputs ? node.inputs.indexOf(input) : -1);

        const isConnected = (input) => {
            const idx = indexOfSlot(input);
            if (idx < 0) return false;
            if (typeof node.isInputConnected === "function") {
                try {
                    return !!node.isInputConnected(idx);
                } catch (e) { /* 落到兜底 */ }
            }
            return input.link != null;
        };

        const maxSlotNumber = () =>
            slotInputs().reduce((m, i) => Math.max(m, slotNumberOf(i)), 0);

        // 取某端口所连源节点的输出类型（用于加载后推断锁定类型）
        const sourceTypeOf = (input) => {
            try {
                const idx = indexOfSlot(input);
                if (idx < 0 || !isConnected(input)) return null;
                const link = typeof node.getInputLink === "function" ? node.getInputLink(idx) : null;
                if (!link || !node.graph) return null;
                const src = typeof node.graph.getNodeById === "function"
                    ? node.graph.getNodeById(link.origin_id) : null;
                if (!src || !src.outputs) return null;
                const out = src.outputs[link.origin_slot];
                return out ? normalizeType(out.type) : null;
            } catch (e) {
                return null;
            }
        };

        const sourceTitleOf = (input) => {
            try {
                const idx = indexOfSlot(input);
                if (idx < 0 || !isConnected(input)) return "";
                const link = typeof node.getInputLink === "function" ? node.getInputLink(idx) : null;
                if (!link || !node.graph) return "";
                const src = typeof node.graph.getNodeById === "function"
                    ? node.graph.getNodeById(link.origin_id) : null;
                return src ? truncate(src.title) : "";
            } catch (e) {
                return "";
            }
        };

        // 扫描所有已连端口，第一个「具体类型」就是锁定类型；全断则解锁
        node.__amUpdateLock = () => {
            let found = null;
            for (const input of slotInputs()) {
                const t = sourceTypeOf(input);
                if (t && t !== "*") { found = t; break; }
            }
            const changed = (node.__amLockedType || null) !== found;
            node.__amLockedType = found;
            if (changed) node.__amRefreshAll && node.__amRefreshAll();
        };

        // 标签：已连 → 源节点标题；未连 → 显示当前锁定类型 / 「任意」
        node.__amRefreshInput = (indexOrInput) => {
            const input = typeof indexOrInput === "number"
                ? (node.inputs || [])[indexOrInput] : indexOrInput;
            if (!input || slotNumberOf(input) < 0) return;
            if (isConnected(input)) {
                input.label = sourceTitleOf(input) || "[" + (node.__amLockedType || input.name) + "]";
            } else {
                input.label = node.__amLockedType
                    ? "[" + node.__amLockedType + "]"
                    : "任意";
            }
        };

        const refreshAll = () => {
            for (const input of slotInputs()) node.__amRefreshInput(input);
        };
        node.__amRefreshAll = refreshAll;

        // 末尾空口已被占用 → 在末尾补一个新空口
        node.__amSyncSlots = (force) => {
            if (!force && amIsConfiguring()) return;
            const slots = slotInputs();
            if (!slots.length) return;
            if (!isConnected(slots[slots.length - 1])) return;
            const nextNum = maxSlotNumber() + 1;
            if (nextNum > AM_MAX_SLOTS) return;
            const added = node.addInput("any_" + nextNum, "*", {
                localized_name: "any_" + nextNum,
                // 抄第一个口的 shape（optional 空心圆），新口才不会是实心圆
                shape: slots[0].shape,
            });
            if (added) node.__amRefreshInput(added);
        };

        // 裁剪：保留「所有已连线的口」+「末尾 1 个规范编号的空口」
        // 必须在 configure 之后（onConfigure）做，理由见文件头 (a)。
        node.__amTrimSlots = () => {
            try {
                const slots = slotInputs();
                if (!slots.length) return;
                const connected = slots.filter((i) => isConnected(i));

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

                const lastConnectedNum = connected.reduce(
                    (m, i) => Math.max(m, slotNumberOf(i)), 0);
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

                for (let i = slots.length - 1; i >= 0; i--) {
                    if (keep.has(slots[i])) continue;
                    const idx = indexOfSlot(slots[i]);
                    if (idx >= 0) node.removeInput(idx);
                }
                refreshAll();
                node.__amSyncSlots(true);
            } catch (e) {
                console.warn("[ComfyUI_MyComfyuiTools] Any Merge 输入口裁剪异常:", e);
            }
        };

        // 新建节点：没有 configure，等微任务裁剪；加载路径交给 onConfigure
        Promise.resolve().then(() => {
            if (!node.__amTrimSlots) return;
            if (node.__amConfigured) return;
            node.__amTrimSlots();
        });

        // 兜底：等节点挂上 graph 后补一次（加载时 realign 可能晚于 onConfigure）
        requestAnimationFrame(() => requestAnimationFrame(() => {
            if (node.__amUpdateLock) node.__amUpdateLock();
            if (node.__amRefreshAll) node.__amRefreshAll();
            if (node.__amSyncSlots && !amIsConfiguring()) node.__amSyncSlots();
        }));
    };
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.AnyMerge",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (ANY_MERGE_NODES.includes(nodeData.name)) {
            setupAnyMerge(nodeType);
        }
    },
});
