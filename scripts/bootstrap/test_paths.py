"""Render environment templates in a sandbox; never load live shell startup files.

Run with: python3 -m unittest discover -s scripts/bootstrap -p 'test_paths.py' -v
Requires chezmoi, Nushell, and Python 3.11+; no apply/install or network access.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[2]
NUSHELL = ROOT / 'home/dot_config/nushell'


class PathTests(unittest.TestCase):
    def setUp(self):
        self.nu = shutil.which('nu')
        self.chezmoi = shutil.which('chezmoi')
        if not self.nu or not self.chezmoi:
            self.fail('PATH tests require both nu and chezmoi')
        self.temporary = tempfile.TemporaryDirectory(prefix='bootstrap paths ')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.home = self.root / 'home with spaces'
        self.home.mkdir()
        self.source = self.root / 'source'
        (self.source / '.chezmoidata').mkdir(parents=True)
        (self.source / '.chezmoitemplates').mkdir()
        for name in ('env.yml', 'mise.yml'):
            shutil.copyfile(ROOT / 'home/.chezmoidata' / name,
                            self.source / '.chezmoidata' / name)
        shutil.copyfile(ROOT / 'home/.chezmoitemplates/env',
                        self.source / '.chezmoitemplates/env')
        self.config = self.root / 'chezmoi.toml'
        self.config.write_text('')
        self.process_env = os.environ.copy()
        for key in list(self.process_env):
            if key.startswith('XDG_') or key in ('NU_LIB_DIRS', 'NU_PLUGIN_DIRS'):
                del self.process_env[key]
        self.process_env.update({
            'HOME': str(self.home),
            'USERPROFILE': str(self.home),
            'APPDATA': str(self.root / 'app data'),
            'LOCALAPPDATA': str(self.root / 'local app data'),
            'XDG_CONFIG_HOME': str(self.root / 'config'),
            'XDG_CACHE_HOME': str(self.root / 'cache'),
            'XDG_DATA_HOME': str(self.root / 'data'),
            'XDG_STATE_HOME': str(self.root / 'state'),
        })
        self.data = json.loads(self.render('{{ .env | toJson }}'))
        self.xdg = self.root / 'xdg.nu'
        self.xdg.write_text(self.render((NUSHELL / 'env/xdg.nu.tmpl').read_text()))
        self.dev = self.root / 'dev.nu'
        self.dev.write_text(self.render((NUSHELL / 'env/dev.nu.tmpl').read_text()))
        self.os_module = self.root / 'os.nu'
        shutil.copyfile(NUSHELL / 'config/os.nu', self.os_module)

    def render(self, template, target_os='darwin', extra_data=None):
        overrides = {'chezmoi': {'homeDir': str(self.home), 'os': target_os}}
        if extra_data:
            overrides.update(extra_data)
        result = subprocess.run([
            self.chezmoi, '--config', str(self.config),
            '--source', str(self.source), '--destination', str(self.home),
            '--cache', str(self.root / 'chezmoi cache'),
            '--persistent-state', str(self.root / 'chezmoi-state.boltdb'),
            '--override-data', json.dumps(overrides), 'execute-template',
        ], input=template, text=True, capture_output=True, env=self.process_env,
            cwd=self.root, check=True)
        return result.stdout

    def run_nu(self, code):
        script = self.root / 'test.nu'
        script.write_text(code)
        result = subprocess.run([self.nu, '--no-config-file', str(script)],
                                text=True, capture_output=True, env=self.process_env,
                                cwd=self.root, check=True)
        return json.loads(result.stdout)

    def source_env(self):
        keys = ' '.join(self.data['xdg'])
        return (f'hide-env --ignore-errors {keys}\n'
                f'source {json.dumps(str(self.xdg))}\n'
                f'source {json.dumps(str(self.dev))}\n')

    def configured_paths(self):
        paths = []
        for key in self.data['path']:
            parts = self.data['dev'].get(key, self.data['xdg'].get(key))
            self.assertIsNotNone(parts, f'Unknown env.path entry: {key}')
            path = self.home.joinpath(*parts)
            if key == 'CARGO_HOME':
                path /= 'bin'
            paths.append(str(path))
        return list(dict.fromkeys(paths))

    def test_xdg_defaults_come_from_shared_data(self):
        keys = ' '.join(self.data['xdg'])
        result = self.run_nu(self.source_env() + f'$env | select {keys} | to json')
        expected = {key: str(self.home.joinpath(*parts))
                    for key, parts in self.data['xdg'].items()}
        self.assertEqual(result, expected)

    def test_xdg_nonempty_inherited_values_are_preserved(self):
        inherited = {key: str(self.root / 'inherited dirs' / key)
                     for key in self.data['xdg']}
        assignments = '\n'.join(f'$env.{key} = {json.dumps(value)}'
                                for key, value in inherited.items())
        keys = ' '.join(inherited)
        result = self.run_nu(assignments + '\n'
                             + f'source {json.dumps(str(self.xdg))}\n'
                             + f'source {json.dumps(str(self.dev))}\n'
                             + f'{{ xdg: ($env | select {keys}), paths: $env.PATH }} | to json')
        self.assertEqual(result['xdg'], inherited)
        self.assertEqual(result['paths'][0], inherited['XDG_BIN_HOME'])
        self.assertNotIn(str(self.home / '.local/bin'), result['paths'])

    def test_xdg_empty_values_use_defaults(self):
        assignments = '\n'.join(f'$env.{key} = ""' for key in self.data['xdg'])
        keys = ' '.join(self.data['xdg'])
        result = self.run_nu(assignments + '\n'
                             + f'source {json.dumps(str(self.xdg))}\n'
                             + f'$env | select {keys} | to json')
        self.assertEqual(result, {key: str(self.home.joinpath(*parts))
                                  for key, parts in self.data['xdg'].items()})

    def test_dev_fallback_matches_mise_for_each_target(self):
        template = (ROOT / 'home/dot_config/mise/config.toml.tmpl').read_text()
        for target_os in ('darwin', 'linux', 'windows'):
            with self.subTest(target_os=target_os):
                self.dev.write_text(self.render((NUSHELL / 'env/dev.nu.tmpl').read_text(),
                                                target_os=target_os))
                mise = tomllib.loads(self.render(template, target_os=target_os))
                mise_paths = [str(Path(path)) for path in mise['env'][0]['_']['path']]
                result = self.run_nu('$env.PATH = []\n' + self.source_env()
                                     + '$env.PATH | to json')
                self.assertEqual(result, mise_paths)
                self.assertEqual(result, self.configured_paths())

    def test_dev_fallback_deduplicates_and_is_idempotent(self):
        configured = self.configured_paths()
        inherited = [str(self.root / 'tool manager/shims'), configured[0],
                     str(self.root / 'system bin'), str(self.root / 'tool manager/shims')]
        result = self.run_nu(f'$env.PATH = {json.dumps(inherited)}\n'
                             + self.source_env() + 'let first = $env.PATH\n'
                             + f'source {json.dumps(str(self.dev))}\n'
                             + '{ first: $first, second: $env.PATH } | to json')
        expected = list(dict.fromkeys(configured + inherited))
        self.assertEqual(result['first'], expected)
        self.assertEqual(result['second'], expected)

    def test_env_path_list_drives_both_consumers(self):
        keys = ['UV_TOOL_BIN_DIR', 'CARGO_HOME', 'XDG_BIN_HOME', 'UV_TOOL_BIN_DIR']
        extra_data = {'env': {'path': keys}}
        self.dev.write_text(self.render((NUSHELL / 'env/dev.nu.tmpl').read_text(),
                                        extra_data=extra_data))
        template = (ROOT / 'home/dot_config/mise/config.toml.tmpl').read_text()
        mise = tomllib.loads(self.render(template, extra_data=extra_data))
        mise_paths = list(dict.fromkeys(str(Path(path))
                                       for path in mise['env'][0]['_']['path']))
        result = self.run_nu('$env.PATH = []\n' + self.source_env() + '$env.PATH | to json')
        self.assertEqual(result, mise_paths)
        self.assertEqual(len(result), 3)

    def test_cargo_executable_bin_is_on_path_not_cargo_home(self):
        self.assertIn('CARGO_HOME', self.data['path'])
        result = self.run_nu('$env.PATH = []\n' + self.source_env() + '$env.PATH | to json')
        cargo_home = self.home.joinpath(*self.data['dev']['CARGO_HOME'])
        self.assertIn(str(cargo_home / 'bin'), result)
        self.assertNotIn(str(cargo_home), result)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS-specific PATH initialization')
    def test_os_macos_preserves_inherited_precedence_and_adds_missing_defaults(self):
        defaults = ['/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin']
        cases = [[], ['/custom/shims', '/usr/bin', '/custom/bin', '/bin'],
                 ['/custom/bin', '/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin']]
        for inherited in cases:
            with self.subTest(inherited=inherited):
                result = self.run_nu(f'use {json.dumps(str(self.os_module))} init-os-env\n'
                                     + f'$env.PATH = {json.dumps(inherited)}\n'
                                     + 'let first = (init-os-env)\nload-env $first\n'
                                     + '{ first: $first.PATH, second: (init-os-env).PATH } | to json')
                expected = list(dict.fromkeys(inherited + defaults))
                self.assertEqual(result['first'], expected)
                self.assertEqual(result['second'], expected)


if __name__ == '__main__':
    unittest.main()
