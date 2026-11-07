# Achroma for Stylus: pinned release consumer

Dotfiles installs the reviewed **noidilin/achroma v0.1.0** release, not a local
palette/UserCSS generator. Personal settings, OS integration, variant selection
and switching remain here. No other application's theme ownership has migrated.
Installation never imports browser state, reloads apps, switches appearance, or
writes `achroma/current`.

> **Manual import changes global Stylus settings:** the export contains
> `updateInterval = 0`, disabling automatic updates **also for unrelated styles**.
> Export a live backup and review this trade-off in an isolated browser profile.

## Trusted pin and render-time snapshot

- Repository: <https://github.com/noidilin/achroma>
- Version: `0.1.0`
- Source revision: `eb4693f91e2d93e146f660b3dc5a1d2981267e15`
- Archive: <https://github.com/noidilin/achroma/releases/download/v0.1.0/achroma-0.1.0.zip>
- Archive SHA-256: `4ca46889271774f1f0a47cdd7d9cca05c42f808d162a2a3113abea9830b64207`
- Native `import.json`: `84cb4b1cfba2cb41076c8e2984cd254feded67b36a26b982e2e40db7ae7615b1`
- Native `lib.less`: `8e0bd1e98e92c7560f175132838d58e2103065514997f281a8916e3b93274717`

The initial pin was supplied from the maintainer's independently downloaded
published-release verification (`VERIFICATION.json`); it matches the reviewed
release/tag and browser-tested native hashes. Checksums prove integrity, **not an
independent authenticity guarantee**. Review release provenance before changing a
pin; do not trust a checksum obtained from an untrusted archive itself.

`home/.chezmoidata/achroma.json` is a **generated, noneditable consumer snapshot**
of verified release `data/consumer.json`, with the trusted URL/checksum injected.
It is not the canonical palette. It replaces `colors.yml`, retaining exactly
`.color.achroma.dark/light`; `.achroma` carries schema, release and mappings.
Templates never download or read installed artifacts. A fresh offline diff works
before installation. `snapshot.json.tmpl` renders the same adapter for the installer.

The separate [personal palette selector](theme.md), `theme.source`, affects local
application palette consumers only. It never changes this generated snapshot,
release pin, resolved Stylus mappings or installed browser artifacts. Other
providers must use their own `color.<source>` namespace, not overwrite
`color.achroma` in another data file.

## Ownership and installation paths

| Path | Owner/purpose |
| --- | --- |
| `home/dot_config/achroma/{install,verify,contract}.py` | stdlib consumer installation and focused v1 contract validation |
| `$XDG_CONFIG_HOME/achroma/snapshot.json` | Applied generated pin/palette/mapping adapter |
| `$XDG_DATA_HOME/achroma/releases/0.1.0/` | Verified release tree, retained for offline rollback |
| `…/releases/0.1.0/archive.zip` | Retained checksum-verified archive, **not disposable cache** |
| `$XDG_DATA_HOME/achroma/stylus/import.json` | Regular manual-import candidate copy |
| `$XDG_DATA_HOME/achroma/stylus/lib.less` | Regular released library copy |
| `$XDG_DATA_HOME/achroma/stylus/build-report.json` | Exact copy of release `reports/stylus-build.json` |
| `$XDG_CACHE_HOME/achroma/<archive-sha256>.zip` | Disposable verified download cache |

Unset XDG paths fall back to `~/.config`, `~/.local/share`, `~/.cache`, including
Windows. Platform `run_after_45-install-achroma` wrappers run after mise tool
installation on every apply. They capture paths before mise overrides its child
environment and disable both mise auto-install options. Python remains `latest`
in the existing tool policy; a missing interpreter fails instead of installing or
upgrading tools here. No generator, fitting, pip or npm is used by installation.
Released filter coefficients and diagnostics are consumed unchanged.

Every run verifies the archive checksum, safe regular ZIP members, exact manifest
and schema v1 fields, release identity, artifact hashes, consumer aggregates,
report, and native style/settings/default consistency. Focused contract checks are
vendored from the pinned producer, not a third-party schema engine. Member count,
paths and duplicates are checked; expanded archives are limited to 256 MiB.
Downloads require a trusted pin, not arbitrary untrusted archives.

The complete tree is staged and verified on the destination filesystem before
rename. A process lock serializes installations. Interrupted release renames are
recoverable; incomplete scratch stages are never activated. Previous versions
are retained with no automatic garbage collection. Compatibility candidates are
individually atomically replaced, with the report written **last**. An interrupted
multi-file activation is detected by verification and repaired on the next run;
this is not a transaction across three files. Never import a candidate while an
installation is running or before verification succeeds.

Healthy installs need neither cache nor network and do not rewrite outputs.
Missing/corrupt copies are repaired from the verified release. A damaged release
is reconstructed from its retained verified archive, verified cache, or a new
verified download in that order. Invalid downloads never replace working
candidates. Failure to install the pinned version fails loudly, without quietly
falling back to a different version. Candidate copies are not symlinks/hardlinks
into releases: extension/app edits cannot mutate the retained payload.

## Verify, repair, local archive

