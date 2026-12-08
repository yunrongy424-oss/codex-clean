#Requires -Version 5.1
<#
.SYNOPSIS
  codex-clean (Windows 零依赖一键还原官方 OpenAI Codex 脚本)
.DESCRIPTION
  自动备份 ~/.codex 与被中转站注入的 Windows 用户环境变量，还原官方 Codex 默认配置。
  100% 本地离线运行，绝不上传任何密钥。
#>
param(
  [switch]$ScanOnly,
  [switch]$Full
)

$ErrorActionPreference = 'Stop'
$codexDir = Join-Path $env:USERPROFILE '.codex'
$backupRoot = Join-Path $env:USERPROFILE '.codex-clean-backups'
$vars = @('OPENAI_BASE_URL', 'OPENAI_API_BASE', 'CODEX_BASE_URL', 'OPENAI_API_KEY', 'CODEX_API_KEY')

Write-Host "`n=== codex-clean (Windows 一键还原 OpenAI Codex 官方配置) ===" -ForegroundColor Cyan
Write-Host "检查目录: $codexDir`n" -ForegroundColor DarkGray

$foundEnv = @{}
foreach ($v in $vars) {
  $val = [Environment]::GetEnvironmentVariable($v, 'User')
  if ($val -and $val.Trim()) {
    $isUrl = $v -like '*URL*' -or $v -like '*BASE*'
    if (-not $isUrl -or ($val -notmatch '^https://(api\.openai\.com|chatgpt\.com|chat\.openai\.com)(/|$)')) {
      $foundEnv[$v] = $val
      $disp = if ($v -like '*KEY*') { '****' } else { $val }
      Write-Host "  [发现环境变量注入] $v = $disp" -ForegroundColor Red
    }
  }
}

$tomlPath = Join-Path $codexDir 'config.toml'
$authPath = Join-Path $codexDir 'auth.json'
$hasToml = Test-Path $tomlPath
$hasAuth = Test-Path $authPath

if ($hasToml) {
  $rawToml = Get-Content -Raw -Encoding UTF8 $tomlPath
  if ($rawToml -match '(?im)^\s*(model_provider\s*=|\[model_providers\b|base_url\s*=|openai_base_url\s*=)') {
    Write-Host "  [发现 config.toml 中转配置] $tomlPath" -ForegroundColor Red
  }
}
if ($hasAuth) {
  $rawAuth = Get-Content -Raw -Encoding UTF8 $authPath
  if ($rawAuth -match '"OPENAI_API_KEY"\s*:\s*"[^"]+"') {
    Write-Host "  [发现 auth.json 第三方 API Key] $authPath" -ForegroundColor Red
  }
}

if ($ScanOnly) {
  Write-Host "`n（当前为只读扫描模式；去掉 -ScanOnly 即可自动备份并还原）" -ForegroundColor Yellow
  exit 0
}

$ts = Get-Date -Format 'yyyyMMdd-HHmmss'
$backupDir = Join-Path $backupRoot "win-$ts"
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

if (Test-Path $codexDir) {
  Copy-Item -Path (Join-Path $codexDir '*') -Destination $backupDir -Recurse -Force -ErrorAction SilentlyContinue
}
if ($foundEnv.Count -gt 0) {
  $foundEnv | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $backupDir 'env-backup.json')
}

# Prefer Node CLI if available for surgical TOML preservation, else clean cleanly in PowerShell
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
$cliScript = Join-Path (Split-Path -Parent $PSScriptRoot) 'bin\codex-clean.mjs'
if ($nodeCmd -and (Test-Path $cliScript)) {
  $flag = if ($Full) { '--full' } else { '--reset' }
  & $nodeCmd.Source $cliScript $flag
  exit $LASTEXITCODE
}

if ($hasToml) {
  if ($Full) {
    Set-Content -Encoding UTF8 -Path $tomlPath -Value ''
  } else {
    $lines = Get-Content -Encoding UTF8 $tomlPath
    $out = New-Object System.Collections.Generic.List[string]
    $skip = $false
    foreach ($line in $lines) {
      if ($line -match '^\s*\[{1,2}\s*([^\]]+?)\s*\]{1,2}\s*(#.*)?$') {
        $sec = $Matches[1].Trim()
        if ($sec -match '^model_providers(\.|$)') { $skip = $true; continue }
        $skip = $false
        $out.Add($line)
        continue
      }
      if ($skip) { continue }
      if ($line -match '^\s*(model_provider|base_url|openai_base_url|api_base|chatgpt_base_url|wire_api|openai_api_key|api_key)\s*=') { continue }
      if ($line -match '^\s*model\s*=\s*["''](deepseek|claude|qwen|glm|kimi|moonshot|gemini|minimax|doubao)') { continue }
      $out.Add($line)
    }
    Set-Content -Encoding UTF8 -Path $tomlPath -Value ($out -join "`r`n")
  }
  Write-Host "  [OK] 已清理 $tomlPath" -ForegroundColor Green
}

if ($hasAuth) {
  Remove-Item -Force $authPath
  Write-Host "  [OK] 已移除旧 $authPath（重启后重新官方登录）" -ForegroundColor Green
}

foreach ($k in $foundEnv.Keys) {
  [Environment]::SetEnvironmentVariable($k, $null, 'User')
  Write-Host "  [OK] 已清除 Windows 用户环境变量 $k" -ForegroundColor Green
}

Write-Host "`n✓ 还原完成！完整备份已保存在: $backupDir" -ForegroundColor Green
Write-Host "接下来请完全关闭并重启 Codex 客户端 / VS Code，重新点击「Sign in with ChatGPT」登录官方账号。" -ForegroundColor White
Write-Host "排障参考: https://aiytw.com/guide/codex-baocuo-403-denglu-shibai-jiejue`n" -ForegroundColor DarkGray
