#!/usr/bin/env python3
"""Offline bootstrap regression tests; never source/run a complete init script."""

import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
ARCH_MODEL = ROOT / "home/.chezmoiscripts/arch/run_once_after_50-download-rime-language-model.sh.tmpl"
MIN_BYTES = 199229440
MAGIC = b"Rime::Grammar/1.0"


def bash_model_functions(path):
    text = path.read_text()
    start = text.index("# The mutable LTS asset")
    end = text.index("\n)\n", start) + 3
    return text[start:end]


def sparse_model(path, size=MIN_BYTES, header=MAGIC):
    with path.open("wb") as stream:
        stream.write(header)
        stream.truncate(size)


class BootstrapAuthenticationTests(unittest.TestCase):
    def test_darwin_and_wsl_require_whoami_not_signin_status(self):
        for platform, command in (("darwin.sh", "op"), ("wsl.sh", "op.exe")):
            text = (ROOT / "init" / platform).read_text()
            start = text.index('print_step "Verifying 1Password CLI access..."')
            block = text[start:text.index("OP_VERSION=", start)]
            for signin_ok, whoami_ok in itertools.product((False, True), repeat=2):
                with self.subTest(platform=platform, signin=signin_ok, whoami=whoami_ok):
                    with tempfile.TemporaryDirectory() as directory:
                        directory = Path(directory)
                        mock = directory / command
                        mock.write_text(f"#!{sys.executable}\n" + '''import os, pathlib, sys
state = pathlib.Path(os.environ['AUTH_STATE'])
with pathlib.Path(os.environ['AUTH_LOG']).open('a') as log:
    log.write(sys.argv[1] + '\\n')
if sys.argv[1] == 'signin':
    # Deliberately emit a session-token-like sentinel; the script must suppress it.
    print('PRIVATE_SESSION_SENTINEL')
    sys.exit(int(os.environ['SIGNIN_STATUS']))
if not state.exists():
    state.touch()
    sys.exit(1)
sys.exit(int(os.environ['WHOAMI_STATUS']))
''')
                        mock.chmod(0o755)
                        env = dict(os.environ, PATH=f"{directory}:{os.environ['PATH']}",
                                   AUTH_STATE=str(directory / "state"), AUTH_LOG=str(directory / "log"),
                                   SIGNIN_STATUS=str(int(not signin_ok)), WHOAMI_STATUS=str(int(not whoami_ok)))
                        result = subprocess.run(["bash", "-c", '''set -euo pipefail
print_step() { :; }
stop_on_error() { exit 1; }
command_exists() { command -v "$1" >/dev/null; }
''' + block], env=env, text=True, capture_output=True, timeout=10)
                        self.assertEqual(result.returncode == 0, whoami_ok, result.stderr)
                        self.assertNotIn("PRIVATE_SESSION_SENTINEL", result.stdout)
                        self.assertEqual((directory / "log").read_text().splitlines(),
                                         ["whoami", "signin", "whoami"])

    def test_authenticated_desktop_skips_signin(self):
        for platform in ("darwin.sh", "wsl.sh"):
            text = (ROOT / "init" / platform).read_text()
            start = text.index('print_step "Verifying 1Password CLI access..."')
            block = text[start:text.index("OP_VERSION=", start)]
            result = subprocess.run(["bash", "-c", '''set -euo pipefail
print_step() { :; }
command_exists() { return 0; }
stop_on_error() { exit 1; }
op() { [ "$1" = whoami ]; }
op.exe() { [ "$1" = whoami ]; }
''' + block], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)


class RimeModelDownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.model = self.directory / "wanxiang.gram"
        self.log = self.directory / "transfer.log"
        self.functions = bash_model_functions(ARCH_MODEL)
        for tool in ("curl", "wget"):
            mock = self.directory / tool
            mock.write_text(f"#!{sys.executable}\n" + '''import os, pathlib, signal, sys
args = sys.argv[1:]
path = pathlib.Path(args[args.index('-o' if '-o' in args else '-O') + 1])
pathlib.Path(os.environ['TRANSFER_LOG']).write_text(str(path))
mode = os.environ['TRANSFER_MODE']
with path.open('wb') as stream:
    if mode == 'empty':
        pass
    elif mode == 'html':
        stream.write(b'<html>error</html>')
        stream.truncate(199229440)
    else:
        stream.write(b'Rime::Grammar/1.0')
        stream.truncate(32 if mode == 'small' else 199229440)
if mode == 'interrupt':
    os.kill(os.getppid(), signal.SIGTERM)
    sys.exit(1)
sys.exit(18 if mode == 'short' else 22 if mode == 'error' else 0)
''')
            mock.chmod(0o755)

    def download(self, mode="valid", wget=False):
        env = dict(os.environ, PATH=f"{self.directory}:{os.environ['PATH']}",
                   TRANSFER_LOG=str(self.log), TRANSFER_MODE=mode, MODEL=str(self.model))
        # Override discovery only, without removing system tools from PATH.
        discovery = '''command() {
  if [ "$1" = -v ] && [ "$2" = curl ]; then return 1; fi
  builtin command "$@"
}
''' if wget else ""
        return subprocess.run(["bash", "-c", "set -euo pipefail\n" + self.functions + discovery +
                               '\ndownload_rime_model "$MODEL" https://example.invalid/model\n'],
                              env=env, text=True, capture_output=True, timeout=15)

    def assert_no_temps(self):
        self.assertEqual(list(self.directory.glob("*.tmp.*")), [])

    def test_bash_implementations_remain_identical(self):
        self.assertEqual(self.functions, bash_model_functions(ROOT / "init/darwin.sh"))

    def test_valid_existing_model_skips_transfer(self):
        sparse_model(self.model)
        result = self.download(mode="error")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.log.exists())
        self.assert_no_temps()

    def test_curl_and_wget_publish_only_valid_downloads(self):
        for wget in (False, True):
            with self.subTest(wget=wget):
                self.model.write_bytes(b"old corrupt model")
                result = self.download(wget=wget)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.model.stat().st_size, MIN_BYTES)
                with self.model.open("rb") as stream:
                    self.assertEqual(stream.read(17), MAGIC)
                temp_path = Path(self.log.read_text())
                self.assertEqual(temp_path.parent, self.model.parent)
                self.assertNotEqual(temp_path, self.model)
                self.assert_no_temps()

    def test_failed_or_invalid_transfers_preserve_destination_and_cleanup(self):
        for mode in ("empty", "html", "small", "short", "error", "interrupt"):
            for existing in (False, True):
                with self.subTest(mode=mode, existing=existing):
                    self.model.unlink(missing_ok=True)
                    if existing:
                        self.model.write_bytes(b"original invalid model")
                    result = self.download(mode=mode)
                    self.assertNotEqual(result.returncode, 0)
                    if existing:
                        self.assertEqual(self.model.read_bytes(), b"original invalid model")
                    else:
                        self.assertFalse(self.model.exists())
                    self.assert_no_temps()

    def test_existing_invalid_format_or_size_is_replaced(self):
        for size, header in ((0, b""), (32, MAGIC), (MIN_BYTES, b"<html>error</html>")):
            with self.subTest(size=size, header=header):
                sparse_model(self.model, size=size, header=header)
                result = self.download()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(self.log.exists())
                self.assert_no_temps()


