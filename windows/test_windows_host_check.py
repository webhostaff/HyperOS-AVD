import unittest
from unittest.mock import patch
import subprocess
from pathlib import Path
import windows_host_check as check


class HostCheckTests(unittest.TestCase):
    def test_windows_intel_is_blocked(self):
        for arch in ('AMD64', 'x86_64'):
            self.assertEqual(check.classify('Windows', arch), 'blocked_arm64_guest_on_intel_amd')

    def test_mac_arm_supported(self):
        self.assertEqual(check.classify('Darwin', 'arm64'), 'upstream_host_supported')

    def test_other_host_not_claimed_supported(self):
        self.assertEqual(check.classify('Linux', 'aarch64'), 'upstream_host_unvalidated')

    def test_missing_tool(self):
        self.assertFalse(check.run_tool(None, '-version')['ok'])

    @patch('windows_host_check.subprocess.run', side_effect=subprocess.TimeoutExpired('qemu', 20))
    def test_timeout(self, run):
        self.assertFalse(check.run_tool('qemu', '--version')['ok'])

    @patch('windows_host_check.subprocess.run')
    def test_tool_exit_code(self, run):
        run.return_value = subprocess.CompletedProcess(['tool'], 1, 'out', 'err')
        self.assertEqual(check.run_tool('tool'), {'ok': False, 'detail': 'out\nerr'})

    def test_explicit_sdk(self):
        self.assertEqual(check.sdk_root('/example/sdk'), Path('/example/sdk'))

    @patch('windows_host_check.run_tool', return_value={'ok': False, 'detail': 'missing'})
    def test_invalid_serial_rejected(self, run):
        with self.assertRaises(ValueError):
            check.collect(serial='unrelated-device')

    @patch('windows_host_check.run_tool')
    def test_guest_check_is_scoped(self, run):
        def answer(exe, *args):
            if args[-1] == 'get-state':
                return {'ok': True, 'detail': 'device'}
            if args[-1] == 'sys.boot_completed':
                return {'ok': True, 'detail': '1'}
            if args[-1] == 'ro.product.cpu.abi':
                return {'ok': True, 'detail': 'x86_64'}
            if args[-1] == 'com.google.android.apps.subscriptions.red':
                return {'ok': True, 'detail': 'package:/example/base.apk'}
            return {'ok': True, 'detail': ''}
        run.side_effect = answer
        result = check.collect(serial='emulator-5554')['existing_guest']
        self.assertTrue(result['google_one'])
        self.assertFalse(result['play_store'])
        self.assertEqual(result['boot']['detail'], '1')
        for call in run.call_args_list:
            if '-s' in call.args:
                self.assertEqual(call.args[2], 'emulator-5554')


if __name__ == '__main__':
    unittest.main()
