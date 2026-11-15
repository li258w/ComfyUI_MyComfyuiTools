// Qwen llama TE Skill加载器（分组版）：两级下拉选 skill
//
// 交互约定抄自本包 widgets.js 的分类选择器（JsonStyleSelector 同款已验证模式），
// 路径显示与「加载临时文件」按钮抄自 comfyUI-llama-TE/web/skill_loader_path.js，
// 只换 NODE_TYPE，不影响原节点的前端逻辑。
//
// 数据流：
//   后端 skill选择 的 choices 是全量列表：[自动选择, "--- 组名 ---", label, ...]
//   前端把 skill选择 过滤成当前分组内的条目；提交时值一定在后端全量列表里，
//   不会触发 "Value not in list"。
//   工作流恢复（onConfigure）以 skill选择 的值为准反查所属分组，分组表改动后
//   旧工作流不会错位；反查不到（skill 被删等）回退「自动选择」。
import { app } from "../../../scripts/app.js";

const NODE_TYPE = "MyQwenTESkillLoaderGrouped";
const AUTO = "自动选择（按提示词匹配）";
const HEAD_PREFIX = "--- ";
const HEAD_SUFFIX = " ---";

function findWidget(node, name) {
    return (node.widgets || []).find((w) => w && w.name === name);
}

// 后端 INPUT_TYPES 给的全量选项（含 "--- 组名 ---" 标题行）。
// applyGroupFilter 会把 itemWidget.options.values 覆盖成当前分组的短列表，
// 因此分组映射只能从这份保存的原始列表解析 —— 否则切组时 map 为空，
// 第二级永远只剩「自动选择」（第一版就栽在这里）。
// 与 js/widgets.js 的 categoryItemMap 闭包是同一个思路。
function allItemValuesOf(node) {
    if (!node.__qwenSkillMenuAllItems) {
        const itemWidget = findWidget(node, "skill选择");
        node.__qwenSkillMenuAllItems = ((itemWidget?.options?.values) || []).slice();
    }
    return node.__qwenSkillMenuAllItems;
}

function setWidgetValue(node, name, value) {
    const widget = findWidget(node, name);
    if (!widget) return false;
    widget.value = value;
    try {
        widget.callback?.(value);
    } catch (error) {
        console.warn("[ComfyUI_MyComfyuiTools] 更新 Skill 分组版 widget 失败:", error);
    }
    const index = node.widgets.indexOf(widget);
    if (index >= 0) {
        node.widgets_values ??= [];
        node.widgets_values[index] = value;
    }
    return true;
}

// 从 skill选择 的全量选项里解析出 "分组 -> [label]" 映射
function buildGroupItemMap(itemValues) {
    const map = {};
    let current = null;
    for (const option of itemValues || []) {
        if (typeof option !== "string") continue;
        if (option.startsWith(HEAD_PREFIX) && option.endsWith(HEAD_SUFFIX)) {
            current = option.slice(HEAD_PREFIX.length, -HEAD_SUFFIX.length);
            map[current] = [];
        } else if (current && option !== AUTO) {
            map[current].push(option);
        }
    }
    return map;
}

// 第一级变化后，把第二级收敛到所选分组；值失效时回退第一项或自动选择
function applyGroupFilter(node) {
    const groupWidget = findWidget(node, "skill分组");
    const itemWidget = findWidget(node, "skill选择");
    if (!groupWidget || !itemWidget) return;

    // 关键：从保存的全量列表解析，不能用被过滤过的 options.values
    const map = buildGroupItemMap(allItemValuesOf(node));
    const group = groupWidget.value;

    if (!group || group === AUTO) {
        itemWidget.options.values = [AUTO];
        if (itemWidget.value !== AUTO) itemWidget.value = AUTO;
    } else {
        const items = map[group] || [];
        itemWidget.options.values = items.length ? items : [AUTO];
        if (!items.includes(itemWidget.value)) {
            itemWidget.value = items.length ? items[0] : AUTO;
        }
    }
    node.graph?.setDirtyCanvas?.(true, true);
}

