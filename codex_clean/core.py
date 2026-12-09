"""
Core diagnostic, surgical cleaner, backup & undo engine for codex-clean Desktop App.
100% Python stdlib, 100% local offline, cross-platform (Windows / macOS / Linux).
"""
from __future__ import annotations

import ctypes
import datetime
import json
import os
import platform as py_platform
import re
import shutil
import socket
import subprocess
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

OFFICIAL_HOSTS = {
    "api.openai.com",
    "chatgpt.com",
    "chat.openai.com",
    "auth.openai.com",
}

CODEX_ENV_VARS = [
    "OPENAI_BASE_URL",
    "OPENAI_API_BASE",
    "CODEX_BASE_URL",
    "OPENAI_API_KEY",
    "CODEX_API_KEY",
]

URL_ENV_VARS = {"OPENAI_BASE_URL", "OPENAI_API_BASE", "CODEX_BASE_URL"}
SECRET_ENV_VARS = {"OPENAI_API_KEY", "CODEX_API_KEY"}
URL_KEYS = {"base_url", "openai_base_url", "api_base", "chatgpt_base_url"}

THIRD_PARTY_MODEL_RE = re.compile(
    r"^(?:deepseek|claude|qwen|glm|chatglm|kimi|moonshot|gemini|minimax|doubao|yi-|llama|mistral|grok|baichuan|spark|ernie|hunyuan)",
    re.IGNORECASE,
)

SECTION_RE = re.compile(r"^\[{1,2}\s*([^\]]+?)\s*\]{1,2}$")
KV_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*=\s*(.+)$")
PROVIDER_SEC_RE = re.compile(r'^model_providers\.([^.\s"\']+|"[^"]+"|\'[^\']+\')', re.IGNORECASE)
PROVIDER_TOP_RE = re.compile(r"^model_providers(?:\.[^.]+)?$", re.IGNORECASE)


def is_official_openai_url(raw_url: str | None) -> bool:
    if not raw_url or not isinstance(raw_url, str):
        return False
    try:
        host = (urlparse(raw_url.strip()).hostname or "").lower()
        return host in OFFICIAL_HOSTS
    except Exception:
        return False


