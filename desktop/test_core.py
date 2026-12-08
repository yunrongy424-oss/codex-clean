import json
import tempfile
import unittest
from pathlib import Path

from codex_clean_core import (
    analyze_and_clean_toml,
    analyze_auth_json,
    apply_codex_reset,
    scan_codex_environment,
    scan_hosts_content,
    undo_codex_reset,
)


class CodexCleanDesktopCoreTest(unittest.TestCase):
    def test_toml_surgical_clean_preserves_mcp_and_projects(self) -> None:
        dirty = "\n".join([
            'model_provider = "yizhineng"',
            'model = "deepseek-chat"',
            'wire_api = "responses"',
            'approval_policy = "on-request"',
            "",
            "[model_providers.yizhineng]",
            'name = "DeepSeek"',
            'base_url = "https://yizhinengai.com/v1"',
            "",
            "[model_providers.yizhineng.http_headers]",
            'X-Relay = "1"',
            "",
            "[mcp_servers.filesystem]",
            'command = "npx"',
            "",
            '[projects."/Users/dev/demo"]',
            'trust_level = "trusted"',
            "",
        ])
        res = analyze_and_clean_toml(dirty)
        self.assertTrue(res["changed"])
        self.assertIn("yizhineng", res["detected_providers"])
        self.assertIn("https://yizhinengai.com/v1", res["detected_urls"])
        self.assertIn("mcp_servers.filesystem", res["preserved_sections"])
        self.assertIn("[mcp_servers.filesystem]", res["cleaned"])
        self.assertIn('trust_level = "trusted"', res["cleaned"])
        self.assertNotIn("yizhineng", res["cleaned"])
        self.assertNotIn("deepseek", res["cleaned"].lower())

    def test_end_to_end_scan_reset_undo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            cdir = home / ".codex"
            cdir.mkdir()
            orig_toml = 'model_provider = "deepseek"\n[model_providers.deepseek]\nbase_url = "https://bad.relay/v1"\n\n[mcp_servers.ok]\ncommand = "node"\n'
            orig_auth = json.dumps({"OPENAI_API_KEY": "sk-relay-secret-99998888"})
            orig_ps = '$env:OPENAI_BASE_URL = "https://bad.relay/v1"\nSet-Alias ll Get-ChildItem\n'
            hosts = "1.2.3.4 api.openai.com\n"

            (cdir / "config.toml").write_text(orig_toml, encoding="utf-8")
            (cdir / "auth.json").write_text(orig_auth, encoding="utf-8")
            ps_path = home / "profile.ps1"
            ps_path.write_text(orig_ps, encoding="utf-8")
            hosts_path = home / "hosts"
            hosts_path.write_text(hosts, encoding="utf-8")

            scan1 = scan_codex_environment(
                home_dir=home, sys_name="Windows", env={}, hosts_path=hosts_path,
                custom_shell_profiles=[ps_path], skip_os_env=True, skip_port_check=True,
            )
            self.assertFalse(scan1["clean"])
            self.assertGreaterEqual(scan1["fixable_count"], 3)

            res = apply_codex_reset(
                home_dir=home, sys_name="Windows", env={}, hosts_path=hosts_path,
                custom_shell_profiles=[ps_path], skip_os_env=True,
            )
            self.assertTrue(res["changed"])
            self.assertFalse((cdir / "auth.json").exists())
            self.assertIn("[mcp_servers.ok]", (cdir / "config.toml").read_text(encoding="utf-8"))
            self.assertNotIn("bad.relay", (cdir / "config.toml").read_text(encoding="utf-8"))
            self.assertIn("neutralized", ps_path.read_text(encoding="utf-8"))
            self.assertEqual(hosts_path.read_text(encoding="utf-8"), hosts)

            undo = undo_codex_reset(home_dir=home, sys_name="Windows", skip_os_env=True)
            self.assertTrue(undo["restored"])
            self.assertEqual((cdir / "config.toml").read_text(encoding="utf-8"), orig_toml)
            self.assertEqual((cdir / "auth.json").read_text(encoding="utf-8"), orig_auth)
            self.assertEqual(ps_path.read_text(encoding="utf-8"), orig_ps)


if __name__ == "__main__":
    unittest.main()
