import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';
import { execFileSync } from 'node:child_process';
import { analyzeAndCleanCodexToml, isOfficialOpenAiUrl, maskSecret } from './toml-cleaner.mjs';

export const CODEX_ENV_VARS = [
  'OPENAI_BASE_URL',
  'OPENAI_API_BASE',
  'CODEX_BASE_URL',
  'OPENAI_API_KEY',
  'CODEX_API_KEY',
];

const URL_ENV_VARS = new Set(['OPENAI_BASE_URL', 'OPENAI_API_BASE', 'CODEX_BASE_URL']);
const SECRET_ENV_VARS = new Set(['OPENAI_API_KEY', 'CODEX_API_KEY']);

const OPENAI_HOSTS = ['api.openai.com', 'chatgpt.com', 'chat.openai.com', 'auth.openai.com'];

function defaultBackupRoot(homeDir) {
  return path.join(homeDir, '.codex-clean-backups');
}

function uniquePaths(paths) {
  const seen = new Set();
  const result = [];
  for (const p of paths) {
    if (!p) continue;
    const norm = path.resolve(p);
    const key = process.platform === 'win32' ? norm.toLowerCase() : norm;
    if (!seen.has(key)) {
      seen.add(key);
      result.push(norm);
    }
  }
  return result;
}

export function discoverCodexDirs({ homeDir = os.homedir(), env = process.env, extraCodexDirs = [] } = {}) {
  const list = [
    env.CODEX_HOME ? env.CODEX_HOME.trim() : null,
    path.join(homeDir, '.codex'),
    ...extraCodexDirs,
  ];
  return uniquePaths(list);
}

export function discoverShellProfiles({ homeDir = os.homedir(), platform = process.platform, customShellProfiles = null } = {}) {
  if (Array.isArray(customShellProfiles)) return uniquePaths(customShellProfiles);
  if (platform === 'win32') {
    return uniquePaths([
      path.join(homeDir, 'Documents', 'PowerShell', 'Microsoft.PowerShell_profile.ps1'),
      path.join(homeDir, 'Documents', 'WindowsPowerShell', 'Microsoft.PowerShell_profile.ps1'),
      path.join(homeDir, '.bashrc'),
      path.join(homeDir, '.bash_profile'),
      path.join(homeDir, '.zshrc'),
    ]);
  }
  return uniquePaths([
    path.join(homeDir, '.zshrc'),
    path.join(homeDir, '.zprofile'),
    path.join(homeDir, '.bashrc'),
    path.join(homeDir, '.bash_profile'),
    path.join(homeDir, '.profile'),
  ]);
}

function defaultHostsPath(platform = process.platform) {
  return platform === 'win32'
    ? 'C:\\Windows\\System32\\drivers\\etc\\hosts'
    : '/etc/hosts';
}

function isSuspiciousEnvValue(name, value) {
  if (!value || !String(value).trim()) return false;
  const trimmed = String(value).trim();
  if (URL_ENV_VARS.has(name)) {
    return !isOfficialOpenAiUrl(trimmed);
  }
  if (SECRET_ENV_VARS.has(name)) {
    // Any persistent OPENAI_API_KEY / CODEX_API_KEY overrides Codex ChatGPT OAuth login!
    return true;
  }
  return false;
}