def strip_inline_comment(raw: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for i, ch in enumerate(raw):
        if escaped:
            escaped = False
            continue
        if in_double and ch == "\\":
            escaped = True
            continue
        if not in_double and ch == "'":
            in_single = not in_single
            continue
        if not in_single and ch == '"':
            in_double = not in_double
            continue
        if not in_single and not in_double and ch == "#":
            return raw[:i]
    return raw


def unquote_toml_value(raw: str) -> str:
    val = strip_inline_comment(raw).strip()
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        return val[1:-1].strip()
    return val


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    t = str(value).strip()
    if len(t) <= 8:
        return "****"
    return f"{t[:4]}****{t[-4:]}"


def analyze_and_clean_toml(content: str) -> dict[str, Any]:
    eol = "\r\n" if "\r\n" in content else "\n"
    lines = content.splitlines()
    findings: list[dict[str, Any]] = []
    detected_providers: list[str] = []
    detected_urls: list[str] = []
    preserved_sections: list[str] = []

    has_custom = False
    for raw in lines:
        t = strip_inline_comment(raw).strip()
        if not t:
            continue
        sm = SECTION_RE.match(t)
        if sm:
            if re.match(r"^model_providers(?:\.|$)", sm.group(1).strip(), re.IGNORECASE):
                has_custom = True
            continue
        kv = KV_RE.match(t)
        if not kv:
            continue
        k = kv.group(1).strip()
        v = unquote_toml_value(kv.group(2))
        if k == "model_provider" and v.lower() != "openai":
            has_custom = True
        if k in URL_KEYS and v and not is_official_openai_url(v):
            has_custom = True

    out_lines: list[str] = []
    current_section = ""
    skipping_section = False
    removed_lines = 0

    for idx, raw in enumerate(lines):
        line_no = idx + 1
        trimmed = strip_inline_comment(raw).strip()
        sm = SECTION_RE.match(trimmed)
        if sm:
            current_section = sm.group(1).strip()
            pm = PROVIDER_SEC_RE.match(current_section)
            if pm or current_section.lower() == "model_providers":
                skipping_section = True
                removed_lines += 1
                pname = pm.group(1).strip("\"'") if pm else "custom"
                if pname not in detected_providers:
                    detected_providers.append(pname)
                if PROVIDER_TOP_RE.match(current_section):
                    findings.append({
                        "line": line_no,
                        "severity": "high",
                        "code": "CUSTOM_MODEL_PROVIDER_TABLE",
                        "message": f"检测到第三方中转服务商配置段 [{current_section}]",
                        "snippet": trimmed,
                    })
                continue
            skipping_section = False
            if current_section not in preserved_sections:
                preserved_sections.append(current_section)
            out_lines.append(raw)
            continue

        if skipping_section:
            kv = KV_RE.match(trimmed)
            if kv:
                k = kv.group(1).strip()
                v = unquote_toml_value(kv.group(2))
                if k in URL_KEYS and v and not is_official_openai_url(v):
                    if v not in detected_urls:
                        detected_urls.append(v)
                    findings.append({
                        "line": line_no,
                        "severity": "high",
                        "code": "RELAY_BASE_URL",
                        "message": f"请求被劫持指向中转站：{v}",
                        "snippet": f'{k} = "{v}"',
                    })
            removed_lines += 1
            continue

        if not trimmed:
            out_lines.append(raw)
            continue

        kv = KV_RE.match(trimmed)
        if not kv:
            out_lines.append(raw)
            continue

        k = kv.group(1).strip()
        v = unquote_toml_value(kv.group(2))
        in_root_or_profile = current_section == "" or current_section.lower().startswith("profiles.")

        if in_root_or_profile and k == "model_provider" and v.lower() != "openai":
            if v not in detected_providers:
                detected_providers.append(v)
            findings.append({
                "line": line_no,
                "severity": "high",
                "code": "MODEL_PROVIDER_OVERRIDE",
                "message": f'默认服务商被绑定为 "{v}"（会导致客户端显示 {v} 或走中转）',
                "snippet": trimmed,
            })
            removed_lines += 1
            continue

        if in_root_or_profile and k in URL_KEYS and v and not is_official_openai_url(v):
            if v not in detected_urls:
                detected_urls.append(v)
            findings.append({
                "line": line_no,
                "severity": "high",
                "code": "RELAY_BASE_URL",
                "message": f"自定义接口地址指向第三方中转：{v}",
                "snippet": trimmed,
            })
            removed_lines += 1
            continue

        if in_root_or_profile and k == "wire_api" and has_custom:
            findings.append({
                "line": line_no,
                "severity": "medium",
                "code": "RELAY_WIRE_API",
                "message": f'中转站附带协议参数 wire_api = "{v}"',
                "snippet": trimmed,
            })
            removed_lines += 1
            continue

        if in_root_or_profile and k == "model" and (THIRD_PARTY_MODEL_RE.match(v) or "/" in v):
            findings.append({
                "line": line_no,
                "severity": "high",
                "code": "THIRD_PARTY_MODEL_OVERRIDE",
                "message": f'默认模型被锁死为非 OpenAI 模型 "{v}"',
                "snippet": trimmed,
            })
            removed_lines += 1
            continue

        if in_root_or_profile and k in {"openai_api_key", "api_key"}:
            findings.append({
                "line": line_no,
                "severity": "high",
                "code": "EMBEDDED_API_KEY",
                "message": f"配置文件硬编码了 API Key ({mask_secret(v)})",
                "snippet": f'{k} = "{mask_secret(v)}"',
            })
            removed_lines += 1
            continue

        out_lines.append(raw)

    collapsed: list[str] = []
    blank_streak = 0
    for line in out_lines:
        if not line.strip():
            blank_streak += 1
            if blank_streak <= 1 and collapsed:
                collapsed.append("")
        else:
            blank_streak = 0
            collapsed.append(line)
    while collapsed and not collapsed[-1].strip():
        collapsed.pop()

    cleaned = (eol.join(collapsed) + eol) if collapsed else ""
    return {
        "findings": findings,
        "cleaned": cleaned,
        "changed": removed_lines > 0,
        "removed_lines": removed_lines,
        "detected_providers": detected_providers,
        "detected_urls": detected_urls,
        "preserved_sections": preserved_sections,
    }


def analyze_auth_json(content: str) -> dict[str, Any]:
    try:
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("not an object")
        findings = []
        cleaned = dict(parsed)
        changed = False

        api_key = parsed.get("OPENAI_API_KEY")
        if isinstance(api_key, str) and api_key.strip():
            findings.append({
                "code": "AUTH_JSON_API_KEY",
                "severity": "high",
                "message": f"auth.json 存在第三方 API Key ({mask_secret(api_key)})，会覆盖官方 ChatGPT 登录",
            })
            cleaned.pop("OPENAI_API_KEY", None)
            changed = True

        for k in list(parsed.keys()):
            if re.match(r"^(?:base_url|openai_base_url|provider|relay|api_base)$", k, re.IGNORECASE):
                findings.append({
                    "code": "AUTH_JSON_RELAY_FIELD",
                    "severity": "high",
                    "message": f'auth.json 存在中转字段 "{k}"',
                })
                cleaned.pop(k, None)
                changed = True

        return {
            "valid_json": True,
            "findings": findings,
            "cleaned": cleaned,
            "changed": changed,
            "has_oauth_tokens": bool(cleaned.get("tokens")),
        }
    except Exception:
        return {
            "valid_json": False,
            "findings": [{
                "code": "AUTH_JSON_CORRUPT",
                "severity": "medium",
                "message": "auth.json 文件损坏或格式异常，还原时将备份并清理",
            }],
            "cleaned": {},
            "changed": True,
            "has_oauth_tokens": False,
        }


def is_suspicious_env(name: str, value: str | None) -> bool:
    if not value or not str(value).strip():
        return False
    t = str(value).strip()
    if name in URL_ENV_VARS:
        return not is_official_openai_url(t)
    if name in SECRET_ENV_VARS:
        return True
    return False


def analyze_shell_profile(content: str) -> tuple[list[dict[str, Any]], str, list[str]]:
    eol = "\r\n" if "\r\n" in content else "\n"
    lines = content.splitlines()
    hits: list[dict[str, Any]] = []
    var_alt = "|".join(CODEX_ENV_VARS)
    posix_re = re.compile(rf"^\s*(?:export\s+)?({var_alt})\s*=\s*(.+)$")
    ps_re = re.compile(rf"^\s*\$env:({var_alt})\s*=\s*(.+)$", re.IGNORECASE)

    for idx, raw in enumerate(lines):
        t = raw.strip()
        if not t or t.startswith("#"):
            continue
        m = posix_re.match(raw) or ps_re.match(raw)
        if not m:
            continue
        name = m.group(1).upper()
        raw_val = m.group(2).strip().rstrip(";").strip("\"'").strip()
        if is_suspicious_env(name, raw_val):
            hits.append({
                "line": idx + 1,
                "var_name": name,
                "display_value": mask_secret(raw_val) if name in SECRET_ENV_VARS else raw_val,
                "raw_line": raw,
            })
    return hits, eol, lines


def neutralize_shell_profile(content: str, tag: str = "codex-clean") -> tuple[bool, str, list[dict[str, Any]]]:
    hits, eol, lines = analyze_shell_profile(content)
    if not hits:
        return False, content, []
    hit_lines = {h["line"] for h in hits}
    updated = [
        f"# [{tag} neutralized] {line}" if (i + 1) in hit_lines else line
        for i, line in enumerate(lines)
    ]
    trailing = eol if content.endswith("\n") else ""
    return True, eol.join(updated) + trailing, hits


def scan_hosts_content(content: str) -> list[dict[str, Any]]:
    findings = []
    for idx, raw in enumerate(content.splitlines()):
        t = raw.strip()
        if not t or t.startswith("#"):
            continue
        parts = t.split("#", 1)[0].strip().split()
        if len(parts) < 2:
            continue
        ip = parts[0]
        hosts = [h.lower() for h in parts[1:]]
        for target in OFFICIAL_HOSTS:
            if target in hosts:
                findings.append({
                    "line": idx + 1,
                    "ip": ip,
                    "host": target,
                    "message": f"hosts 第 {idx + 1} 行将 {target} 指向 {ip}（请手动检查并移除）",
                })
    return findings


def _read_windows_user_env() -> dict[str, str]:
    out: dict[str, str] = {}
    if py_platform.system() != "Windows":
        return out
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_READ) as key:
            for name in CODEX_ENV_VARS:
                try:
                    val, _ = winreg.QueryValueEx(key, name)
                    if isinstance(val, str) and val.strip():
                        out[name] = val.strip()
                except FileNotFoundError:
                    pass
    except Exception:
        pass
    return out


