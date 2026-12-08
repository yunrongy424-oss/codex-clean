/**
 * Surgical, zero-dependency analyzer and cleaner for OpenAI Codex `config.toml`.
 *
 * Removes third-party relay / mirror / switcher injections (`model_provider`,
 * `[model_providers.*]`, custom `base_url`, relay-only `model` overrides, etc.)
 * while preserving harmless user preferences (`[mcp_servers.*]`, `[projects.*]`,
 * `approval_policy`, `sandbox_mode`, `[tui]`, etc.).
 */

const OFFICIAL_HOSTS = new Set([
  'api.openai.com',
  'chatgpt.com',
  'chat.openai.com',
  'auth.openai.com',
]);

const THIRD_PARTY_MODEL_RE =
  /^(?:deepseek|claude|qwen|glm|chatglm|kimi|moonshot|gemini|minimax|doubao|yi-|llama|mistral|grok|baichuan|spark|ernie|hunyuan)/i;

const URL_KEYS = new Set(['base_url', 'openai_base_url', 'api_base', 'chatgpt_base_url']);

export function isOfficialOpenAiUrl(rawUrl) {
  if (!rawUrl || typeof rawUrl !== 'string') return false;
  try {
    const parsed = new URL(rawUrl.trim());
    const host = parsed.hostname.toLowerCase();
    return OFFICIAL_HOSTS.has(host);
  } catch {
    return false;
  }
}

function unquoteTomlValue(raw) {
  const withoutComment = stripInlineComment(raw).trim();
  if (
    (withoutComment.startsWith('"') && withoutComment.endsWith('"') && withoutComment.length >= 2) ||
    (withoutComment.startsWith("'") && withoutComment.endsWith("'") && withoutComment.length >= 2)
  ) {
    return withoutComment.slice(1, -1).trim();
  }
  return withoutComment;
}

function stripInlineComment(raw) {
  let inSingle = false;
  let inDouble = false;
  let escaped = false;
  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i];
    if (escaped) {
      escaped = false;
      continue;
    }
    if (inDouble && ch === '\\') {
      escaped = true;
      continue;
    }
    if (!inDouble && ch === "'") {
      inSingle = !inSingle;
      continue;
    }
    if (!inSingle && ch === '"') {
      inDouble = !inDouble;
      continue;
    }
    if (!inSingle && !inDouble && ch === '#') {
      return raw.slice(0, i);
    }
  }
  return raw;
}

export function maskSecret(value) {
  if (!value || typeof value !== 'string') return '';
  const trimmed = value.trim();
  if (trimmed.length <= 8) return '****';
  return `${trimmed.slice(0, 4)}****${trimmed.slice(-4)}`;
}

/**
 * Analyze and clean a Codex `config.toml` string.
 * @param {string} content
 * @returns {{
 *   findings: Array<{ line: number, severity: 'high'|'medium'|'info', code: string, message: string, snippet: string }>,
 *   cleaned: string,
 *   changed: boolean,
 *   removedLines: number,
 *   detectedProviders: string[],
 *   detectedUrls: string[],
 *   preservedSections: string[]
 * }}
 */
