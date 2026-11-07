"""Isolated consumer tests. Set ACHROMA_TEST_ARCHIVE to the reviewed v0.1.0 ZIP."""

import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / 'home/dot_config/achroma'
sys.path.insert(0, str(CONFIG))
import install


class InstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        archive = os.environ.get('ACHROMA_TEST_ARCHIVE')
        if not archive:
            raise RuntimeError('Set ACHROMA_TEST_ARCHIVE to a verified achroma-0.1.0.zip; tests never download.')
        cls.archive = Path(archive).resolve()
        cls.snapshot = install.load_snapshot(ROOT / 'home/.chezmoidata/achroma.json')
        cls.payload = install.checked_archive(cls.archive, cls.snapshot)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='achroma test spaces ')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / 'custom data'
        self.cache = self.root / 'custom cache' / 'achroma'
        self.config = self.root / 'custom config' / 'achroma'
        self.config.mkdir(parents=True)
        (self.config / 'variants/light').mkdir(parents=True)
        (self.config / 'current').symlink_to('variants/light', target_is_directory=True)
        self.browser = self.root / 'browser untouched'
        self.browser.write_text('sentinel')
        self.network = mock.patch('urllib.request.urlopen', side_effect=AssertionError('Network forbidden'))
        self.network.start()
        self.addCleanup(self.network.stop)
        self.environment = mock.patch.dict(os.environ, {'HOME': str(self.root),
            'XDG_CONFIG_HOME': str(self.config.parent), 'XDG_DATA_HOME': str(self.data),
            'XDG_CACHE_HOME': str(self.cache.parent)})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    @property
    def release(self):
        return self.data / 'achroma/releases/0.1.0'

    @property
    def candidates(self):
        return self.data / 'achroma/stylus'

    def run_install(self, snapshot=None, archive=None, verify=False):
        install.install(snapshot or self.snapshot, self.data, self.cache, archive, verify)
        self.assertEqual(os.readlink(self.config / 'current'), 'variants/light')
        self.assertEqual(self.browser.read_text(), 'sentinel')

    def fresh(self):
        self.run_install(archive=self.archive)

    def assert_valid(self, snapshot=None):
        self.run_install(snapshot, verify=True)

    def archive_with(self, payload, name='mutated.zip'):
        path = self.root / name
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_STORED) as archive:
            for name, content in payload.items():
                entry = zipfile.ZipInfo(name)
                entry.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(entry, content)
        return path

    def repinned(self, payload, version=None):
        payload = dict(payload)
        manifest = json.loads(payload['manifest.json'])
        if version:
            consumer = json.loads(payload['data/consumer.json'])
            for document in (manifest, consumer):
                document['release']['version'] = version
            payload['data/consumer.json'] = json.dumps(consumer).encode()
        manifest['artifacts'] = {name: hashlib.sha256(content).hexdigest()
                                 for name, content in payload.items() if name != 'manifest.json'}
        payload['manifest.json'] = json.dumps(manifest).encode()
        archive = self.archive_with(payload)
        pin = dict(self.snapshot['achroma']['release'])
        if version:
            pin['version'] = version
        pin['archiveSha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
        snapshot = install.snapshot_for(payload, pin)
        return archive, snapshot

    def test_fresh_repeat_healthy_offline_no_rewrites(self):
        self.fresh()
        paths = [*self.candidates.iterdir(), self.release / 'manifest.json']
        times = {p: p.stat().st_mtime_ns for p in paths}
        shutil.rmtree(self.cache)
        self.run_install()
        self.assertEqual(times, {p: p.stat().st_mtime_ns for p in paths})
        self.assertFalse(self.cache.exists())
        self.assert_valid()
        self.assertEqual(hashlib.sha256((self.candidates / 'import.json').read_bytes()).hexdigest(),
                         '84cb4b1cfba2cb41076c8e2984cd254feded67b36a26b982e2e40db7ae7615b1')
        self.assertEqual(hashlib.sha256((self.candidates / 'lib.less').read_bytes()).hexdigest(),
                         '8e0bd1e98e92c7560f175132838d58e2103065514997f281a8916e3b93274717')

    def test_missing_and_corrupt_candidates_repaired_offline(self):
        self.fresh()
        for name in install.CANDIDATES:
            with self.subTest(name=name):
                (self.candidates / name).unlink()
                with self.assertRaises(ValueError):
                    self.assert_valid()
                self.run_install()
                (self.candidates / name).write_text('corrupt')
                self.run_install()
                self.assert_valid()

    def test_cached_offline_install_and_repair(self):
        self.fresh()
        shutil.rmtree(self.release)
        self.run_install()
        (self.release / 'palette/dark.json').write_text('corrupt')
        self.run_install()
        self.assert_valid()

    def test_regular_file_release_and_backup_repaired_from_verified_cache_twice(self):
        self.fresh()
        backup = self.release.with_name('.0.1.0.previous')
        for attempt in range(2):
            with self.subTest(attempt=attempt):
                shutil.rmtree(self.release)
                self.release.write_text('corrupt release path')
                backup.write_text('leftover regular-file backup')
                self.run_install()
                self.assert_valid()
                self.assertFalse(backup.exists())
                self.run_install()
                self.assert_valid()

    def test_regular_file_backup_removed_on_healthy_install(self):
        self.fresh()
        backup = self.release.with_name('.0.1.0.previous')
        backup.write_text('leftover regular-file backup')
        self.run_install()
        self.assertFalse(backup.exists())
        self.run_install()
        self.assert_valid()

    def test_symlink_backup_is_rejected_without_touching_target(self):
        self.fresh()
        backup = self.release.with_name('.0.1.0.previous')
        backup.symlink_to(self.browser)
        with self.assertRaises(ValueError):
            self.run_install()
        self.assertTrue(backup.is_symlink())
        self.assertEqual(self.browser.read_text(), 'sentinel')
        self.assert_valid()

    def test_retained_archive_repairs_release_without_cache(self):
        self.fresh()
        shutil.rmtree(self.cache)
        (self.release / 'themes/stylus/import.json').unlink()
        self.run_install()
        self.assert_valid()

    def test_cache_absent_rollback_reuses_previous_release(self):
        self.fresh()
        previous_outputs = {name: self.payload[source] for name, source in install.CANDIDATES.items()}
        next_payload = dict(self.payload)
        native = json.loads(next_payload['themes/stylus/import.json'])
        style = next(record for record in native if 'sourceCode' in record)
        style['sourceCode'] += '\n/* Synthetic 0.1.1 rollback fixture. */\n'
        next_payload['themes/stylus/import.json'] = json.dumps(native, indent=2).encode()
        next_payload['themes/stylus/lib.less'] += b'\n/* Synthetic 0.1.1 rollback fixture. */\n'
        report = json.loads(next_payload['reports/stylus-build.json'])
        report['artifacts'] = {name: hashlib.sha256(next_payload[f'themes/stylus/{name}']).hexdigest()
                               for name in ('import.json', 'lib.less')}
        next_payload['reports/stylus-build.json'] = json.dumps(report, indent=2).encode()
        archive, next_snapshot = self.repinned(next_payload, '0.1.1')
        self.run_install(next_snapshot, archive)
        self.assert_valid(next_snapshot)
        for name, source in install.CANDIDATES.items():
            with self.subTest(candidate=name):
                self.assertNotEqual(next_payload[source], previous_outputs[name])
                self.assertEqual((self.candidates / name).read_bytes(), next_payload[source])
        shutil.rmtree(self.cache)
        archive.unlink()
        self.run_install()
        self.assert_valid()
        self.assertEqual({p.name: p.read_bytes() for p in self.candidates.iterdir()}, previous_outputs)
        self.assertFalse(self.cache.exists())
        self.assertTrue((self.data / 'achroma/releases/0.1.1').is_dir())

    def test_invalid_update_preserves_working_candidates(self):
        self.fresh()
        before = {p.name: p.read_bytes() for p in self.candidates.iterdir()}
        archive, snapshot = self.repinned(self.payload, '0.1.1')
        archive.write_bytes(b'not the pinned archive')
        with self.assertRaises(ValueError):
            self.run_install(snapshot, archive)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.candidates.iterdir()})
        self.assert_valid()

    def test_download_verified_before_activation(self):
        with mock.patch('urllib.request.urlopen', return_value=io.BytesIO(self.archive.read_bytes())) as request:
            self.run_install()
        request.assert_called_once_with(self.snapshot['achroma']['release']['archiveUrl'], timeout=60)
        self.assert_valid()

    def test_unavailable_pinned_update_does_not_fallback(self):
        self.fresh()
        before = {p.name: p.read_bytes() for p in self.candidates.iterdir()}
        archive, snapshot = self.repinned(self.payload, '0.1.1')
        with mock.patch('urllib.request.urlopen', side_effect=OSError('offline')):
            with self.assertRaises(OSError):
                self.run_install(snapshot)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.candidates.iterdir()})
        self.assertFalse((self.data / 'achroma/releases/0.1.1').exists())
        self.assert_valid()

    def test_corrupt_cache_is_rejected_and_replaced_by_verified_download(self):
        self.cache.mkdir(parents=True)
        cached = self.cache / (self.snapshot['achroma']['release']['archiveSha256'] + '.zip')
        cached.write_bytes(b'corrupt')
        with mock.patch('urllib.request.urlopen', return_value=io.BytesIO(self.archive.read_bytes())):
            self.run_install()
        self.assertEqual(cached.read_bytes(), self.archive.read_bytes())
        self.assert_valid()

    def test_invalid_archive_not_cached_or_activated(self):
        bad = self.root / 'bad.zip'
        bad.write_bytes(b'truncated')
        with self.assertRaises(ValueError):
            self.run_install(archive=bad)
        self.assertFalse(self.release.exists())
        self.assertFalse(list(self.cache.glob('*.zip')))
        self.assertFalse(list(self.candidates.iterdir()))

    def test_snapshot_identity_and_palette_mismatch(self):
        for field, value in [('version', '0.1.1'), ('sourceRevision', '0' * 40)]:
            snapshot = copy.deepcopy(self.snapshot)
            snapshot['achroma']['release'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                install.checked_archive(self.archive, snapshot)
        snapshot = copy.deepcopy(self.snapshot)
        snapshot['color']['achroma']['dark']['text'] = '#ffffff'
        with self.assertRaises(ValueError):
            install.checked_archive(self.archive, snapshot)

    def test_candidate_symlink_and_hardlink_replaced_not_followed(self):
        self.fresh()
        candidate = self.candidates / 'import.json'
        source = self.release / 'themes/stylus/import.json'
        candidate.unlink()
        candidate.symlink_to(source)
        self.run_install()
        self.assertFalse(candidate.is_symlink())
        candidate.unlink()
        os.link(source, candidate)
        self.run_install()
        self.assertNotEqual(candidate.stat().st_ino, source.stat().st_ino)
        candidate.write_text('app edit')
        self.assertEqual(source.read_bytes(), self.payload['themes/stylus/import.json'])
        self.run_install()
        self.assert_valid()

    def test_unsafe_release_or_candidate_directory_refused(self):
        (self.data / 'achroma').mkdir(parents=True)
        (self.data / 'achroma/stylus').symlink_to(self.config, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.fresh()
        self.assertFalse((self.config / 'import.json').exists())

    def test_interrupted_candidate_activation_detected_and_repaired(self):
        self.fresh()
        for p in self.candidates.iterdir():
            p.write_text('old')
        original = install.atomic_copy
        count = 0
        def interrupt(path, content):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError('simulated interruption')
            original(path, content)
        with mock.patch.object(install, 'atomic_copy', side_effect=interrupt), self.assertRaises(OSError):
            self.run_install()
        self.assertEqual((self.candidates / 'build-report.json').read_text(), 'old')
        with self.assertRaises(ValueError):
            self.assert_valid()
        self.run_install()
        self.assert_valid()

    def test_interrupted_stage_does_not_replace_release(self):
        self.fresh()
        (self.release / 'palette/dark.json').write_text('needs repair')
        before = {p.name: p.read_bytes() for p in self.candidates.iterdir()}
        with mock.patch.object(install.shutil, 'copyfile', side_effect=OSError('interrupted stage')):
            with self.assertRaises(OSError):
                self.run_install()
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.candidates.iterdir()})
        self.run_install()
        self.assert_valid()

    def test_interrupted_directory_rename_recovers_offline(self):
        self.fresh()
        backup = self.release.with_name('.0.1.0.previous')
        os.replace(self.release, backup)
        shutil.rmtree(self.cache)
        (self.data / 'achroma/releases/.stage-interrupted').mkdir()
        self.run_install()
        self.assert_valid()

    def test_concurrent_install_processes(self):
        command = [sys.executable, str(CONFIG / 'install.py'), 'install', '--snapshot',
                   str(ROOT / 'home/.chezmoidata/achroma.json'), '--data', str(self.data),
                   '--cache', str(self.cache), '--archive', str(self.archive)]
        processes = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(3)]
        for process in processes:
            stdout, stderr = process.communicate(timeout=45)
            self.assertEqual(process.returncode, 0, (stdout, stderr))
        self.assert_valid()

    def test_explicit_pin_disagreement_fails(self):
        result = subprocess.run([sys.executable, str(CONFIG / 'install.py'), 'install', '--snapshot',
            str(ROOT / 'home/.chezmoidata/achroma.json'), '--data', str(self.data),
            '--version', '0.1.1'], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.release.exists())

    def test_updater_verify_local_archive_no_write(self):
        pin = self.snapshot['achroma']['release']
        command = [sys.executable, str(ROOT / 'scripts/achroma/update.py'), '--version', pin['version'],
            '--revision', pin['sourceRevision'], '--url', pin['archiveUrl'], '--sha256', pin['archiveSha256'],
            '--archive', str(self.archive), '--snapshot', str(self.root / 'generated.json')]
        subprocess.run(command, check=True, capture_output=True)
        path = self.root / 'generated.json'
        timestamp = path.stat().st_mtime_ns
        subprocess.run([*command, '--verify'], check=True, capture_output=True)
        self.assertEqual(timestamp, path.stat().st_mtime_ns)
        self.assertEqual(json.loads(path.read_text()), self.snapshot)
        path.write_text('{}')
        result = subprocess.run([*command, '--verify'], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(path.read_text(), '{}')

    def test_safe_archive_members(self):
        for name in ('../escape', '/absolute', 'a\\b', 'C:drive', 'a/../b', './relative'):
            payload = dict(self.payload, **{name: b'bad'})
            archive = self.archive_with(payload)
            with self.subTest(name=name), self.assertRaises(ValueError):
                install.verify.verify_archive(archive, hashlib.sha256(archive.read_bytes()).hexdigest())
        archive = self.archive_with(self.payload)
        with zipfile.ZipFile(archive, 'a') as z:
            entry = zipfile.ZipInfo('link')
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(entry, 'manifest.json')
        with self.assertRaises(ValueError):
            install.verify.verify_archive(archive, hashlib.sha256(archive.read_bytes()).hexdigest())

    def test_duplicate_archive_members_and_duplicate_json(self):
        archive = self.archive_with(self.payload)
        import warnings
        with warnings.catch_warnings(), zipfile.ZipFile(archive, 'a') as z:
            warnings.simplefilter('ignore', UserWarning)
            z.writestr('manifest.json', self.payload['manifest.json'])
        with self.assertRaises(ValueError):
            install.verify.verify_archive(archive, hashlib.sha256(archive.read_bytes()).hexdigest())
        payload = dict(self.payload)
        payload['manifest.json'] = payload['manifest.json'].replace(b'"schemaVersion": 1', b'"schemaVersion": 1, "schemaVersion": 1')
        with self.assertRaises(ValueError):
            install.verify.verify_payload(payload)

    def test_hash_schema_native_and_manifest_fail_closed(self):
        payload = dict(self.payload)
        payload['themes/stylus/lib.less'] = b'corrupt'
        with self.assertRaises(ValueError):
            install.verify.verify_payload(payload)
        for name, mutate in [
            ('data/consumer.json', lambda obj: obj.update(schemaVersion=2)),
            ('data/consumer.json', lambda obj: obj.update(unexpected=True)),
            ('reports/stylus-build.json', lambda obj: obj['artifacts'].pop('lib.less')),
            ('themes/stylus/import.json', lambda obj: obj[0]['settings'].update(updateInterval=24)),
            ('manifest.json', lambda obj: obj['artifacts'].update({'unknown': '0' * 64})),
        ]:
            with self.subTest(name=name):
                payload = dict(self.payload)
                obj = json.loads(payload[name])
                mutate(obj)
                payload[name] = json.dumps(obj).encode()
                manifest = json.loads(payload['manifest.json'])
                if name != 'manifest.json':
                    manifest['artifacts'][name] = hashlib.sha256(payload[name]).hexdigest()
                    payload['manifest.json'] = json.dumps(manifest).encode()
                with self.assertRaises(ValueError):
                    install.verify.verify_payload(payload)


if __name__ == '__main__':
    unittest.main()
