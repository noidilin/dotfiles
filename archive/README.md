# Reference archives (not applied)

This directory is outside the `home/` chezmoi source root. Its files are retained
for manual recovery and are **never installed or removed by `chezmoi apply`**.
Moving the source files here does not remove copies already present on a machine.

- `resolve/Resolve Projects/`: historical Resolve project databases and associated
  settings. Close Resolve and back up the active project library before recovery.
  Copy the archive to a separate recovery directory, then connect/import that copy
  using Resolve's project-library tools. Do not overwrite an active library.
- `resolve/noidilin.resolve.diskdb`: historical Resolve database export. Restore
  through Resolve into a separate library rather than replacing live state.
- `keyboard/image-custom-tool-0703-abm066.zip`: reference keyboard utility archive.
  Extract and inspect it manually if needed; bootstrap does not execute it.

`manifest.json` records the original source paths, archive paths, and SHA-256
hashes. The migration preserved every byte. Run the archive regression test to
verify integrity:

```bash
python3 -m unittest discover -s scripts/bootstrap -p test_archive.py -v
```

Application preferences, keyboard layouts, and Blender startup/preferences remain
under `home/`: those are configuration, not project database backups. Keep future
project backups and downloaded installers outside `home/`, preferably in a
separate backup system. This migration does not rewrite Git history, so existing
clones do not shrink.
