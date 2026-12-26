"""Reference backups stay outside chezmoi's source root and retain their bytes."""

import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ArchiveTests(unittest.TestCase):
    def test_manifest_paths_and_content(self):
        manifest = json.loads((ROOT / 'archive/manifest.json').read_text())
        self.assertEqual(manifest['schemaVersion'], 1)
        self.assertTrue(manifest['files'])
        archived_paths = set()
        for entry in manifest['files']:
            with self.subTest(path=entry['archive']):
                relative = Path(entry['archive'])
                self.assertEqual(relative.parts[0], 'archive')
                self.assertNotIn('..', relative.parts)
                self.assertNotIn(entry['archive'], archived_paths)
                archived_paths.add(entry['archive'])
                self.assertFalse((ROOT / entry['original']).exists())
                self.assertEqual(
                    hashlib.sha256((ROOT / relative).read_bytes()).hexdigest(),
                    entry['sha256'],
                )
        actual_paths = {
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / 'archive').rglob('*')
            if path.is_file() and path.name not in ('manifest.json', 'README.md')
        }
        self.assertEqual(actual_paths, archived_paths)


if __name__ == '__main__':
    unittest.main()
