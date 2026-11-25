"""Launcher boundaries: preserve MCP config, stale status, and existing edits."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import launcher as hub


class LauncherTests(unittest.TestCase):
    def test_mcp_existing_mismatch_never_overwritten(self):
        calls = []
        def run(args):
            calls.append(args)
            return 0, json.dumps(dict(enabled=True, transport=dict(type='stdio', command='other', args=[]))), ''
        with patch.object(hub, 'cli_path', return_value='codex.exe'):
            with self.assertRaisesRegex(RuntimeError, '保留原配置'):
                hub.register_mcp(run)
        self.assertFalse(any('add' in args for args in calls))

    def test_mcp_idempotent_with_both_existing(self):
        def run(args):
            target = hub.desired_servers()[args[3]]
            return 0, json.dumps(dict(enabled=True, transport=dict(type='stdio',
                              command=target['command'], args=target['args']))), ''
        with patch.object(hub, 'cli_path', return_value='codex.exe'):
            result = hub.register_mcp(run)
        self.assertEqual([r['status'] for r in result], ['already_registered']*2)

    def test_mcp_list_failure_does_not_write(self):
        calls = []
        def run(args):
            calls.append(args)
            return 1, '', 'not readable'
        with patch.object(hub, 'cli_path', return_value='codex.exe'):
            with self.assertRaisesRegex(RuntimeError, '未改配置'):
                hub.register_mcp(run)
        self.assertFalse(any('add' in args for args in calls))

    def test_absence_verified_then_add_and_get(self):
        installed, calls = {}, []
        def run(args):
            calls.append(args)
            action = args[2]
            if action == 'list': return 0, json.dumps([]), ''
            if action == 'add':
                target = hub.desired_servers()[args[3]]
                installed[args[3]] = dict(enabled=True, transport=dict(type='stdio',
                    command=target['command'], args=target['args']))
                return 0, '', ''
            return (0, json.dumps(installed[args[3]]), '') if args[3] in installed else (1, '', '')
        with patch.object(hub, 'cli_path', return_value='codex.exe'):
            result = hub.register_mcp(run)
        self.assertEqual(len(result), 2)
        self.assertEqual(len([c for c in calls if c[2] == 'add']), 2)
        self.assertFalse(any('--fake-actions' in c for c in calls))

    def test_disabled_entry_is_not_success(self):
        target = hub.desired_servers()['chaldea_bridge06']
        self.assertFalse(hub.same_server(dict(enabled=False, transport=dict(type='stdio',
            command=target['command'], args=target['args'])), target))

    def test_fake_flag_is_not_same_server(self):
        target = hub.desired_servers()['chaldea_bridge06']
        self.assertFalse(hub.same_server(dict(transport=dict(type='stdio',
            command=target['command'], args=target['args'] + ['--fake-actions'])), target))

    def test_old_or_future_bbc_status_not_live(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(hub, 'STATE', Path(directory)):
            for timestamp in (90, 101):
                hub.write_json(Path(directory)/'bbc-status.json', dict(time=timestamp,
                    schema='automata-bbc-launcher-status-1'))
                self.assertIsNone(hub.cached_bbc_status(now=100))

    def test_bbc_status_requires_current_expected_process(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(hub, 'STATE', Path(directory)):
            hub.write_json(Path(directory)/'bbc-status.json', dict(time=99,
                schema='automata-bbc-launcher-status-1', executable=str(hub.BBC), pid=19))
            with patch.object(hub, 'executable_for_pid', return_value=Path('other.exe')):
                self.assertIsNone(hub.cached_bbc_status(now=100))

    def test_bbc_wrong_binary_never_launched(self):
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory)/'BBchannel.exe'; binary.write_bytes(b'not BBC')
            with patch.object(hub, 'BBC', binary), patch.object(hub.subprocess, 'Popen') as spawn:
                with self.assertRaisesRegex(RuntimeError, '版本'):
                    hub.launch_bbc()
                spawn.assert_not_called()

    def test_existing_bbc_window_is_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory)/'BBC.exe'; binary.write_bytes(b'unit fixture')
            with patch.object(hub, 'BBC', binary), \
                 patch.object(hub, 'BBC_HASH', hub.hashlib.sha256(binary.read_bytes()).hexdigest()), \
                 patch.object(hub, 'bbc_window', return_value=dict(pid=42, hwnd=3)), \
                 patch.object(hub, 'raise_window') as raise_, patch.object(hub.subprocess, 'Popen') as spawn:
                self.assertEqual(hub.launch_bbc()['pid'], 42)
                spawn.assert_not_called(); raise_.assert_called_once()

    def test_existing_editor_preserves_edits(self):
        window = dict(title='FGO Automata · 多回合剧本', hwnd=2)
        with patch.object(hub, 'native_windows', return_value=[window]), \
             patch.object(hub, 'raise_window'), patch.object(hub.subprocess, 'Popen') as spawn:
            self.assertEqual(hub.launch_editor(hub.PLAN)['status'], 'existing_editor')
            spawn.assert_not_called()

    def test_protocol_failure_cannot_be_reported_passed(self):
        with patch.object(hub, 'command', return_value=(1, json.dumps(dict(error='bad')), '')):
            with self.assertRaisesRegex(RuntimeError, 'bad'):
                hub.protocol_probe()

    def test_powershell_quotes_paths_and_not_command_substitution(self):
        value = "C:/a'b/$(hello)`test"
        self.assertEqual(hub.powershell_literal(value), "'C:/a''b/$(hello)`test'")

    def test_default_preparation_does_not_launch_bbc_or_connect_device(self):
        with patch.object(hub, 'launch_bbc') as bbc, patch.object(hub, 'direct_inspect') as device, \
             patch.object(hub, 'launch_editor'), patch.object(hub, 'environment'), \
             patch.object(hub, 'protocol_probe'):
            steps = hub.preparation_steps(hub.PLAN, False)
            for _, callback in steps: callback()
            self.assertEqual([name for name, _ in steps], ['editor', 'environment', 'registration', 'mcp'])
            bbc.assert_not_called(); device.assert_not_called()

    def test_standalone_configuration_has_no_bbc_dependency(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(hub, 'STATE', Path(directory)):
            expected = dict(install='Q:/MuMu', instance=2)
            hub.write_json(Path(directory)/'standalone-device.json', expected)
            with patch.object(hub, 'BBC', Path(directory)/'absent-BBC.exe'):
                self.assertEqual(hub.device_config(), expected)

    def test_direct_connection_refuses_existing_bbc_owner(self):
        with tempfile.TemporaryDirectory() as directory:
            install = Path(directory); (install/'nx_main').mkdir()
            for name in ['MuMuManager.exe', 'adb.exe']:
                (install/'nx_main'/name).touch()
            with patch.object(hub, 'bbc_processes', return_value=[42]), \
                 patch('mumu_lifecycle.MuMuLifecycle') as adapter:
                with self.assertRaisesRegex(RuntimeError, '先退出BBC'):
                    hub.direct_inspect(install, 0)
                adapter.assert_not_called()

    def test_direct_connection_never_silently_chooses_another_instance(self):
        for invalid in [-1, '0', True]:
            with self.assertRaisesRegex(ValueError, '实例编号'):
                hub.direct_inspect('D:/MuMu', invalid)


if __name__ == '__main__':
    unittest.main(verbosity=2)