// 工作流恢复：以 skill选择 的值反查所属分组；反查不到回退自动选择
function restoreGroupFromItem(node) {
    const groupWidget = findWidget(node, "skill分组");
    const itemWidget = findWidget(node, "skill选择");
    if (!groupWidget || !itemWidget) return;

    const value = itemWidget.value;
    if (!value || value === AUTO || String(value).startsWith(HEAD_PREFIX)) {
        groupWidget.value = AUTO;
        if (itemWidget.value !== AUTO) itemWidget.value = AUTO;
        applyGroupFilter(node);
        return;
    }
    const map = buildGroupItemMap(allItemValuesOf(node));
    for (const [group, items] of Object.entries(map)) {
        if (items.includes(value)) {
            groupWidget.value = group;
            applyGroupFilter(node);
            return;
        }
    }
    console.warn(
        "[ComfyUI_MyComfyuiTools] Skill 分组版：工作流里的 Skill 不在当前列表，回退自动选择:",
        String(value).slice(0, 80)
    );
    groupWidget.value = AUTO;
    itemWidget.value = AUTO;
    applyGroupFilter(node);
}

app.registerExtension({
    name: "ComfyUI_MyComfyuiTools.QwenSkillMenu",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_TYPE) return;

        const hiddenPath = nodeData.input?.hidden?.skill_folder_path;
        const skillPath = String(
            typeof hiddenPath === "string" ? hiddenPath : hiddenPath?.default || ""
        );
        const originalOnNodeCreated = nodeType.prototype.onNodeCreated;
        const originalOnConfigure = nodeType.prototype.onConfigure;

        nodeType.prototype.onConfigure = function (info) {
            const result = originalOnConfigure?.apply(this, arguments);
            // configure 跑完后 widgets 值已从磁盘恢复，此时按 skill 值摆正分组
            try {
                restoreGroupFromItem(this);
            } catch (error) {
                console.warn("[ComfyUI_MyComfyuiTools] 分组恢复异常:", error);
            }
            return result;
        };

        nodeType.prototype.onNodeCreated = function () {
            originalOnNodeCreated?.apply(this, arguments);
            const node = this;
            const getWidget = (name) => findWidget(node, name);

            // ── 两级下拉联动 ─────────────────────────────────────
            const groupWidget = getWidget("skill分组");
            const itemWidget = getWidget("skill选择");
            if (!groupWidget || !itemWidget) return;

            // 在任何过滤发生之前，先把后端给的全量选项存下来（含分组标题行）。
            // 这份原始列表是后续所有切组解析的依据，options.values 会被反复覆盖。
            node.__qwenSkillMenuAllItems = ((itemWidget.options?.values) || []).slice();

            const originalGroupCallback = groupWidget.callback;
            groupWidget.callback = function (value) {
                if (originalGroupCallback) {
                    try {
                        originalGroupCallback.call(this, value);
                    } catch (error) {
                        /* 忽略原始回调异常 */
                    }
                }
                applyGroupFilter(node);
            };

            // 新建节点先收敛一次（默认自动选择状态）
            applyGroupFilter(node);

            // ── Skill 路径显示 + 加载临时文件按钮 ────────────────
            if (typeof this.addDOMWidget !== "function") return;
            if (this.__qwenSkillMenuPathWidget) return;

            const label = document.createElement("div");
            const path = document.createElement("div");
            const controls = document.createElement("div");
            const loadButton = document.createElement("button");
            const clearButton = document.createElement("button");
            const status = document.createElement("div");
            label.textContent = "Skill文件放置路径：";
            path.textContent = skillPath;
            loadButton.textContent = "加载 Skill/提示词";
            clearButton.textContent = "清除文件";
            status.textContent = "未加载临时文件";
            controls.append(loadButton, clearButton);
            const root = document.createElement("div");
            root.append(label, path, controls, status);
            root.style.boxSizing = "border-box";
            root.style.width = "100%";
            root.style.minHeight = "26px";
            root.style.padding = "4px 6px";
            root.style.border = "1px solid rgba(255, 255, 255, 0.12)";
            root.style.borderRadius = "4px";
            root.style.background = "rgba(0, 0, 0, 0.16)";
            root.style.color = "#cfd5dc";
            root.style.fontSize = "10px";
            root.style.lineHeight = "13px";
            root.style.whiteSpace = "normal";
            root.style.overflowWrap = "anywhere";
            root.title = skillPath;
            label.style.fontWeight = "600";
            path.style.marginBottom = "4px";
            controls.style.display = "flex";
            controls.style.gap = "4px";
            controls.style.alignItems = "center";
            loadButton.style.flex = "1 1 auto";
            clearButton.style.flex = "0 0 auto";
            for (const button of [loadButton, clearButton]) {
                button.type = "button";
                button.style.minHeight = "24px";
                button.style.padding = "2px 7px";
                button.style.border = "1px solid rgba(255, 255, 255, 0.16)";
                button.style.borderRadius = "3px";
                button.style.background = "rgba(255, 255, 255, 0.08)";
                button.style.color = "inherit";
                button.style.font = "inherit";
                button.style.cursor = "pointer";
            }
            status.style.color = "#9da8b5";
            status.style.marginTop = "3px";
            status.style.overflowWrap = "anywhere";

            const hideWidget = (widget) => {
                if (!widget || widget.__qwenSkillMenuHidden) return;
                widget.__qwenSkillMenuHidden = true;
                widget.hidden = true;
                widget.computeSize = () => [0, -4];
                widget.draw = () => {};
                widget.mouse = () => false;
                for (const element of [widget.element, widget.domElement, widget.el, widget.container]) {
                    if (!element?.style) continue;
                    element.style.display = "none";
                    element.style.visibility = "hidden";
                    element.style.width = "0";
                    element.style.height = "0";
                    element.style.margin = "0";
                    element.style.padding = "0";
                }
            };
            hideWidget(getWidget("加载文件名"));
            hideWidget(getWidget("加载文件内容"));

            const getPathHeight = (width) => {
                const availableWidth = Math.max(Number(width || 300) - 12, 120);
                const charsPerLine = Math.max(18, Math.floor(availableWidth / 5.5));
                const pathLineCount = Math.max(1, Math.ceil(skillPath.length / charsPerLine));
                return 8 + (1 + pathLineCount) * 13 + 24 + 17;
            };

            const originalOnResize = this.onResize;
            const updatePathLayout = (size) => {
                const pathHeight = getPathHeight(size?.[0] || node.size?.[0]);
                root.style.height = `${pathHeight}px`;
                root.style.minHeight = `${pathHeight}px`;
                const requiredNodeHeight = 100 + pathHeight;
                if (!node.__qwenSkillMenuResizing && (node.size?.[1] || 0) < requiredNodeHeight) {
                    node.__qwenSkillMenuResizing = true;
                    node.setSize([node.size?.[0] || 300, requiredNodeHeight]);
                    node.__qwenSkillMenuResizing = false;
                }
                node.graph?.setDirtyCanvas?.(true, true);
            };

            this.onResize = function (size) {
                originalOnResize?.apply(this, arguments);
                updatePathLayout(size);
            };

            const pathWidget = this.addDOMWidget(
                "qwen_te_skill_menu_folder_path",
                "qwen_te_skill_menu_folder_path",
                root,
                {
                    hideOnZoom: false,
                    serialize: false,
                    getMinHeight: () => getPathHeight(this.size?.[0]),
                },
            );
            pathWidget.computeSize = (width) => [width, getPathHeight(width)];
            this.__qwenSkillMenuPathWidget = pathWidget;
            updatePathLayout(this.size);

            const refreshStatus = () => {
                const fileName = String(getWidget("加载文件名")?.value || "").trim();
                const content = String(getWidget("加载文件内容")?.value || "");
                status.textContent =
                    fileName && content.trim() ? `已加载：${fileName}` : "未加载临时文件";
                clearButton.disabled = !(fileName && content.trim());
                clearButton.style.opacity = clearButton.disabled ? "0.5" : "1";
                node.graph?.setDirtyCanvas?.(true, true);
            };

            loadButton.onclick = (event) => {
                event.preventDefault();
                event.stopPropagation();
                const input = document.createElement("input");
                input.type = "file";
                input.accept = ".md,.txt,text/markdown,text/plain";
                input.onchange = () => {
                    const file = input.files?.[0];
                    if (!file) return;
                    const extension = file.name.toLowerCase().split(".").pop();
                    if (extension !== "md" && extension !== "txt") {
                        status.textContent = "仅支持 .md 或 .txt 文件";
                        return;
                    }
                    const reader = new FileReader();
                    reader.onerror = () => {
                        status.textContent = "文件读取失败";
                    };
                    reader.onload = () => {
                        setWidgetValue(node, "加载文件名", file.name);
                        setWidgetValue(node, "加载文件内容", String(reader.result || ""));
                        // 与原节点一致：加载临时文件后回到自动选择
                        setWidgetValue(node, "skill分组", AUTO);
                        setWidgetValue(node, "skill选择", AUTO);
                        refreshStatus();
                    };
                    reader.readAsText(file, "UTF-8");
                };
                input.click();
            };
            clearButton.onclick = (event) => {
                event.preventDefault();
                event.stopPropagation();
                setWidgetValue(node, "加载文件名", "");
                setWidgetValue(node, "加载文件内容", "");
                refreshStatus();
            };

            // DOM 可能还没挂上，等两帧再收敛一次布局
            requestAnimationFrame(() =>
                requestAnimationFrame(() => {
                    applyGroupFilter(node);
                    refreshStatus();
                })
            );
            refreshStatus();
        };
    },
});
