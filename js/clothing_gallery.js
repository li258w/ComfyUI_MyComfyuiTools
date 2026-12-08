// Clothing Selector 穿搭图库：节点上放一个「选图」按钮，点开列出带配图的穿搭，
// 鼠标停在条目上看大图，点一下直接选中该条目（写回 item_select widget）。
// 原生下拉无法在选项旁浮图，这个面板就是替代方案。
// 601 条全量配图后：支持按描述搜索 + 滚动分批渲染，避免一次挂几百个 img 卡住。
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

const NODE_TYPE = "JsonClothingSelector";
const BTN_LABEL = "选图";   // 按钮显示文字（LiteGraph 的 button 显示 name）
const PAGE = 60;
const LIST_URL = () => api.apiURL("/mycomfyuitools/selector/thumbs?json=clothing");
const IMG_URL = (desc) => api.apiURL(`/mycomfyuitools/selector/thumb?json=clothing&desc=${encodeURIComponent(desc)}`);
const NO_CAT = ["无 (None)", "随机 (Random)", "自定义 (Custom)"];

function findWidget(node, name) {
    return (node.widgets || []).find((w) => w && w.name === name);
}

let panel = null;
let galleryReq = 0;

function closePanel() {
    if (!panel) return;
    panel.remove();
    panel = null;
}

