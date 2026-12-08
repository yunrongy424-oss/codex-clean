"""
Codex 一键还原官方版 (codex-clean Desktop GUI)
Cream-white native Windows / macOS desktop application built with CustomTkinter.
100% local offline — zero telemetry, automatic backup & one-click undo.
"""
from __future__ import annotations

import ctypes
import os
import platform
import subprocess
import sys
import webbrowser
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from codex_clean_core import (
    apply_codex_reset,
    default_backup_root,
    list_backups,
    scan_codex_environment,
    undo_codex_reset,
)

# Enable sharp HiDPI rendering on Windows before creating any window
if platform.system() == "Windows":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

BG = "#FAF8F4"
CARD = "#FFFFFF"
BORDER = "#E8E2D6"
TEXT = "#1C1917"
MUTED = "#57534E"
ACCENT = "#166534"
ACCENT_HOVER = "#14532D"
ACCENT_SOFT = "#ECFDF5"
ACCENT_BORDER = "#BBF7D0"
DANGER = "#B91C1C"
DANGER_SOFT = "#FEF2F2"
DANGER_BORDER = "#FECACA"
BTN_SOFT = "#F5F2EB"
BTN_SOFT_HOVER = "#EAE4D7"

FONT_FAMILY = "Microsoft YaHei UI" if platform.system() == "Windows" else "PingFang SC"


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if platform.system() == "Windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif platform.system() == "Darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class CodexCleanApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("light")
        self.title("Codex 一键还原官方版 · codex-clean v1.0")
        self.geometry("760x660")
        self.minsize(680, 580)
        self.configure(fg_color=BG)

        # Center on screen
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x, y = max(0, (sw - 760) // 2), max(0, (sh - 660) // 2)
        self.geometry(f"760x660+{x}+{y}")

        # Set window icon if bundled
        icon_path = self._resource_path("codex_clean.ico")
        if platform.system() == "Windows" and icon_path.exists():
            try:
                self.iconbitmap(str(icon_path))
            except Exception:
                pass

        self.last_scan: dict | None = None
        self._build_ui()
        self.after(120, self.run_scan)

    @staticmethod
    def _resource_path(rel_name: str) -> Path:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        return base / rel_name

    def _font(self, size: int | float, weight: str = "normal") -> ctk.CTkFont:
        return ctk.CTkFont(family=FONT_FAMILY, size=int(round(size)), weight=weight)

    def _build_ui(self) -> None:
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=24, pady=20)

        # Top header
        header = ctk.CTkFrame(container, fg_color="transparent")
        header.pack(fill="x", pady=(0, 12))

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(fill="x")

        ctk.CTkLabel(
            title_row,
            text="Codex 一键还原官方版",
            font=self._font(24, "bold"),
            text_color=TEXT,
        ).pack(side="left")

        ctk.CTkLabel(
            title_row,
            text="  🔒 100% 本地离线 · 绝不上传密钥  ",
            font=self._font(12, "bold"),
            text_color=ACCENT,
            fg_color=ACCENT_SOFT,
            corner_radius=999,
            height=26,
        ).pack(side="right", pady=4)

        ctk.CTkLabel(
            header,
            text="专治用过中转站/切换器后，Codex 显示 DeepSeek、报 403 余额不足或请求仍指向第三方地址（支持自动备份与回滚）",
            font=self._font(13),
            text_color=MUTED,
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        # Status banner card
        self.status_card = ctk.CTkFrame(
            container,
            fg_color=CARD,
            border_color=BORDER,
            border_width=1,
            corner_radius=14,
        )
        self.status_card.pack(fill="x", pady=(0, 14))

        self.status_title = ctk.CTkLabel(
            self.status_card,
            text="正在自动体检你的 Codex 配置…",
            font=self._font(16, "bold"),
            text_color=TEXT,
            anchor="w",
        )
        self.status_title.pack(fill="x", padx=18, pady=(14, 2))

        self.status_sub = ctk.CTkLabel(
            self.status_card,
            text="正在检查 ~/.codex/config.toml、auth.json、环境变量、Shell 与 hosts",
            font=self._font(13),
            text_color=MUTED,
            anchor="w",
        )
        self.status_sub.pack(fill="x", padx=18, pady=(0, 14))

        # Main action buttons
        btn_row = ctk.CTkFrame(container, fg_color="transparent")
        btn_row.pack(fill="x", pady=(0, 14))

        self.btn_reset = ctk.CTkButton(
            btn_row,
            text="一键备份并还原官方 Codex",
            font=self._font(15, "bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            height=44,
            corner_radius=12,
            command=lambda: self.run_reset(full=False),
        )
        self.btn_reset.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.btn_scan = ctk.CTkButton(
            btn_row,
            text="重新扫描",
            font=self._font(14, "bold"),
            fg_color=CARD,
            hover_color=BTN_SOFT_HOVER,
            text_color=TEXT,
            border_color=BORDER,
            border_width=1,
            height=44,
            width=102,
            corner_radius=12,
            command=self.run_scan,
        )
        self.btn_scan.pack(side="left", padx=(0, 8))

        self.btn_undo = ctk.CTkButton(
            btn_row,
            text="一键撤销回滚",
            font=self._font(14, "bold"),
            fg_color=CARD,
            hover_color=BTN_SOFT_HOVER,
            text_color=TEXT,
            border_color=BORDER,
            border_width=1,
            height=44,
            width=122,
            corner_radius=12,
            command=self.run_undo,
        )
        self.btn_undo.pack(side="left")

        # Secondary utility bar
        sub_bar = ctk.CTkFrame(container, fg_color="transparent")
        sub_bar.pack(fill="x", pady=(0, 10))

        self.backup_hint = ctk.CTkLabel(
            sub_bar,
            text="还原时会自动备份原文件，保留你的 MCP 与项目信任设置",
            font=self._font(12),
            text_color=MUTED,
            anchor="w",
        )
        self.backup_hint.pack(side="left")

        ctk.CTkButton(
            sub_bar,
            text="打开备份目录",
            font=self._font(12),
            fg_color=BTN_SOFT,
            hover_color=BTN_SOFT_HOVER,
            text_color=MUTED,
            height=26,
            width=96,
            corner_radius=8,
            command=lambda: open_folder(default_backup_root()),
        ).pack(side="right")

        ctk.CTkButton(
            sub_bar,
            text="彻底出厂清空",
            font=self._font(12),
            fg_color=BTN_SOFT,
            hover_color="#FEE2E2",
            text_color=DANGER,
            height=26,
            width=96,
            corner_radius=8,
            command=lambda: self.run_reset(full=True),
        ).pack(side="right", padx=(0, 8))

        # Scrollable checklist & issues details
        self.list_frame = ctk.CTkScrollableFrame(
            container,
            fg_color=CARD,
            border_color=BORDER,
            border_width=1,
            corner_radius=14,
        )
        self.list_frame.pack(fill="both", expand=True, pady=(0, 12))

        # Footer helpful links (live selling guides & open source)
        footer = ctk.CTkFrame(container, fg_color="transparent")
        footer.pack(fill="x")

        links = [
            ("Codex 403 / 1455 排查教程", "https://aiytw.com/guide/codex-baocuo-403-denglu-shibai-jiejue"),
            ("ChatGPT 官方升级通道", "https://aiytw.com/products/chatgpt-plus-cdk"),
            ("Codex 接码验证", "https://aiytw.com/products/jiema"),
            ("MIT 开源源码 (GitHub)", "https://github.com/yunrongy424-oss/codex-clean"),
        ]
        for idx, (label, url) in enumerate(links):
            btn = ctk.CTkButton(
                footer,
                text=label,
                font=self._font(12),
                fg_color="transparent",
                hover_color=BTN_SOFT,
                text_color=ACCENT if idx < 3 else MUTED,
                height=26,
                corner_radius=8,
                command=lambda u=url: webbrowser.open(u),
            )
            btn.pack(side="left", padx=(0, 6))

    def _refresh_backup_label(self) -> None:
        bks = list_backups()
        if bks:
            self.backup_hint.configure(
                text=f"最近备份：{bks[0]['id']}（共 {len(bks)} 份备份，随时可点「一键撤销回滚」）"
            )
            self.btn_undo.configure(state="normal")
        else:
            self.backup_hint.configure(text="还原前会自动打包备份原文件，保留你的 MCP 与项目信任设置")
            self.btn_undo.configure(state="disabled")

    def _clear_list(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()

    def run_scan(self) -> None:
        self.last_scan = scan_codex_environment()
        self._refresh_backup_label()
        self._clear_list()

        issues = self.last_scan["issues"]
        fixable = self.last_scan["fixable_count"]
        dirs_str = " , ".join(self.last_scan["codex_dirs"])

        if self.last_scan["clean"]:
            self.status_card.configure(fg_color=ACCENT_SOFT, border_color=ACCENT_BORDER)
            self.status_title.configure(
                text="✓ 检测通过：你的 OpenAI Codex 已是官方纯净状态",
                text_color=ACCENT,
            )
            self.status_sub.configure(
                text=f"扫描目录：{dirs_str}（如客户端仍异常，请按 Cmd+Q / 任务管理器彻底退出重启再重新登录）",
                text_color=ACCENT,
            )
        else:
            self.status_card.configure(fg_color=DANGER_SOFT, border_color=DANGER_BORDER)
            self.status_title.configure(
                text=f"⚠ 发现 {len(issues)} 处中转站 / 异常配置痕迹（其中 {fixable} 处可一键清理）",
                text_color=DANGER,
            )
            self.status_sub.configure(
                text=f"扫描目录：{dirs_str} · 点击下方绿色按钮即可自动备份并一键还原官方配置",
                text_color="#7F1D1D",
            )

        # Render detailed issues first if any
        if issues:
            ctk.CTkLabel(
                self.list_frame,
                text="命中异常详情（点击「一键备份并还原官方 Codex」将自动修复可清理项）",
                font=self._font(13, "bold"),
                text_color=DANGER,
                anchor="w",
            ).pack(fill="x", padx=12, pady=(8, 4))

            for issue in issues:
                row = ctk.CTkFrame(
                    self.list_frame,
                    fg_color=DANGER_SOFT,
                    border_color=DANGER_BORDER,
                    border_width=1,
                    corner_radius=10,
                )
                row.pack(fill="x", padx=12, pady=4)
                tag = "可一键清理" if issue.get("fixable") else "需手动核查"
                ctk.CTkLabel(
                    row,
                    text=f"● [{tag}] {issue['message']}",
                    font=self._font(13, "bold"),
                    text_color="#7F1D1D",
                    anchor="w",
                    wraplength=640,
                    justify="left",
                ).pack(fill="x", padx=12, pady=(8, 2))
                if issue.get("file"):
                    loc = f"{issue['file']}:{issue['line']}" if issue.get("line") else issue["file"]
                    ctk.CTkLabel(
                        row,
                        text=f"位置：{loc}",
                        font=self._font(12),
                        text_color=MUTED,
                        anchor="w",
                        wraplength=640,
                        justify="left",
                    ).pack(fill="x", padx=12, pady=(0, 8))

        # Render 5/6 standard check cards
        ctk.CTkLabel(
            self.list_frame,
            text="全部体检项总览",
            font=self._font(13, "bold"),
            text_color=TEXT,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 4))

        for chk in self.last_scan["checks"]:
            ok = chk["ok"]
            card = ctk.CTkFrame(
                self.list_frame,
                fg_color="#FCFBF9",
                border_color=BORDER,
                border_width=1,
                corner_radius=10,
            )
            card.pack(fill="x", padx=12, pady=4)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=12, pady=(8, 2))

            ctk.CTkLabel(
                top,
                text=chk["name"],
                font=self._font(13, "bold"),
                text_color=TEXT,
            ).pack(side="left")

            ctk.CTkLabel(
                top,
                text=" ✓ 正常 " if ok else " ✗ 发现注入 ",
                font=self._font(12, "bold"),
                text_color=ACCENT if ok else DANGER,
                fg_color=ACCENT_SOFT if ok else DANGER_SOFT,
                corner_radius=6,
            ).pack(side="right")

            ctk.CTkLabel(
                card,
                text=chk["detail"],
                font=self._font(12),
                text_color=MUTED,
                anchor="w",
            ).pack(fill="x", padx=12, pady=(0, 8))

    def run_reset(self, full: bool = False) -> None:
        if full:
            confirmed = messagebox.askyesno(
                "确认彻底出厂清空",
                "将先完整备份你的 ~/.codex 与环境变量，然后彻底清空 config.toml 和 auth.json 回到出厂官方状态。\n\n随时可点「一键撤销回滚」恢复原样，确定继续吗？",
            )
            if not confirmed:
                return
        else:
            if self.last_scan and self.last_scan["fixable_count"] == 0:
                messagebox.showinfo(
                    "无需清理",
                    "未检测到需要清理的中转站配置，你的 Codex 已是官方纯净状态。\n\n如果客户端仍显示异常，可尝试点右侧「彻底出厂清空」并重启客户端重新登录。",
                )
                return
            confirmed = messagebox.askyesno(
                "确认一键还原官方 Codex",
                "即将执行以下安全操作：\n"
                "1. 自动备份所有原文件到 ~/.codex-clean-backups/\n"
                "2. 移除 config.toml 里的第三方中转站/DeepSeek 配置（保留 MCP 与项目信任设置）\n"
                "3. 清理残留第三方 API Key 与系统环境变量\n\n"
                "确定继续吗？",
            )
            if not confirmed:
                return

        res = apply_codex_reset(full=full)
        self.run_scan()

        if not res["changed"]:
            messagebox.showinfo("提示", "没有需要自动修改的文件。")
            return

        lines = "\n".join(f"• {a}" for a in res["actions"])
        warn_txt = ""
        if res["remaining_warnings"]:
            warn_txt = "\n\n⚠ 以下项目需手动核查：\n" + "\n".join(
                f"• {w['message']}" for w in res["remaining_warnings"]
            )
        messagebox.showinfo(
            "✓ 还原官方 Codex 成功！",
            f"已完成一键还原，原文件已备份至：\n{res['backup_dir']}\n\n"
            f"本次执行：\n{lines}{warn_txt}\n\n"
            "【最后一步】请彻底退出并重新打开 Codex 桌面端 / VS Code，"
            "重新点击「Sign in with ChatGPT」登录你的官方 Plus / Pro 账号即可！",
        )

    def run_undo(self) -> None:
        bks = list_backups()
        if not bks:
            messagebox.showinfo("提示", "暂无可回滚的备份记录。")
            return
        confirmed = messagebox.askyesno(
            "确认一键撤销回滚",
            f"将把所有配置与环境变量原样恢复到最近一次备份：\n{bks[0]['id']}\n\n确定恢复吗？",
        )
        if not confirmed:
            return
        res = undo_codex_reset()
        self.run_scan()
        if res["restored"]:
            lines = "\n".join(f"• {a}" for a in res["actions"])
            messagebox.showinfo("✓ 回滚成功", f"已恢复到备份 {res['backup_id']}：\n\n{lines}")
        else:
            messagebox.showwarning("回滚失败", res.get("reason", "未知错误"))


def main() -> None:
    app = CodexCleanApp()
    if "--self-test" in sys.argv:
        app.run_scan()
        app.update_idletasks()
        app.update()
        app.destroy()
        print("GUI_SELF_TEST_OK")
        return
    app.mainloop()


if __name__ == "__main__":
    main()