In Nushell, `stylus-check` verifies all installed payload/candidate files;
`stylus-repair` runs idempotent installation/repair. `stylus-examine` opens the
released report, or an explicitly supplied JSON file. Obsolete `stylus-build` and
`stylus-update` fail with migration guidance, rather than invoking a hidden builder.
`style-carapace` is unchanged and unrelated to this integration.

Equivalent explicit invocations (substitute and quote actual XDG paths):

```text
mise exec -- python "<XDG_CONFIG_HOME>/achroma/install.py" verify --data "<XDG_DATA_HOME>" --cache "<XDG_CACHE_HOME>/achroma"
mise exec -- python "<XDG_CONFIG_HOME>/achroma/install.py" repair --data "<XDG_DATA_HOME>" --cache "<XDG_CACHE_HOME>/achroma" --archive "<download>/achroma-0.1.0.zip"
```

As in the wrappers, set `MISE_AUTO_INSTALL=0` and `MISE_EXEC_AUTO_INSTALL=0` for
these manual invocations. `install`, `repair` and `verify` accept `--snapshot`;
optional explicit `--version`, `--archive-url`, `--archive-sha256` must agree with
it. `verify` does not write or download. `--archive` allows a fresh offline install.

## Updating or rolling back the committed pin

From the repository root, review a release and run the updater with its trusted
identity (example for the current release):

```text
python scripts/achroma/update.py --version 0.1.0 --revision eb4693f91e2d93e146f660b3dc5a1d2981267e15 --url https://github.com/noidilin/achroma/releases/download/v0.1.0/achroma-0.1.0.zip --sha256 4ca46889271774f1f0a47cdd7d9cca05c42f808d162a2a3113abea9830b64207 --archive "<download>/achroma-0.1.0.zip"
```

Without `--archive` the updater downloads that URL. It verifies the entire release,
shows the snapshot diff, and atomically updates pin and snapshot **in one file**.
Add `--verify` for CI verification with no writes. Review the resulting diff and
render checks before the normal operator-controlled dotfiles rollout. Never edit
palette values or pin fields by hand. Source accent customization and upstream
refresh now belong in [Achroma](https://github.com/noidilin/achroma/blob/main/docs/stylus.md),
not the personal configuration directory.

To roll back, restore the previous **committed pin + snapshot together**, then run
the normal installer. The verified previous release and retained archive suffice
with disposable cache deleted and networking unavailable. Do not delete retained
releases needed for rollback. Repository rollback does not restore browser state;
restore the saved **live Stylus backup** for browser rollback.

## Browser rollout and compatibility

1. Export current live Stylus configuration before any manual rollout.
2. Import only the verified candidate in an isolated profile first.
3. Check both modes on text-heavy sites, dashboards, independent site appearance
   toggles, and SVG/filter/syntax-highlighting examples. Review contrast, focus,
   controls, modals, borders, alerts, selections and muted text.
4. Check enabled states, custom inclusions and site variables after reimport;
   do not assume existing settings survive. Review global `updateInterval = 0`.
5. Only after acceptance, manually import `$XDG_DATA_HOME/achroma/stylus/import.json`
   into the intended profile. No dotfiles command imports it automatically.

`latte` is Achroma Light, `mocha` is Achroma Dark; Frappé/Macchiato remain upstream
Catppuccin palettes. Browser roles preserve `rosewater → acc07`, `flamingo → acc06`
and the `rosewater` accent default. Website/browser settings, not the shell's
`ACHROMA_VARIANT`, select browser appearance. Selectors/layout/site variables stay
upstream-owned. Bundled styles strip update URLs/stale compiled data and require
no runtime Less imports; website image/font URLs can still be external.

132 styles are released; Codeberg and PythonAnywhere remain excluded because
of precompiled, hardcoded dependencies. Reimport does not remove previously
installed excluded styles: disable old copies explicitly when appropriate.
The legacy hosted URL **https://noidilin.github.io/achroma/lib/lib.less** remains
unchanged and is not needed by the released native styles.

## Consumer validation and gaps

Run the isolated consumer suite with a reviewed local ZIP (Nushell):

```nu
$env.ACHROMA_TEST_ARCHIVE = '/path/to/achroma-0.1.0.zip'
python -m unittest discover -s scripts/achroma -v
```

Tests cover 57 palette-dependent renders against the pre-extraction YAML at `530cad9`, offline snapshot
render/diff, installation/repair, archive rejection, pin consistency, interrupted
activation/recovery, concurrent installers, cache-absent rollback (synthetic second
version), custom XDG paths with spaces, unchanged light pointer, and Bash wrappers
with a mise stub overriding XDG values. Chezmoi checks use scratch homes and dry-run
apply only; no live apply, browser writes/import, app reload or OS changes occur.
Windows wrapper rendering is checked, but **PowerShell/Windows execution is not
verified** locally (no `pwsh`). Windows filesystem locking/rename behavior and native
Linux execution still need platform acceptance. No new browser acceptance is
claimed: the producer records operator visual approval, with versions and individual
checklist coverage unreported. Producer build/compiler tests belong in Achroma;
no npm/generator checks run during dotfiles installation.