function openPanel(itemW, node) {
    closePanel();
    const n = ++galleryReq;

    panel = document.createElement("div");
    panel.style.cssText = [
        "position:fixed", "inset:0", "z-index:2147483000", "display:flex",
        "align-items:center", "justify-content:center", "background:rgba(0,0,0,.62)"
    ].join(";");
    const card = document.createElement("div");
    card.style.cssText = [
        "width:min(900px,92vw)", "height:min(660px,88vh)", "background:#1f1f22",
        "border:1px solid #4a4a52", "border-radius:10px", "box-shadow:0 16px 48px rgba(0,0,0,.7)",
        "display:flex", "flex-direction:column", "overflow:hidden", "font:12px sans-serif", "color:#e8e8e8"
    ].join(";");
    panel.appendChild(card);

    const head = document.createElement("div");
    head.style.cssText = "display:flex;align-items:center;gap:10px;padding:10px 14px;border-bottom:1px solid #3a3a40;";
    const title = document.createElement("div");
    title.textContent = "穿搭图库 · 点条目即选中";
    title.style.cssText = "font-weight:600;font-size:13px;flex:none;";
    const curCat = String(findWidget(node, "category_select")?.value || "");
    const catTip = document.createElement("div");
    catTip.textContent = curCat && !NO_CAT.includes(curCat) ? `分类：${curCat}` : "全部分类";
    catTip.style.cssText = "color:#9a9aa2;flex:none;";
    const search = document.createElement("input");
    search.placeholder = "搜索描述…";
    search.style.cssText = [
        "flex:1", "min-width:80px", "background:#2a2a30", "border:1px solid #4a4a52",
        "border-radius:5px", "color:#eee", "padding:3px 8px", "font:12px sans-serif"
    ].join(";");
    const count = document.createElement("div");
    count.style.cssText = "color:#9a9aa2;flex:none;min-width:48px;text-align:right;";
    const close = document.createElement("button");
    close.textContent = "✕";
    close.style.cssText = "background:none;border:0;color:#ccc;font-size:16px;cursor:pointer;padding:0 4px;flex:none;";
    close.onclick = closePanel;
    head.append(title, catTip, search, count, close);
    card.appendChild(head);

    const body = document.createElement("div");
    body.style.cssText = "flex:1;display:flex;min-height:0;";
    const list = document.createElement("div");
    list.style.cssText = "width:52%;overflow:auto;padding:8px;border-right:1px solid #3a3a40;";

    const stage = document.createElement("div");
    stage.style.cssText = "flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:12px;min-width:0;gap:8px;";
    const big = document.createElement("img");
    big.style.cssText = "max-width:100%;max-height:100%;object-fit:contain;border-radius:6px;background:#f8f7f3;display:none;";
    const bigCap = document.createElement("div");
    bigCap.style.cssText = "color:#9a9aa2;text-align:center;line-height:1.4;max-width:100%;";
    const stageTip = document.createElement("div");
    stageTip.textContent = "鼠标停在左侧条目上看大图";
    stageTip.style.cssText = "color:#888;";
    stage.append(big, bigCap, stageTip);
    body.append(list, stage);
    card.appendChild(body);

    panel.onclick = (e) => { if (e.target === panel) closePanel(); };
    document.body.appendChild(panel);

    // 只显示当前 category_select 类目下的条目。
    // 两种形态都要兼容：
    //   ① 全量列表（带 `--- 分类 ---` 标题行）→ 按标题切段取当前分类
    //   ② widgets.js 在选中具体分类后会把 options.values 替换成
    //      ["*全部* (随机)", ...该分类的条目]（**没有标题行**）
    //      → 此时 values 本身就是该分类的条目，直接用它们做过滤集合。
    // 注意：不能用 null（= 不过滤）！那样会把 632 条全显示出来（2026-12-05 二次修的 bug）。
    const visibleSet = (() => {
        if (NO_CAT.includes(curCat)) return null;   // 无/随机/自定义：本来就不限分类
        const vals = (itemW.options?.values || []).filter((v) => typeof v === "string");
        const hasHeaders = vals.some((v) => v.startsWith("--- "));
        if (!hasHeaders) {
            // 已被前端按分类过滤：排除「*全部* (随机)」后，剩下的就是当前分类条目
            const set = new Set(vals.filter((v) => v !== "*全部* (随机)" && !v.startsWith("--- ")));
            return set.size ? set : null;
        }
        const all = new Set();
        let cur = null;
        for (const v of vals) {
            if (v.startsWith("--- ")) {
                cur = v.replace("--- ", "").replace(" ---", "");
            } else if (cur === curCat) {
                all.add(v);
            }
        }
        return all.size ? all : null;
    })();

    const state = { all: [], items: [], shown: 0 };

    const makeRow = (it) => {
        const row = document.createElement("div");
        row.style.cssText = "display:flex;gap:9px;align-items:center;padding:6px;border-radius:6px;cursor:pointer;border:1px solid transparent;";
        const thumb = document.createElement("img");
        thumb.loading = "lazy";
        thumb.decoding = "async";
        thumb.src = IMG_URL(it.desc);
        thumb.style.cssText = "width:44px;height:64px;object-fit:cover;border-radius:3px;background:#f8f7f3;flex:none;";
        const label = document.createElement("div");
        label.textContent = it.desc;
        label.style.cssText = "flex:1;line-height:1.35;color:#ddd;";
        row.append(thumb, label);

        row.onmouseenter = () => {
            row.style.background = "#33333a";
            row.style.borderColor = "#666";
            big.src = IMG_URL(it.desc);
            big.style.display = "block";
            bigCap.textContent = it.desc;
            stageTip.style.display = "none";
        };
        row.onmouseleave = () => {
            row.style.background = "transparent";
            row.style.borderColor = "transparent";
        };
        row.onclick = () => {
            const chosen = it.desc;
            const catW = findWidget(node, "category_select");
            // 先把 category_select 切到该条目所属分类（cat 由后端列表接口带回来）。
            // 原因：分类为「随机/无/自定义」时，widgets.js 会把 item_select 的选项清空，
            // 此时直接写值会"写进去但不在候选列表里"，表现为点击没反应。
            // 先切分类 → widgets.js 重建该分类选项 → 再写具体条目，值才合法。
            if (it.cat && catW && String(catW.value || "") !== it.cat) {
                catW.value = it.cat;
                catW.callback?.(it.cat);
            }
            // 若切换后选项里仍没有该值，兜底用标题行分组再找一次分类
            const values = itemW.options?.values || [];
            if (!values.includes(chosen)) {
                const groups = {};
                let cur = null;
                for (const v of values) {
                    if (typeof v === "string" && v.startsWith("--- ")) {
                        cur = v.replace("--- ", "").replace(" ---", "");
                        groups[cur] = [];
                    } else if (cur) groups[cur].push(v);
                }
                for (const [g, vals] of Object.entries(groups)) {
                    if (vals.includes(chosen) && catW) {
                        catW.value = g;
                        catW.callback?.(g);
                        break;
                    }
                }
            }
            itemW.value = chosen;
            itemW.callback?.(chosen);
            closePanel();
        };
        return row;
    };

    // 全部分类时按首位分类插入小标题，同一类聚在一起更好翻
    const buildRows = (items) => {
        const rows = [];
        let lastCat = null;
        for (const it of items) {
            if (!visibleSet && it.cat && it.cat !== lastCat) {
                rows.push({ head: it.cat });
                lastCat = it.cat;
            }
            rows.push({ it });
        }
        return rows;
    };

    const draw = (append) => {
        if (n !== galleryReq || !panel) return;
        if (!append) {
            list.innerHTML = "";
            state.shown = 0;
            state.rows = buildRows(state.items);
        }
        const rows = state.rows || [];
        const end = Math.min(rows.length, state.shown + PAGE);
        for (let i = state.shown; i < end; i++) {
            const r = rows[i];
            if (r.head) {
                const h = document.createElement("div");
                h.textContent = `── ${r.head} ──`;
                h.style.cssText = "color:#7f7f88;padding:8px 4px 4px;font-size:11px;letter-spacing:.5px;";
                list.appendChild(h);
            } else {
                list.appendChild(makeRow(r.it));
            }
        }
        state.shown = end;
        count.textContent = `${state.items.length} 条`;
        if (!state.items.length) {
            list.textContent = state.all.length
                ? "没有匹配的条目"
                : (visibleSet ? `「${curCat}」类目下没有带配图的条目` : "当前没有带配图的条目");
            stageTip.textContent = "换个关键字或类目再看";
        }
    };

    // 全部分类时按首位分类插入小标题，同一类聚在一起更好翻

    // 滚动到底自动加载下一批
    list.addEventListener("scroll", () => {
        if (state.shown < state.items.length &&
            list.scrollTop + list.clientHeight > list.scrollHeight - 60) draw(true);
    });

    search.addEventListener("input", () => {
        const kw = search.value.trim();
        state.items = kw ? state.all.filter((it) => it.desc.includes(kw)) : state.all.slice();
        draw(false);
    });

    const render = (rawItems) => {
        if (n !== galleryReq || !panel) return;
        const items = visibleSet ? rawItems.filter((it) => visibleSet.has(it.desc)) : rawItems;
        state.all = items;
        state.items = items.slice();
        draw(false);
    };

    search.focus();
    fetch(LIST_URL())
        .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then((data) => render(data?.items || []))
        .catch((e) => {
            if (n !== galleryReq || !panel) return;
            list.textContent = "图库接口未就绪，请重启 ComfyUI 后再试（" + e + "）";
        });
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.ClothingGallery",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_TYPE) return;

        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            const node = this;
            // 幂等：同一个节点只加一次（用运行时标记，不依赖 widget 名，
            // 因为 button 显示的是 name，名字得用中文"选图"）
            if (node._clothingGalleryBtn) return result;
            const itemW = findWidget(node, "item_select");
            if (!itemW) return result;

            // 与 widgets.js 一致的写法：name=显示文字，value=null，回调走第 4 个参数
            const btn = node.addWidget("button", BTN_LABEL, null,
                () => openPanel(itemW, node), { serialize: false });
            node._clothingGalleryBtn = btn || true;
            return result;
        };
    },
});
