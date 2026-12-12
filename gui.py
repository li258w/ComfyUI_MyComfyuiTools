#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
素材入库工具 — 图形界面

界面用系统 Python（自带 tkinter），业务调 ComfyUI 的 python_embeded（有 ultralytics）。
双击同目录的「启动入库工具.bat」。

支持：
  · 按钮选图 / 选文件夹
  · 直接把图片拖进待处理区
  · Ctrl+V 粘贴剪贴板里的图片或图片文件
  · 待处理区显示缩略图 + 实时状态，处理完可一键清走
"""
import json
import pathlib
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageGrab, ImageTk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except Exception:
    HAS_DND = False

ROOT = pathlib.Path(__file__).resolve().parent
ERRLOG = ROOT / "gui_error.log"
TMPDIR = ROOT / "_tmp_add_item" / "gui_paste"
PY_EMBED = r"D:\AI\ComfyUI_windows\V0.7.0\python_embeded\python.exe"
ADD_ITEM = ROOT / "add_item.py"
JSON_PATH = ROOT / "json" / "clothing.json"
EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")

FONT = "Microsoft YaHei UI"
FS = 11
THUMB_W, THUMB_H = 66, 99


def _log_exc(et, ev, tb):
    import traceback
    try:
        with open(ERRLOG, "a", encoding="utf-8") as f:
            f.write("=" * 60 + "\n")
            f.write("".join(traceback.format_exception(et, ev, tb)))
    except Exception:
        pass
    try:
        messagebox.showerror("出错了", f"{ev}\n\n详情见 gui_error.log")
    except Exception:
        pass


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("素材入库工具 · 服装库")
        self.root.geometry("1000x780")
        self.items = []
        self.proc = None
        self.q = queue.Queue()
        self.running = False
        self._commit_info = None
        self._style()
        self._build()
        self._poll()

    def _style(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(".", font=(FONT, FS))
        st.configure("TButton", font=(FONT, FS), padding=(12, 7))
        st.configure("TLabel", font=(FONT, FS))
        st.configure("TLabelframe.Label", font=(FONT, FS, "bold"))
        st.configure("TCheckbutton", font=(FONT, FS))
        st.configure("TRadiobutton", font=(FONT, FS))
        st.configure("TCombobox", font=(FONT, FS))

    def _build(self):
        pad = {"padx": 10, "pady": 6}

        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        ttk.Button(top, text="添加图片", command=self.pick_files).pack(side="left")
        ttk.Button(top, text="添加文件夹", command=self.pick_dir).pack(side="left", padx=6)
        ttk.Button(top, text="粘贴 (Ctrl+V)", command=self.paste).pack(side="left")
        ttk.Button(top, text="清空已完成", command=self.clear_done).pack(side="left", padx=6)
        ttk.Button(top, text="全部清空", command=self.clear_all).pack(side="left")
        self.commit_btn = ttk.Button(top, text="写入已预览", command=self.commit_pending)
        self.commit_btn.pack(side="left", padx=6)

        self.count_var = tk.StringVar(value="待处理：0")
        ttk.Label(top, textvariable=self.count_var, font=(FONT, FS, "bold")).pack(side="left", padx=16)

        self.status_var = tk.StringVar(value="模型：检查中…")
        ttk.Label(top, textvariable=self.status_var).pack(side="right")
        threading.Thread(target=self._check_model, daemon=True).start()

        opt = ttk.LabelFrame(self.root, text="选项")
        opt.pack(fill="x", **pad)
        self.use_llm = tk.BooleanVar(value=True)
        self.do_write = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text="调本地模型写文案", variable=self.use_llm).grid(
            row=0, column=0, sticky="w", padx=10, pady=6)
        ttk.Checkbutton(opt, text="直接写入库（不勾=只预览）", variable=self.do_write).grid(
            row=0, column=1, sticky="w", padx=10)

        ttk.Label(opt, text="图集布局：").grid(row=1, column=0, sticky="w", padx=10, pady=4)
        self.grid_var = tk.StringVar(value="自动")
        ttk.Combobox(opt, textvariable=self.grid_var, width=10, state="readonly",
                     values=["自动", "2x2", "2x3", "2x4", "3x3", "4x4", "手动输入"]).grid(
            row=1, column=1, sticky="w")
        self.grid_custom = ttk.Entry(opt, width=8)
        self.grid_custom.grid(row=1, column=2, sticky="w", padx=6)
        ttk.Label(opt, text="（如 3x5）").grid(row=1, column=3, sticky="w")

        ttk.Label(opt, text="模式：").grid(row=2, column=0, sticky="w", padx=10, pady=6)
        self.mode = tk.StringVar(value="入库")
        ttk.Radiobutton(opt, text="入库", value="入库", variable=self.mode).grid(
            row=2, column=1, sticky="w")
        ttk.Radiobutton(opt, text="只盘点重复（只读）", value="盘点", variable=self.mode).grid(
            row=2, column=2, columnspan=2, sticky="w")

        act = ttk.Frame(self.root)
        act.pack(fill="x", **pad)
        self.start_btn = ttk.Button(act, text="开始处理", command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(act, text="停止", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=8)
        self.progress = ttk.Progressbar(act, mode="indeterminate", length=260)
        self.progress.pack(side="left", padx=14)

        lf = ttk.LabelFrame(self.root, text="待处理（可把图片直接拖进来 / Ctrl+V 粘贴）")
        lf.pack(fill="both", expand=False, **pad)
        wrap = ttk.Frame(lf)
        wrap.pack(fill="both", expand=True, padx=6, pady=6)
        self.canvas = tk.Canvas(wrap, height=200, highlightthickness=0, bg="#fafafa")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.inner = ttk.Frame(self.canvas)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._relayout)

        if HAS_DND:
            try:
                for w in (self.canvas, self.inner):
                    w.drop_target_register(DND_FILES)
                    w.dnd_bind("<<Drop>>", self.on_drop)
            except Exception:
                pass

        lg = ttk.LabelFrame(self.root, text="日志")
        lg.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(lg, wrap="word", height=12, state="disabled", font=("Consolas", 11))
        sb2 = ttk.Scrollbar(lg, command=self.log.yview)
        self.log.configure(yscrollcommand=sb2.set)
        self.log.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        sb2.pack(side="right", fill="y", pady=6)

        self.root.bind("<Control-v>", self.paste)
        self.root.bind("<Control-V>", self.paste)
        self._append(f"库：{JSON_PATH.name}（{self._lib_count()} 条）"
                     + ("" if HAS_DND else "　[拖拽不可用：未装 tkinterdnd2]"))

    def _lib_count(self):
        try:
            return len(json.loads(JSON_PATH.read_text(encoding="utf-8")))
        except Exception:
            return "?"

    def _append(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _check_model(self):
        import urllib.request
        try:
            req = urllib.request.Request("http://127.0.0.1:8080/health",
                                         headers={"Authorization": "Bearer sk88888"})
            with urllib.request.urlopen(req, timeout=3) as r:
                ok = r.status == 200
            self.root.after(0, lambda: self.status_var.set(
                "模型：就绪 ✅" if ok else "模型：未就绪"))
        except Exception:
            self.root.after(0, lambda: self.status_var.set("模型：未运行 ⚠️"))

    def _add_paths(self, paths):
        added = 0
        for p in paths:
            p = str(p)
            if pathlib.Path(p).suffix.lower() not in EXT:
                continue
            if any(it["path"] == p for it in self.items):
                continue
            self._add_row(p)
            added += 1
        if added:
            self._append(f"已添加 {added} 个文件")
        self._refresh_count()

    def _add_row(self, path, label=None):
        row = ttk.Frame(self.inner, relief="solid", borderwidth=2)
        # 不在这里 pack/grid —— 交给 _relayout 按窗口宽度自动折行
        photo = None
        try:
            im = Image.open(path)
            im.thumbnail((THUMB_W, THUMB_H), Image.LANCZOS)
            photo = ImageTk.PhotoImage(im)
        except Exception:
            pass
        img_lbl = ttk.Label(row, image=photo) if photo else ttk.Label(row, text="?")
        img_lbl.pack(padx=4, pady=(4, 2))
        name = label or pathlib.Path(path).name
        short = name[:14] + "…" if len(name) > 14 else name
        txt_lbl = ttk.Label(row, text=short + "\n待处理", font=(FONT, 9), justify="center")
        txt_lbl.pack(padx=4, pady=(0, 4))
        item = {"path": path, "row": row, "img": img_lbl, "txt": txt_lbl,
                "photo": photo, "status": "待处理", "name": name,
                "key": "", "keys": [], "dup": False, "selected": False,
                "got_result": False}
        for w in (row, img_lbl, txt_lbl):
            w.bind("<Button-1>", lambda e, it=item: self._toggle_select(it))
            w.bind("<Double-Button-1>", lambda e, it=item: self._show_compare(it))
        self.items.append(item)
        self._paint(item)
        self._relayout()

    def _relayout(self, event=None):
        """按可用宽度把卡片排成多行（窗口变窄自动折行，而不是挤在一行）。"""
        try:
            w = self.canvas.winfo_width()
        except Exception:
            return
        if w <= 1:
            return
        cell = THUMB_W + 34           # 卡片宽 + 间距
        per_row = max(1, w // cell)
        for i, it in enumerate(self.items):
            it["row"].grid_forget()
            it["row"].grid(row=i // per_row, column=i % per_row,
                           padx=5, pady=5, sticky="nw")
        # 让列宽均匀，避免最后一列被挤扁
        for c in range(per_row):
            self.inner.grid_columnconfigure(c, minsize=THUMB_W + 20, weight=1)

        # 行数增加时把待处理区撑高（最多 3 行的高度，再多就滚动）
        rows = (len(self.items) + per_row - 1) // per_row if self.items else 1
        h = max(160, min(rows * 130 + 30, 420))
        try:
            if int(self.canvas.cget("height")) != h:
                self.canvas.configure(height=h)
        except Exception:
            pass

    def pick_files(self):
        try:
            ps = filedialog.askopenfilenames(
                title="选择图片",
                filetypes=[("图片文件", "*.jpg *.jpeg *.png *.webp *.bmp"), ("全部文件", "*.*")])
        except Exception as e:
            self._append(f"[错误] 文件对话框失败: {e}")
            return
        self._add_paths(ps)

    def pick_dir(self):
        try:
            d = filedialog.askdirectory(title="选择文件夹")
        except Exception as e:
            self._append(f"[错误] 目录对话框失败: {e}")
            return
        if d:
            self._add_paths(sorted(p for p in pathlib.Path(d).iterdir()))

    def on_drop(self, event):
        raw = event.data
        paths, buf, in_brace = [], "", False
        for ch in raw:
            if ch == "{":
                in_brace, buf = True, ""
            elif ch == "}":
                in_brace = False
                paths.append(buf)
            elif ch == " " and not in_brace:
                if buf:
                    paths.append(buf)
                buf = ""
            else:
                buf += ch
        if buf:
            paths.append(buf)
        expanded = []
        for p in paths:
            pp = pathlib.Path(p)
            if pp.is_dir():
                expanded += [q for q in pp.iterdir() if q.suffix.lower() in EXT]
            else:
                expanded.append(pp)
        self._add_paths(expanded)

    def paste(self, event=None):
        try:
            data = ImageGrab.grabclipboard()
        except Exception as e:
            self._append(f"[错误] 读剪贴板失败: {e}")
            return "break"
        if data is None:
            self._append("剪贴板里没有图片")
            return "break"
        if isinstance(data, list):
            self._add_paths([p for p in data if pathlib.Path(p).suffix.lower() in EXT])
        else:
            TMPDIR.mkdir(parents=True, exist_ok=True)
            fp = TMPDIR / f"paste_{time.strftime('%Y%m%d_%H%M%S')}.png"
            data.save(fp)
            self._add_paths([fp])
            self._append(f"已粘贴剪贴板图片 → {fp.name}")
        return "break"

    def _toggle_select(self, item):
        if item["status"] == "待处理":
            return
        item["selected"] = not item["selected"]
        self._paint(item)
        self._refresh_count()

    def _paint(self, item):
        name = item["name"]
        short = name[:14] + "…" if len(name) > 14 else name
        mark = "☑ " if item["selected"] else ""
        item["txt"].configure(text=short + "\n" + mark + item["status"])
        color = "#2f6fed" if item["selected"] else "#d0d0d0"
        item["row"].configure(relief="solid", borderwidth=2)
        try:
            item["row"].configure(bordercolor=color)
        except Exception:
            pass

    def _show_compare(self, item):
        """并排显示：本次图 vs 库里最像的几条，方便人工判断。"""
        sus = item.get("suspects") or []
        if not sus:
            messagebox.showinfo("对比", "这张没有疑似重复项")
            return
        win = tk.Toplevel(self.root)
        win.title(f"对比确认 · {item['name'][:26]}")
        win.geometry("1020x620")

        ttk.Label(win, text="本次图片", font=(FONT, 12, "bold")).grid(
            row=0, column=0, pady=6)
        ttk.Label(win, text="库里相近项（点选查看）", font=(FONT, 12, "bold")).grid(
            row=0, column=1, columnspan=3, pady=6)

        # 左：本次
        try:
            im = Image.open(item.get("preview") or item["path"])
            im.thumbnail((330, 480), Image.LANCZOS)
            ph = ImageTk.PhotoImage(im)
            lb = ttk.Label(win, image=ph)
            lb.image = ph
            lb.grid(row=1, column=0, rowspan=2, padx=10, sticky="n")
        except Exception as e:
            ttk.Label(win, text=f"图打不开: {e}").grid(row=1, column=0)

        # 右：候选（最多 3 个并排）
        for i, c in enumerate(sus[:3]):
            frame = ttk.Frame(win, relief="solid", borderwidth=1)
            frame.grid(row=1, column=1 + i, padx=6, sticky="n")
            pth = ROOT / "thumbs" / "outfits" / c["thumb"]
            try:
                im2 = Image.open(pth)
                im2.thumbnail((300, 430), Image.LANCZOS)
                ph2 = ImageTk.PhotoImage(im2)
                lb2 = ttk.Label(frame, image=ph2)
                lb2.image = ph2
                lb2.pack(padx=4, pady=4)
            except Exception:
                ttk.Label(frame, text="图缺失").pack(padx=20, pady=40)
            inf = (f"关键词重合 {c['cov']*100:.0f}%" if c.get("cov")
                   else (f"图像距离 {c['dist']}" if c.get("dist", -1) >= 0 else "相近"))
            ttk.Label(frame, text=inf, font=(FONT, 10)).pack()
            ttk.Label(frame, text=c["thumb"][:34], font=(FONT, 9),
                      wraplength=280).pack(pady=(0, 4))

        tip = ttk.Label(win, text="看着是同一套 → 关掉窗口，不要选中它；\n"
                                  "确实不是同一套 → 关掉窗口，点选这张卡片再写入。",
                        font=(FONT, 11), foreground="#444")
        tip.grid(row=3, column=0, columnspan=4, pady=10)
        ttk.Button(win, text="关闭", command=win.destroy).grid(row=4, column=0, columnspan=4, pady=6)

    def _set_status(self, item, text):
        # __RESULT__ 已经给出更准的状态（疑似重复/待写入）时，不被通用状态覆盖
        if text in ("✅ 预览完成", "✅ 完成"):
            st = item["status"]
            if st.startswith("⚠️") or st.startswith("⛔") or st == "✅ 待写入":
                return
        item["status"] = text
        self._paint(item)

    def _refresh_count(self):
        pend = sum(1 for it in self.items if it["status"] in ("待处理", "处理中…"))
        sel = sum(1 for it in self.items if it.get("selected"))
        self.count_var.set(f"待处理：{pend}　共 {len(self.items)}"
                           + (f"　已选：{sel}" if sel else ""))

    def clear_done(self):
        keep = []
        for it in self.items:
            if it["status"] in ("待处理", "处理中…"):
                keep.append(it)
            else:
                it["row"].destroy()
        self.items = keep
        self._refresh_count()
        self._relayout()

    def clear_all(self):
        for it in self.items:
            it["row"].destroy()
        self.items = []
        self._refresh_count()
        self._relayout()

    def commit_pending(self):
        """把上次预览的结果直接写库（不重跑模型）。"""
        if self.running:
            return
        pend = ROOT / "_tmp_add_item" / "pending.json"
        if not pend.is_file():
            messagebox.showinfo("提示", "没有待写入的预览结果。\n先不勾「直接写入库」跑一遍。")
            return
        try:
            n = len(json.loads(pend.read_text(encoding="utf-8")))
        except Exception:
            n = 0
        if n == 0:
            messagebox.showinfo("提示", "待写入列表是空的")
            return
        def _keys(it):
            return it.get("keys") or ([it["key"]] if it.get("key") else [])

        sel = [it for it in self.items if it.get("selected") and _keys(it)]
        if sel:
            msg = (f"把选中的 {len(sel)} 条写入库？\n\n"
                   f"选中的一律写入（包括疑似重复的）。\n"
                   f"文案已经生成好，不会重新调用模型。")
        else:
            msg = (f"队列里共 {n} 条，全部写入库？\n\n"
                   f"疑似重复的会自动跳过，其余写入。\n"
                   f"（想连疑似重复一起写，就点选它们再点这个按钮）")
        if not messagebox.askyesno("确认写入", msg):
            return
        self.running = True
        self.start_btn.configure(state="disabled")
        self.commit_btn.configure(state="disabled")
        self.progress.start(12)
        self._append("=" * 64)
        self._append(f"$ commit（{n} 条待写入）")

        def run():
            try:
                cmd = [PY_EMBED, str(ADD_ITEM), "commit"]
                if sel:
                    allk = []
                    for it in sel:
                        allk += _keys(it)
                    cmd += ["--only", "||".join(allk)]
                self._run(cmd)
            finally:
                self.q.put(("done", None, None))

        threading.Thread(target=run, daemon=True).start()

    def start(self):
        if self.running:
            return
        todo = [it for it in self.items if it["status"] == "待处理"]
        if not todo:
            messagebox.showinfo("提示", "没有待处理的图片")
            return
        if self.use_llm.get() and "未运行" in self.status_var.get():
            if not messagebox.askyesno("模型未运行", "8080 上没检测到模型，调文案会失败。\n继续吗？"):
                return
        grid = self.grid_var.get()
        grid_arg = None
        if grid == "手动输入":
            grid_arg = self.grid_custom.get().strip()
        elif grid != "自动":
            grid_arg = grid
        self.running = True
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.progress.start(12)
        self._append("=" * 64)
        threading.Thread(target=self._worker,
                         args=(todo, self.mode.get(), grid_arg,
                               self.use_llm.get(), self.do_write.get()), daemon=True).start()

    def _worker(self, todo, mode, grid_arg, use_llm, do_write):
        base = [PY_EMBED, str(ADD_ITEM)]
        try:
            if mode == "盘点":
                dirs = sorted({str(pathlib.Path(it["path"]).parent) for it in todo})
                for it in todo:
                    self.q.put(("status", it, "盘点中"))
                for d in dirs:
                    self.q.put(("log", None, f"$ 盘点 {d}"))
                    self._run(base + ["dup", d])
                for it in todo:
                    self.q.put(("status", it, "✅ 已盘点"))
            else:
                for it in todo:
                    p = it["path"]
                    self.q.put(("status", it, "处理中…"))
                    self.q.put(("log", None, f"$ {pathlib.Path(p).name}"))
                    cmd = base + ["add", p, "--pick", "all"]
                    if use_llm:
                        cmd.append("--llm")
                    if do_write:
                        cmd.append("--write")
                    if grid_arg:
                        cmd += ["--grid", grid_arg]
                    rc = self._run(cmd)
                    if rc != 0:
                        self.q.put(("status", it, "❌ 失败"))
                    elif it["status"] == "处理中…":
                        # 没有任何 __RESULT__ 回来，说明脚本提前退出了
                        self.q.put(("status", it, "⚠️ 未处理（看日志）"))
        finally:
            self.q.put(("done", None, None))

    def _run(self, cmd):
        try:
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
            for line in self.proc.stdout:
                self.q.put(("log", None, line.rstrip()))
            self.proc.wait()
            return self.proc.returncode or 0
        except Exception as e:
            self.q.put(("log", None, f"[错误] {e}"))
            return 1
        finally:
            self.proc = None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.q.put(("log", None, "[已停止当前任务]"))

    def _apply_result(self, js):
        """把 add_item 的结果贴到卡片上。一张图集可能产出多条（多格），要汇总到同一张卡片。"""
        try:
            arr = json.loads(js)
        except Exception:
            return
        if not arr:
            return
        # 找当前正在处理、且还没接收过结果的卡片
        target = next((it for it in self.items
                       if it["status"] == "处理中…" and not it.get("got_result")), None)
        if not target:
            return
        target["got_result"] = True
        target["keys"] = [r.get("key", "") for r in arr if r.get("key")]
        target["key"] = target["keys"][0] if target["keys"] else ""
        target["dup"] = any(r.get("dup") for r in arr)
        target["preview"] = arr[0].get("preview", "")
        # 疑似候选汇总（多格时合并）
        sus = []
        for r in arr:
            for c in (r.get("suspects") or []):
                if all(c["thumb"] != x["thumb"] for x in sus):
                    sus.append(c)
        target["suspects"] = sus

        n_ok = sum(1 for r in arr if r.get("ok"))
        n_dup = sum(1 for r in arr if r.get("dup"))
        if len(arr) == 1:
            n_sus = len(arr[0].get("suspects") or [])
            if arr[0].get("dup"):
                text = f"⚠️ 疑似重复({n_sus})" if n_sus else "⛔ 确认重复"
            else:
                text = "✅ 待写入"
            self._set_status(target, text)
        else:
            # 图集：原卡片改成第 1 格，其余各格新建卡片，方便逐格对比
            base_name = pathlib.Path(target["path"]).stem[:10]
            for i, r in enumerate(arr):
                if i == 0:
                    it = target
                    it["path"] = r.get("preview") or it["path"]
                    it["name"] = f"{base_name} 第1格"
                else:
                    before = len(self.items)
                    self._add_row(r.get("preview") or target["path"],
                                  label=f"{base_name} 第{i+1}格")
                    it = self.items[before] if len(self.items) > before else None
                    if it is None:
                        continue
                    it["got_result"] = True
                it["key"] = r.get("key", "")
                it["keys"] = [r.get("key", "")] if r.get("key") else []
                it["dup"] = bool(r.get("dup"))
                it["suspects"] = r.get("suspects") or []
                it["preview"] = r.get("preview", "")
                n_sus = len(it["suspects"])
                if r.get("dup"):
                    t = f"⚠️ 疑似({n_sus})" if n_sus else "⛔ 重复"
                else:
                    t = "✅ 待写入"
                self._set_status(it, t)
                self._paint(it)
        self._refresh_count()
        self._relayout()

    def _poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                item = msg[1] if len(msg) > 1 else None
                payload = msg[2] if len(msg) > 2 else None
                if kind == "log":
                    if isinstance(payload, str) and payload.startswith("__RESULT__"):
                        self._apply_result(payload[len("__RESULT__"):])
                        continue
                    if isinstance(payload, str) and payload.startswith("__COMMIT__"):
                        self._commit_info = json.loads(payload[len("__COMMIT__"):])
                        continue
                    self._append(payload)
                elif kind == "status":
                    self._set_status(item, payload)
                    self._refresh_count()
                elif kind == "done":
                    self.running = False
                    self.progress.stop()
                    self.start_btn.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    try:
                        self.commit_btn.configure(state="normal")
                    except Exception:
                        pass
                    ready = sum(1 for it in self.items if it["status"] == "✅ 待写入")
                    sus = sum(1 for it in self.items if it["status"].startswith("⚠️"))
                    conf = sum(1 for it in self.items if it["status"].startswith("⛔"))
                    fail = sum(1 for it in self.items if it["status"].startswith("❌"))
                    ci = getattr(self, "_commit_info", None)
                    if ci:
                        self._commit_info = None
                        self._append("\n" + "═" * 44)
                        if ci["written"] == 0 and ci["skipped"] > 0:
                            self._append(f"❌ 一条都没写入！跳过 {ci['skipped']} 条。")
                            self._append("   原因：这些都被判为疑似/确认重复。")
                            self._append("   想强行写入 → 点选卡片（选中=确认），再点「写入已预览」。")
                            messagebox.showwarning(
                                "没有写入任何条目",
                                f"跳过了 {ci['skipped']} 条（疑似/确认重复）。\n\n"
                                f"如果是误判，点选那些卡片（选中=你确认），\n"
                                f"再点一次「写入已预览」就会照写。")
                        else:
                            self._append(f"✅ 写入 {ci['written']} 条，跳过 {ci['skipped']} 条，"
                                         f"库现共 {ci['total']} 条。")
                        self._append("═" * 44)
                    self._append("\n" + "─" * 40)
                    self._append(f"[本轮汇总] 共 {len(self.items)} 条　"
                                 f"待写入 {ready}　疑似重复 {sus}　确认重复 {conf}　失败 {fail}")
                    if sus or conf:
                        self._append("  双击卡片看对比图；确认不是同一套，就点选它再点「写入已预览」。")
                    self._append(f"库现有 {self._lib_count()} 条。")
                    self._refresh_count()
        except queue.Empty:
            pass
        self.root.after(120, self._poll)


def main():
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    root.report_callback_exception = _log_exc
    sys.excepthook = _log_exc
    try:
        root.call("tk", "scaling", 1.25)
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
