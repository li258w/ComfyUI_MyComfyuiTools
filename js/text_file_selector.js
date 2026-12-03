// 文本行读取节点：浏览文件 + 行下拉 + 模式联动
//   随机 → 起止行 / seed
//   顺序 → 起止行 / 重置序列
//   选择 → 行选择按钮（下拉列表，可搜索）
// 注意：ComfyUI 深色主题给 button 全局设了浅色文字，这里每个按钮都显式写 color，
// 否则会白底白字（姿势选择 Pro 踩过）。
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

const NODE_TYPE = "MyTextLineSelector";
const MODE_RANDOM = "随机 (Random)";
const MODE_SEQUENCE = "顺序 (Sequential)";
const MODE_SELECT = "选择 (Pick)";

const MODE_VISIBLE = {
    [MODE_RANDOM]: ["start_line", "end_line", "seed"],
    [MODE_SEQUENCE]: ["start_line", "end_line", "reset_sequence"],
    [MODE_SELECT]: [],
};
// 只按模式显隐的原生 widget；file_path / line_index 永久隐藏（用自定义按钮代替）
const MODE_CONTROLLED = ["start_line", "end_line", "seed", "reset_sequence"];

function findWidget(node, name) {
    return (node.widgets || []).find((w) => w && w.name === name);
}

function hideWidget(w) {
    if (!w) return;
    if (w.element) w.element.style.display = "none";
    if (w.parentEl) w.parentEl.style.display = "none";
    w.computeSize = () => [0, -4];
}

function applyModeVisibility(node, mode, lineHolder) {
    const allow = MODE_VISIBLE[mode] || MODE_VISIBLE[MODE_RANDOM];
    for (const w of node.widgets || []) {
        if (!MODE_CONTROLLED.includes(w.name)) continue;
        const show = allow.includes(w.name);
        const display = show ? "" : "none";
        if (w.parentEl) w.parentEl.style.display = display;
        else if (w.element) w.element.style.display = display;
    }
    // 「选择行」按钮只在选择模式出现，其余模式藏起来
    if (lineHolder) lineHolder.style.display = (mode === MODE_SELECT) ? "block" : "none";
    try {
        const sz = node.computeSize();
        node.setSize([Math.max(node.size[0], sz[0]), sz[1]]);
    } catch (e) { /* 尺寸计算失败不影响功能 */ }
    node.setDirtyCanvas(true, true);
}

