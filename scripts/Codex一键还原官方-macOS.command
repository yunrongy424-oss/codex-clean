#!/usr/bin/env bash
set -euo pipefail

echo "============================================================"
echo "  codex-clean — macOS 一键清理中转站注入，还原 OpenAI Codex 官方版"
echo "============================================================"
echo ""

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CLI_JS="$SCRIPT_DIR/../bin/codex-clean.mjs"

if command -v node >/dev/null 2>&1 && [ -f "$CLI_JS" ]; then
  node "$CLI_JS" --reset
  echo ""
  read -r -p "按回车键关闭窗口..."
  exit 0
fi

# Zero-Node fallback using macOS built-in bash + python3
TS="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="$HOME/.codex-clean-backups/mac-$TS"
mkdir -p "$BACKUP_DIR"

if [ -d "$HOME/.codex" ]; then
  cp -a "$HOME/.codex/." "$BACKUP_DIR/" 2>/dev/null || true
fi

if [ -f "$HOME/.codex/config.toml" ]; then
  python3 - "$HOME/.codex/config.toml" <<'PY'
import re, sys, pathlib
p = pathlib.Path(sys.argv[1])
lines = p.read_text(encoding='utf-8').splitlines()
out = []
skip = False
for line in lines:
    m = re.match(r'^\s*\[{1,2}\s*([^\]]+?)\s*\]{1,2}\s*(?:#.*)?$', line)
    if m:
        sec = m.group(1).strip()
        if re.match(r'^model_providers(?:\.|$)', sec, re.I):
            skip = True
            continue
        skip = False
        out.append(line)
        continue
    if skip:
        continue
    if re.match(r'^\s*(?:model_provider|base_url|openai_base_url|api_base|chatgpt_base_url|wire_api|openai_api_key|api_key)\s*=', line):
        continue
    if re.match(r'''^\s*model\s*=\s*["'](?:deepseek|claude|qwen|glm|kimi|moonshot|gemini|minimax|doubao)''', line, re.I):
        continue
    out.append(line)
cleaned = '\n'.join(out).strip()
p.write_text((cleaned + '\n') if cleaned else '', encoding='utf-8')
PY
  echo "✓ 已清理 ~/.codex/config.toml 中的中转站配置（保留 MCP 与项目信任设置）"
fi

if [ -f "$HOME/.codex/auth.json" ]; then
  rm -f "$HOME/.codex/auth.json"
  echo "✓ 已移除旧 ~/.codex/auth.json（重启后重新官方登录即可）"
fi

for VAR in OPENAI_BASE_URL OPENAI_API_BASE CODEX_BASE_URL OPENAI_API_KEY CODEX_API_KEY; do
  launchctl unsetenv "$VAR" 2>/dev/null || true
done
echo "✓ 已清理 macOS GUI launchctl 环境变量残留"

for RC in "$HOME/.zshrc" "$HOME/.zprofile" "$HOME/.bashrc" "$HOME/.bash_profile"; do
  if [ -f "$RC" ] && grep -Eq '^\s*(export\s+)?(OPENAI_BASE_URL|OPENAI_API_BASE|CODEX_BASE_URL|OPENAI_API_KEY|CODEX_API_KEY)=' "$RC"; then
    cp "$RC" "$BACKUP_DIR/$(basename "$RC").bak"
    sed -i.codexclean -E "s/^([[:space:]]*(export[[:space:]]+)?(OPENAI_BASE_URL|OPENAI_API_BASE|CODEX_BASE_URL|OPENAI_API_KEY|CODEX_API_KEY)=)/# [codex-clean $TS] \1/" "$RC"
    rm -f "$RC.codexclean"
    echo "✓ 已在 $RC 中注释掉中转环境变量"
  fi
done

echo ""
echo "✓ 还原完成！完整备份已保存在: $BACKUP_DIR"
echo "接下来请按 Cmd+Q 彻底退出 Codex 桌面端 / VS Code 并重新打开，点「Sign in with ChatGPT」登录官号。"
echo "排查指南: https://aiytw.com/guide/codex-baocuo-403-denglu-shibai-jiejue"
echo ""
read -r -p "按回车键关闭窗口..."
