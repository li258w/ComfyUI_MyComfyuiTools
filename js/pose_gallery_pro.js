// 姿势选择 Pro：自定义两级下拉（体系 / 姿势），悬停弹缩略图。
// 数据来自原 plugin 的 /aicg3d_pose/catalog（只读复用，不重复实现路由）。
// 原生 combo widget 保留用于序列化（值传给后端），前端用 DOM 按钮 + 弹层覆盖交互。
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

const NODE_TYPE = "MyPoseGallerySelect";
const RANDOM = "随机（每次运行抽）";

function findWidget(node, name) {
    return (node.widgets || []).find((w) => w && w.name === name);
}

// 把图库记录按体系分组；体系顺序按首次出现（与后端 systems() 一致：按条目数降序在后端算，
// 这里前端只用于展示，顺序差异不影响功能）
function groupRecords(records) {
    const groups = new Map();
    for (const r of records) {
        const sys = r["体系"] || "其他";
        if (!groups.has(sys)) groups.set(sys, []);
        groups.get(sys).push(r);
    }
    return groups;
}

function labelOf(r) {
    return `${r["姿势编号"] || ""} ${r["姿势名称"] || ""} · ${r["角度"] || ""}  [${r["id"]}]`;
}

// 后端选项是「纯字符串标签」（ComfyUI 校验要求值必须在选项列表里，
// 不能用 (label,value) 二元组）。所以选中姿势时要写完整标签，后端再正则提 ID。
function findOption(node, widgetName, idOrRandom) {
    const w = (node.widgets || []).find((x) => x && x.name === widgetName);
    const opts = (w?.options?.values) || [];
    if (idOrRandom === RANDOM) return RANDOM;
    return opts.find((s) => typeof s === "string" && s.endsWith(`[${idOrRandom}]`)) || idOrRandom;
}

// 值可能是「标签 [id]」或裸 id（旧工作流），统一取出 id
function idFromValue(raw) {
    const s = String(raw || "");
    if (s === RANDOM) return RANDOM;
    const m = s.match(/\[([^\]]+)\]\s*$/);
    return m ? m[1] : s;
}

