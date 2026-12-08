#!/usr/bin/env node
import { applyCodexReset, scanCodexEnvironment, undoCodexReset } from '../src/core.mjs';

const args = new Set(process.argv.slice(2));
const rawArgs = process.argv.slice(2);

const GREEN = '\x1b[32m';
const RED = '\x1b[31m';
const YELLOW = '\x1b[33m';
const CYAN = '\x1b[36m';
const BOLD = '\x1b[1m';
const DIM = '\x1b[2m';
const RESET = '\x1b[0m';

function printHelp() {
  console.log(`
${BOLD}codex-clean${RESET} — 一键清理中转站注入、还原 OpenAI Codex 官方配置（支持 Desktop App / VS Code / CLI）

${BOLD}用法 / Usage:${RESET}
  npx codex-clean              默认只读体检扫描（不修改任何文件）
  npx codex-clean --scan       同上：扫描 ~/.codex、环境变量、Shell 配置与 hosts
  npx codex-clean --reset      自动完整备份后，一键清理中转站配置并还原官版（保留 MCP 等无害配置）
  npx codex-clean --full       自动备份后，彻底清空 config.toml 与 auth.json 回到出厂官方状态
  npx codex-clean --undo       一键无损回滚到最近一次备份
  npx codex-clean --json       以 JSON 格式输出扫描结果
  npx codex-clean --help       查看帮助

${DIM}100% 本地离线运行，绝不上传任何密钥或配置文件 · MIT Open Source${RESET}
${DIM}还原官版后登录/403/1455 排查指南: https://aiytw.com/guide/codex-baocuo-403-denglu-shibai-jiejue${RESET}
`);
}

function getBackupIdArg() {
  const idx = rawArgs.indexOf('--undo');
  if (idx >= 0 && rawArgs[idx + 1] && !rawArgs[idx + 1].startsWith('-')) {
    return rawArgs[idx + 1];
  }
  return null;
}

async function main() {
  if (args.has('-h') || args.has('--help')) {
    printHelp();
    return;
  }

  const asJson = args.has('--json');

  if (args.has('--undo') || args.has('--restore')) {
    const res = undoCodexReset({ backupId: getBackupIdArg() });
    if (asJson) {
      console.log(JSON.stringify(res, null, 2));
      return;
    }
    if (!res.restored) {
      console.log(`${YELLOW}⚠ ${res.reason}${RESET}`);
      process.exitCode = 1;
      return;
    }
    console.log(`\n${GREEN}${BOLD}✓ 已成功回滚到备份 ${res.backupId}${RESET}`);
    for (const act of res.actions) console.log(`  - ${act}`);
    console.log('');
    return;
  }

  const doReset = args.has('--reset') || args.has('--apply') || args.has('--full');
  const full = args.has('--full');

  if (!doReset) {
    const report = await scanCodexEnvironment();
    if (asJson) {
      console.log(JSON.stringify(report, null, 2));
      return;
    }

    console.log(`\n${BOLD}${CYAN}codex-clean — OpenAI Codex 官方配置体检报告${RESET}`);
    console.log(`${DIM}检查目录: ${report.codexDirs.join(', ')}${RESET}\n`);

    if (report.clean) {
      console.log(`${GREEN}${BOLD}✓ 未发现第三方中转站或异常服务商注入，你的 Codex 配置已是官方纯净状态！${RESET}\n`);
      return;
    }

    console.log(`${RED}${BOLD}发现 ${report.issues.length} 处中转站 / 异常配置痕迹：${RESET}\n`);
    for (const issue of report.issues) {
      const color = issue.severity === 'high' ? RED : YELLOW;
      const badge = issue.fixable ? '[可一键清理]' : '[需手动核查]';
      console.log(`  ${color}● ${badge}${RESET} ${issue.message}`);
      if (issue.file) console.log(`    ${DIM}位置: ${issue.file}${issue.line ? `:${issue.line}` : ''}${RESET}`);
    }

    console.log(`\n${BOLD}下一步操作：${RESET}`);
    console.log(`  执行一键备份并还原官版： ${CYAN}npx codex-clean --reset${RESET}`);
    console.log(`  （如想彻底恢复出厂空白： ${CYAN}npx codex-clean --full${RESET}，随时可用 ${CYAN}--undo${RESET} 撤销）`);
    console.log(`${DIM}Codex 403 / 1455 端口 / 手机验证完整图文排障: https://aiytw.com/guide/codex-baocuo-403-denglu-shibai-jiejue${RESET}\n`);
    return;
  }

  const result = await applyCodexReset({ full });
  if (asJson) {
    console.log(JSON.stringify(result, null, 2));
    return;
  }

  if (!result.changed) {
    console.log(`\n${GREEN}${BOLD}✓ 没有需要自动清理的中转站配置。${RESET}`);
  } else {
    console.log(`\n${GREEN}${BOLD}✓ 已完成 OpenAI Codex 官方配置一键还原！${RESET}`);
    console.log(`${DIM}完整备份已保存在: ${result.backupDir}${RESET}\n`);
    for (const act of result.actions) {
      console.log(`  ${GREEN}✓${RESET} ${act}`);
    }
  }

  if (result.remainingWarnings.length > 0) {
    console.log(`\n${YELLOW}${BOLD}⚠ 以下项目需要手动确认（工具不会擅自修改系统 hosts 或当前终端会话）：${RESET}`);
    for (const w of result.remainingWarnings) {
      console.log(`  ${YELLOW}!${RESET} ${w.message}`);
    }
  }

  console.log(`\n${BOLD}接下来请按这 2 步完成切换：${RESET}`);
  console.log('  1. 完全退出并重新打开 Codex 桌面端 / VS Code / 终端（macOS 按 Cmd+Q 彻底退出）');
  console.log('  2. 重新点击「Sign in with ChatGPT」登录你的官方 Plus / Pro 账号');
  console.log(`  ${DIM}随时可撤销本次操作: npx codex-clean --undo${RESET}`);
  console.log(`  ${DIM}官方排障与订阅指南: https://aiytw.com/guide/codex-baocuo-403-denglu-shibai-jiejue${RESET}\n`);
}

main().catch(err => {
  console.error(`${RED}运行出错:${RESET}`, err instanceof Error ? err.message : String(err));
  process.exitCode = 1;
});
