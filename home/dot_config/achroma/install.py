"""Install verified Achroma release copies, never select a variant or write browser state."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import urllib.request
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract
import verify

CANDIDATES = {'import.json': 'themes/stylus/import.json',
              'lib.less': 'themes/stylus/lib.less',
              'build-report.json': 'reports/stylus-build.json'}


def snapshot_for(payload, release):
    manifest, consumer = verify.verify_payload(payload)
    identity = {key: release[key] for key in ('version', 'sourceRevision')}
    contract.require(manifest['release'] == identity, 'Pinned release identity mismatch')
    return {'color': {'achroma': consumer['palettes']},
            'achroma': {'schemaVersion': consumer['schemaVersion'], 'release': release,
                        'mappings': consumer['mappings']}}


def load_snapshot(path):
    snapshot = json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=verify.json_object)
    contract.object_keys(snapshot, ('color', 'achroma'), 'snapshot')
    achroma = snapshot['achroma']
    contract.object_keys(achroma, ('schemaVersion', 'release', 'mappings'), 'snapshot Achroma')
    release = achroma['release']
    contract.object_keys(release, ('version', 'sourceRevision', 'archiveUrl', 'archiveSha256'), 'pin')
    contract.validate_release({key: release[key] for key in ('version', 'sourceRevision')})
    contract.digest(release['archiveSha256'], 'pin archive checksum')
    contract.require(isinstance(release['archiveUrl'], str) and release['archiveUrl'].startswith('https://'),
                     'Pin must use an HTTPS archive URL')
    contract.object_keys(snapshot['color'], ('achroma',), 'snapshot color')
    consumer = {'schemaVersion': achroma['schemaVersion'],
                'release': {key: release[key] for key in ('version', 'sourceRevision')},
                'palettes': snapshot['color']['achroma'], 'mappings': achroma['mappings']}
    contract.validate_consumer(consumer)
    return snapshot


def checked_archive(path, snapshot):
    try:
        payload = verify.verify_archive(path, snapshot['achroma']['release']['archiveSha256'])
    except zipfile.BadZipFile as error:
        raise ValueError(f'Invalid ZIP: {error}') from error
    contract.require(snapshot_for(payload, snapshot['achroma']['release']) == snapshot,
                     'Snapshot differs from verified release consumer data')
    return payload


def is_link(path):
    # Windows junctions are directory redirects too, but is_symlink() does not detect them.
    return path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction())


def regular_directory(path):
    contract.require(not is_link(path), f'Refusing symlink directory: {path}')
    path.mkdir(parents=True, exist_ok=True)


def remove_release_backup(path):
    contract.require(not is_link(path), f'Refusing symlink recovery path: {path}')
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def matches(path, content):
    return path.is_file() and not is_link(path) and path.stat().st_nlink == 1 and path.read_bytes() == content


def atomic_copy(path, content):
    # Replacing, rather than writing through an existing symlink/hardlink, isolates app writes.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.achroma-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink()
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def installation_lock(root):
    # OS locks are released on process termination; no stale PID/lock-directory recovery.
    path = root / '.install.lock'
    contract.require(not is_link(path), f'Refusing symlink lock: {path}')
    with path.open('a+b') as stream:
        if os.name == 'nt':
            import msvcrt
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                stream.write(b'0')
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == 'nt':
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def installed_payload(release_dir, snapshot):
    contract.require(release_dir.is_dir() and not is_link(release_dir), 'Release directory missing/unsafe')
    archive = release_dir / 'archive.zip'
    contract.require(archive.is_file() and not is_link(archive), 'Retained release archive missing/unsafe')
    payload = checked_archive(archive, snapshot)
    expected = {*payload, 'archive.zip'}
    actual = set()
    for path in release_dir.rglob('*'):
        contract.require(not is_link(path), f'Symlink in release: {path}')
        if not path.is_dir():
            actual.add(path.relative_to(release_dir).as_posix())
    contract.require(actual == expected, 'Installed release member mismatch')
    for name, content in payload.items():
        contract.require(matches(release_dir / name, content), f'Installed artifact damaged: {name}')
    return payload


def acquire_archive(cache, snapshot, local_archive=None):
    regular_directory(cache)
    pin = snapshot['achroma']['release']
    cached = cache / (pin['archiveSha256'] + '.zip')
    if local_archive is None:
        try:
            return cached, checked_archive(cached, snapshot)
        except (OSError, ValueError, KeyError):
            pass
    with tempfile.NamedTemporaryFile(dir=cache, prefix='.download-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            if local_archive is not None:
                with Path(local_archive).open('rb') as source:
                    shutil.copyfileobj(source, stream)
            else:
                with urllib.request.urlopen(pin['archiveUrl'], timeout=60) as source:
                    shutil.copyfileobj(source, stream)
            stream.close()
            payload = checked_archive(temporary, snapshot)
            os.replace(temporary, cached)
            return cached, payload
        finally:
            temporary.unlink(missing_ok=True)


def install(snapshot, data, cache, local_archive=None, verify_only=False):
    root = Path(data) / 'achroma'
    pin = snapshot['achroma']['release']
    release_dir = root / 'releases' / pin['version']
    candidates = root / 'stylus'
    if verify_only:
        payload = installed_payload(release_dir, snapshot)
        for name, source in CANDIDATES.items():
            contract.require(matches(candidates / name, payload[source]), f'Candidate damaged: {name}')
        contract.require(not is_link(candidates), 'Unsafe candidate directory')
        return
    regular_directory(root)
    with installation_lock(root):
        regular_directory(root / 'releases')
        regular_directory(candidates)
        contract.require(not is_link(release_dir), 'Refusing symlink release directory')
        backup = release_dir.with_name('.' + pin['version'] + '.previous')
        contract.require(not is_link(backup), 'Refusing symlink recovery directory')
        # A crash between the two directory renames must leave an offline recovery path.
        if backup.exists() and not release_dir.exists():
            os.replace(backup, release_dir)
        try:
            payload = installed_payload(release_dir, snapshot)
        except (OSError, ValueError, KeyError):
            # Retained archive is also a repair source, independently of disposable cache.
            try:
                payload = checked_archive(release_dir / 'archive.zip', snapshot)
                archive = release_dir / 'archive.zip'
            except (OSError, ValueError, KeyError):
                archive, payload = acquire_archive(Path(cache), snapshot, local_archive)
            with tempfile.TemporaryDirectory(dir=root / 'releases', prefix='.stage-') as temporary:
                stage = Path(temporary) / 'release'
                stage.mkdir()
                for name, content in payload.items():
                    target = stage / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
                shutil.copyfile(archive, stage / 'archive.zip')
                installed_payload(stage, snapshot)
                if backup.exists():
                    remove_release_backup(backup)
                if release_dir.exists():
                    os.replace(release_dir, backup)
                try:
                    os.replace(stage, release_dir)
                except BaseException:
                    if backup.exists() and not release_dir.exists():
                        os.replace(backup, release_dir)
                    raise
        if backup.exists():
            remove_release_backup(backup)
        # All inputs are verified before any candidate changes. Report is the last consistency marker.
        for name, source in CANDIDATES.items():
            if not matches(candidates / name, payload[source]):
                atomic_copy(candidates / name, payload[source])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('install', 'repair', 'verify'))
    parser.add_argument('--snapshot', type=Path, default=Path(__file__).with_name('snapshot.json'))
    parser.add_argument('--data', type=Path, default=Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share'))
    parser.add_argument('--cache', type=Path, default=Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'achroma')
    parser.add_argument('--archive', type=Path, help='Verified local archive (offline install)')
    for field in ('version', 'archive-url', 'archive-sha256'):
        parser.add_argument('--' + field)
    args = parser.parse_args()
    try:
        snapshot = load_snapshot(args.snapshot)
        pin = snapshot['achroma']['release']
        for attr, field in (('version', 'version'), ('archive_url', 'archiveUrl'), ('archive_sha256', 'archiveSha256')):
            contract.require(getattr(args, attr) in (None, pin[field]), f'Explicit {attr} differs from snapshot')
        install(snapshot, args.data, args.cache, args.archive, args.operation == 'verify')
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        parser.exit(1, f'achroma-install: {error}\n')
    print(f'Achroma {pin["version"]}: {args.operation} verified; no browser or variant changes.')


if __name__ == '__main__':
    main()