export function analyzeAndCleanCodexToml(content) {
  const eol = content.includes('\r\n') ? '\r\n' : '\n';
  const lines = content.split(/\r?\n/);

  /** @type {Array<{ line: number, severity: 'high'|'medium'|'info', code: string, message: string, snippet: string }>} */
  const findings = [];
  const detectedProviders = new Set();
  const detectedUrls = new Set();
  const preservedSections = new Set();

  // First pass: check whether custom providers or custom URLs exist at all
  let hasCustomProviderOrUrl = false;
  let scanSection = '';
  for (const rawLine of lines) {
    const trimmed = stripInlineComment(rawLine).trim();
    if (!trimmed) continue;
    const secMatch = /^\[{1,2}\s*([^\]]+?)\s*\]{1,2}$/.exec(trimmed);
    if (secMatch) {
      scanSection = secMatch[1].trim();
      if (/^model_providers(?:\.|$)/i.test(scanSection)) {
        hasCustomProviderOrUrl = true;
      }
      continue;
    }
    const kv = /^([A-Za-z0-9_.-]+)\s*=\s*(.+)$/.exec(trimmed);
    if (!kv) continue;
    const key = kv[1].trim();
    const val = unquoteTomlValue(kv[2]);
    if (key === 'model_provider' && val.toLowerCase() !== 'openai') {
      hasCustomProviderOrUrl = true;
    }
    if (URL_KEYS.has(key) && val && !isOfficialOpenAiUrl(val)) {
      hasCustomProviderOrUrl = true;
    }
  }

  // Second pass: classify every line and build surgically cleaned TOML
  const outputLines = [];
  let currentSection = '';
  let skippingSection = false;
  let removedLines = 0;

  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i];
    const lineNo = i + 1;
    const trimmed = stripInlineComment(rawLine).trim();

    // Check section header `[...]` or `[[...]]`
    const secMatch = /^\[{1,2}\s*([^\]]+?)\s*\]{1,2}$/.exec(trimmed);
    if (secMatch) {
      currentSection = secMatch[1].trim();
      const providerMatch = /^model_providers\.([^.\s"']+|"[^"]+"|'[^']+')/i.exec(currentSection);
      if (providerMatch || currentSection.toLowerCase() === 'model_providers') {
        skippingSection = true;
        removedLines++;
        const pName = providerMatch ? providerMatch[1].replace(/^["']|["']$/g, '') : 'custom';
        detectedProviders.add(pName);
        // Only record one top-level finding per provider table (not subtables separately unless URL found)
        if (/^model_providers\.[^.]+$/i.test(currentSection) || currentSection.toLowerCase() === 'model_providers') {
          findings.push({
            line: lineNo,
            severity: 'high',
            code: 'CUSTOM_MODEL_PROVIDER_TABLE',
            message: `检测到第三方中转服务商配置段 [${currentSection}]`,
            snippet: trimmed,
          });
        }
        continue;
      }
      skippingSection = false;
      preservedSections.add(currentSection);
      outputLines.push(rawLine);
      continue;
    }

    if (skippingSection) {
      // Still inspect base_url inside skipped [model_providers.*] so the report shows the exact relay URL
      const kv = /^([A-Za-z0-9_.-]+)\s*=\s*(.+)$/.exec(trimmed);
      if (kv) {
        const key = kv[1].trim();
        const val = unquoteTomlValue(kv[2]);
        if (URL_KEYS.has(key) && val && !isOfficialOpenAiUrl(val)) {
          detectedUrls.add(val);
          findings.push({
            line: lineNo,
            severity: 'high',
            code: 'RELAY_BASE_URL',
            message: `请求被劫持指向第三方中转地址: ${val}`,
            snippet: `${key} = "${val}"`,
          });
        }
      }
      removedLines++;
      continue;
    }

    if (!trimmed) {
      outputLines.push(rawLine);
      continue;
    }

    const kv = /^([A-Za-z0-9_.-]+)\s*=\s*(.+)$/.exec(trimmed);
    if (!kv) {
      outputLines.push(rawLine);
      continue;
    }

    const key = kv[1].trim();
    const val = unquoteTomlValue(kv[2]);
    const inRootOrProfile = currentSection === '' || /^profiles\./i.test(currentSection);

    if (inRootOrProfile && key === 'model_provider' && val.toLowerCase() !== 'openai') {
      detectedProviders.add(val);
      findings.push({
        line: lineNo,
        severity: 'high',
        code: 'MODEL_PROVIDER_OVERRIDE',
        message: `默认服务商被改为 "${val}"（会导致客户端显示 ${val} 或走中转）`,
        snippet: trimmed,
      });
      removedLines++;
      continue;
    }

    if (inRootOrProfile && URL_KEYS.has(key) && val && !isOfficialOpenAiUrl(val)) {
      detectedUrls.add(val);
      findings.push({
        line: lineNo,
        severity: 'high',
        code: 'RELAY_BASE_URL',
        message: `自定义接口地址指向第三方中转: ${val}`,
        snippet: trimmed,
      });
      removedLines++;
      continue;
    }

    if (inRootOrProfile && key === 'wire_api' && hasCustomProviderOrUrl) {
      findings.push({
        line: lineNo,
        severity: 'medium',
        code: 'RELAY_WIRE_API',
        message: `中转站附带协议项 wire_api = "${val}"`,
        snippet: trimmed,
      });
      removedLines++;
      continue;
    }

    if (inRootOrProfile && key === 'model' && (THIRD_PARTY_MODEL_RE.test(val) || val.includes('/'))) {
      findings.push({
        line: lineNo,
        severity: 'high',
        code: 'THIRD_PARTY_MODEL_OVERRIDE',
        message: `默认模型被锁死为非 OpenAI 模型 "${val}"（切回官版后会导致 model_not_found）`,
        snippet: trimmed,
      });
      removedLines++;
      continue;
    }

    if (inRootOrProfile && (key === 'openai_api_key' || key === 'api_key')) {
      findings.push({
        line: lineNo,
        severity: 'high',
        code: 'EMBEDDED_API_KEY',
        message: `配置文件中硬编码了 API Key (${maskSecret(val)})`,
        snippet: `${key} = "${maskSecret(val)}"`,
      });
      removedLines++;
      continue;
    }

    outputLines.push(rawLine);
  }

  // Collapse excess consecutive blank lines left by removed sections
  const collapsed = [];
  let blankStreak = 0;
  for (const line of outputLines) {
    if (line.trim() === '') {
      blankStreak++;
      if (blankStreak <= 1 && collapsed.length > 0) {
        collapsed.push('');
      }
    } else {
      blankStreak = 0;
      collapsed.push(line);
    }
  }
  while (collapsed.length > 0 && collapsed[collapsed.length - 1].trim() === '') {
    collapsed.pop();
  }

  const cleaned = collapsed.length > 0 ? collapsed.join(eol) + eol : '';
  const changed = removedLines > 0;

  return {
    findings,
    cleaned,
    changed,
    removedLines,
    detectedProviders: [...detectedProviders],
    detectedUrls: [...detectedUrls],
    preservedSections: [...preservedSections],
  };
}
