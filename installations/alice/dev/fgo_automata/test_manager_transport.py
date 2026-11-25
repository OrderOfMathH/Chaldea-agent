"""Real local subprocesses only; never launches MuMu or sends game input."""
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from mumu_lifecycle import command, file_command


class ManagerTransportTests(unittest.TestCase):
    def test_default_timeout_does_not_launch_host_diagnostic_helper(self):
        import mumu_lifecycle as m
        self.assertFalse(m.MANAGER_WAIT_DIAGNOSTICS)
        with patch.object(m,'diagnostic_wait',side_effect=AssertionError('diagnostic entered normal path')):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                file_command([getattr(sys,'_base_executable',sys.executable),'-c',
                    "import time;print('partial',flush=True);time.sleep(3)"],timeout=.35)
        self.assertIn(b'partial',caught.exception.output)

    @unittest.skipUnless(sys.platform=='win32','Windows console fixture only')
    def test_explicit_console_comparison_is_hidden_and_zero_exit_required(self):
        import json,mumu_lifecycle as m
        code="import ctypes,json;k=ctypes.windll.kernel32;u=ctypes.windll.user32;k.GetConsoleWindow.restype=ctypes.c_void_p;u.IsWindowVisible.argtypes=[ctypes.c_void_p];h=k.GetConsoleWindow();print(json.dumps({'console':bool(h),'visible':bool(u.IsWindowVisible(h))}),flush=True)"
        for mode,present in [('no_window',False),('hidden_new_console',True)]:
            with patch.object(m,'MANAGER_CONSOLE_MODE',mode):
                r=file_command([getattr(sys,'_base_executable',sys.executable),'-c',code],2)
                self.assertEqual(r.returncode,0);self.assertEqual(json.loads(r.stdout),{'console':present,'visible':False})
        with self.assertRaises(ValueError):m.manager_process_options('auto')

    def test_descendant_holding_stdout_does_not_hold_wrapper_wait(self):
        code = ("import subprocess,sys; "
            "subprocess.Popen([sys.executable,'-c','import time; time.sleep(1)'], "
            "stdout=sys.stdout,stderr=sys.stderr); print('complete',flush=True)")
        start = time.monotonic()
        result = file_command([sys.executable, '-c', code], timeout=.8)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), b'complete')
        self.assertLess(time.monotonic()-start, .8)

    def test_timeout_keeps_partial_bytes_and_is_not_success(self):
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            file_command([sys.executable, '-c',
                "import time;print('partial',flush=True);time.sleep(2)"], timeout=.25)
        self.assertIn(b'partial', caught.exception.output)

    def test_manager_uses_files_and_adb_keeps_binary_pipe(self):
        done = subprocess.CompletedProcess([], 0, b'ok', b'')
        with patch('mumu_lifecycle.file_command', return_value=done) as files, \
                patch('mumu_lifecycle.subprocess.Popen') as pipes:
            self.assertEqual(command(['MuMuManager.exe', 'info'], timeout=2), b'ok')
            files.assert_called_once(); pipes.assert_not_called()
            proc=pipes.return_value.__enter__.return_value
            proc.communicate.return_value=(b'ok',b'');proc.returncode=0
            self.assertEqual(command(['adb.exe', 'exec-out', 'screencap'], timeout=2), b'ok')
            pipes.assert_called_once()
            self.assertEqual(pipes.call_args.kwargs['stdout'],subprocess.PIPE)
            proc.communicate.assert_called_once_with(timeout=2)

    def test_manager_nonzero_exit_is_rejected(self):
        with patch('mumu_lifecycle.file_command',
                return_value=subprocess.CompletedProcess([], 7, b'boot-like', b'failure')):
            with self.assertRaisesRegex(RuntimeError, 'Command failed'):
                command(['MuMuManager.exe', 'info'])

    def test_diagnostic_timeout_records_wrapper_not_success(self):
        import mumu_lifecycle as m
        with patch.object(m,'MANAGER_WAIT_DIAGNOSTICS',True),patch.object(m,'MANAGER_WAIT_RECEIPTS',[]):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                file_command([sys.executable,'-c',"import time;print('ready',flush=True);time.sleep(2)"],.25)
            receipt=caught.exception.host_wait_diagnostic
            self.assertEqual(receipt['wait_kind'],'wrapper_process_handle')
            self.assertIsNone(receipt['exit_code_before_timeout'])
            self.assertIsNotNone(receipt['exit_code_after_termination'])
            self.assertGreater(receipt['samples'][-1]['stdout_bytes'],0)
            self.assertLess(receipt['elapsed_ms'],1000)

    def test_concurrent_timeout_diagnostics_keep_their_own_pid_and_output(self):
        from concurrent.futures import ThreadPoolExecutor
        def one(label):
            try:file_command([sys.executable,'-c',"import time;print(%r,flush=True);time.sleep(2)"%label],.3)
            except subprocess.TimeoutExpired as exc:return exc
            self.fail('expected bounded timeout')
        with ThreadPoolExecutor(max_workers=2) as pool:rows=list(pool.map(one,['left','right']))
        self.assertNotEqual(rows[0].host_wait_diagnostic['pid'],rows[1].host_wait_diagnostic['pid'])
        for row,label in zip(rows,['left','right']):self.assertEqual(row.output.strip(),label.encode())


if __name__ == '__main__':
    unittest.main()