def _broadcast_win_env_change() -> None:
    if py_platform.system() != "Windows":
        return
    try:
        HWND_BROADCAST = 0xFFFF
        WM_SETTINGCHANGE = 0x001A
        SMTO_ABORTIFHUNG = 0x0002
        ctypes.windll.user32.SendMessageTimeoutW(
            HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", SMTO_ABORTIFHUNG, 1000, None
        )
    except Exception:
        pass


def _delete_windows_user_env(name: str) -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
        _broadcast_win_env_change()
        return True
    except Exception:
        return False


def _set_windows_user_env(name: str, val: str) -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, val)
        _broadcast_win_env_change()
        return True
    except Exception:
        return False


def _read_mac_launchctl_env() -> dict[str, str]:
    out: dict[str, str] = {}
    if py_platform.system() != "Darwin":
        return out
    for name in CODEX_ENV_VARS:
        try:
            r = subprocess.run(["launchctl", "getenv", name], capture_output=True, text=True, timeout=3)
            val = (r.stdout or "").strip()
            if val:
                out[name] = val
        except Exception:
            pass
    return out


def check_port_1455() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 1455), timeout=0.3):
            return True
    except OSError:
        return False


def discover_codex_dirs(home_dir: Path, env: dict[str, str]) -> list[Path]:
    raw = []
    if env.get("CODEX_HOME", "").strip():
        raw.append(Path(env["CODEX_HOME"].strip()).expanduser().resolve())
    raw.append((home_dir / ".codex").resolve())
    seen: set[str] = set()
    res: list[Path] = []
    for p in raw:
        key = str(p).lower() if py_platform.system() == "Windows" else str(p)
        if key not in seen:
            seen.add(key)
            res.append(p)
    return res