export function analyzeShellProfileContent(content) {
  const eol = content.includes('\r\n') ? '\r\n' : '\n';
  const lines = content.split(/\r?\n/);
  const hits = [];

  // Match bash/zsh `export VAR=...`, `VAR=...`, PowerShell `$env:VAR = ...`, cmd `set VAR=...`
  const varAlt = CODEX_ENV_VARS.join('|');
  const posixRe = new RegExp(`^\\s*(?:export\\s+)?(${varAlt})\\s*=\\s*(.+)$`);
  const psRe = new RegExp(`^\\s*\\$env:(${varAlt})\\s*=\\s*(.+)$`, 'i');

  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const trimmed = raw.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const match = posixRe.exec(raw) || psRe.exec(raw);
    if (!match) continue;
    const name = match[1].toUpperCase();
    const rawVal = match[2].trim().replace(/;$/, '').replace(/^["']|["']$/g, '').trim();
    if (isSuspiciousEnvValue(name, rawVal)) {
      hits.push({
        line: i + 1,
        varName: name,
        displayValue: SECRET_ENV_VARS.has(name) ? maskSecret(rawVal) : rawVal,
        rawLine: raw,
      });
    }
  }

  return { hits, eol, lines };
}

export function neutralizeShellProfileContent(content, tag = 'codex-clean') {
  const { hits, eol, lines } = analyzeShellProfileContent(content);
  if (hits.length === 0) return { changed: false, updated: content, hits: [] };
  const hitLines = new Set(hits.map(h => h.line));
  const nextLines = lines.map((line, idx) =>
    hitLines.has(idx + 1) ? `# [${tag} neutralized] ${line}` : line,
  );
  return { changed: true, updated: nextLines.join(eol), hits };
}

export function analyzeAuthJsonContent(content) {
  try {
    const parsed = JSON.parse(content);
    const findings = [];
    const cleaned = { ...parsed };
    let changed = false;

    if (typeof parsed.OPENAI_API_KEY === 'string' && parsed.OPENAI_API_KEY.trim()) {
      findings.push({
        code: 'AUTH_JSON_API_KEY',
        severity: 'high',
        message: `auth.json 中存在 API Key (${maskSecret(parsed.OPENAI_API_KEY)})，会覆盖 ChatGPT 官方 OAuth 登录态`,
      });
      delete cleaned.OPENAI_API_KEY;
      changed = true;
    }

    // Detect non-official custom token / relay fields often injected by switchers
    for (const key of Object.keys(parsed)) {
      if (/^(?:base_url|openai_base_url|provider|relay|api_base)$/i.test(key)) {
        findings.push({
          code: 'AUTH_JSON_RELAY_FIELD',
          severity: 'high',
          message: `auth.json 中存在第三方中转字段 "${key}"`,
        });
        delete cleaned[key];
        changed = true;
      }
    }

    return { validJson: true, findings, cleaned, changed, hasOAuthTokens: Boolean(cleaned.tokens) };
  } catch {
    return {
      validJson: false,
      findings: [
        {
          code: 'AUTH_JSON_CORRUPT',
          severity: 'medium',
          message: 'auth.json JSON 格式异常，建议还原后重新官方登录',
        },
      ],
      cleaned: {},
      changed: true,
      hasOAuthTokens: false,
    };
  }
}

export function scanHostsContent(content) {
  const findings = [];
  const lines = content.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const trimmed = lines[i].trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const noComment = trimmed.split('#')[0].trim();
    const parts = noComment.split(/\s+/);
    if (parts.length < 2) continue;
    const ip = parts[0];
    const hosts = parts.slice(1).map(h => h.toLowerCase());
    for (const target of OPENAI_HOSTS) {
      if (hosts.includes(target)) {
        findings.push({
          line: i + 1,
          ip,
          host: target,
          message: `hosts 第 ${i + 1} 行将 ${target} 指向 ${ip}（请手动检查并移除劫持记录）`,
        });
      }
    }
  }
  return findings;
}

