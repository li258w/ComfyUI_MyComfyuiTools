// Resolution Preset：选中「自定义」时才显示尺寸文本框，其余预设把它藏起来
import { app } from "../../../scripts/app.js";

const RESOLUTION_NODES = ["MyResolutionPresetSelector"];
const CUSTOM_OPTION = "自定义 (Custom)";
// 受下拉控制、需要显示/隐藏的 widget
const MODE_CONTROLLED = ["custom_size"];

function applyCustomVisibility(node, preset) {
    const isCustom = preset === CUSTOM_OPTION;
    for (const w of node.widgets || []) {
        if (!MODE_CONTROLLED.includes(w.name)) continue;
        const display = isCustom ? "" : "none";
        if (w.parentEl) w.parentEl.style.display = display;
        else if (w.element) w.element.style.display = display;
    }
    // 重新量高度，否则隐藏后节点会空一大块
    try {
        const sz = node.computeSize();
        node.setSize([Math.max(node.size[0], sz[0]), sz[1]]);
    } catch (e) {
        /* 尺寸计算失败不影响功能 */
    }
    node.setDirtyCanvas(true, true);
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.ResolutionWidget",

    async beforeRegisterNodeDef(nodeType, nodeData, app) {
        if (!RESOLUTION_NODES.includes(nodeData.name)) return;

        const originalOnNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            if (originalOnNodeCreated) originalOnNodeCreated.apply(this, arguments);

            const node = this;
            const presetWidget = (node.widgets || []).find((w) => w.name === "preset");
            if (!presetWidget) return;

            const originalCallback = presetWidget.callback;
            presetWidget.callback = function (value) {
                if (originalCallback) {
                    try {
                        originalCallback.call(this, value);
                    } catch (e) {
                        /* 忽略原始回调异常 */
                    }
                }
                applyCustomVisibility(node, presetWidget.value ?? value);
            };

            // DOM 可能还没挂上，等两帧再应用一次
            requestAnimationFrame(() => requestAnimationFrame(() => {
                applyCustomVisibility(node, presetWidget.value);
            }));
        };
    },
});
