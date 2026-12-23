# codex-clean

> **One-click diagnostic & restore utility for OpenAI Codex (Desktop App, VS Code Extension & CLI)**  
> **一键扫描、备份并清理第三方中转站/切换器注入，无损还原 OpenAI Codex 官方版本（Windows / macOS / Linux）**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](#)
[![Local Only](https://img.shields.io/badge/privacy-100%25%20local%20offline-blue.svg)](#)

---

## Why `codex-clean`? / 解决什么真实痛点？

Many developers try a third-party API relay ("中转站") or config switcher and later switch back to an official **ChatGPT Plus / Pro** subscription—only to find Codex Desktop App, VS Code Extension, or Codex CLI still broken:

- **Symptom 1**: Codex Desktop App settings still show **`DeepSeek`** or a third-party provider name instead of your official OpenAI account.
- **Symptom 2**: Even after signing in with your paid ChatGPT Plus/Pro account, requests still fail with `unexpected status 403 Forbidden: 账户余额不足 ... url: https://<relay-domain>/v1/responses`.
- **Symptom 3**: Hidden `OPENAI_BASE_URL` or `OPENAI_API_KEY` entries in `~/.zshrc`, PowerShell `$PROFILE`, Windows Registry (`HKCU\Environment`), or macOS `launchctl` silently override official OAuth login.

`codex-clean` scans all of those locations **100% locally offline**, backs up every modified file automatically, surgically strips relay injections (while **preserving your `[mcp_servers.*]` and `[projects.*]` settings**), and supports **`--undo` one-click rollback**.

---

## Download Desktop App (No Coding Required) / 下载独立桌面端（免安装、点一下就还原）

- **Windows (`.exe` 单文件版，免装 Node/Python)**: [Download `CodexClean-Windows-x64.exe`](https://github.com/yunrongy424-oss/codex-clean/releases/latest/download/CodexClean-Windows-x64.exe)
- **macOS Apple Silicon M1–M4 (`.app` 桌面版)**: [Download `CodexClean-macOS-AppleSilicon-arm64.zip`](https://github.com/yunrongy424-oss/codex-clean/releases/latest/download/CodexClean-macOS-AppleSilicon-arm64.zip)
- **macOS Intel x64 (`.app` 桌面版)**: [Download `CodexClean-macOS-Intel-x64.zip`](https://github.com/yunrongy424-oss/codex-clean/releases/latest/download/CodexClean-macOS-Intel-x64.zip)
- **Online Download & Local Config Cleaner Page**: [https://yunrongy424-oss.github.io/codex-clean/](https://yunrongy424-oss.github.io/codex-clean/)
- **All Releases & Checksums**: [GitHub Releases](https://github.com/yunrongy424-oss/codex-clean/releases)

---

## Quick Start (CLI) / 开发者命令行快速使用

### 1. Read-Only Diagnostic Scan (Safe Default — Touches Nothing)
```bash
npx codex-clean --scan
```

### 2. Auto-Backup & Restore Official Codex Config (Preserves MCP & Trusted Projects)
```bash
npx codex-clean --reset
```

### 3. Full Factory Reset (Clears `config.toml` & `auth.json` after full backup)
```bash
npx codex-clean --full
```

### 4. One-Click Rollback / Undo
```bash
npx codex-clean --undo
```

### 5. Python CLI (via PyPI — Zero Dependencies, Python 3.9+)
```bash
pip install codex-clean
codex-clean --scan
codex-clean --reset
codex-clean --undo
```

### 6. Zero-Node Double-Click Scripts & Browser-Local Web Cleaner
- **Windows (No Node.js required)**: run `scripts/Codex一键还原官方-Windows.bat`
- **macOS (No Node.js required)**: run `scripts/Codex一键还原官方-macOS.command`
- **Browser-Local `config.toml` Cleaner**: open `web/index.html` locally in any browser (zero upload, 100% client-side)

---

## What It Checks & Cleans / 覆盖的全部注入点

| Target | Detected Hijack / Injection | Action on `--reset` |
|---|---|---|
| `~/.codex/config.toml` (and `$CODEX_HOME`) | `model_provider != "openai"`, `[model_providers.*]` (including nested `.http_headers`), custom `base_url` / `openai_base_url`, relay `wire_api`, non-OpenAI `model` (`deepseek*`, etc.) | **Surgically removed** after backup; preserves `[mcp_servers.*]`, `[projects.*]`, `approval_policy`, etc. |
| `~/.codex/auth.json` | Third-party `OPENAI_API_KEY` or custom relay fields overriding ChatGPT OAuth | Backed up & cleaned so official `Sign in with ChatGPT` takes over |
| Legacy `config.json` / `config.yaml` | Relay `base_url` / `provider` leftovers | Backed up & removed |
| Shell Profiles (`.zshrc`, `.zprofile`, `.bashrc`, PowerShell `$PROFILE`) | `OPENAI_BASE_URL`, `OPENAI_API_BASE`, `CODEX_BASE_URL`, `OPENAI_API_KEY`, `CODEX_API_KEY` | Backed up & cleanly **commented out** (never blindly deleted) |
| OS Persistent Env (Windows `HKCU\Environment` / macOS `launchctl`) | GUI-level relay env vars that hijack Codex Desktop App | Saved in backup `manifest.json` & unset cleanly |
| System `hosts` file | Hijacked `api.openai.com` / `chatgpt.com` / `auth.openai.com` | **Read-only alert** with exact line number |
| Localhost Port `1455` | Occupied OAuth callback port (`127.0.0.1:1455`) | **Read-only alert** |

---

## Privacy & Safety Guarantees / 隐私与安全承诺

- **Zero dependencies (`0` third-party npm packages)** — auditable in 2 minutes.
- **100% offline local execution** — never transmits your `auth.json`, API keys, or configs anywhere.
- **Automatic secret masking** — keys are always masked (`sk-a****9z`) in terminal output.
- **Mandatory backup before write** — every change is archived to `~/.codex-clean-backups/<timestamp>/` with `manifest.json` for byte-for-byte `--undo`.

---

## Post-Reset Official Codex Troubleshooting / 还原后排查参考

After restoring the official configuration, quit and reopen Codex Desktop App (`Cmd + Q` on macOS) or VS Code and sign in with your official ChatGPT account. If you hit any remaining login, port, or phone verification errors:

- [Codex Showing DeepSeek / 403 Relay Balance Error? Full Official Restore Guide (`aiytw.com`)](https://aiytw.com/guide/codex-huanyuan-guanfang-qingli-zhongzhuan)
- [OpenAI Codex 403 / Port 1455 / WSL2 Login Troubleshooting Guide](https://aiytw.com/guide/codex-baocuo-403-denglu-shibai-jiejue)
- [Fixing Codex "Phone number is required" & Verification Code Issues](https://aiytw.com/guide/codex-shouji-yanzheng-shoubudao-ma)
- [OpenAI Skydive (Mac/Windows) Setup & 4-Region Alipay Subscription Guide (`2026-12-23`)](https://aiytw.com/guide/openai-skydive-mac-windows-shangshou-yu-zhifubao-dingyue-zhinan)
- [ChatGPT Native US vs PH / EG / CL 4-Region Comparison & Self-Service Channels (`aiytw.com`)](https://aiytw.com/guide/chatgpt-meiqu-daichong-yu-feiqu-aiqu-zhili-duibi) · [US USD Zone](https://aiytw.com/products/chatgpt-plus-us) · [AYai Codex Rescue v0.2.0 (Windows GUI)](https://github.com/yunrongy424-oss/ayai-codex-rescue)
- [Gemini Pro / Ultra 5x & 20x (Antigravity) iOS Channel](https://aiytw.com/products/gemini-ios) · [Complete AI Troubleshooting Knowledge Base (47 Guides · `aiytw.com/guide`)](https://aiytw.com/guide)

---

*Independent open-source utility maintained by AYai Dev under the MIT License. Not affiliated with OpenAI.*
