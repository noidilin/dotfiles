"""Render, wrapper and dry-run checks against scratch homes; never live apply."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / 'scripts/theme/fixtures'


@unittest.skipUnless(shutil.which('chezmoi'), 'chezmoi required for integration checks')
class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='achroma integration spaces ')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.destination = self.root / 'home'
        self.destination.mkdir()
        self.source = self.root / 'source'
        self.source.mkdir()
        for directory in ('.chezmoidata', '.chezmoitemplates', 'dot_config/achroma'):
            shutil.copytree(ROOT / 'home' / directory, self.source / directory,
                            ignore=shutil.ignore_patterns('__pycache__'))
        for filename in ('.chezmoiignore', '.chezmoiremove'):
            shutil.copyfile(ROOT / 'home' / filename, self.source / filename)
        self.config = self.root / 'chezmoi.json'
        self.config.write_text(json.dumps({'data': {'osId': 'darwin', 'archEnv': '', 'isWsl': False}}))
        self.command = ['chezmoi', '--source', str(self.source), '--destination', str(self.destination),
            '--config', str(self.config), '--cache', str(self.root / 'cache'),
            '--persistent-state', str(self.root / 'state.boltdb'), '--refresh-externals=never', '--no-tty']

    def render(self, path, osname='darwin'):
        return subprocess.check_output([*self.command, '--override-data', json.dumps({'chezmoi': {'os': osname}}),
                                        'execute-template', '-f', str(path)])

    def test_all_palette_dependent_renders_match_before_extraction(self):
        # Pin this compatibility check to Achroma even if the personal selector changes.
        (self.source / '.chezmoidata/theme.yml').write_text('theme:\n  source: achroma\n')
        baseline = self.root / 'baseline source'
        shutil.copytree(self.source, baseline)
        (baseline / '.chezmoidata/achroma.json').unlink()
        shutil.copyfile(FIXTURES / 'legacy-colors.yml', baseline / '.chezmoidata/colors.yml')
        # Compare identical personal templates with old YAML versus new snapshot data.
        # This includes any unrelated local edits without baking them into fixtures.
        paths = sorted(path for path in (ROOT / 'home').rglob('*.tmpl')
                       if 'includeTemplate "theme-palettes"' in path.read_text())
        self.assertTrue(paths, 'No personal theme consumers discovered')
        for path in paths:
            with self.subTest(source=str(path.relative_to(ROOT))):
                command = [*self.command, '--override-data', '{"chezmoi":{"os":"darwin"}}',
                           'execute-template', '-f', str(path)]
                current = subprocess.check_output(command)
                previous = subprocess.check_output([*command, '--source', str(baseline)])
                self.assertTrue(current.strip(), 'Consumer must render substantive output')
                self.assertEqual(current, previous)

    def test_rendered_snapshot_equals_committed_adapter(self):
        output = self.render(ROOT / 'home/dot_config/achroma/snapshot.json.tmpl')
        self.assertEqual(json.loads(output), json.loads((ROOT / 'home/.chezmoidata/achroma.json').read_text()))

    def test_current_explicitly_ignored_even_if_source_pointer_added(self):
        achroma = self.destination / '.config/achroma'
        (achroma / 'variants/light').mkdir(parents=True)
        (achroma / 'current').symlink_to('variants/light', target_is_directory=True)
        # Prove ignore behavior, not merely the absence of a source entry today.
        (self.source / 'dot_config/achroma/symlink_current').write_text('variants/dark')
        ignored = subprocess.check_output([*self.command, 'ignored']).decode()
        self.assertIn('.config/achroma/current', ignored)
        managed = subprocess.check_output([*self.command, 'managed']).decode()
        self.assertNotIn('.config/achroma/current', managed)
        output = subprocess.check_output([*self.command, '--dry-run', '--verbose', 'apply', '--exclude=scripts',
                                           str(achroma)]).decode()
        self.assertNotIn('symlink_current', output)
        self.assertEqual(os.readlink(achroma / 'current'), 'variants/light')

    def test_fresh_offline_diff_without_release_or_cache(self):
        (self.destination / '.config/achroma').mkdir(parents=True)
        output = subprocess.check_output([*self.command, '--use-builtin-diff', 'diff', '--recursive', '--exclude=scripts',
                                         str(self.destination / '.config/achroma')]).decode()
        self.assertIn('snapshot.json', output)
        self.assertFalse((self.destination / '.local/share/achroma').exists())

    def test_bash_wrappers_capture_xdg_before_mise_and_disable_install(self):
        config = self.root / 'custom config'
        data = self.root / 'custom data'
        cache = self.root / 'custom cache'
        tools = self.root / 'bin'
        tools.mkdir()
        stub = tools / 'mise'
        stub.write_text('''#!/usr/bin/env bash
set -euo pipefail
[[ "$MISE_AUTO_INSTALL" == 0 && "$MISE_EXEC_AUTO_INSTALL" == 0 ]]
[[ "$1" == exec && "$2" == python@latest && "$3" == -- && "$4" == python ]]
shift 4
export XDG_CONFIG_HOME=/wrong/config XDG_DATA_HOME=/wrong/data XDG_CACHE_HOME=/wrong/cache
exec "$REAL_PYTHON" "$@"
''')
        stub.chmod(0o755)
        (config / 'achroma').mkdir(parents=True)
        (config / 'achroma/install.py').write_text('''import json, os, sys
from pathlib import Path
assert os.environ['XDG_DATA_HOME'] == '/wrong/data'
Path(os.environ['CAPTURE']).write_text(json.dumps(sys.argv[1:]))
''')
        env = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ['PATH'],
                   XDG_CONFIG_HOME=str(config), XDG_DATA_HOME=str(data), XDG_CACHE_HOME=str(cache),
                   REAL_PYTHON=sys.executable, CAPTURE=str(self.root / 'captured.json'))
        for platform, osname in (('arch', 'linux'), ('darwin', 'darwin')):
            with self.subTest(platform=platform):
                path = ROOT / f'home/.chezmoiscripts/{platform}/run_after_45-install-achroma.sh.tmpl'
                script = self.root / f'{platform}.sh'
                script.write_bytes(self.render(path, osname))
                subprocess.run(['bash', '-n', str(script)], check=True)
                subprocess.run(['bash', str(script)], env=env, check=True)
                self.assertEqual(json.loads((self.root / 'captured.json').read_text()),
                    ['install', '--snapshot', str(config / 'achroma/snapshot.json'),
                     '--data', str(data), '--cache', str(cache / 'achroma')])

    def test_windows_wrapper_render(self):
        path = ROOT / 'home/.chezmoiscripts/windows/run_after_45-install-achroma.ps1.tmpl'
        output = self.render(path, 'windows').decode()
        for expected in ('$env:XDG_CONFIG_HOME', '$env:XDG_DATA_HOME', '$env:XDG_CACHE_HOME',
                         "$env:MISE_AUTO_INSTALL = '0'", "$env:MISE_EXEC_AUTO_INSTALL = '0'",
                         'finally', '--data $data --cache $cache', 'python@latest'):
            self.assertIn(expected, output)
        self.assertNotIn('USERPROFILE', output)
        self.assertNotIn('build.py', output)

    def test_carapace_styles_follow_current_variant(self):
        source = self.source / 'dot_config/carapace'
        source.mkdir()
        shutil.copyfile(ROOT / 'home/dot_config/carapace/symlink_styles.json',
                        source / 'symlink_styles.json')
        config = self.destination / '.config'
        achroma = config / 'achroma'
        styles = config / 'carapace/styles.json'
        variants = [achroma / 'variants' / name / 'carapace.json' for name in ('dark', 'light')]
        for path in (styles, *variants):
            path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([*self.command, 'apply', '--exclude=scripts', str(styles),
                        *map(str, variants)], check=True)

        current = achroma / 'current'
        self.assertTrue(styles.is_symlink())
        for variant in variants:
            with self.subTest(variant=variant.parent.name):
                current.symlink_to(variant.parent.relative_to(achroma), target_is_directory=True)
                self.assertEqual(styles.resolve(strict=True), variant.resolve())
                self.assertEqual(json.loads(styles.read_text()), json.loads(variant.read_text()))
                current.unlink()

    @unittest.skipUnless(shutil.which('nu'), 'Nushell required for shell checks')
    def test_nushell_stylus_commands_load(self):
        path = ROOT / 'home/dot_config/nushell/autoload/commands/colors.nu'
        command = (f'source "{path}"; scope commands | where name =~ "^(stylus-|style-carapace$)"'
                   ' | get name | sort | to json')
        result = subprocess.check_output(['nu', '--no-config-file', '-c', command])
        self.assertEqual(json.loads(result), ['stylus-check', 'stylus-examine', 'stylus-repair', 'stylus-run'])


if __name__ == '__main__':
    unittest.main()
