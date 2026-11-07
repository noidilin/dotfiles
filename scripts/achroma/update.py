"""Verify a trusted release and update the generated pin + palette snapshot together."""

import argparse
import difflib
import json
from pathlib import Path
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'home/dot_config/achroma'))
import install


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--url', required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--archive', type=Path, help='Local archive; no network when supplied')
    parser.add_argument('--snapshot', type=Path, default=ROOT / 'home/.chezmoidata/achroma.json')
    parser.add_argument('--verify', action='store_true', help='Check committed snapshot; do not write')
    args = parser.parse_args()
    release = {'version': args.version, 'sourceRevision': args.revision,
               'archiveUrl': args.url, 'archiveSha256': args.sha256}
    try:
        install.contract.validate_release({'version': args.version, 'sourceRevision': args.revision})
        install.contract.digest(args.sha256, 'archive checksum')
        install.contract.require(args.url.startswith('https://'), 'Expected HTTPS release URL')
        with tempfile.TemporaryDirectory(prefix='achroma-update-') as temporary:
            archive = args.archive
            if archive is None:
                archive = Path(temporary) / 'archive.zip'
                with urllib.request.urlopen(args.url, timeout=60) as source:
                    archive.write_bytes(source.read())
            payload = install.verify.verify_archive(archive, args.sha256)
            snapshot = install.snapshot_for(payload, release)
        content = json.dumps(snapshot, indent=2) + '\n'
        previous = args.snapshot.read_text(encoding='utf-8') if args.snapshot.exists() else ''
        diff = ''.join(difflib.unified_diff(previous.splitlines(True), content.splitlines(True),
                                           fromfile=str(args.snapshot), tofile='verified release snapshot'))
        print(diff, end='')
        if args.verify:
            install.contract.require(previous == content, 'Committed snapshot differs from verified release')
        elif previous != content:
            install.atomic_copy(args.snapshot, content.encode())
        print(f'Verified Achroma {args.version}; snapshot generated, not editable. Integrity is not authenticity.')
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        parser.exit(1, f'achroma-update: {error}\n')


if __name__ == '__main__':
    main()