def discover_shell_profiles(home_dir: Path, sys_name: str, custom: list[Path] | None = None) -> list[Path]:
    if custom is not None:
        return [Path(p).resolve() for p in custom]
    if sys_name == "Windows":
        cands = [
            home_dir / "Documents" / "PowerShell" / "Microsoft.PowerShell_profile.ps1",
            home_dir / "Documents" / "WindowsPowerShell" / "Microsoft.PowerShell_profile.ps1",
            home_dir / ".bashrc",
            home_dir / ".zshrc",
        ]
    else:
        cands = [
            home_dir / ".zshrc",
            home_dir / ".zprofile",
            home_dir / ".bashrc",
            home_dir / ".bash_profile",
            home_dir / ".profile",
        ]
    return [c.resolve() for c in cands]


def default_backup_root(home_dir: Path | None = None) -> Path:
    return (home_dir or Path.home()) / ".codex-clean-backups"


def list_backups(home_dir: Path | None = None, backup_root: Path | None = None) -> list[dict[str, Any]]:
    root = backup_root or default_backup_root(home_dir)
    if not root.exists():
        return []
    out = []
    for item in sorted(root.iterdir(), key=lambda p: p.name, reverse=True):
        mf = item / "manifest.json"
        if item.is_dir() and mf.exists():
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                out.append({
                    "id": item.name,
                    "path": str(item),
                    "created_at": data.get("created_at", ""),
                    "file_count": len(data.get("files", [])),
                    "env_count": len(data.get("os_env", {})),
                })
            except Exception:
                pass
    return out


