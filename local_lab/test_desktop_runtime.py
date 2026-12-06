"""Unit checks for the Desktop adapter that do not require Docker."""
import io
import ipaddress
import unittest
from contextlib import redirect_stdout
from unittest.mock import call, patch

from desktop_runtime import KEY, bird_conf, cleanup, select_pool


class DesktopTests(unittest.TestCase):
    def test_pool_does_not_overlap(self):
        current = [ipaddress.ip_network('198.18.0.0/16'), ipaddress.ip_network('fd00::/8')]
        self.assertEqual(str(select_pool(current)), '10.243.128.0/21')

    def test_bird_uses_only_data_interfaces(self):
        cfg = bird_conf('198.18.0.2', [(1, '198.18.2.2')])
        self.assertIn('router id 198.18.0.2;', cfg)
        self.assertIn('interface "sl1"', cfg)
        self.assertIn('neighbors { 198.18.2.2; }', cfg)
        self.assertNotIn('eth0', cfg)

    @patch('desktop_runtime.call')
    def test_cleanup_only_label_owned_resources(self, cmd):
        run = 'stn-123456abcdef'
        label = f'label={KEY}={run}'
        cmd.side_effect = ['owned-container\n', 'owned-network\n', '', '', '', '']
        with redirect_stdout(io.StringIO()):
            cleanup(run)
        self.assertEqual(cmd.call_args_list, [
            call('container', 'ls', '-a', '-q', '--filter', label),
            call('network', 'ls', '-q', '--filter', label),
            call('container', 'rm', '-f', 'owned-container'),
            call('network', 'rm', 'owned-network'),
            call('container', 'ls', '-a', '-q', '--filter', label),
            call('network', 'ls', '-q', '--filter', label),
        ])

    @patch('desktop_runtime.call')
    def test_cleanup_rejects_non_exact_id(self, cmd):
        with self.assertRaises(ValueError):
            cleanup('stn-*')
        cmd.assert_not_called()


if __name__ == '__main__':
    unittest.main()
