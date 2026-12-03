// 智能调整尺寸并填充（骨骼优化）：填充色选「自定义」时才显示颜色输入框，
// 选预设（白色/黑色）时把它藏起来，跟本包 resolution.js / widgets.js 同一套已验证模式。
import { app } from "../../../scripts/app.js";

const NODE_TYPE = "MySmartResizeFill";
const CUSTOM_OPTION = "自定义（用下方颜色）";
const CONTROLLED = ["custom_color"];

function findWidget(node, name) {
    return (node.widgets || []).find((w) => w && w.name === name);
}

function applyVisibility(node, value) {
    const isCustom = value === CUSTOM_OPTION;
    for (const w of node.widgets || []) {
        if (!CONTROLLED.includes(w.name)) continue;
        const display = isCustom ? "" : "none";
        if (w.parentEl) w.parentEl.style.display = display;
        else if (w.element) w.element.style.display = display;
    }
    try {
        const sz = node.computeSize();
        node.setSize([Math.max(node.size[0], sz[0]), sz[1]]);
    } catch (e) {
        /* 尺寸计算失败不影响功能 */
    }
    node.setDirtyCanvas(true, true);
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.SmartResizeFillWidget",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_TYPE) return;

        const originalOnNodeCreated = nodeType.prototype.onNodeCreated;
        const originalOnConfigure = nodeType.prototype.onConfigure;

        nodeType.prototype.onConfigure = function (info) {
            const result = originalOnConfigure?.apply(this, arguments);
            try {
                const w = findWidget(this, "fill_color");
                if (w) applyVisibility(this, w.value);
            } catch (e) {
                console.warn("[ComfyUI_MyComfyuiTools] 智能缩放填充：恢复控件可见性失败", e);
            }
            return result;
        };

        nodeType.prototype.onNodeCreated = function () {
            const result = originalOnNodeCreated?.apply(this, arguments);
            const node = this;
            const fillWidget = findWidget(node, "fill_color");
            if (!fillWidget) return result;

            const originalCallback = fillWidget.callback;
            fillWidget.callback = function (value) {
                if (originalCallback) {
                    try {
                        originalCallback.call(this, value);
                    } catch (e) {
                        /* 忽略原始回调异常 */
                    }
                }
                applyVisibility(node, fillWidget.value ?? value);
            };

            // DOM 尚未挂载，等两帧再应用一次
            requestAnimationFrame(() => requestAnimationFrame(() => {
                applyVisibility(node, fillWidget.value);
            }));
            return result;
        };
    },
});
