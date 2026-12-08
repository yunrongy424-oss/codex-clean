import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { analyzeAndCleanCodexToml } from '../src/toml-cleaner.mjs';
import {
  analyzeAuthJsonContent,
  applyCodexReset,
  scanCodexEnvironment,
  scanHostsContent,
  undoCodexReset,
} from '../src/core.mjs';

function makeTempHome() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'codex-clean-test-'));
}

test('surgically cleans DeepSeek & relay injections in config.toml while preserving MCP and projects', () => {
  const dirtyToml = [
    'model_provider = "yizhineng"',
    'model = "deepseek-chat"',
    'wire_api = "responses"',
    'approval_policy = "on-request"',
    '',
    '[model_providers.yizhineng]',
    'name = "DeepSeek"',
    'base_url = "https://yizhinengai.com/v1"',
    'wire_api = "responses"',
    'requires_openai_auth = true',
    '',
    '[model_providers.yizhineng.http_headers]',
    'X-Relay = "1"',
    '',
    '[mcp_servers.filesystem]',
    'command = "npx"',
    'args = ["-y", "@modelcontextprotocol/server-filesystem", "."]',
    '',
    '[projects."/Users/dev/demo"]',
    'trust_level = "trusted"',
    '',
  ].join('\n');

  const res = analyzeAndCleanCodexToml(dirtyToml);
  assert.equal(res.changed, true);
  assert.ok(res.detectedProviders.includes('yizhineng'));
  assert.ok(res.detectedUrls.includes('https://yizhinengai.com/v1'));
  assert.ok(res.preservedSections.includes('mcp_servers.filesystem'));
  assert.ok(res.preservedSections.includes('projects."/Users/dev/demo"'));

  assert.match(res.cleaned, /approval_policy = "on-request"/);
  assert.match(res.cleaned, /\[mcp_servers\.filesystem\]/);
  assert.match(res.cleaned, /trust_level = "trusted"/);
  assert.doesNotMatch(res.cleaned, /yizhineng/);
  assert.doesNotMatch(res.cleaned, /deepseek/i);
  assert.doesNotMatch(res.cleaned, /wire_api/);
});

test('keeps clean official OpenAI config untouched with zero false positives', () => {
  const cleanToml = [
    'model = "gpt-5.3-codex"',
    'approval_policy = "on-request"',
    '',
    '[mcp_servers.github]',
    'command = "npx"',
    '',
  ].join('\n');

  const res = analyzeAndCleanCodexToml(cleanToml);
  assert.equal(res.changed, false);
  assert.equal(res.findings.length, 0);
  assert.equal(res.cleaned, cleanToml);
});

test('masks API keys and cleans auth.json while preserving OAuth tokens when present', () => {
  const raw = JSON.stringify({
    OPENAI_API_KEY: 'sk-relay-secret-1234567890abcdef',
    tokens: { access_token: 'oauth-tok', refresh_token: 'oauth-ref' },
  });
  const res = analyzeAuthJsonContent(raw);
  assert.equal(res.changed, true);
  assert.equal(res.hasOAuthTokens, true);
  assert.equal(res.cleaned.OPENAI_API_KEY, undefined);
  assert.ok(res.cleaned.tokens);
  assert.doesNotMatch(res.findings[0].message, /1234567890/);
  assert.match(res.findings[0].message, /\*\*\*\*/);
});

test('detects OpenAI domain hijacking in hosts file without false positives on comments', () => {
  const hosts = [
    '# 127.0.0.1 api.openai.com',
    '127.0.0.1 localhost',
    '104.21.99.88 api.openai.com chatgpt.com',
  ].join('\n');
  const hits = scanHostsContent(hosts);
  assert.equal(hits.length, 2);
  assert.equal(hits[0].line, 3);
  assert.equal(hits[0].host, 'api.openai.com');
  assert.equal(hits[1].host, 'chatgpt.com');
});

