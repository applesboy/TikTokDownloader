"""DouK-Downloader 简易窗口版（自用，不对外发布）

只用 Python 标准库 tkinter 做一层 GUI 壳，不改下载引擎。
真正干活的还是原项目逻辑：

    main.py 入口: TikTokDownloader.run()
    批量下载账号作品(抖音): src/application/main_terminal.py
        TikTok.account_detail_inquire()
          -> self.links.run(url, "user")     # 解析链接，短链会先跟随跳转
          -> self.deal_account_detail(index=1, sec_user_id=..., tab="post")

配置：原项目把 Cookie 以 dict 形式存在 Volume/settings.json 的 "cookie" 键，
保存目录由 "root" + "folder_name"（默认 "Download"）决定。
本 GUI 只在启动下载前改写这两项，其余配置原样不动。

用法（Windows）：python gui.py
  需要先装好原项目依赖：pip install -r requirements.txt（Python 3.12+）

注意：上游代码只在用户自己的 Windows 机器上运行；本文件在导入时
不 import 任何 src.* 模块（只在 worker 线程里真正下载时才 lazy import），
所以 `python -m py_compile gui.py` 和 `python gui.py --dry-run <链接>`
都不会触碰上游代码，只校验 GUI 自己的参数组装。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import queue
import re
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

SCRIPT_DIR = Path(__file__).resolve().parent
STATE_FILE = SCRIPT_DIR / "gui_state.json"

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b\[[0-9;]*m")
COOKIE_MIN_RE = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+=([^;\s][^;]*)")
# 原项目 src/link/extractor.py 里账号主页链接的正则（只取 sec_user_id 部分）
SEC_USER_RE = re.compile(r"https://www\.douyin\.com/user/([A-Za-z0-9_-]+)")
DOUYIN_URL_RE = re.compile(r"https?://[^\s\"<>\\^`{|}]+douyin\.com[^\s]*|https?://[^\s\"<>\\^`{|}]+iesdouyin\.com[^\s]*")


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text).replace("\r", "\n")


def extract_sec_user_id_from_text(url: str) -> str:
    """只对已经是完整主页链接的文本做本地提取，不联网。

    短链（v.douyin.com/...）里没有 sec_user_id，必须由原项目的
    LinkExtractor.run() 联网跟随跳转后才能拿到，这里返回空串，
    调用方据此提示“短链需联网解析”。
    """
    m = SEC_USER_RE.search(url)
    return m.group(1) if m else ""


def validate_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ValueError("请先粘贴账号主页链接")
    if "douyin.com" not in url and "iesdouyin.com" not in url:
        raise ValueError("链接里没有 douyin.com，看起来不是抖音主页链接")
    return url


def build_call_record(url: str) -> dict:
    """GUI 点击开始后要传给原项目入口的参数（dry-run / 日志用）。"""
    return {
        "step1_link_resolve": "TikTok.links.run(url, 'user')",
        "step2_download": "TikTok.deal_account_detail(index=1, sec_user_id=<解析得到>, tab='post')",
        "url": url,
        "sec_user_id_local": extract_sec_user_id_from_text(url) or "<短链，需联网解析>",
        "tab": "post",
    }


def dry_run(url: str) -> int:
    """模拟调用检查：不联网、不 import 上游代码，只校验参数组装。"""
    try:
        url = validate_url(url)
    except ValueError as exc:
        print(f"[dry-run] 链接校验失败：{exc}")
        return 2
    record = build_call_record(url)
    print("[dry-run] 链接校验通过")
    print(f"[dry-run] url = {record['url']}")
    print(f"[dry-run] sec_user_id（本地提取）= {record['sec_user_id_local']}")
    print(f"[dry-run] 第 1 步：{record['step1_link_resolve']}")
    print(f"[dry-run] 第 2 步：{record['step2_download']}")
    print("[dry-run] OK：参数格式正确，未调用真实下载，未 import 上游代码。")
    return 0


class QueueWriter:
    """把引擎输出（rich console 写到 stdout）转发到队列，供 GUI 显示。"""

    def __init__(self, q: queue.Queue):
        self._q = q

    def write(self, text: str):
        if text:
            self._q.put(text)

    def flush(self):
        pass

    def isatty(self):
        return False


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("抖音主页批量下载（简易窗口版）")
        self.geometry("780x620")
        self._log_queue: queue.Queue = queue.Queue()
        self._running = False
        self._total = 0
        self._downloaded = 0
        self._state = self._load_state()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- 状态 ----------
    def _load_state(self) -> dict:
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_state(self):
        try:
            STATE_FILE.write_text(
                json.dumps(self._state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    # ---------- 界面 ----------
    def _build_ui(self):
        pad = {"padx": 10, "pady": 4}
        ttk.Label(self, text="账号主页链接：").pack(anchor="w", **pad)
        self.url_entry = ttk.Entry(self)
        self.url_entry.pack(fill="x", **pad)
        self.url_entry.insert(0, self._state.get("url", ""))
        ttk.Label(
            self,
            text="粘贴 https://www.douyin.com/user/... ，短链 https://v.douyin.com/... 也能直接粘（由原项目联网解析）。",
            foreground="gray",
        ).pack(anchor="w", padx=10)

        ttk.Label(self, text="Cookie（抖音）：").pack(anchor="w", **pad)
        self.cookie_text = tk.Text(self, height=3)
        self.cookie_text.pack(fill="x", **pad)
        ttk.Label(
            self,
            text="留空则用已保存的配置（Volume/settings.json 里的 cookie）；填了就保存并覆盖。",
            foreground="gray",
        ).pack(anchor="w", padx=10)

        ttk.Label(self, text="保存位置：").pack(anchor="w", **pad)
        folder_row = ttk.Frame(self)
        folder_row.pack(fill="x", **pad)
        self.folder_entry = ttk.Entry(folder_row)
        self.folder_entry.pack(side="left", fill="x", expand=True)
        self.folder_entry.insert(0, self._state.get("root", str(SCRIPT_DIR)))
        ttk.Button(folder_row, text="浏览…", command=self._choose_folder).pack(side="left", padx=(6, 0))
        ttk.Label(
            self,
            text="文件将存到该目录下的 Download 文件夹（原项目 root + folder_name 的规则）。",
            foreground="gray",
        ).pack(anchor="w", padx=10)

        self.disclaimer_var = tk.BooleanVar(value=bool(self._state.get("disclaimer_accepted", False)))
        ttk.Checkbutton(
            self,
            text="我已阅读并接受 DouK-Downloader 免责声明（仅自用，不传播下载内容）",
            variable=self.disclaimer_var,
        ).pack(anchor="w", **pad)

        self.start_btn = ttk.Button(self, text="开始下载", command=self._on_start)
        self.start_btn.pack(fill="x", padx=10, pady=8)

        status_row = ttk.Frame(self)
        status_row.pack(fill="x", **pad)
        self.status_label = ttk.Label(status_row, text="就绪")
        self.status_label.pack(side="left")
        self.count_label = ttk.Label(status_row, text="")
        self.count_label.pack(side="right")
        self.progress = ttk.Progressbar(self, mode="indeterminate")
        self.progress.pack(fill="x", padx=10)

        ttk.Label(self, text="日志：").pack(anchor="w", **pad)
        self.log_text = scrolledtext.ScrolledText(self, state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.after(150, self._poll_log)

    def _choose_folder(self):
        d = filedialog.askdirectory(initialdir=self.folder_entry.get() or str(SCRIPT_DIR))
        if d:
            self.folder_entry.delete(0, tk.END)
            self.folder_entry.insert(0, d)

    def _on_close(self):
        if self._running:
            messagebox.showwarning("正在下载", "正在下载中，请等下载结束后再关闭窗口。")
            return
        self.destroy()

    # ---------- 日志 ----------
    def _log(self, text: str):
        for line in strip_ansi(text).splitlines():
            self._log_queue.put(line + "\n")

    def _poll_log(self):
        try:
            while True:
                line = self._log_queue.get_nowait()
                self._append_log_line(line)
                self._parse_progress(line)
        except queue.Empty:
            pass
        self.after(150, self._poll_log)

    def _append_log_line(self, line: str):
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, line)
        lines = int(self.log_text.index("end-1c").split(".")[0])
        if lines > 2000:  # 只保留最近 2000 行
            self.log_text.delete("1.0", f"{lines - 2000}.0")
        self.log_text.see(tk.END)
        self.log_text.configure(state="disabled")

    def _parse_progress(self, line: str):
        m = re.search(r"共获取到\s*(\d+)\s*个", line)
        if m:
            self._total = int(m.group(1))
        if "文件下载成功" in line:
            self._downloaded += 1
        m = re.search(r"开始处理第\s*(\d+)\s*个账号", line)
        if m:
            self.status_label.configure(text=f"正在处理第 {m.group(1)} 个账号…")
        m = re.search(r"程序共处理\s*(\d+)\s*个账号，成功\s*(\d+)\s*个，失败\s*(\d+)\s*个", line)
        if m:
            self.status_label.configure(text=f"完成：共 {m.group(1)} 个账号，成功 {m.group(2)} 个，失败 {m.group(3)} 个")
        if self._total:
            self.count_label.configure(text=f"已下载 {self._downloaded} / 共 {self._total} 个作品")

    # ---------- 下载 ----------
    def _on_start(self):
        if self._running:
            return
        try:
            url = validate_url(self.url_entry.get())
        except ValueError as exc:
            messagebox.showwarning("链接不对", str(exc))
            return
        if not self.disclaimer_var.get():
            messagebox.showwarning("先确认", "请先勾选已阅读并接受免责声明。")
            return
        cookie = self.cookie_text.get("1.0", tk.END).strip()
        if cookie and not COOKIE_MIN_RE.search(cookie):
            messagebox.showwarning("Cookie 不对", "Cookie 里至少要有一段 key=value 的内容，请重新复制。")
            return
        root_dir = self.folder_entry.get().strip() or str(SCRIPT_DIR)
        if not Path(root_dir).is_dir():
            messagebox.showwarning("保存位置不对", f"文件夹不存在：{root_dir}")
            return
        self._state.update(
            {"url": url, "root": root_dir, "disclaimer_accepted": True}
        )
        self._save_state()
        self._running = True
        self._total = 0
        self._downloaded = 0
        self.count_label.configure(text="")
        self.start_btn.configure(state="disabled", text="下载中…")
        self.status_label.configure(text="正在启动…")
        self.progress.start(20)
        self._log(f"主页链接：{url}\n")
        self._log(f"保存位置：{root_dir}\\Download\n")
        threading.Thread(
            target=self._worker,
            args=(url, cookie, root_dir),
            daemon=True,
        ).start()

    def _worker(self, url: str, cookie: str, root_dir: str):
        old_stdout, old_stderr = sys.stdout, sys.stderr
        writer = QueueWriter(self._log_queue)
        sys.stdout = writer  # type: ignore[assignment]
        sys.stderr = writer  # type: ignore[assignment]
        try:
            asyncio.run(self._download_async(url, cookie, root_dir))
            self._log_queue.put("[GUI] 下载结束。\n")
        except Exception as exc:  # noqa: BLE001 - 把引擎报错原样显示给用户
            self._log_queue.put(f"[GUI] 出错：{exc}\n")
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr
            self.after(0, self._finish)

    def _finish(self):
        self._running = False
        self.progress.stop()
        self.start_btn.configure(state="normal", text="开始下载")
        if not self.status_label.cget("text").startswith("完成"):
            self.status_label.configure(text="已结束，见日志。")
        messagebox.showinfo("结束", "下载流程已结束，请看日志里的成功/失败数和保存位置。")

    async def _download_async(self, url: str, cookie: str, root_dir: str):
        """真正调用原项目逻辑。只在这里 import 上游代码。"""
        sys.path.insert(0, str(SCRIPT_DIR))
        from src.application import TikTokDownloader
        from src.application.main_terminal import TikTok

        self._log_queue.put("[GUI] 正在初始化原项目…\n")
        async with TikTokDownloader() as downloader:
            # 用户在 GUI 勾选后，把免责声明写入原项目的数据库配置
            await downloader.database.update_config_data("Disclaimer", 1)
            # 保存位置：只改 root，folder_name 保持默认 Download
            settings = downloader.settings.read()
            settings["root"] = root_dir
            settings["folder_name"] = "Download"
            downloader.settings.update(settings)
            # Cookie：填了就用原项目的 Cookie.run() 校验并写入 settings.json
            if cookie:
                self._log_queue.put("[GUI] 正在写入 Cookie…\n")
                if not downloader.cookie.run(cookie):
                    raise RuntimeError("Cookie 无效，未写入配置。")
            downloader.check_config()
            await downloader.check_settings(False)
            terminal = TikTok(downloader.parameter, downloader.database)
            self._log_queue.put(f"[GUI] 正在解析链接：{url}\n")
            links = await terminal.links.run(url, "user")
            if not links:
                raise RuntimeError("提取 sec_user_id 失败，请检查链接是否正确、Cookie 是否有效。")
            sec_user_id = links[0]
            self._log_queue.put(f"[GUI] 账号 sec_user_id：{sec_user_id}\n")
            ok = await terminal.deal_account_detail(
                1, sec_user_id=sec_user_id, tab="post"
            )
            self._log_queue.put(
                "[GUI] 下载流程返回：成功\n" if ok else "[GUI] 下载流程返回：失败，见上方日志。\n"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DouK-Downloader 简易窗口版（自用）")
    parser.add_argument("--dry-run", metavar="URL", help="模拟调用检查：只校验参数，不联网、不下载")
    args = parser.parse_args(argv)
    if args.dry_run:
        return dry_run(args.dry_run)
    if os.environ.get("DOUK_GUI_DRY_RUN"):
        return dry_run(os.environ["DOUK_GUI_DRY_RUN"])
    app = App()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
