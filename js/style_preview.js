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
            const update = () => {
                const val = String(itemW.value || "");
                // 分类内随机 / 隐藏 / 分类标题：不显示具体图
                if (!isValidStyle(val)) {
                    img.style.display = "none";
                    tip.style.display = "grid";
                    const cat = String(catW?.value || "");
                    tip.textContent = val === "*全部* (随机)" || val.includes("(随机)")
                        ? `随机：从「${cat.replace(" (Random)", "")}」里抽一个，预览不固定`
                        : "从下拉里选一个具体风格，这里显示预览图";
                    cap.textContent = "";
                    img.removeAttribute("src");
                    return;
                }
                const n = ++req;
                cap.textContent = val;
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
                img.src = api.apiURL(`/mycomfyuitools/style/thumb?desc=${encodeURIComponent(val)}`);
            };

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
            const configured = node.onConfigure;
            node.onConfigure = function () {
                const r = configured?.apply(this, arguments);
                update();
                return r;
            };
            requestAnimationFrame(() => requestAnimationFrame(update));
            return result;
        };
    },
});
