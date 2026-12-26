"""Exercise setup scripts only in scratch homes, with package commands mocked."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
HOME_SOURCE = ROOT / 'home'
LIB = HOME_SOURCE / '.chezmoitemplates/scripts'


class ScratchSetup(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='setup regression spaces ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / 'home'
        self.home.mkdir()
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.log = self.root / 'commands.log'
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                        PATH=str(self.bin), COMMAND_LOG=str(self.log), DOTFILES_STRICT='0')
        for variable in ('QUERY_FAIL', 'UPDATE_FAIL', 'MISSING_TOOL', 'MISE_FAIL'):
            self.env[variable] = '0'

    def stub(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/bash\n' + body)
        path.chmod(0o755)

    def run_bash(self, text, **environment):
        return subprocess.run([shutil.which('bash'), '-c', text], env=dict(self.env, **environment),
                              text=True, capture_output=True, cwd=self.root)

    def mock_packages(self):
        self.stub('sudo', 'exec "$@"\n')
        self.stub('brew', '''printf '%s\\n' "brew $*" >> "$COMMAND_LOG"
case "$1" in
  update) exit "$UPDATE_FAIL" ;;
  list) exit "$QUERY_FAIL" ;;
  install) [[ "${*: -1}" != bad ]] ;;
esac
''')
        for name in ('pacman', 'yay'):
            self.stub(name, '''printf '%s\\n' "$0 $*" >> "$COMMAND_LOG"
case "$1" in
  -Qq|-Qm) exit "$QUERY_FAIL" ;;
  -Syu) exit "$UPDATE_FAIL" ;;
  --version) echo 'mock 1.0' ;;
  -S) [[ "${*: -1}" != bad ]] ;;
esac
''')
        self.stub('mise', '''printf '%s\\n' "mise $*" >> "$COMMAND_LOG"
if [[ "$1" == install ]]; then exit "$MISE_FAIL"; fi
if [[ "${*: -1}" == --version ]]; then
  [[ "$MISSING_TOOL" == 0 ]] || exit 1
  echo 'mock 1.0'
  exit 0
fi
case "$*" in
  *--list|*--json|'exec -- uv tool list') exit "$QUERY_FAIL" ;;
esac
[[ "${*: -1}" != bad ]]
''')
        # No real jq or package executable can be reached through this PATH.
        self.stub('jq', 'exit "$QUERY_FAIL"\n')


@unittest.skipUnless(shutil.which('bash'), 'bash required')
class BashSymlinkTests(ScratchSetup):
    def setUp(self):
        super().setUp()
        for name in ('dirname', 'mkdir', 'mktemp', 'mv', 'readlink', 'ln'):
            os.symlink(shutil.which(name), self.bin / name)
        self.source = self.home / 'source with spaces'
        self.source.mkdir()
        (self.source / 'source-data').write_text('source stays intact')
        self.target = self.home / 'target with spaces'

    def link(self, source=None, target=None):
        return self.run_bash(
            f'source {shlex.quote(str(LIB / "lib/bash/symlinks.sh"))}\n'
            f'create_symlink_safe {shlex.quote(str(target or self.target))} '
            f'{shlex.quote(str(source or self.source))}')

    def test_real_directory_is_backed_up_and_second_run_is_benign(self):
        self.target.mkdir()
        (self.target / 'precious').write_text('keep me')
        first = self.link()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.target.resolve(), self.source.resolve())
        backups = list(self.home.glob('target with spaces.chezmoi-backup.*/original/precious'))
        self.assertEqual([path.read_text() for path in backups], ['keep me'])
        second = self.link()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn('Already linked', second.stdout)
        self.assertEqual(len(list(self.home.glob('*.chezmoi-backup.*'))), 1)

    def test_file_and_dangling_link_are_preserved_in_backups(self):
        self.target.write_text('original file')
        self.assertEqual(self.link().returncode, 0)
        self.target.unlink()
        self.target.symlink_to(self.home / 'missing old source')
        self.assertEqual(self.link().returncode, 0)
        originals = list(self.home.glob('*.chezmoi-backup.*/original'))
        self.assertTrue(any(path.is_file() and path.read_text() == 'original file' for path in originals))
        self.assertTrue(any(path.is_symlink() and os.readlink(path).endswith('missing old source')
                            for path in originals))

    def test_failed_link_restores_original(self):
        self.target.mkdir()
        (self.target / 'precious').write_text('keep me')
        (self.bin / 'ln').unlink()
        self.stub('ln', 'exit 17\n')
        result = self.link()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.target.is_symlink())
        self.assertEqual((self.target / 'precious').read_text(), 'keep me')

    def test_missing_source_and_overlapping_source_leave_original_intact(self):
        self.target.mkdir()
        original = self.target / 'precious'
        original.write_text('keep me')
        for source in (self.home / 'missing', original):
            with self.subTest(source=source):
                self.assertNotEqual(self.link(source=source).returncode, 0)
                self.assertEqual(original.read_text(), 'keep me')
                self.assertEqual(list(self.home.glob('*.chezmoi-backup.*')), [])

    def test_home_prefix_expands_without_evaluating_shell_content(self):
        malicious = 'literal $(touch PWNED); `touch ALSO_PWNED`'
        target = '$HOME/' + malicious
        result = self.link(target=target, source='${HOME}/source with spaces')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.home / malicious).is_symlink())
        self.assertFalse((self.root / 'PWNED').exists())
        self.assertFalse((self.root / 'ALSO_PWNED').exists())


@unittest.skipUnless(shutil.which('bash'), 'bash required')
class BashPackagePolicyTests(ScratchSetup):
    def setUp(self):
        super().setUp()
        self.mock_packages()

    def harness(self, manager, body, **environment):
        includes = [LIB / 'lib/bash/common.sh', LIB / 'error-policy.sh',
                    LIB / f'lib/bash/{manager}.sh']
        return self.run_bash('set -euo pipefail\n' + ''.join(
            f'source {shlex.quote(str(path))}\n' for path in includes) + body + '\nfinish_install',
            **environment)

    def test_best_effort_reports_failure_after_attempting_later_packages(self):
        for manager in ('brew', 'pacman', 'yay', 'cargo', 'pnpm', 'uv'):
            with self.subTest(manager=manager):
                function = 'uv_install_tool' if manager == 'uv' else f'{manager}_install_package'
                result = self.harness(manager, f'{function} bad\n{function} good')
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn('installed=1 skipped=0 failed=1', result.stdout)
                self.assertIn(f'{manager}:bad', result.stdout)

    def test_success_and_empty_package_queries_are_not_failures(self):
        for manager in ('brew', 'pacman', 'yay', 'cargo', 'pnpm', 'uv'):
            with self.subTest(manager=manager):
                function = 'uv_install_tool' if manager == 'uv' else f'{manager}_install_package'
                result = self.harness(manager, f'{function} good')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('failed=0', result.stdout)

    def test_query_and_update_errors_are_not_silently_successful(self):
        for manager in ('brew', 'pacman', 'yay', 'cargo', 'pnpm', 'uv'):
            with self.subTest(manager=manager):
                function = 'uv_install_tool' if manager == 'uv' else f'{manager}_install_package'
                result = self.harness(manager, f'{function} good', QUERY_FAIL='1')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f'{manager}:list', result.stdout)
        for manager, function in (('brew', 'brew_update_once'), ('pacman', 'pacman_upgrade_once')):
            with self.subTest(update=manager):
                result = self.harness(manager, f'{function}\n{manager}_install_package good', UPDATE_FAIL='1')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('installed=1', result.stdout)

    def test_cargo_and_uv_detect_installed_packages_without_ripgrep(self):
        self.stub('mise', "echo 'present v1.2.3:'\n")
        for manager in ('cargo', 'uv'):
            with self.subTest(manager=manager):
                function = 'uv_install_tool' if manager == 'uv' else 'cargo_install_package'
                result = self.harness(manager, f'{function} present')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('installed=0 skipped=1 failed=0', result.stdout)

    def test_strict_mode_stops_at_first_failure(self):
        result = self.harness('cargo', 'cargo_install_package bad\ncargo_install_package good',
                              DOTFILES_STRICT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('cargo install good', self.log.read_text())


@unittest.skipUnless(shutil.which('chezmoi') and shutil.which('bash'), 'chezmoi and bash required')
class RenderedSetupTests(ScratchSetup):
    def setUp(self):
        super().setUp()
        self.mock_packages()
        self.source = self.root / 'source'
        self.source.mkdir()
        for directory in ('.chezmoidata', '.chezmoitemplates'):
            shutil.copytree(HOME_SOURCE / directory, self.source / directory)
        self.config = self.root / 'config.json'
        self.config.write_text('{}')

    def render(self, relative, platform='darwin', extra=None):
        data = {'chezmoi': {'os': 'linux' if platform.startswith('arch') else platform,
                            'homeDir': str(self.home)},
                'osId': 'linux-arch' if platform.startswith('arch') else platform,
                'archEnv': 'wsl' if platform == 'arch/wsl' else 'native'}
        data.update(extra or {})
        command = [shutil.which('chezmoi'), '--source', str(self.source), '--destination', str(self.home),
                   '--config', str(self.config), '--cache', str(self.root / 'cache'),
                   '--persistent-state', str(self.root / 'state.boltdb'), '--refresh-externals=never',
                   '--no-tty', '--override-data', json.dumps(data), 'execute-template', '-f',
                   str(HOME_SOURCE / '.chezmoiscripts' / relative)]
        result = subprocess.run(command, env=self.env, text=True, capture_output=True, cwd=self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_mise_install_failure_and_missing_prerequisites_propagate(self):
        (self.home / '.config/mise').mkdir(parents=True)
        (self.home / '.config/mise/config.toml').write_text('[tools]\n')
        for platform in ('darwin', 'arch'):
            with self.subTest(platform=platform):
                script = self.render(f'{platform}/run_onchange_after_20-mise-tools.sh.tmpl', platform)
                self.assertNotEqual(self.run_bash(script, MISE_FAIL='1').returncode, 0)
                for number, manager in ((21, 'cargo'), (22, 'pnpm'), (23, 'uv')):
                    package_script = self.render(
                        f'{platform}/run_onchange_after_{number}-{manager}-pkgs.sh.tmpl', platform)
                    self.assertNotEqual(self.run_bash(package_script, MISSING_TOOL='1').returncode, 0)
                    (self.bin / 'mise').rename(self.bin / 'unavailable-mise')
                    try:
                        self.assertNotEqual(self.run_bash(package_script).returncode, 0)
                    finally:
                        (self.bin / 'unavailable-mise').rename(self.bin / 'mise')

    def test_all_package_wrappers_finalize_best_effort_failures(self):
        packages = {'common': {
            'a': {'brew': 'bad', 'pacman': 'bad', 'aur': 'bad'},
            'b': {'brew': 'good', 'pacman': 'good', 'aur': 'good'}},
            'brew': ['bad', 'good'], 'cargo': ['bad', 'good'], 'pnpm': ['bad', 'good'],
            'uv': ['bad', 'good'], 'pacman': {'common': ['bad', 'good'], 'native': [], 'wsl': []},
            'yay': {'common': ['bad', 'good'], 'native': [], 'wsl': []}}
        for platform in ('darwin', 'arch'):
            paths = sorted((HOME_SOURCE / '.chezmoiscripts' / platform).rglob('*.sh.tmpl'))
            for path in paths:
                if 'error-policy.sh' not in path.read_text():
                    continue
                variant = f'arch/{path.parent.name}' if path.parent.name in ('native', 'wsl') else platform
                with self.subTest(path=path.name, platform=variant):
                    script = self.render(str(path.relative_to(HOME_SOURCE / '.chezmoiscripts')),
                                         variant, {'pkgs': packages})
                    result = self.run_bash(script)
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertRegex(result.stdout, r'Summary: installed=[1-9]')
                    self.assertIn('Installing', result.stdout)

    def test_missing_yay_fails_both_arch_variants(self):
        (self.bin / 'yay').unlink()
        for variant in ('native', 'wsl'):
            with self.subTest(variant=variant):
                script = self.render(f'arch/{variant}/run_onchange_after_12-yay-{variant}.sh.tmpl',
                                     f'arch/{variant}')
                self.assertNotEqual(self.run_bash(script).returncode, 0)

    def test_symlink_wrapper_aggregates_errors_and_quotes_definitions(self):
        for name in ('dirname', 'mkdir', 'mktemp', 'mv', 'readlink', 'ln'):
            os.symlink(shutil.which(name), self.bin / name)
        source = self.home / "source ' $(touch PWNED)"
        source.mkdir()
        target = self.home / "target ' $(touch PWNED)"
        items = [{'source': str(self.home / 'missing'), 'target': str(self.home / 'bad')},
                 {'source': str(source), 'target': str(target)}]
        for platform, key in (('darwin', 'darwin'), ('arch/native', 'arch')):
            with self.subTest(platform=platform):
                script = self.render(f'{platform}/run_onchange_after_05-setup-symlinks.sh.tmpl', platform,
                                     {'symlinks': {key: items}})
                result = self.run_bash(script)
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertTrue(target.is_symlink())
                self.assertFalse((self.root / 'PWNED').exists())
                only_good = self.render(f'{platform}/run_onchange_after_05-setup-symlinks.sh.tmpl', platform,
                                        {'symlinks': {key: items[1:]}})
                self.assertEqual(self.run_bash(only_good).returncode, 0)


@unittest.skipUnless(shutil.which('pwsh'), 'PowerShell required')
class PowerShellSetupTests(ScratchSetup):
    def run_ps(self, body):
        script = self.root / 'test.ps1'
        script.write_text(body)
        return subprocess.run([shutil.which('pwsh'), '-NoProfile', '-File', str(script)],
                              env=self.env, text=True, capture_output=True, cwd=self.root)

    def test_package_failure_is_best_effort_but_nonzero(self):
        quote = lambda path: "'" + str(path).replace("'", "''") + "'"
        result = self.run_ps(f'''
. {quote(LIB / 'error-policy.ps1')}
. {quote(LIB / 'lib/powershell/common.ps1')}
. {quote(LIB / 'lib/powershell/cargo.ps1')}
function mise {{
    if ($args[-1] -eq '--list') {{ $global:LASTEXITCODE = 0; return }}
    Write-Host "ATTEMPT $($args[-1])"
    $global:LASTEXITCODE = if ($args[-1] -eq 'bad') {{ 1 }} else {{ 0 }}
}}
Install-CargoPackage bad
Install-CargoPackage good
Complete-Install
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ATTEMPT good', result.stdout)
        self.assertIn('installed=1 skipped=0 failed=1', result.stdout)

    def test_failed_link_restores_real_directory(self):
        target = self.home / 'target'
        target.mkdir()
        (target / 'precious').write_text('keep me')
        source = self.home / 'source'
        source.mkdir()
        quote = lambda path: "'" + str(path).replace("'", "''") + "'"
        result = self.run_ps(f'''
. {quote(LIB / 'lib/powershell/symlinks.ps1')}
function New-Item {{
    param($ItemType, $Path, $Target, [switch]$Force, $ErrorAction)
    if ($ItemType -eq 'SymbolicLink') {{ throw 'simulated link failure' }}
    Microsoft.PowerShell.Management\\New-Item -ItemType $ItemType -Path $Path -ErrorAction Stop
}}
try {{ New-SymbolicLinkSafe -Target {quote(target)} -Source {quote(source)} }} catch {{ exit 1 }}
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((target / 'precious').read_text(), 'keep me')


if __name__ == '__main__':
    unittest.main()
