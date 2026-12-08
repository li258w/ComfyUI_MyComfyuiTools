// 姿势骨架选择 Pro：三级（体系 / 细分类 / 具体骨架），悬停弹骨架缩略图，每级都能随机。
// 数据来自本插件自己的 /mycomfyuitools/skeleton/catalog（骨架库在 G 盘，不走 LoadImage）。
// 原生 widget 保留用于序列化与校验，前端用 DOM 按钮 + 弹层覆盖交互。
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

const NODE_TYPE = "MySkeletonGallerySelect";
const RANDOM = "随机（每次运行抽）";
const ALL_CAT = "全部分类";
const TIP_W = 190;
const TIP_H = 280;

function findWidget(node, name) {
    return (node.widgets || []).find((w) => w && w.name === name);
}

// 值可能是「标签 [id]」或裸 id，统一取出 id；空串 = 随机
function idFromValue(raw) {
    const s = String(raw || "").trim();
    if (!s || s === RANDOM) return RANDOM;
    const m = s.match(/\[([^\]]+)\]\s*$/);
    return m ? m[1] : s;
}

function stripCount(s) {
    return String(s || "").replace(/（\d+）\s*$/, "").trim();
}

function bareSystem(raw) {
    const s = stripCount(raw);
    return (!s || s === RANDOM) ? "" : s;
}

function bareCategory(raw) {
    const s = stripCount(raw);
    return (!s || s === RANDOM || s === ALL_CAT) ? "" : s;
}

// 原生 widget 视觉隐藏（值仍保留用于序列化与校验）
function hideWidget(w) {
    if (!w) return;
    if (w.element) w.element.style.display = "none";
    if (w.parentEl) w.parentEl.style.display = "none";
    w.computeSize = () => [0, -4];
}

