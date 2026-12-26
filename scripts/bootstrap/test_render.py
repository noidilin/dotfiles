"""Render platform bootstrap templates in scratch homes; parse, never run them."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
PLATFORMS = {
    'darwin': {'os': 'darwin', 'osId': 'darwin', 'archEnv': '', 'isWsl': False, 'shell': 'bash'},
    'windows': {'os': 'windows', 'osId': 'windows', 'archEnv': '', 'isWsl': False, 'shell': 'pwsh'},
    'arch-native': {'os': 'linux', 'osId': 'linux-arch', 'archEnv': 'native', 'isWsl': False, 'shell': 'bash'},
    'arch-wsl': {'os': 'linux', 'osId': 'linux-arch', 'archEnv': 'wsl', 'isWsl': True, 'shell': 'bash'},
}


@unittest.skipUnless(shutil.which('chezmoi'), 'chezmoi required for render checks')
class BootstrapRenderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='bootstrap render spaces ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / 'source'
        self.destination = self.root / 'home'
        self.destination.mkdir()
        shutil.copytree(ROOT / 'home', self.source, symlinks=True,
                        ignore=shutil.ignore_patterns('__pycache__', '.DS_Store'))
        config = self.root / 'config.json'
        config.write_text('{}')
        self.environment = dict(os.environ, HOME=str(self.destination), USERPROFILE=str(self.destination),
                                XDG_CONFIG_HOME=str(self.destination / '.config'),
                                XDG_DATA_HOME=str(self.destination / '.local/share'),
                                XDG_CACHE_HOME=str(self.destination / '.cache'))
        self.command = ['chezmoi', '--source', str(self.source), '--destination', str(self.destination),
                        '--config', str(config), '--cache', str(self.root / 'cache'),
                        '--persistent-state', str(self.root / 'state.boltdb'),
                        '--refresh-externals=never', '--no-tty']

    def render(self, path, platform):
        data = {key: value for key, value in platform.items() if key != 'os'}
        data['chezmoi'] = {
            'os': platform['os'], 'osRelease': {'id': 'arch'},
            'kernel': {'osrelease': 'microsoft-standard-WSL2' if platform['isWsl'] else 'generic'},
            'homeDir': str(self.destination),
        }
        return subprocess.check_output([*self.command, '--override-data', json.dumps(data),
                                        'execute-template', '-f', str(path)], env=self.environment)

    def script_paths(self, name):
        directory = name if name in ('darwin', 'windows') else 'arch'
        paths = sorted((self.source / '.chezmoiscripts' / directory).rglob('*.tmpl'))
        if directory == 'arch':
            excluded = 'wsl' if name == 'arch-native' else 'native'
            paths = [path for path in paths if excluded not in path.relative_to(
                self.source / '.chezmoiscripts/arch').parts]
        self.assertTrue(paths, f'No bootstrap scripts discovered for {name}')
        return paths

    def rendered_scripts(self, name):
        for path in self.script_paths(name):
            with self.subTest(platform=name, source=str(path.relative_to(self.source))):
                output = self.render(path, PLATFORMS[name])
                self.assertTrue(output.strip(), 'Active platform script must not render empty')
                # Output is only saved for syntax parsing, never executed.
                target = self.root / name / path.relative_to(self.source).with_suffix('')
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(output)
                yield target

    def test_config_and_ignore_render_for_every_platform(self):
        for name, platform in PLATFORMS.items():
            with self.subTest(platform=name):
                output = self.render(self.source / '.chezmoi.toml.tmpl', platform)
                config = tomllib.loads(output.decode())
                for key, value in platform.items():
                    if key != 'os':
                        self.assertEqual(config['data'][key], value)
                self.assertTrue(config['scriptEnv'])
                for value in config['scriptEnv'].values():
                    self.assertTrue(value.startswith(str(self.destination) + '/'), value)
                self.assertEqual(config.get('onepassword', {}).get('command'),
                                 'op.exe' if platform['isWsl'] else None)
                ignored = self.render(self.source / '.chezmoiignore', platform).decode().splitlines()
                self.assertIn('.config/achroma/current', ignored)
                for directory in ('arch', 'darwin', 'windows'):
                    pattern = f'.chezmoiscripts/{directory}/**'
                    self.assertEqual(pattern in ignored, directory != (
                        'arch' if platform['os'] == 'linux' else platform['os']))
                if platform['os'] == 'linux':
                    excluded = 'wsl' if name == 'arch-native' else 'native'
                    self.assertIn(f'.chezmoiscripts/arch/{excluded}/**', ignored)

    @unittest.skipUnless(shutil.which('bash'), 'bash required for syntax checks')
    def test_all_active_bash_scripts_render_and_parse(self):
        for name in ('darwin', 'arch-native', 'arch-wsl'):
            for path in self.rendered_scripts(name):
                with self.subTest(platform=name, source=str(path.relative_to(self.root))):
                    subprocess.run(['bash', '-n', str(path)], env=self.environment, check=True)
        for path in sorted((ROOT / 'init').glob('*.sh')):
            with self.subTest(source=str(path.relative_to(ROOT))):
                subprocess.run(['bash', '-n', str(path)], env=self.environment, check=True)

    def test_all_active_windows_scripts_render(self):
        for _ in self.rendered_scripts('windows'):
            pass

    @unittest.skipUnless(shutil.which('pwsh'), 'PowerShell required for syntax checks (required in CI)')
    def test_all_active_powershell_scripts_parse_without_execution(self):
        parser = self.root / 'parse.ps1'
        parser.write_text('''param([string]$Path)
$tokens = $null
$parseErrors = $null
$null = [System.Management.Automation.Language.Parser]::ParseFile($Path, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -gt 0) {
    $parseErrors | ForEach-Object { [Console]::Error.WriteLine($_.ToString()) }
    exit 1
}
''')
        paths = [*self.rendered_scripts('windows'), *sorted((ROOT / 'init').glob('*.ps1'))]
        for path in paths:
            with self.subTest(source=str(path)):
                subprocess.run(['pwsh', '-NoLogo', '-NoProfile', '-NonInteractive',
                                '-File', str(parser), str(path)], env=self.environment, check=True)


if __name__ == '__main__':
    unittest.main()
