// 下拉菜单悬浮示例图：鼠标停在某个具体条目上时，在光标旁浮出该条目的配图。
// 只有 JSON 条目带「缩略图」字段才有图（见 thumbs/ 目录和后端 selector/thumb 接口），
// 没配图的条目不弹层，不影响原生下拉的任何行为。
import { api } from "../../../scripts/api.js";

// PrimeVue Select / 部分前端的 option 节点。多写几个选择器以兼容不同前端版本。
const OPTION_SELECTOR = ".p-select-option, [role='option'], .p-dropdown-item";
// 按库顺序查，描述命中即停；给新类目配图时在后端 THUMB_DIRS 加目录，在这里加库名。
const JSON_ORDER = ["clothing", "styles"];
const cache = new Map(); // 描述 -> 图片 URL 或 null

function closestOption(target) {
    if (!target || typeof target.closest !== "function") return null;
    return target.closest(OPTION_SELECTOR);
}

function optionText(el) {
    return (el?.textContent || "").trim();
}

function isConcrete(text) {
    if (!text) return false;
    if (text.startsWith("--- ") || text.startsWith("[")) return false;
    if (text.includes("(随机)") || text.includes("(Random)")) return false;
    return true;
}

// 浮层挂在 body 上，不依赖节点 DOM；pointer-events:none 保证不挡下拉操作。
const layer = document.createElement("div");
layer.className = "mycomfy-selector-thumb";
layer.style.cssText = [
    "position:fixed", "display:none", "z-index:2147483000", "pointer-events:none",
    "background:#202024", "border:1px solid #4a4a52", "border-radius:8px",
    "padding:5px", "box-shadow:0 8px 28px rgba(0,0,0,.55)"
].join(";");

const img = document.createElement("img");
img.style.cssText = "display:block;max-width:260px;max-height:400px;object-fit:contain;background:#f8f7f3;border-radius:4px;";

const cap = document.createElement("div");
cap.style.cssText = "color:#ddd;font:11px/1.4 sans-serif;max-width:260px;padding:4px 2px 1px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";

layer.append(img, cap);
document.body.appendChild(layer);

let seq = 0;
let shown = false;

function place(x, y) {
    const w = layer.offsetWidth || 270;
    const h = layer.offsetHeight || 200;
    let left = x + 18;
    let top = y + 12;
    if (left + w > window.innerWidth - 8) left = Math.max(8, x - w - 18);
    if (top + h > window.innerHeight - 8) top = Math.max(8, window.innerHeight - h - 8);
    layer.style.left = left + "px";
    layer.style.top = top + "px";
}

async function lookup(desc) {
    if (cache.has(desc)) return cache.get(desc);
    for (const name of JSON_ORDER) {
        try {
            const url = api.apiURL(`/mycomfyuitools/selector/thumb?json=${name}&desc=${encodeURIComponent(desc)}`);
            // HEAD 只探测有没有图，真正加载交给下面的 img.src（浏览器会缓存）
            const res = await fetch(url, { method: "HEAD" });
            if (res.ok) {
                cache.set(desc, url);
                return url;
            }
        } catch (e) {
            // 接口不可用或网络异常，继续查下一个库
        }
    }
    cache.set(desc, null);
    return null;
}

function hide() {
    seq++;
    if (!shown) return;
    shown = false;
    layer.style.display = "none";
    img.removeAttribute("src");
}

document.addEventListener("mouseover", (event) => {
    const opt = closestOption(event.target);
    if (!opt) return;
    const text = optionText(opt);
    if (!isConcrete(text)) {
        hide();
        return;
    }
    const n = ++seq;
    lookup(text).then((url) => {
        if (n !== seq || !url) return; // 已经移到别的选项上了
        img.src = url;
        cap.textContent = text;
        layer.style.display = "block";
        shown = true;
        place(event.clientX, event.clientY);
    });
});

document.addEventListener("mousemove", (event) => {
    if (shown) place(event.clientX, event.clientY);
});

document.addEventListener("mouseout", (event) => {
    const opt = closestOption(event.target);
    if (!opt) return;
    if (closestOption(event.relatedTarget) === opt) return; // 同一选项内部移动
    hide();
});