@unittest.skipUnless(shutil.which("chezmoi"), "chezmoi unavailable")
class LegacyAgeTemplateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.config = self.directory / "chezmoi.toml"
        self.config.write_text("")

    def render(self, path, data):
        return subprocess.run(["chezmoi", "--config", str(self.config), "--source", str(ROOT),
                               "--destination", str(self.directory / "home"),
                               "--cache", str(self.directory / "cache"),
                               "--persistent-state", str(self.directory / "state.boltdb"),
                               "--override-data", json.dumps(data), "execute-template", "--file", str(path)],
                              text=True, capture_output=True, timeout=15)

    def templates(self):
        yield ROOT / "home/.chezmoi.toml.tmpl", "darwin"
        for platform, os_name, extension in (("arch", "linux", "sh"), ("darwin", "darwin", "sh"),
                                              ("windows", "windows", "ps1")):
            yield ROOT / f"home/.chezmoiscripts/{platform}/run_once_before_01-decrypt-private-key.{extension}.tmpl", os_name

    def test_config_and_decrypt_scripts_default_disabled_and_opt_in(self):
        for path, os_name in self.templates():
            for setting in (None, False, True):
                with self.subTest(path=path.name, platform=os_name, setting=setting):
                    data = {"chezmoi": {"os": os_name}}
                    if setting is not None:
                        data["legacyAge"] = setting
                    result = self.render(path, data)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    if path.name == ".chezmoi.toml.tmpl":
                        self.assertEqual('encryption = "age"' in result.stdout, setting is True)
                        self.assertEqual("[age]" in result.stdout, setting is True)
                        self.assertIn(f"legacyAge = {str(setting is True).lower()}", result.stdout)
                    else:
                        self.assertEqual("chezmoi age decrypt" in result.stdout, setting is True)

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_config_edit_then_scratch_init_preserves_explicit_opt_in(self):
        # Only the config template and env data exist in this throwaway repo:
        # no apply, bootstrap scripts, credentials, or live config/state access.
        source = self.directory / "source"
        (source / ".chezmoidata").mkdir(parents=True)
        shutil.copy(ROOT / "home/.chezmoi.toml.tmpl", source / ".chezmoi.toml.tmpl")
        shutil.copy(ROOT / "home/.chezmoidata/env.yml", source / ".chezmoidata/env.yml")
        subprocess.run(["git", "init", "--quiet", str(source)], check=True,
                       capture_output=True, timeout=10)
        home = self.directory / "home"
        home.mkdir()
        for enabled in (True, False, True):
            self.config.write_text(f"[data]\nlegacyAge = {str(enabled).lower()}\n")
            result = subprocess.run(["chezmoi", "--config", str(self.config), "--source", str(source),
                                     "--destination", str(home), "--cache", str(self.directory / "cache"),
                                     "--persistent-state", str(self.directory / "state.boltdb"),
                                     "--no-tty", "init"], text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            rendered = self.config.read_text()
            self.assertEqual('encryption = "age"' in rendered, enabled)
            self.assertEqual("[age]" in rendered, enabled)
            self.assertIn(f"legacyAge = {str(enabled).lower()}", rendered)

    def test_string_false_is_rejected_not_treated_as_true(self):
        for path, os_name in self.templates():
            result = self.render(path, {"legacyAge": "false", "chezmoi": {"os": os_name}})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("legacyAge must be a boolean", result.stderr)

    def test_enabled_scripts_still_obey_os_gate(self):
        for path, _ in list(self.templates())[1:]:
            result = self.render(path, {"legacyAge": True, "chezmoi": {"os": "other"}})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("chezmoi age decrypt", result.stdout)


@unittest.skipUnless(shutil.which("pwsh"), "PowerShell unavailable; run on Windows CI")
class WindowsBootstrapTests(unittest.TestCase):
    def test_offline_model_and_authentication(self):
        text = (ROOT / "init/win.ps1").read_text()
        definitions = text[:text.index("\nClear-Host\n")]
        auth_start = text.index('Write-Step "Verifying 1Password CLI access..."')
        auth = text[auth_start:text.index('Write-ManualStep "Symlink Privileges"', auth_start)]
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "test.ps1"
            script.write_text(definitions + '''
$ErrorActionPreference = 'Stop'
function Assert($condition, $message) { if (-not $condition) { throw $message } }
function Write-Step { param($Message) }
function Write-Success { param($Message) }
function Stop-OnError { param($Message, $Hint) throw $Message }
function Test-CommandExists { param($Command) return $true }
function op {
  param($Command)
  if ($Command -eq 'signin') {
    if ($script:signinStatus -eq 2) { throw 'simulated sign-in failure' }
    $global:LASTEXITCODE = $script:signinStatus
    return
  }
  $script:whoamiCalls++
  $global:LASTEXITCODE = if ($script:whoamiCalls -eq 1) { 1 } else { $script:whoamiStatus }
}
''' + "\n$authBlock = {\n" + auth + "\n}\n" + '''
foreach ($signinStatus in @(0, 1, 2)) {
  foreach ($whoamiStatus in @(0, 1)) {
    $script:signinStatus = $signinStatus
    $script:whoamiStatus = $whoamiStatus
    $script:whoamiCalls = 0
    $failed = $false
    try { & $authBlock } catch { $failed = $true }
    Assert ($failed -eq ($whoamiStatus -ne 0)) 'whoami must gate authentication'
  }
}
$model = Join-Path $PSScriptRoot 'test.gram'
function Invoke-WebRequest {
  param($Uri, $OutFile, [switch]$UseBasicParsing, [switch]$PassThru, $ErrorAction)
  Assert ($OutFile -ne $script:model) 'transfer must use temporary sibling'
  Assert ((Split-Path $OutFile) -eq (Split-Path $script:model)) 'temporary file must be sibling'
  $stream = [System.IO.File]::Create($OutFile)
  try {
    $header = [System.Text.Encoding]::ASCII.GetBytes('Rime::Grammar/1.0')
    $stream.Write($header, 0, $header.Length)
    $stream.SetLength(199229440)
  } finally { $stream.Dispose() }
  if ($script:mode -eq 'error') { throw 'simulated transfer error' }
  $length = if ($script:mode -eq 'short') { 199229441 } else { 199229440 }
  return @{ Headers = @{ 'Content-Length' = "$length" } }
}
foreach ($mode in @('error', 'short', 'valid')) {
  $script:mode = $mode
  [System.IO.File]::WriteAllText($model, 'old invalid model')
  $failed = $false
  try { Save-RimeModel -Path $model -Uri 'https://example.invalid/model' } catch { $failed = $true }
  Assert ($failed -eq ($mode -ne 'valid')) 'transfer error or length mismatch must fail'
  if ($failed) { Assert ([System.IO.File]::ReadAllText($model) -eq 'old invalid model') 'preserve destination' }
  Assert (@(Get-ChildItem "$model.tmp.*").Count -eq 0) 'temporary files must be cleaned'
}
Assert (Test-RimeModel $model) 'published model must validate'
$script:mode = 'error'
Save-RimeModel -Path $model -Uri 'https://example.invalid/model'
Remove-Item $model
''')
            result = subprocess.run(["pwsh", "-NoProfile", "-File", str(script)],
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