def scan_codex_environment(
    home_dir: Path | None = None,
    sys_name: str | None = None,
    env: dict[str, str] | None = None,
    hosts_path: Path | None = None,
    custom_shell_profiles: list[Path] | None = None,
    skip_os_env: bool = False,
    skip_port_check: bool = False,
) -> dict[str, Any]:
    home = (home_dir or Path.home()).resolve()
    system = sys_name or py_platform.system()
    env_map = dict(os.environ) if env is None else env
    codex_dirs = discover_codex_dirs(home, env_map)
    issues: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []

    # 1. config.toml & auth.json & legacy files
    toml_hit = False
    auth_hit = False
    legacy_hit = False
    for cdir in codex_dirs:
        toml_path = cdir / "config.toml"
        if toml_path.exists():
            res = analyze_and_clean_toml(toml_path.read_text(encoding="utf-8", errors="replace"))
            for f in res["findings"]:
                toml_hit = True
                issues.append({
                    "category": "config.toml",
                    "file": str(toml_path),
                    "line": f["line"],
                    "severity": f["severity"],
                    "code": f["code"],
                    "message": f["message"],
                    "fixable": True,
                })

        auth_path = cdir / "auth.json"
        if auth_path.exists():
            res = analyze_auth_json(auth_path.read_text(encoding="utf-8", errors="replace"))
            for f in res["findings"]:
                auth_hit = True
                issues.append({
                    "category": "auth.json",
                    "file": str(auth_path),
                    "severity": f["severity"],
                    "code": f["code"],
                    "message": f["message"],
                    "fixable": True,
                })

        for lname in ("config.json", "config.yaml", "config.yml"):
            lp = cdir / lname
            if lp.exists():
                raw = lp.read_text(encoding="utf-8", errors="replace")
                if re.search(r"base_?url|provider|api_?base|deepseek|yizhineng|relay", raw, re.IGNORECASE):
                    legacy_hit = True
                    issues.append({
                        "category": "legacy-config",
                        "file": str(lp),
                        "severity": "medium",
                        "code": "LEGACY_CONFIG_RELAY",
                        "message": f"发现旧版中转配置文件 {lname}",
                        "fixable": True,
                    })

    checks.append({
        "name": "Codex 主配置 (config.toml)",
        "ok": not toml_hit,
        "detail": "发现中转站服务商或自定义地址注入" if toml_hit else "未发现中转服务商劫持",
    })
    checks.append({
        "name": "登录凭据 (auth.json)",
        "ok": not auth_hit,
        "detail": "存在第三方 API Key 覆盖官方 OAuth 登录" if auth_hit else "无第三方 API Key 残留",
    })
    if legacy_hit:
        checks.append({
            "name": "旧版配置文件 (config.json/yaml)",
            "ok": False,
            "detail": "存在旧版中转配置文件，还原时将自动备份移除",
        })

    # 2. Shell profiles
    shell_hit = False
    for sp in discover_shell_profiles(home, system, custom_shell_profiles):
        if not sp.exists():
            continue
        hits, _, _ = analyze_shell_profile(sp.read_text(encoding="utf-8", errors="replace"))
        for h in hits:
            shell_hit = True
            issues.append({
                "category": "shell-profile",
                "file": str(sp),
                "line": h["line"],
                "severity": "high",
                "code": "SHELL_ENV_INJECTION",
                "message": f"{sp.name} 第 {h['line']} 行注入了 {h['var_name']}={h['display_value']}",
                "var_name": h["var_name"],
                "fixable": True,
            })
    checks.append({
        "name": "终端配置 (.zshrc / PowerShell)",
        "ok": not shell_hit,
        "detail": "发现终端环境变量注入，还原时将安全注释" if shell_hit else "无中转环境变量注入",
    })

    # 3. OS persistent env
    os_env_found: dict[str, str] = {}
    if not skip_os_env:
        raw_os_env = _read_windows_user_env() if system == "Windows" else (_read_mac_launchctl_env() if system == "Darwin" else {})
        for k, v in raw_os_env.items():
            if is_suspicious_env(k, v):
                os_env_found[k] = v
                disp = mask_secret(v) if k in SECRET_ENV_VARS else v
                issues.append({
                    "category": "os-env",
                    "var_name": k,
                    "severity": "high",
                    "code": "OS_ENV_INJECTION",
                    "message": f"系统用户环境变量存在 {k}={disp}",
                    "fixable": True,
                })
    checks.append({
        "name": "系统环境变量 (注册表 / launchctl)",
        "ok": len(os_env_found) == 0,
        "detail": f"发现 {len(os_env_found)} 项中转环境变量（{', '.join(os_env_found.keys())}）" if os_env_found else "系统环境变量干净",
    })

    # 4. Hosts (read-only)
    hpath = hosts_path if hosts_path is not None else Path(r"C:\Windows\System32\drivers\etc\hosts" if system == "Windows" else "/etc/hosts")
    hosts_hit = False
    if hpath.exists():
        try:
            for hf in scan_hosts_content(hpath.read_text(encoding="utf-8", errors="replace")):
                hosts_hit = True
                issues.append({
                    "category": "hosts",
                    "file": str(hpath),
                    "line": hf["line"],
                    "severity": "high",
                    "code": "HOSTS_HIJACK",
                    "message": hf["message"],
                    "fixable": False,
                })
        except Exception:
            pass
    checks.append({
        "name": "系统 hosts 域名核查",
        "ok": not hosts_hit,
        "detail": "发现 OpenAI 域名被指向自定义 IP（需手动核查）" if hosts_hit else "无 OpenAI 域名劫持",
    })

    # 5. Port 1455
    port_busy = False if skip_port_check else check_port_1455()
    if port_busy:
        issues.append({
            "category": "port",
            "severity": "medium",
            "code": "PORT_1455_OCCUPIED",
            "message": "127.0.0.1:1455 端口被占用，可能导致官方登录回调失败",
            "fixable": False,
        })
    checks.append({
        "name": "官方登录回调端口 (1455)",
        "ok": not port_busy,
        "detail": "1455 端口被其他程序占用" if port_busy else "端口空闲，可正常完成 OAuth 登录",
    })

    return {
        "system": system,
        "codex_dirs": [str(d) for d in codex_dirs],
        "os_env_found": os_env_found,
        "checks": checks,
        "issues": issues,
        "fixable_count": sum(1 for i in issues if i.get("fixable")),
        "clean": len(issues) == 0,
    }