// 把原生 combo 视觉隐藏（值仍保留用于序列化和校验）。
// 不改 widget.type，避免影响序列化；只用 display + 高度收缩（resolution.js 同款做法）。
function hideWidget(w) {
    if (!w) return;
    if (w.element) w.element.style.display = "none";
    if (w.parentEl) w.parentEl.style.display = "none";
    w.computeSize = () => [0, -4];
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.PoseGalleryPro",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_TYPE) return;

        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            const node = this;
            const groupWidget = findWidget(node, "pose_group");
            const poseWidget = findWidget(node, "pose_id");
            if (!groupWidget || !poseWidget) return result;

            let records = [];
            let grouped = new Map();
            let hoverTimer = null;

            // ── 缩略图浮层 ──────────────────────────────────────
            const tip = document.createElement("div");
            tip.style.cssText = [
                "position:fixed", "z-index:100000", "display:none",
                "width:180px", "padding:6px", "background:#fff",
                "border:1px solid #ccd1e3", "border-radius:8px",
                "box-shadow:0 6px 20px rgba(0,0,0,.18)", "pointer-events:none",
            ].join(";");
            const tipImg = document.createElement("img");
            tipImg.style.cssText = "display:block;width:100%;height:200px;object-fit:contain;background:#f8f7f3;border-radius:5px;";
            const tipText = document.createElement("div");
            tipText.style.cssText = "margin-top:5px;font:11px/1.4 sans-serif;color:#444;";
            tip.append(tipImg, tipText);
            document.body.append(tip);

            const showTip = (r, x, y) => {
                if (!r || !r["缩略图"]) return;
                clearTimeout(hoverTimer);
                hoverTimer = setTimeout(() => {
                    tipImg.src = api.apiURL(`/aicg3d_pose/assets/thumbs/${encodeURIComponent(r["缩略图"].split("/").pop())}`);
                    tipText.textContent = `${labelOf(r)}  [${r["id"]}]`;
                    tip.style.display = "block";
                    const tw = 180, th = 240;
                    tip.style.left = Math.min(x + 16, window.innerWidth - tw - 12) + "px";
                    tip.style.top = Math.min(y + 16, window.innerHeight - th - 12) + "px";
                }, 160);
            };
            const hideTip = () => { clearTimeout(hoverTimer); tip.style.display = "none"; };

            // ── 弹出选择面板 ────────────────────────────────────
            const panel = document.createElement("div");
            panel.style.cssText = [
                "display:none", "position:fixed", "z-index:99999",
                "left:50%", "top:50%", "transform:translate(-50%,-50%)",
                "width:760px", "max-width:96vw", "max-height:80vh", "background:#fff",
                "color:#333", "border:1px solid #888", "border-radius:10px",
                "box-shadow:0 8px 28px rgba(0,0,0,.3)", "overflow:hidden",
                "font:13px/1.5 sans-serif",
            ].join(";");
            const head = document.createElement("div");
            head.style.cssText = "display:flex;align-items:center;justify-content:space-between;padding:8px 14px;background:#eef2ee;border-bottom:1px solid #dfe5df;color:#253c32;";
            const headTitle = document.createElement("strong");
            headTitle.textContent = "姿势选择 Pro · 左侧体系 / 右侧姿势（悬停看预览）";
            const closeBtn = document.createElement("button");
            closeBtn.textContent = "关闭";
            closeBtn.style.cssText = "cursor:pointer;padding:4px 12px;border:1px solid #bac9bd;border-radius:6px;background:#fff;color:#253c32;font:13px sans-serif;";
            closeBtn.onclick = () => { panel.style.display = "none"; hideTip(); };
            head.append(headTitle, closeBtn);

            const body = document.createElement("div");
            body.style.cssText = "display:flex;height:60vh;";
            const left = document.createElement("div");
            left.style.cssText = "width:210px;flex:0 0 210px;overflow:auto;border-right:1px solid #eee;padding:8px;";
            const right = document.createElement("div");
            right.style.cssText = "flex:1;overflow:auto;padding:8px;";
            body.append(left, right);
            panel.append(head, body);
            document.body.append(panel);

            const renderGroups = () => {
                left.textContent = "";
                const names = [RANDOM, ...grouped.keys()];
                for (const name of names) {
                    const b = document.createElement("button");
                    b.textContent = name;
                    const on = name === (groupWidget.value || RANDOM);
                    b.style.cssText = `display:block;width:100%;text-align:left;margin:2px 0;padding:7px 9px;cursor:pointer;border:1px solid ${on ? "#7f77dd" : "#e2e2e2"};border-radius:6px;background:${on ? "#eeedfe" : "#fff"};color:#333;`;
                    b.onmouseenter = (e) => showTip(null, e.clientX, e.clientY);
                    b.onclick = () => {
                        groupWidget.value = name;
                        groupWidget.callback?.(name);
                        renderGroups();
                        renderPoses();
                        updateButton();
                        app.graph.change();
                    };
                    left.append(b);
                }
            };

            const renderPoses = () => {
                right.textContent = "";
                const sys = groupWidget.value || RANDOM;
                const rows = sys === RANDOM ? records : (grouped.get(sys) || []);
                const curId = idFromValue(poseWidget.value);
                // 随机项置顶：明确写出随机范围，避免跟一级"随机体系"混淆
                const rb = document.createElement("button");
                rb.textContent = sys === RANDOM
                    ? "随机：全库任意一张（由 seed 决定）"
                    : `随机：仅限「${sys}」内的任意一张（由 seed 决定）`;
                rb.style.cssText = `display:block;width:100%;text-align:left;margin:2px 0 6px;padding:8px 9px;cursor:pointer;font:13px sans-serif;border:1px solid ${curId === RANDOM ? "#7f77dd" : "#d9d4f5"};border-radius:6px;background:${curId === RANDOM ? "#eeedfe" : "#faf9ff"};color:${curId === RANDOM ? "#3c3489" : "#534AB7"};font-weight:${curId === RANDOM ? "600" : "500"};`;
                rb.onmouseenter = hideTip;
                rb.onclick = () => pick(RANDOM);
                right.append(rb);
                for (const r of rows) {
                    const b = document.createElement("button");
                    b.textContent = labelOf(r);
                    const on = curId === r["id"];
                    b.style.cssText = `display:block;width:100%;text-align:left;margin:1px 0;padding:5px 9px;cursor:pointer;border:1px solid ${on ? "#1d9e75" : "#eee"};border-radius:5px;background:${on ? "#e1f5ee" : "#fff"};color:#333;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;`;
                    b.onmouseenter = (e) => showTip(r, e.clientX, e.clientY);
                    b.onmouseleave = hideTip;
                    b.onclick = () => pick(r["id"]);
                    right.append(b);
                }
            };

            const pick = (id) => {
                const value = findOption(node, "pose_id", id);
                poseWidget.value = value;
                poseWidget.callback?.(value);
                panel.style.display = "none";
                hideTip();
                updateButton();
                node.setDirtyCanvas(true, true);
                app.graph.change();
            };

            // 按钮文字显示当前选的是什么（因为原生下拉被隐藏了）
            const updateButton = () => {
                const id = idFromValue(poseWidget.value);
                const g = String(groupWidget.value || "");
                const gtxt = g === RANDOM ? "全库" : g;
                if (id === RANDOM || !id) {
                    // 二级随机：直接说清楚"随机 + 范围"，不掺具体姿势名
                    openBtn.textContent = `选择姿势 ▸ 随机（${gtxt}，每张由 seed 决定）`;
                    openBtn.style.background = "#f3f2ff";
                } else {
                    const r = records.find((x) => x["id"] === id);
                    openBtn.textContent = `选择姿势 ▸ ${r ? labelOf(r).replace(/\s*\[[^\]]+\]$/, "") : id}`;
                    openBtn.style.background = "#e9f7f1";
                }
            };

            // 用一个 DOM widget 显示当前选择，点击弹面板
            const btnHolder = document.createElement("div");
            btnHolder.style.cssText = "width:100%;height:100%;padding:4px;box-sizing:border-box;";
            const openBtn = document.createElement("button");
            openBtn.textContent = "选择姿势（体系 / 姿势 / 随机）";
            openBtn.style.cssText = "width:100%;height:100%;cursor:pointer;border:1px solid #7f77dd;border-radius:7px;background:#f3f2ff;color:#3c3489;font:12px sans-serif;padding:0 8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
            openBtn.onclick = async () => {
                panel.style.display = "block";
                if (!records.length) {
                    try {
                        const res = await fetch(api.apiURL("/aicg3d_pose/catalog"));
                        records = await res.json();
                        grouped = groupRecords(records);
                    } catch (e) {
                        headTitle.textContent = "图库加载失败：" + e.message;
                        return;
                    }
                }
                renderGroups();
                renderPoses();
            };
            btnHolder.append(openBtn);
            node.addDOMWidget("pose_picker", "custom", btnHolder, {
                serialize: false, hideOnZoom: false,
                getMinHeight: () => 40, getMaxHeight: () => 80,
            });

            // 隐藏两个原生下拉：只保留值用于序列化/校验，交互全部走自定义面板
            hideWidget(groupWidget);
            hideWidget(poseWidget);

            // 节点上显示当前选中的姿势预览图（运行随机时也显示抽中的那张）
            const previewBox = document.createElement("div");
            previewBox.style.cssText = "position:relative;width:100%;height:100%;background:#f8f7f3;border-radius:8px;overflow:hidden;";
            const preview = document.createElement("img");
            preview.alt = "所选姿势预览";
            preview.style.cssText = "display:block;width:100%;height:100%;object-fit:contain;";
            const info = document.createElement("div");
            info.style.cssText = "position:absolute;left:0;right:0;bottom:0;padding:3px 6px;background:rgba(255,255,255,.85);font:11px sans-serif;color:#444;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
            previewBox.append(preview, info);
            let req = 0;
            const updatePreview = () => {
                const id = idFromValue(poseWidget.value);
                const r = records.find((x) => x["id"] === id);
                info.textContent = r ? labelOf(r) : (id === RANDOM ? "随机（运行时按 seed 抽取）" : id);
                updateButton();
                if (id === RANDOM || !id) { preview.removeAttribute("src"); return; }
                const n = ++req;
                preview.onload = () => { if (n === req) preview.style.display = "block"; };
                preview.onerror = () => { if (n === req) preview.style.display = "none"; };
                preview.src = api.apiURL(`/aicg3d_pose/assets/img/${encodeURIComponent(id)}.webp`);
            };
            const originalPoseCallback = poseWidget.callback;
            poseWidget.callback = function () {
                originalPoseCallback?.apply(this, arguments);
                updatePreview();
            };
            node.addDOMWidget("pose_preview_pro", "image", previewBox, {
                serialize: false, hideOnZoom: false,
                getMinHeight: () => 280, getMaxHeight: () => 460,
            });
            const configured = node.onConfigure;
            node.onConfigure = function () { const r = configured?.apply(this, arguments); updatePreview(); return r; };
            const removed = node.onRemoved;
            node.onRemoved = function () { panel.remove(); tip.remove(); removed?.apply(this, arguments); };
            node.setSize([380, 480]);
            updatePreview();
            return result;
        };
    },
});
