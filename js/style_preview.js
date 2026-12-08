// Style Selector 缩略图预览：选中风格后，节点上显示该风格的预览图。
// 只有接了 CLIO 图片的风格（styles.json 里带「缩略图」字段）才有图，其余显示"无预览"。
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

const NODE_TYPE = "JsonStyleSelector";
// 这些不是具体风格，不请求预览
const NON_STYLE = ["[隐藏]", "*全部* (随机)"];
const NO_PREVIEW = "该风格没有预览图（原有风格库未配图）";

function findWidget(node, name) {
    return (node.widgets || []).find((w) => w && w.name === name);
}

function isValidStyle(v) {
    const s = String(v || "");
    if (!s || NON_STYLE.includes(s)) return false;
    if (s.startsWith("--- ")) return false;
    if (s.includes("(随机)")) return false;
    return true;
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.StylePreview",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_TYPE) return;

        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            const node = this;
            const itemW = findWidget(node, "item_select");
            const catW = findWidget(node, "category_select");
            if (!itemW) return result;

            const box = document.createElement("div");
            box.style.cssText = "position:relative;width:100%;height:100%;background:#f8f7f3;border-radius:8px;overflow:hidden;";
            const img = document.createElement("img");
            img.alt = "风格预览";
            img.style.cssText = "display:block;width:100%;height:100%;object-fit:contain;";
            const tip = document.createElement("div");
            tip.style.cssText = "position:absolute;inset:0;display:none;place-items:center;padding:12px;color:#777;font:12px/1.5 sans-serif;text-align:center;";
            const cap = document.createElement("div");
            cap.style.cssText = "position:absolute;left:0;right:0;bottom:0;padding:4px 8px;background:rgba(255,255,255,.88);color:#444;font:11px sans-serif;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
            box.append(img, tip, cap);

            let req = 0;

            const showImage = (desc) => {
                const n = ++req;
                cap.textContent = desc;
                img.onload = () => {
                    if (n !== req) return;
                    img.style.display = "block";
                    tip.style.display = "none";
                };
                img.onerror = () => {
                    if (n !== req) return;
                    img.style.display = "none";
                    tip.style.display = "grid";
                    tip.textContent = NO_PREVIEW;
                };
                img.src = api.apiURL(`/mycomfyuitools/style/thumb?desc=${encodeURIComponent(desc)}`);
            };

            // 随机模式：向后端问「按当前 分类/条目/seed 会选中哪条」。
            // 新版前端丢弃后端 send_sync 的自定义事件（Unknown message type），故走 HTTP。
            let fetchToken = 0;
            const fetchRandom = async () => {
                const token = ++fetchToken;
                const filtW = findWidget(node, "random_filter");
                const seedW = findWidget(node, "seed");
                const q = `json=styles&category_select=${encodeURIComponent(String(catW?.value || ""))}` +
                          `&item_select=${encodeURIComponent(String(itemW.value || ""))}` +
                          `&random_filter=${encodeURIComponent(String(filtW?.value || ""))}` +
                          `&seed=${encodeURIComponent(String(seedW?.value ?? 0))}`;
                try {
                    const res = await fetch(api.apiURL(`/mycomfyuitools/selector/random?${q}`));
                    const d = await res.json();
                    if (token !== fetchToken) return;
                    if (!d.ok || !d.desc) {
                        img.style.display = "none";
                        tip.style.display = "grid";
                        tip.textContent = "随机预览取不到：" + (d.error || "该条件下没有条目");
                        cap.textContent = "";
                        return;
                    }
                    showImage(d.desc);
                } catch (e) {
                    if (token === fetchToken) tip.textContent = "随机预览取不到：" + e.message;
                }
            };

            const update = () => {
                const val = String(itemW.value || "");
                const catVal = String(catW?.value || "");
                const randomMode = val.includes("(随机)") || catVal.includes("随机");
                if (!isValidStyle(val)) {
                    if (randomMode) {
                        fetchRandom();
                        return;
                    }
                    img.style.display = "none";
                    tip.style.display = "grid";
                    tip.textContent = "从下拉里选一个具体风格，这里显示预览图";
                    cap.textContent = "";
                    img.removeAttribute("src");
                    return;
                }
                showImage(val);
            };



            // ── 执行完成后显示「本次实际选中」的条目（官方 executed 事件）──
            // 后端返回 {ui:{selector_key,selector_desc}}，前端据此覆盖预览。
            // 这样预览永远等于实际输出，不受 seed 被 randomize 改写的影响。
            node.__selOnExecuted = (e) => {
                const d = e?.detail;
                if (!d) return;
                const nid = d.node ?? d.display_node;
                if (nid !== undefined && String(nid) !== String(node.id)) return;
                const out = d.output || d;
                const arr = out.selector_desc || out["selector_desc"];
                const desc = Array.isArray(arr) ? arr[0] : arr;
                if (!desc || typeof desc !== "string") return;
                showImage(desc);
            };
            api.addEventListener("executed", node.__selOnExecuted);

            node.addDOMWidget("style_preview", "image", box, {
                serialize: false, hideOnZoom: false,
                getMinHeight: () => 220, getMaxHeight: () => 380,
            });

            const origCb = itemW.callback;
            itemW.callback = function () {
                origCb?.apply(this, arguments);
                update();
            };
            if (catW) {
                const origCat = catW.callback;
                catW.callback = function () {
                    origCat?.apply(this, arguments);
                    update();
                };
            }
            for (const name of ["seed", "random_filter"]) {
                const w = findWidget(node, name);
                if (!w) continue;
                const orig = w.callback;
                w.callback = function () {
                    orig?.apply(this, arguments);
                    update();
                };
            }
            const configured = node.onConfigure;
            node.onConfigure = function () {
                const r = configured?.apply(this, arguments);
                update();
                return r;
            };
            const removed = node.onRemoved;
            node.onRemoved = function () {
                api.removeEventListener("executed", node.__selOnExecuted);
                return removed?.apply(this, arguments);
            };
            requestAnimationFrame(() => requestAnimationFrame(update));
            return result;
        };
    },
});