def apply_codex_reset(
    home_dir: Path | None = None,
    sys_name: str | None = None,
    env: dict[str, str] | None = None,
    backup_root: Path | None = None,
    full: bool = False,
    hosts_path: Path | None = None,
    custom_shell_profiles: list[Path] | None = None,
    skip_os_env: bool = False,
) -> dict[str, Any]:
    home = (home_dir or Path.home()).resolve()
    system = sys_name or py_platform.system()
    broot = backup_root or default_backup_root(home)
    scan = scan_codex_environment(
        home_dir=home,
        sys_name=system,
        env=env,
        hosts_path=hosts_path,
        custom_shell_profiles=custom_shell_profiles,
        skip_os_env=skip_os_env,
        skip_port_check=True,
    )

    if scan["fixable_count"] == 0 and not full:
        return {
            "changed": False,
            "backup_dir": None,
            "actions": [],
            "remaining_warnings": [i for i in scan["issues"] if not i.get("fixable")],
            "scan": scan,
        }

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bdir = broot / ts
    bdir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "version": 1,
        "created_at": datetime.datetime.now().isoformat(),
        "system": system,
        "full": full,
        "files": [],
        "os_env": {},
    }
    actions: list[str] = []
    idx = 0

    def backup_file(p: Path) -> None:
        nonlocal idx
        idx += 1
        safe = f"{idx:02d}_{p.name}"
        existed = p.exists()
        if existed:
            shutil.copy2(p, bdir / safe)
        manifest["files"].append({"original_path": str(p), "backup_file": safe if existed else None, "existed": existed})

    for d_str in scan["codex_dirs"]:
        cdir = Path(d_str)
        toml_path = cdir / "config.toml"
        if toml_path.exists():
            raw = toml_path.read_text(encoding="utf-8", errors="replace")
            res = analyze_and_clean_toml(raw)
            if full or res["changed"]:
                backup_file(toml_path)
                if full:
                    toml_path.write_text("", encoding="utf-8")
                    actions.append(f"已彻底恢复出厂空白 {toml_path.name}（原文件已完整备份）")
                else:
                    toml_path.write_text(res["cleaned"], encoding="utf-8")
                    kept = f"，已保留 {', '.join(res['preserved_sections'])}" if res["preserved_sections"] else ""
                    actions.append(f"已清理 {toml_path.name} 中 {res['removed_lines']} 行中转配置{kept}")

        auth_path = cdir / "auth.json"
        if auth_path.exists():
            raw = auth_path.read_text(encoding="utf-8", errors="replace")
            res = analyze_auth_json(raw)
            if full or res["changed"]:
                backup_file(auth_path)
                if full or not res["valid_json"] or not res["has_oauth_tokens"]:
                    auth_path.unlink(missing_ok=True)
                    actions.append("已清除旧 auth.json（重启客户端后用官方 ChatGPT 账号登录即可）")
                else:
                    auth_path.write_text(json.dumps(res["cleaned"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    actions.append("已移除 auth.json 中的第三方 API Key，保留官方 OAuth 块")

        for lname in ("config.json", "config.yaml", "config.yml"):
            lp = cdir / lname
            if lp.exists():
                raw = lp.read_text(encoding="utf-8", errors="replace")
                if full or re.search(r"base_?url|provider|api_?base|deepseek|yizhineng|relay", raw, re.IGNORECASE):
                    backup_file(lp)
                    lp.unlink(missing_ok=True)
                    actions.append(f"已备份并移除旧版中转配置文件 {lname}")

    for sp in discover_shell_profiles(home, system, custom_shell_profiles):
        if not sp.exists():
            continue
        raw = sp.read_text(encoding="utf-8", errors="replace")
        changed, updated, hits = neutralize_shell_profile(raw, f"codex-clean {ts}")
        if changed:
            backup_file(sp)
            sp.write_text(updated, encoding="utf-8")
            vnames = ", ".join(sorted({h["var_name"] for h in hits}))
            actions.append(f"已在 {sp.name} 中安全注释 {len(hits)} 行中转环境变量 ({vnames})")

    if not skip_os_env and scan["os_env_found"]:
        for k, v in scan["os_env_found"].items():
            manifest["os_env"][k] = v
            ok = False
            if system == "Windows":
                ok = _delete_windows_user_env(k)
            elif system == "Darwin":
                try:
                    subprocess.run(["launchctl", "unsetenv", k], check=False, timeout=3)
                    ok = True
                except Exception:
                    ok = False
            actions.append(f"已清除系统环境变量 {k}" if ok else f"清除系统环境变量 {k} 失败，请手动检查")

    (bdir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "changed": len(actions) > 0,
        "backup_id": ts,
        "backup_dir": str(bdir),
        "actions": actions,
        "remaining_warnings": [i for i in scan["issues"] if not i.get("fixable")],
        "scan": scan,
    }


def undo_codex_reset(
    home_dir: Path | None = None,
    sys_name: str | None = None,
    backup_root: Path | None = None,
    backup_id: str | None = None,
    skip_os_env: bool = False,
) -> dict[str, Any]:
    home = (home_dir or Path.home()).resolve()
    system = sys_name or py_platform.system()
    broot = backup_root or default_backup_root(home)
    backups = list_backups(home, broot)
    if not backups:
        return {"restored": False, "reason": "未找到任何备份记录（尚未执行过一键还原）", "actions": []}

    target = next((b for b in backups if b["id"] == backup_id), backups[0]) if backup_id else backups[0]
    tdir = Path(target["path"])
    manifest = json.loads((tdir / "manifest.json").read_text(encoding="utf-8"))
    actions: list[str] = []

    for entry in manifest.get("files", []):
        orig = Path(entry["original_path"])
        if entry.get("existed") and entry.get("backup_file"):
            orig.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tdir / entry["backup_file"], orig)
            actions.append(f"已恢复原文件 {orig.name}")
        elif not entry.get("existed") and orig.exists():
            orig.unlink(missing_ok=True)
            actions.append(f"已删除新建文件 {orig.name}")

    if not skip_os_env:
        for k, v in (manifest.get("os_env") or {}).items():
            if system == "Windows":
                if _set_windows_user_env(k, v):
                    actions.append(f"已恢复系统环境变量 {k}")
            elif system == "Darwin":
                subprocess.run(["launchctl", "setenv", k, v], check=False, timeout=3)
                actions.append(f"已恢复 macOS 环境变量 {k}")

    return {"restored": True, "backup_id": target["id"], "backup_dir": str(tdir), "actions": actions}