test('end-to-end scan -> reset -> backup -> undo restores every file byte-for-byte', async () => {
  const tmpHome = makeTempHome();
  try {
    const codexDir = path.join(tmpHome, '.codex');
    fs.mkdirSync(codexDir, { recursive: true });

    const origToml = [
      'model_provider = "relay"',
      'approval_policy = "never"',
      '',
      '[model_providers.relay]',
      'name = "DeepSeek"',
      'base_url = "https://bad-relay.example/v1"',
      '',
      '[mcp_servers.docs]',
      'command = "node"',
      '',
    ].join('\n');
    const origAuth = JSON.stringify({ OPENAI_API_KEY: 'sk-relay-000011112222' }, null, 2);
    const origZshrc = [
      '# my zsh',
      'export PATH="$HOME/bin:$PATH"',
      'export OPENAI_BASE_URL="https://bad-relay.example/v1"',
      'export OPENAI_API_KEY="sk-relay-000011112222"',
      '',
    ].join('\n');
    const fakeHosts = '1.2.3.4 api.openai.com\n';

    const tomlPath = path.join(codexDir, 'config.toml');
    const authPath = path.join(codexDir, 'auth.json');
    const zshrcPath = path.join(tmpHome, '.zshrc');
    const hostsPath = path.join(tmpHome, 'hosts');

    fs.writeFileSync(tomlPath, origToml, 'utf8');
    fs.writeFileSync(authPath, origAuth, 'utf8');
    fs.writeFileSync(zshrcPath, origZshrc, 'utf8');
    fs.writeFileSync(hostsPath, fakeHosts, 'utf8');

    const opts = {
      homeDir: tmpHome,
      platform: 'darwin',
      env: {},
      hostsPath,
      customShellProfiles: [zshrcPath],
      skipOsEnv: true,
      skipPortCheck: true,
    };

    // 1. Scan finds config.toml + auth.json + .zshrc + hosts
    const scan1 = await scanCodexEnvironment(opts);
    assert.equal(scan1.clean, false);
    assert.ok(scan1.issues.some(i => i.code === 'RELAY_BASE_URL'));
    assert.ok(scan1.issues.some(i => i.code === 'AUTH_JSON_API_KEY'));
    assert.ok(scan1.issues.some(i => i.code === 'SHELL_ENV_INJECTION'));
    assert.ok(scan1.issues.some(i => i.code === 'HOSTS_HIJACK'));

    // 2. Reset backs up and cleans fixable items, leaving hosts alert untouched
    const resetRes = await applyCodexReset(opts);
    assert.equal(resetRes.changed, true);
    assert.ok(fs.existsSync(path.join(resetRes.backupDir, 'manifest.json')));
    assert.equal(fs.existsSync(authPath), false, 'relay-only auth.json should be removed');

    const cleanedToml = fs.readFileSync(tomlPath, 'utf8');
    assert.match(cleanedToml, /approval_policy = "never"/);
    assert.match(cleanedToml, /\[mcp_servers\.docs\]/);
    assert.doesNotMatch(cleanedToml, /bad-relay\.example/);

    const cleanedZshrc = fs.readFileSync(zshrcPath, 'utf8');
    assert.match(cleanedZshrc, /# \[codex-clean .* neutralized\] export OPENAI_BASE_URL=/);
    assert.match(cleanedZshrc, /export PATH=/);

    // Hosts file must NEVER be modified automatically
    assert.equal(fs.readFileSync(hostsPath, 'utf8'), fakeHosts);
    assert.ok(resetRes.remainingWarnings.some(w => w.code === 'HOSTS_HIJACK'));

    // 3. Re-scan shows zero fixable issues remaining
    const scan2 = await scanCodexEnvironment(opts);
    assert.equal(scan2.issues.filter(i => i.fixable).length, 0);

    // 4. Undo restores every file byte-for-byte
    const undoRes = undoCodexReset(opts);
    assert.equal(undoRes.restored, true);
    assert.equal(fs.readFileSync(tomlPath, 'utf8'), origToml);
    assert.equal(fs.readFileSync(authPath, 'utf8'), origAuth);
    assert.equal(fs.readFileSync(zshrcPath, 'utf8'), origZshrc);
  } finally {
    fs.rmSync(tmpHome, { recursive: true, force: true });
  }
});
