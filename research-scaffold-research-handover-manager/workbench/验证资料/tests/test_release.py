"""Regression checks for stale services and cached application assets."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import app
import launcher


class ReleaseTests(unittest.TestCase):
    def test_assets_disable_caching_and_identify_backend(self):
        client = TestClient(app)
        for url in ('/', '/client.js', '/style.css', '/api/instance'):
            response = client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(client.get('/api/instance').json()['release'], 'research-scaffold-2.0')

    def test_stale_runtime_is_not_reused(self):
        previous_cwd = Path.cwd()
        self.addCleanup(os.chdir, previous_cwd)
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ):
            data = Path(directory)
            (data / 'local-port').write_text('12345')
            with patch.object(launcher, 'DATA', data), \
                 patch.object(launcher, 'instance_token', return_value=launcher.DATA_TOKEN + '-previous'), \
                 patch.object(launcher, 'open_page') as open_page:
                with self.assertRaisesRegex(RuntimeError, '旧版工作台仍在运行'):
                    launcher.serve()
                open_page.assert_not_called()

    def test_changed_assets_change_runtime_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'launcher.py').write_bytes(Path(launcher.__file__).read_bytes())
            (root / 'requirements.txt').write_text('')
            static = root / 'static'
            static.mkdir()
            asset = static / 'client.js'
            asset.write_text('first build')
            command = [sys.executable, '-c', 'import launcher; print(launcher.TOKEN)']
            first = subprocess.check_output(command, cwd=root)
            asset.write_text('updated build')
            second = subprocess.check_output(command, cwd=root)
            self.assertNotEqual(first, second)
