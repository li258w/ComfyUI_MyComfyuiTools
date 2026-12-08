// Clothing Selector 穿搭示例图：选中具体条目后，节点上显示该条目的配图。
// 沿用 style_preview.js 已验证的模式，不依赖下拉菜单的前端实现（PrimeVue / 原生 select 都能用）。
// 只有 clothing.json 里带「缩略图」字段的条目才有图，其余显示"无预览"。
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

const NODE_TYPE = "JsonClothingSelector";
const NON_ITEM = ["[隐藏]", "*全部* (随机)"];
const NO_PREVIEW = "该穿搭没有配图（仅本次录入的 6 套有示例图）";

// 带配图的 6 套穿搭描述，用于随机执行后从输出文本反查实际抽中的那一条
const THUMB_DESCS = [
    "棕色灯芯绒短夹克，白色紧身背心，炭黑超阔腿牛仔裤，白色厚底帆布鞋，米白帆布托特包",
    "米白V领针织开衫，牛仔衬衫翻领，蓝色高腰阔腿牛仔裤，黑色厚底乐福鞋，黑色方包",
    "酒红宽松圆领毛衣，红白条纹衬衫叠穿，蓝色阔腿牛仔裤，酒红玛丽珍鞋",
    "酒红短款针织开衫，炭灰紧身背心，黑色超阔腿牛仔裤，黑白拼色厚底凉拖",
    "藏青米白宽条纹斜肩毛衣，浅蓝阔腿牛仔裤，白色厚底运动鞋，藏青帆布托特包",
    "灰褐一字肩罗纹针织衫，中蓝阔腿牛仔裤，白色厚底运动鞋，棕色皮质小包",
];

function findWidget(node, name) {
    return (node.widgets || []).find((w) => w && w.name === name);
}

function isValidItem(v) {
    const s = String(v || "");
    if (!s || NON_ITEM.includes(s)) return false;
    if (s.startsWith("--- ")) return false;
    if (s.includes("(随机)")) return false;
    return true;
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.ClothingPreview",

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
            img.alt = "穿搭示例图";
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
                img.src = api.apiURL(`/mycomfyuitools/selector/thumb?json=clothing&desc=${encodeURIComponent(desc)}`);
            };

            // 随机模式：向后端问「按当前 分类/条目/seed 会选中哪套」。
            // 新版前端不支持后端 send_sync 的自定义事件（会报 Unknown message type 并丢弃），
            // 所以不用事件，改走 HTTP。seed=0 已在后端改为确定性，接口预测与实际出图一致。
            let fetchToken = 0;
            const fetchRandom = async () => {
                const token = ++fetchToken;
                const val = String(itemW.value || "");
                const catVal = String(catW?.value || "");
                const filtW = findWidget(node, "random_filter");
                const seedW = findWidget(node, "seed");
                const q = `json=clothing&category_select=${encodeURIComponent(catVal)}` +
                          `&item_select=${encodeURIComponent(val)}` +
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
                // 「分类=随机」时 item_select 是 [隐藏]，光看 val 判断不出随机，要连分类一起看
                const randomMode = val.includes("(随机)") || catVal.includes("随机");
                if (!isValidItem(val)) {
                    if (randomMode) {
                        fetchRandom();
                        return;
                    }
                    img.style.display = "none";
                    tip.style.display = "grid";
                    tip.textContent = "从下拉里选一套具体穿搭，这里显示示例图";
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

            node.addDOMWidget("clothing_preview", "image", box, {
                serialize: false, hideOnZoom: false,
                getMinHeight: () => 260, getMaxHeight: () => 520,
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
            // seed / random_filter 变化时重算随机预览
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