function previewUrl(id) {
    return api.apiURL(`/mycomfyuitools/skeleton/preview?id=${encodeURIComponent(id)}`);
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.SkeletonGallery",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_TYPE) return;

        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            const node = this;
            const groupWidget = findWidget(node, "skeleton_group");
            const catWidget = findWidget(node, "skeleton_category");
            const idWidget = findWidget(node, "skeleton_id");
            const seedWidget = findWidget(node, "seed");
            const rootWidget = findWidget(node, "library_root");
            if (!groupWidget || !idWidget) return result;

            let items = [];             // [{id, system, category, label}]
            let bySystem = new Map();   // system -> items
            let hoverTimer = null;
            let loaded = false;

            // ── 悬停浮层 ─────────────────────────────────────
            const tip = document.createElement("div");
            tip.style.cssText = [
                "position:fixed", "z-index:100000", "display:none",
                `width:${TIP_W}px`, "padding:6px", "background:#1b1b1b",
                "border:1px solid #3a3a3a", "border-radius:8px",
                "box-shadow:0 6px 20px rgba(0,0,0,.45)", "pointer-events:none",
            ].join(";");
            const tipImg = document.createElement("img");
            tipImg.style.cssText = `display:block;width:100%;height:${TIP_H - 44}px;object-fit:contain;background:#000;border-radius:5px;`;
            const tipText = document.createElement("div");
            tipText.style.cssText = "margin-top:5px;font:11px/1.4 sans-serif;color:#ddd;height:32px;overflow:hidden;";
            tip.append(tipImg, tipText);
            document.body.append(tip);

            const showTip = (it, x, y) => {
                if (!it) return;
                clearTimeout(hoverTimer);
                hoverTimer = setTimeout(() => {
                    tipImg.src = previewUrl(it.id);
                    tipText.textContent = `${it.label || it.id}`;
                    tip.style.display = "block";
                    tip.style.left = Math.min(x + 16, window.innerWidth - TIP_W - 12) + "px";
                    tip.style.top = Math.min(y + 16, window.innerHeight - TIP_H - 12) + "px";
                }, 150);
            };
            const hideTip = () => { clearTimeout(hoverTimer); tip.style.display = "none"; };

            // ── 选择面板（三栏） ────────────────────────────
            const panel = document.createElement("div");
            panel.style.cssText = [
                "display:none", "position:fixed", "z-index:99999",
                "left:50%", "top:50%", "transform:translate(-50%,-50%)",
                "width:960px", "max-width:97vw", "max-height:84vh", "background:#fff",
                "color:#333", "border:1px solid #888", "border-radius:10px",
                "box-shadow:0 8px 28px rgba(0,0,0,.3)", "overflow:hidden",
                "font:13px/1.5 sans-serif",
            ].join(";");
            const head = document.createElement("div");
            head.style.cssText = "display:flex;align-items:center;justify-content:space-between;padding:8px 14px;background:#eef2ee;border-bottom:1px solid #dfe5df;color:#253c32;";
            const headTitle = document.createElement("strong");
            headTitle.textContent = "姿势骨架选择 Pro · 体系 → 细分类 → 骨架（悬停看预览）";
            const headRight = document.createElement("div");
            const reloadBtn = document.createElement("button");
            reloadBtn.textContent = "重新扫描";
            reloadBtn.style.cssText = "cursor:pointer;margin-right:8px;padding:4px 10px;border:1px solid #bac9bd;border-radius:6px;background:#fff;color:#253c32;font:12px sans-serif;";
            reloadBtn.onclick = async () => { await load(true); renderGroups(); renderCats(); renderPoses(); };
            const closeBtn = document.createElement("button");
            closeBtn.textContent = "关闭";
            closeBtn.style.cssText = "cursor:pointer;padding:4px 12px;border:1px solid #bac9bd;border-radius:6px;background:#fff;color:#253c32;font:13px sans-serif;";
            closeBtn.onclick = () => { panel.style.display = "none"; hideTip(); };
            headRight.append(reloadBtn, closeBtn);
            head.append(headTitle, headRight);

            const body = document.createElement("div");
            body.style.cssText = "display:flex;height:64vh;";
            const left = document.createElement("div");
            left.style.cssText = "width:190px;flex:0 0 190px;overflow:auto;border-right:1px solid #eee;padding:8px;background:#fbfbfb;";
            const mid = document.createElement("div");
            mid.style.cssText = "width:180px;flex:0 0 180px;overflow:auto;border-right:1px solid #eee;padding:8px;background:#fdfdfd;";
            const right = document.createElement("div");
            right.style.cssText = "flex:1;overflow:auto;padding:8px;";
            body.append(left, mid, right);
            panel.append(head, body);
            document.body.append(panel);

            const colTitle = (parent, text) => {
                const d = document.createElement("div");
                d.textContent = text;
                d.style.cssText = "font:11px/1.6 sans-serif;color:#999;padding:0 2px 4px;";
                parent.append(d);
            };

            const load = async (force = false) => {
                try {
                    const res = await fetch(api.apiURL(`/mycomfyuitools/skeleton/catalog${force ? "?refresh=1" : ""}`));
                    const json = await res.json();
                    if (!json.ok) { headTitle.textContent = "骨架库加载失败：" + (json.error || "未知错误"); return; }
                    items = json.items || [];
                    bySystem = new Map();
                    for (const it of items) {
                        if (!bySystem.has(it.system)) bySystem.set(it.system, []);
                        bySystem.get(it.system).push(it);
                    }
                    loaded = true;
                    headTitle.textContent = `姿势骨架选择 Pro · 共 ${json.total || items.length} 张 · ${json.root || ""}`;
                } catch (e) {
                    headTitle.textContent = "骨架库加载失败：" + e.message;
                }
            };

            // 当前体系下的分类 -> 数量
            const catsOf = (sys) => {
                const rows = sys ? (bySystem.get(sys) || []) : items;
                const m = new Map();
                for (const it of rows) {
                    const c = it.category || "未分类";
                    m.set(c, (m.get(c) || 0) + 1);
                }
                return [...m.entries()].sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0]));
            };

            const renderGroups = () => {
                left.textContent = "";
                colTitle(left, "① 体系");
                // 三个参数都是 STRING：空串 = 随机 / 全部分类。写入时只写裸名，不带数量。
                const curSys = bareSystem(groupWidget.value);
                const names = [RANDOM, ...bySystem.keys().map((s) => `${s}（${bySystem.get(s).length}）`)];
                for (const name of names) {
                    const b = document.createElement("button");
                    b.textContent = name === RANDOM ? "随机体系" : name;
                    const on = (name === RANDOM) ? (curSys === "") : (curSys === stripCount(name));
                    b.style.cssText = `display:block;width:100%;text-align:left;margin:2px 0;padding:7px 9px;cursor:pointer;border:1px solid ${on ? "#7f77dd" : "#e2e2e2"};border-radius:6px;background:${on ? "#eeedfe" : "#fff"};color:#333;`;
                    b.onmouseenter = hideTip;
                    b.onclick = () => {
                        const raw = (name === RANDOM) ? "" : stripCount(name);
                        groupWidget.value = raw;
                        groupWidget.callback?.(raw);
                        // 换体系后，若原分类不在新体系里就回落到「全部分类」
                        if (catWidget) {
                            const okCats = new Set(catsOf(bareSystem(raw)).map(([c]) => c));
                            const curCat = bareCategory(catWidget.value);
                            if (curCat && !okCats.has(curCat)) {
                                catWidget.value = "";
                                catWidget.callback?.("");
                            }
                        }
                        renderGroups(); renderCats(); renderPoses(); updateButton();
                        app.graph.change();
                    };
                    left.append(b);
                }
            };

            const renderCats = () => {
                mid.textContent = "";
                colTitle(mid, "② 细分类");
                if (!catWidget) return;
                const sys = bareSystem(groupWidget.value);
                const cats = catsOf(sys);
                const curCat = bareCategory(catWidget.value);
                const total = cats.reduce((s, [, n]) => s + n, 0);

                const mk = (label, value, on) => {
                    const b = document.createElement("button");
                    b.textContent = label;
                    b.style.cssText = `display:block;width:100%;text-align:left;margin:2px 0;padding:6px 9px;cursor:pointer;border:1px solid ${on ? "#1d9e75" : "#e8e8e8"};border-radius:6px;background:${on ? "#e1f5ee" : "#fff"};color:#333;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;`;
                    b.onmouseenter = hideTip;
                    b.onclick = () => {
                        catWidget.value = value;   // 裸名，"全部分类" 写空串
                        catWidget.callback?.(value);
                        renderCats(); renderPoses(); updateButton();
                        app.graph.change();
                    };
                    mid.append(b);
                };

                mk(`${ALL_CAT}（${total}）`, "", curCat === "");
                for (const [c, n] of cats) mk(`${c}（${n}）`, c, curCat === c);
            };

            const pick = (id) => {
                // skeleton_id 是 STRING；随机用空串表示，具体用 `体系/文件名`
                const value = (id === RANDOM) ? "" : id;
                idWidget.value = value;
                idWidget.callback?.(value);
                panel.style.display = "none";
                hideTip();
                updateButton();
                updatePreview();
                node.setDirtyCanvas(true, true);
                app.graph.change();
            };

            const renderPoses = () => {
                right.textContent = "";
                colTitle(right, "③ 具体骨架");
                const sys = bareSystem(groupWidget.value);
                const cat = bareCategory(catWidget?.value);
                const curId = idFromValue(idWidget.value);

                let rows = sys ? (bySystem.get(sys) || []) : items;
                if (cat) rows = rows.filter((it) => (it.category || "未分类") === cat);

                const scope = `${sys || "全库"} / ${cat || "全部分类"}`;
                const rb = document.createElement("button");
                rb.textContent = `随机：在「${scope}」内抽一张（共 ${rows.length} 张，由 seed 决定）`;
                rb.style.cssText = `display:block;width:100%;text-align:left;margin:2px 0 6px;padding:8px 9px;cursor:pointer;font:13px sans-serif;border:1px solid ${curId === RANDOM ? "#7f77dd" : "#d9d4f5"};border-radius:6px;background:${curId === RANDOM ? "#eeedfe" : "#faf9ff"};color:${curId === RANDOM ? "#3c3489" : "#534AB7"};font-weight:${curId === RANDOM ? "600" : "500"};`;
                rb.onmouseenter = hideTip;
                rb.onclick = () => pick(RANDOM);
                right.append(rb);

                if (!rows.length) {
                    const empty = document.createElement("div");
                    empty.textContent = `「${scope}」还没有骨架图 —— 先跑 batch_line2pose.py，再点「重新扫描」`;
                    empty.style.cssText = "padding:16px;color:#999;font:12px sans-serif;";
                    right.append(empty);
                    return;
                }

                for (const it of rows) {
                    const b = document.createElement("button");
                    b.textContent = it.label || it.id;
                    const on = curId === it.id;
                    b.style.cssText = `display:block;width:100%;text-align:left;margin:1px 0;padding:5px 9px;cursor:pointer;border:1px solid ${on ? "#1d9e75" : "#eee"};border-radius:5px;background:${on ? "#e1f5ee" : "#fff"};color:#333;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;`;
                    b.onmouseenter = (e) => showTip(it, e.clientX, e.clientY);
                    b.onmouseleave = hideTip;
                    b.onclick = () => pick(it.id);
                    right.append(b);
                }
            };

            // ── 节点上的当前选择按钮 ───────────────────────────
            const btnHolder = document.createElement("div");
            btnHolder.style.cssText = "width:100%;height:100%;padding:4px;box-sizing:border-box;";
            const openBtn = document.createElement("button");
            openBtn.textContent = "选择骨架（体系 / 分类 / 骨架 / 随机）";
            openBtn.style.cssText = "width:100%;height:100%;cursor:pointer;border:1px solid #7f77dd;border-radius:7px;background:#f3f2ff;color:#3c3489;font:12px sans-serif;padding:0 8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
            openBtn.onclick = async () => {
                panel.style.display = "block";
                if (!loaded) await load(false);
                renderGroups(); renderCats(); renderPoses();
            };
            btnHolder.append(openBtn);
            node.addDOMWidget("skeleton_picker", "custom", btnHolder, {
                serialize: false, hideOnZoom: false,
                getMinHeight: () => 40, getMaxHeight: () => 80,
            });

            const updateButton = () => {
                const id = idFromValue(idWidget.value);
                const sys = bareSystem(groupWidget.value) || "全库";
                const cat = bareCategory(catWidget?.value) || "全部分类";
                if (id === RANDOM || !id) {
                    openBtn.textContent = `选择骨架 ▸ 随机（${sys} / ${cat}，由 seed 决定）`;
                    openBtn.style.background = "#f3f2ff";
                } else {
                    const it = items.find((x) => x.id === id);
                    const text = (it?.label || id).replace(/\s*\[[^\]]+\]$/, "");
                    const sc = it ? `${it.system} / ${it.category}` : "";
                    openBtn.textContent = `选择骨架 ▸ ${text}${sc ? `（${sc}）` : ""}`;
                    openBtn.style.background = "#e9f7f1";
                }
            };

            // ── 节点上的骨架预览 ──────────────────────────────
            const previewBox = document.createElement("div");
            previewBox.style.cssText = "position:relative;width:100%;height:100%;background:#000;border-radius:8px;overflow:hidden;";
            const preview = document.createElement("img");
            preview.alt = "所选骨架预览";
            preview.style.cssText = "display:block;width:100%;height:100%;object-fit:contain;";
            const info = document.createElement("div");
            info.style.cssText = "position:absolute;left:0;right:0;bottom:0;padding:3px 6px;background:rgba(0,0,0,.6);font:11px sans-serif;color:#ddd;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
            previewBox.append(preview, info);
            let req = 0;

            // 注意：新版 ComfyUI 前端对后端 send_sync 的自定义事件会报
            // "Unknown message type" 并直接丢弃（api.addEventListener 收不到），
            // 所以这里不用事件，随机预览一律走下面的 HTTP 接口主动拉。

            // 显示某张骨架的预览（随机结果共用）
            const showRandom = (id, label, cat, tag = "随机预览") => {
                const it = items.find((x) => x.id === id);
                const n = ++req;
                info.textContent = `${label || (it && it.label) || id} · ${cat || (it && it.category) || ""}（${tag}）`;
                preview.onload = () => { if (n === req) preview.style.display = "block"; };
                preview.onerror = () => { if (n === req) preview.style.display = "none"; };
                preview.src = previewUrl(id);
                updateButton();
            };

            // ── 执行完成后显示「本次实际抽中」的骨架（官方 executed 事件）──
            // 后端 select_skeleton 用 {ui:{skeleton_id:[...]}} 把真实结果回传。
            // 这是唯一能保证"预览 == 实际输出"的通道：不受 seed 被 randomize 改写的影响。
            node.__sgOnExecuted = (e) => {
                const d = e?.detail;
                if (!d) return;
                const nid = d.node ?? d.display_node;
                if (nid !== undefined && String(nid) !== String(node.id)) return;
                const out = d.output || d;
                const arr = out.skeleton_id || out["skeleton_id"];
                const id = Array.isArray(arr) ? arr[0] : arr;
                if (!id || typeof id !== "string") return;
                // 只在随机模式（或当前确实是随机）时用真实结果覆盖，避免干扰手动选择
                const cur = idFromValue(idWidget.value);
                if (cur !== RANDOM && cur) return;
                showRandom(id, "", "", "本次实际");
            };
            api.addEventListener("executed", node.__sgOnExecuted);

            // 主动问后端「按当前 体系/分类/seed 会抽中哪张」——走 HTTP，不依赖 WebSocket 时序
            let fetchToken = 0;
            const fetchRandom = async () => {
                const token = ++fetchToken;
                const g = String(groupWidget?.value || "");
                const c = String(catWidget?.value || "");
                const sd = String(seedWidget?.value ?? 0);
                const root = String(rootWidget?.value || "");
                try {
                    const q = `group=${encodeURIComponent(g)}&category=${encodeURIComponent(c)}` +
                              `&seed=${encodeURIComponent(sd)}&root=${encodeURIComponent(root)}`;
                    const res = await fetch(api.apiURL(`/mycomfyuitools/skeleton/random?${q}`));
                    const d = await res.json();
                    if (token !== fetchToken) return;   // 期间又改过参数，丢弃旧结果
                    if (!d.ok) {
                        info.textContent = "随机预览取不到：" + (d.error || "未知错误");
                        return;
                    }
                    showRandom(d.id, d.label, d.category);
                } catch (e) {
                    if (token === fetchToken) info.textContent = "随机预览取不到：" + e.message;
                }
            };

            const updatePreview = () => {
                const id = idFromValue(idWidget.value);
                // 随机模式：向后端问「按当前 体系/分类/seed 会抽中哪张」
                if (id === RANDOM || !id) {
                    fetchRandom();
                    return;
                }
                const it = items.find((x) => x.id === id);
                info.textContent = it ? `${it.label || id} · ${it.category || ""}` : id;
                updateButton();
                const n = ++req;
                preview.onload = () => { if (n === req) preview.style.display = "block"; };
                preview.onerror = () => { if (n === req) preview.style.display = "none"; };
                preview.src = previewUrl(id);
            };
            const originalCb = idWidget.callback;
            idWidget.callback = function () {
                originalCb?.apply(this, arguments);
                updatePreview();
            };

            node.addDOMWidget("skeleton_preview", "image", previewBox, {
                serialize: false, hideOnZoom: false,
                getMinHeight: () => 300, getMaxHeight: () => 480,
            });

            hideWidget(groupWidget);
            hideWidget(catWidget);
            hideWidget(idWidget);

            const configured = node.onConfigure;
            node.onConfigure = function () {
                const r = configured?.apply(this, arguments);
                load(false).then(() => { updatePreview(); });
                return r;
            };
            const removed = node.onRemoved;
            node.onRemoved = function () {
                api.removeEventListener("executed", node.__sgOnExecuted);
                panel.remove();
                tip.remove();
                removed?.apply(this, arguments);
            };

            // seed / 体系 / 分类 变化都要重算随机预览（seed 决定抽哪张）
            for (const w of [seedWidget, groupWidget, catWidget]) {
                if (!w) continue;
                const orig = w.callback;
                w.callback = function () {
                    orig?.apply(this, arguments);
                    if (idFromValue(idWidget.value) === RANDOM) {
                        updatePreview();
                    }
                };
            }

            node.setSize([400, 540]);
            updateButton();
            // 图库列表加载完再刷新一次预览，让"随机"一开始就能出图
            load(false).then(() => { updatePreview(); });
            return result;
        };
    },
});