const BTN_BASE = "cursor:pointer;font:12px sans-serif;padding:0 8px;border-radius:7px;" +
    "overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.TextFileSelector",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_TYPE) return;

        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            const node = this;
            const modeW = findWidget(node, "mode");
            const fileW = findWidget(node, "file_path");
            const lineW = findWidget(node, "line_index");
            const skipEmptyW = findWidget(node, "skip_empty");
            const skipCommentW = findWidget(node, "skip_comments");
            if (!modeW || !fileW || !lineW) return result;

            let lines = [];        // [{no, text}]
            let linesPath = "";    // lines 对应的文件
            let linesKey = "";     // 跳过规则签名

            hideWidget(fileW);
            hideWidget(lineW);

            // ── 通用面板骨架 ──────────────────────────────
            const makePanel = (titleText) => {
                const p = document.createElement("div");
                p.style.cssText = [
                    "display:none", "position:fixed", "z-index:99999",
                    "left:50%", "top:50%", "transform:translate(-50%,-50%)",
                    "width:760px", "max-width:96vw", "max-height:82vh",
                    "background:#fff", "color:#333", "border:1px solid #888",
                    "border-radius:10px", "box-shadow:0 8px 28px rgba(0,0,0,.3)",
                    "overflow:hidden", "font:13px/1.5 sans-serif",
                ].join(";");
                const head = document.createElement("div");
                head.style.cssText = "display:flex;align-items:center;justify-content:space-between;padding:8px 14px;background:#eef2ee;border-bottom:1px solid #dfe5df;color:#253c32;";
                const t = document.createElement("strong");
                t.textContent = titleText;
                const close = document.createElement("button");
                close.textContent = "关闭";
                close.style.cssText = BTN_BASE + "padding:4px 12px;border:1px solid #bac9bd;background:#fff;color:#253c32;";
                close.onclick = () => { p.style.display = "none"; };
                head.append(t, close);
                p.append(head);
                document.body.append(p);
                return { panel: p, head, title: t, close };
            };

            // ── ① 文件浏览器 ──────────────────────────────
            const fileUI = makePanel("选择文本 / MD 文件");
            const fileBar = document.createElement("div");
            fileBar.style.cssText = "display:flex;gap:8px;align-items:center;padding:8px 14px;border-bottom:1px solid #eee;background:#fafafa;";
            const btnUp = document.createElement("button");
            btnUp.textContent = "上一级";
            btnUp.style.cssText = BTN_BASE + "height:28px;border:1px solid #ccc;background:#fff;color:#333;";
            const pathText = document.createElement("div");
            pathText.style.cssText = "flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#555;font-size:12px;";
            fileBar.append(btnUp, pathText);
            const fileList = document.createElement("div");
            fileList.style.cssText = "height:56vh;overflow:auto;padding:8px;";
            fileUI.panel.append(fileBar, fileList);

            let curPath = "";
            const loadDir = async (path) => {
                fileList.textContent = "加载中…";
                try {
                    const res = await fetch(api.apiURL(`/mycomfyuitools/textfile/entries?path=${encodeURIComponent(path || "")}`));
                    const d = await res.json();
                    if (!d.ok) { fileList.textContent = d.error || "加载失败"; return; }
                    curPath = d.path || "";
                    pathText.textContent = curPath || "（选择盘符）";
                    btnUp.disabled = !d.parent;
                    btnUp.style.opacity = d.parent ? "1" : ".45";
                    btnUp.onclick = () => d.parent && loadDir(d.parent);
                    fileList.textContent = "";
                    if (!d.entries.length) {
                        fileList.textContent = "这个目录里没有子文件夹或文本文件（支持 .txt .md .csv .jsonl .yaml 等）";
                        return;
                    }
                    for (const e of d.entries) {
                        const b = document.createElement("button");
                        b.textContent = (e.type === "dir" ? "[文件夹] " : "") + e.name;
                        const isCur = d.current && e.path === d.current;
                        b.style.cssText = BTN_BASE +
                            `display:block;width:100%;text-align:left;margin:1px 0;padding:6px 9px;` +
                            `border:1px solid ${isCur ? "#1d9e75" : "#eee"};border-radius:5px;` +
                            `background:${isCur ? "#e1f5ee" : "#fff"};color:${e.type === "dir" ? "#185FA5" : "#333"};`;
                        b.onclick = () => {
                            if (e.type === "dir") { loadDir(e.path); return; }
                            fileW.value = e.path;
                            fileW.callback?.(e.path);
                            fileUI.panel.style.display = "none";
                            lines = []; linesPath = ""; linesKey = "";
                            updateFileBtn();
                            updateLineBtn();
                            node.setDirtyCanvas(true, true);
                            app.graph.change();
                        };
                        fileList.append(b);
                    }
                } catch (err) {
                    fileList.textContent = "加载失败：" + err.message;
                }
            };

            // ── ② 行选择 ──────────────────────────────────
            const lineUI = makePanel("选择要输出的行");
            const lineBar = document.createElement("div");
            lineBar.style.cssText = "padding:8px 14px;border-bottom:1px solid #eee;background:#fafafa;";
            const search = document.createElement("input");
            search.type = "search";
            search.placeholder = "搜索行内容…";
            search.style.cssText = "width:100%;box-sizing:border-box;padding:6px 9px;border:1px solid #ccc;border-radius:6px;color:#333;background:#fff;font:13px sans-serif;";
            lineBar.append(search);
            const lineList = document.createElement("div");
            lineList.style.cssText = "height:56vh;overflow:auto;padding:8px;";
            lineUI.panel.append(lineBar, lineList);

            const ensureLines = async () => {
                const path = String(fileW.value || "");
                if (!path) { lineList.textContent = "先在节点上点「浏览文件」选一个文件"; return false; }
                const key = `${skipEmptyW?.value ? 1 : 0}${skipCommentW?.value ? 1 : 0}`;
                if (lines.length && linesPath === path && linesKey === key) return true;
                lineList.textContent = "读取文件…";
                try {
                    const q = `path=${encodeURIComponent(path)}&skip_empty=${skipEmptyW?.value ? 1 : 0}&skip_comments=${skipCommentW?.value ? 1 : 0}`;
                    const res = await fetch(api.apiURL(`/mycomfyuitools/textfile/lines?${q}`));
                    const d = await res.json();
                    if (!d.ok) { lineList.textContent = d.error || "读取失败"; return false; }
                    lines = d.items || [];
                    linesPath = path;
                    linesKey = key;
                    if (d.truncated) {
                        lineUI.title.textContent = `选择要输出的行（共 ${d.count} 行，只显示前 ${d.shown} 行）`;
                    } else {
                        lineUI.title.textContent = `选择要输出的行（共 ${d.count} 行）`;
                    }
                    return true;
                } catch (err) {
                    lineList.textContent = "读取失败：" + err.message;
                    return false;
                }
            };

            const renderLines = (kw = "") => {
                lineList.textContent = "";
                const q = kw.trim().toLowerCase();
                const cur = Number(lineW.value || 0);
                const shown = q ? lines.filter((r) => String(r.text).toLowerCase().includes(q)) : lines;
                if (!shown.length) { lineList.textContent = q ? "没有匹配的行" : "没有可用的行"; return; }
                const frag = document.createDocumentFragment();
                for (const r of shown) {
                    const b = document.createElement("button");
                    b.textContent = `${r.no}: ${r.text}`;
                    const on = r.no === cur;
                    b.style.cssText = BTN_BASE +
                        `display:block;width:100%;text-align:left;margin:1px 0;padding:5px 9px;` +
                        `border:1px solid ${on ? "#1d9e75" : "#eee"};border-radius:5px;` +
                        `background:${on ? "#e1f5ee" : "#fff"};color:#333;`;
                    b.onclick = () => {
                        lineW.value = r.no;
                        lineW.callback?.(r.no);
                        lineUI.panel.style.display = "none";
                        updateLineBtn();
                        node.setDirtyCanvas(true, true);
                        app.graph.change();
                    };
                    frag.append(b);
                }
                lineList.append(frag);
            };
            search.oninput = () => renderLines(search.value);

            // ── ③ 节点上的两个按钮 ────────────────────────
            const fileHolder = document.createElement("div");
            fileHolder.style.cssText = "width:100%;height:100%;padding:3px;box-sizing:border-box;";
            const btnFile = document.createElement("button");
            btnFile.style.cssText = BTN_BASE + "width:100%;height:100%;border:1px solid #7f77dd;background:#f3f2ff;color:#3c3489;";
            const updateFileBtn = () => {
                const p = String(fileW.value || "");
                btnFile.textContent = p ? `文件：${p.split(/[\\/]/).pop()}` : "浏览文件（.txt / .md）";
                btnFile.title = p || "";
            };
            btnFile.onclick = () => {
                fileUI.panel.style.display = "block";
                const p = String(fileW.value || "");
                loadDir(p ? p : "");
            };
            fileHolder.append(btnFile);
            node.addDOMWidget("tf_file", "custom", fileHolder, {
                serialize: false, hideOnZoom: false,
                getMinHeight: () => 34, getMaxHeight: () => 60,
            });

            const lineHolder = document.createElement("div");
            lineHolder.style.cssText = "width:100%;height:100%;padding:3px;box-sizing:border-box;";
            const btnLine = document.createElement("button");
            btnLine.style.cssText = BTN_BASE + "width:100%;height:100%;border:1px solid #1d9e75;background:#e9f7f1;color:#085041;";
            const updateLineBtn = () => {
                const no = Number(lineW.value || 0);
                const hit = lines.find((r) => r.no === no);
                btnLine.textContent = hit ? `第 ${no} 行：${hit.text}` : `选择行（当前第 ${no} 行）`;
                btnLine.title = hit ? hit.text : "";
            };
            btnLine.onclick = async () => {
                lineUI.panel.style.display = "block";
                renderLines("");
                if (await ensureLines()) renderLines(search.value);
            };
            lineHolder.append(btnLine);
            node.addDOMWidget("tf_line", "custom", lineHolder, {
                serialize: false, hideOnZoom: false,
                getMinHeight: () => 34, getMaxHeight: () => 60,
            });

            // ── 模式联动 ──────────────────────────────────
            const origModeCb = modeW.callback;
            modeW.callback = function (value) {
                origModeCb?.apply(this, arguments);
                applyModeVisibility(node, modeW.value ?? value, lineHolder);
            };

            const configured = node.onConfigure;
            node.onConfigure = function () {
                const r = configured?.apply(this, arguments);
                applyModeVisibility(node, modeW.value, lineHolder);
                updateFileBtn();
                updateLineBtn();
                return r;
            };
            const removed = node.onRemoved;
            node.onRemoved = function () {
                fileUI.panel.remove(); lineUI.panel.remove();
                removed?.apply(this, arguments);
            };

            node.setSize([380, 300]);
            requestAnimationFrame(() => requestAnimationFrame(() => {
                applyModeVisibility(node, modeW.value, lineHolder);
            }));
            updateFileBtn();
            updateLineBtn();
            return result;
        };
    },
});