function readWindowsUserEnv(execFn = execFileSync) {
  const result = {};
  try {
    const out = execFn('reg', ['query', 'HKCU\\Environment'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
    for (const line of out.split(/\r?\n/)) {
      const m = /^\s+([A-Za-z0-9_]+)\s+REG_(?:SZ|EXPAND_SZ)\s+(.*)$/.exec(line);
      if (!m) continue;
      const key = m[1].toUpperCase();
      if (CODEX_ENV_VARS.includes(key)) {
        result[key] = m[2].trim();
      }
    }
  } catch {
    // Registry key missing or inaccessible
  }
  return result;
}

function readMacLaunchctlEnv(execFn = execFileSync) {
  const result = {};
  for (const name of CODEX_ENV_VARS) {
    try {
      const out = execFn('launchctl', ['getenv', name], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
      if (out) result[name] = out;
    } catch {
      // Ignore
    }
  }
  return result;
}

export function checkPort1455() {
  return new Promise(resolve => {
    const socket = net.createConnection({ host: '127.0.0.1', port: 1455 });
    const done = occupied => {
      socket.removeAllListeners();
      socket.destroy();
      resolve(occupied);
    };
    socket.setTimeout(350);
    socket.once('connect', () => done(true));
    socket.once('timeout', () => done(false));
    socket.once('error', () => done(false));
  });
}

/**
 * Full read-only scan of Codex config, auth, env vars, shell profiles, hosts & port 1455.
 */
export async function scanCodexEnvironment(options = {}) {
  const {
    homeDir = os.homedir(),
    platform = process.platform,
    env = process.env,
    hostsPath = defaultHostsPath(platform),
    extraCodexDirs = [],
    customShellProfiles = null,
    skipOsEnv = false,
    skipPortCheck = false,
    execFn = execFileSync,
  } = options;

  const codexDirs = discoverCodexDirs({ homeDir, env, extraCodexDirs });
  const issues = [];
  const inspectedFiles = [];

  for (const dir of codexDirs) {
    // 1. config.toml
    const tomlPath = path.join(dir, 'config.toml');
    if (fs.existsSync(tomlPath)) {
      const raw = fs.readFileSync(tomlPath, 'utf8');
      const analysis = analyzeAndCleanCodexToml(raw);
      inspectedFiles.push({ path: tomlPath, kind: 'config.toml', findings: analysis.findings.length });
      for (const f of analysis.findings) {
        issues.push({
          category: 'config.toml',
          file: tomlPath,
          line: f.line,
          severity: f.severity,
          code: f.code,
          message: f.message,
          snippet: f.snippet,
          fixable: true,
        });
      }
    }

    // 2. auth.json
    const authPath = path.join(dir, 'auth.json');
    if (fs.existsSync(authPath)) {
      const raw = fs.readFileSync(authPath, 'utf8');
      const analysis = analyzeAuthJsonContent(raw);
      inspectedFiles.push({ path: authPath, kind: 'auth.json', findings: analysis.findings.length });
      for (const f of analysis.findings) {
        issues.push({
          category: 'auth.json',
          file: authPath,
          severity: f.severity,
          code: f.code,
          message: f.message,
          fixable: true,
        });
      }
    }

    // 3. Legacy config.json / config.yaml / config.yml
    for (const legacyName of ['config.json', 'config.yaml', 'config.yml']) {
      const legacyPath = path.join(dir, legacyName);
      if (!fs.existsSync(legacyPath)) continue;
      const raw = fs.readFileSync(legacyPath, 'utf8');
      inspectedFiles.push({ path: legacyPath, kind: legacyName, findings: 0 });
      if (/base_?url|provider|api_?base|deepseek|yizhineng|relay/i.test(raw)) {
        issues.push({
          category: 'legacy-config',
          file: legacyPath,
          severity: 'medium',
          code: 'LEGACY_CONFIG_RELAY',
          message: `发现旧版配置文件 ${legacyName} 含自定义接口/服务商字段，还原时将备份并移走`,
          fixable: true,
        });
      }
    }
  }

  // 4. Shell profiles
  const profiles = discoverShellProfiles({ homeDir, platform, customShellProfiles });
  for (const profilePath of profiles) {
    if (!fs.existsSync(profilePath)) continue;
    const raw = fs.readFileSync(profilePath, 'utf8');
    const { hits } = analyzeShellProfileContent(raw);
    inspectedFiles.push({ path: profilePath, kind: 'shell-profile', findings: hits.length });
    for (const h of hits) {
      issues.push({
        category: 'shell-profile',
        file: profilePath,
        line: h.line,
        severity: 'high',
        code: 'SHELL_ENV_INJECTION',
        message: `${path.basename(profilePath)} 第 ${h.line} 行注入了 ${h.varName}=${h.displayValue}`,
        varName: h.varName,
        fixable: true,
      });
    }
  }

  // 5. Current process env
  for (const name of CODEX_ENV_VARS) {
    const val = env[name];
    if (isSuspiciousEnvValue(name, val)) {
      issues.push({
        category: 'process-env',
        varName: name,
        severity: 'high',
        code: 'PROCESS_ENV_INJECTION',
        message: `当前终端环境变量存在 ${name}=${SECRET_ENV_VARS.has(name) ? maskSecret(val) : val}`,
        fixable: false,
      });
    }
  }

  // 6. OS persistent env (Windows HKCU\Environment / macOS launchctl)
  const osEnvFound = {};
  if (!skipOsEnv) {
    const persistent =
      platform === 'win32'
        ? readWindowsUserEnv(execFn)
        : platform === 'darwin'
          ? readMacLaunchctlEnv(execFn)
          : {};
    for (const [name, val] of Object.entries(persistent)) {
      if (isSuspiciousEnvValue(name, val)) {
        osEnvFound[name] = val;
        issues.push({
          category: 'os-env',
          varName: name,
          severity: 'high',
          code: 'OS_ENV_INJECTION',
          message: `${platform === 'win32' ? 'Windows 用户环境变量' : 'macOS GUI launchctl 环境变量'} 存在 ${name}=${SECRET_ENV_VARS.has(name) ? maskSecret(val) : val}`,
          fixable: true,
        });
      }
    }
  }

  // 7. System hosts file (read-only)
  if (hostsPath && fs.existsSync(hostsPath)) {
    try {
      const hostsRaw = fs.readFileSync(hostsPath, 'utf8');
      const hostFindings = scanHostsContent(hostsRaw);
      for (const hf of hostFindings) {
        issues.push({
          category: 'hosts',
          file: hostsPath,
          line: hf.line,
          severity: 'high',
          code: 'HOSTS_HIJACK',
          message: hf.message,
          fixable: false,
        });
      }
    } catch {
      // Unreadable hosts file
    }
  }

  // 8. Port 1455 check (Codex OAuth callback)
  const port1455Occupied = skipPortCheck ? false : await checkPort1455();
  if (port1455Occupied) {
    issues.push({
      category: 'port',
      severity: 'medium',
      code: 'PORT_1455_OCCUPIED',
      message: '本地 127.0.0.1:1455 端口被占用，可能导致官方 ChatGPT 登录回调失败',
      fixable: false,
    });
  }

  return {
    platform,
    codexDirs,
    inspectedFiles,
    osEnvFound,
    port1455Occupied,
    issues,
    clean: issues.length === 0,
  };
}

function makeTimestamp() {
  const now = new Date();
  const pad = n => String(n).padStart(2, '0');
  return (
    `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-` +
    `${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`
  );
}

/**
 * Backup and surgically restore OpenAI Codex to clean official state.
 */
export async function applyCodexReset(options = {}) {
  const {
    homeDir = os.homedir(),
    platform = process.platform,
    env = process.env,
    backupRoot = defaultBackupRoot(homeDir),
    full = false,
    hostsPath = defaultHostsPath(platform),
    extraCodexDirs = [],
    customShellProfiles = null,
    skipOsEnv = false,
    skipPortCheck = true,
    execFn = execFileSync,
  } = options;

  const scan = await scanCodexEnvironment({
    homeDir,
    platform,
    env,
    hostsPath,
    extraCodexDirs,
    customShellProfiles,
    skipOsEnv,
    skipPortCheck,
    execFn,
  });

  const fixableIssues = scan.issues.filter(i => i.fixable);
  if (fixableIssues.length === 0 && !full) {
    return {
      changed: false,
      backupDir: null,
      actions: [],
      remainingWarnings: scan.issues.filter(i => !i.fixable),
      scan,
    };
  }

  const timestamp = makeTimestamp();
  const backupDir = path.join(backupRoot, timestamp);
  fs.mkdirSync(backupDir, { recursive: true });

  const manifest = {
    version: 1,
    createdAt: new Date().toISOString(),
    platform,
    full,
    files: [],
    osEnv: {},
  };
  const actions = [];

  const backupFile = (filePath, index) => {
    const safeName = `${String(index).padStart(2, '0')}_${path.basename(filePath)}`;
    const dest = path.join(backupDir, safeName);
    const existed = fs.existsSync(filePath);
    if (existed) {
      fs.copyFileSync(filePath, dest);
    }
    manifest.files.push({ originalPath: filePath, backupFile: existed ? safeName : null, existed });
  };

  let fileCounter = 0;

  // 1. Clean Codex config directories
  for (const dir of scan.codexDirs) {
    const tomlPath = path.join(dir, 'config.toml');
    if (fs.existsSync(tomlPath)) {
      const raw = fs.readFileSync(tomlPath, 'utf8');
      const analysis = analyzeAndCleanCodexToml(raw);
      if (full || analysis.changed) {
        backupFile(tomlPath, ++fileCounter);
        if (full) {
          fs.writeFileSync(tomlPath, '', 'utf8');
          actions.push(`已彻底清空 ${tomlPath} 为官方初始状态（原文件已备份）`);
        } else {
          fs.writeFileSync(tomlPath, analysis.cleaned, 'utf8');
          const kept = analysis.preservedSections.length
            ? `，保留了 ${analysis.preservedSections.join(', ')}`
            : '';
          actions.push(`已清理 ${tomlPath} 中 ${analysis.removedLines} 行中转配置${kept}`);
        }
      }
    }

    const authPath = path.join(dir, 'auth.json');
    if (fs.existsSync(authPath)) {
      const raw = fs.readFileSync(authPath, 'utf8');
      const analysis = analyzeAuthJsonContent(raw);
      if (full || analysis.changed) {
        backupFile(authPath, ++fileCounter);
        if (full || !analysis.validJson || !analysis.hasOAuthTokens) {
          fs.unlinkSync(authPath);
          actions.push(`已移除 ${authPath}（重启 Codex 后用官方 ChatGPT 账号重新登录即可）`);
        } else {
          fs.writeFileSync(authPath, `${JSON.stringify(analysis.cleaned, null, 2)}\n`, 'utf8');
          actions.push(`已移除 ${authPath} 中的第三方 API Key，保留原有官方 OAuth 登录块`);
        }
      }
    }

    for (const legacyName of ['config.json', 'config.yaml', 'config.yml']) {
      const legacyPath = path.join(dir, legacyName);
      if (!fs.existsSync(legacyPath)) continue;
      const raw = fs.readFileSync(legacyPath, 'utf8');
      if (full || /base_?url|provider|api_?base|deepseek|yizhineng|relay/i.test(raw)) {
        backupFile(legacyPath, ++fileCounter);
        fs.unlinkSync(legacyPath);
        actions.push(`已备份并移除旧版中转配置 ${legacyPath}`);
      }
    }
  }

  // 2. Neutralize shell profiles
  const profiles = discoverShellProfiles({ homeDir, platform, customShellProfiles });
  for (const profilePath of profiles) {
    if (!fs.existsSync(profilePath)) continue;
    const raw = fs.readFileSync(profilePath, 'utf8');
    const res = neutralizeShellProfileContent(raw, `codex-clean ${timestamp}`);
    if (res.changed) {
      backupFile(profilePath, ++fileCounter);
      fs.writeFileSync(profilePath, res.updated, 'utf8');
      const vars = [...new Set(res.hits.map(h => h.varName))].join(', ');
      actions.push(`已在 ${profilePath} 中注释掉 ${res.hits.length} 行中转环境变量 (${vars})`);
    }
  }

  // 3. Clean OS persistent env (Windows HKCU\Environment / macOS launchctl)
  if (!skipOsEnv && Object.keys(scan.osEnvFound).length > 0) {
    for (const [name, val] of Object.entries(scan.osEnvFound)) {
      manifest.osEnv[name] = val;
      try {
        if (platform === 'win32') {
          execFn('reg', ['delete', 'HKCU\\Environment', '/v', name, '/f'], { stdio: 'ignore' });
          actions.push(`已清除 Windows 用户环境变量 ${name}`);
        } else if (platform === 'darwin') {
          execFn('launchctl', ['unsetenv', name], { stdio: 'ignore' });
          actions.push(`已清除 macOS GUI 环境变量 ${name}`);
        }
      } catch {
        actions.push(`尝试清除系统环境变量 ${name} 失败，请手动在系统环境变量中移除`);
      }
    }
  }

  fs.writeFileSync(path.join(backupDir, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`, 'utf8');

  return {
    changed: actions.length > 0,
    backupId: timestamp,
    backupDir,
    actions,
    remainingWarnings: scan.issues.filter(i => !i.fixable),
    scan,
  };
}

/**
 * Restore all backed-up files and OS env vars from the latest (or specified) backup.
 */
export function undoCodexReset(options = {}) {
  const {
    homeDir = os.homedir(),
    platform = process.platform,
    backupRoot = defaultBackupRoot(homeDir),
    backupId = null,
    skipOsEnv = false,
    execFn = execFileSync,
  } = options;

  if (!fs.existsSync(backupRoot)) {
    return { restored: false, reason: '未找到任何备份记录（尚未执行过还原）', actions: [] };
  }

  const dirs = fs
    .readdirSync(backupRoot, { withFileTypes: true })
    .filter(d => d.isDirectory() && fs.existsSync(path.join(backupRoot, d.name, 'manifest.json')))
    .map(d => d.name)
    .sort()
    .reverse();

  if (dirs.length === 0) {
    return { restored: false, reason: '备份目录为空，未找到可恢复的 manifest.json', actions: [] };
  }

  const targetId = backupId || dirs[0];
  const targetDir = path.join(backupRoot, targetId);
  const manifestPath = path.join(targetDir, 'manifest.json');
  if (!fs.existsSync(manifestPath)) {
    return { restored: false, reason: `找不到指定备份: ${targetId}`, actions: [] };
  }

  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const actions = [];

  for (const entry of manifest.files || []) {
    if (entry.existed && entry.backupFile) {
      const src = path.join(targetDir, entry.backupFile);
      fs.mkdirSync(path.dirname(entry.originalPath), { recursive: true });
      fs.copyFileSync(src, entry.originalPath);
      actions.push(`已恢复原文件 ${entry.originalPath}`);
    } else if (!entry.existed && fs.existsSync(entry.originalPath)) {
      fs.unlinkSync(entry.originalPath);
      actions.push(`已删除还原时新建的文件 ${entry.originalPath}`);
    }
  }

  if (!skipOsEnv && manifest.osEnv) {
    for (const [name, val] of Object.entries(manifest.osEnv)) {
      try {
        if (platform === 'win32') {
          execFn('reg', ['add', 'HKCU\\Environment', '/v', name, '/t', 'REG_SZ', '/d', val, '/f'], { stdio: 'ignore' });
          actions.push(`已恢复 Windows 用户环境变量 ${name}`);
        } else if (platform === 'darwin') {
          execFn('launchctl', ['setenv', name, val], { stdio: 'ignore' });
          actions.push(`已恢复 macOS GUI 环境变量 ${name}`);
        }
      } catch {
        actions.push(`恢复环境变量 ${name} 失败，请手动检查`);
      }
    }
  }

  return { restored: true, backupId: targetId, backupDir: targetDir, actions };
}
