# Personal theme palette sources

Personal application templates select their palette with
`home/.chezmoidata/theme.yml`:

```yaml
theme:
  source: achroma
```

This selector controls the 57 palette-consuming templates in this repository.
It selects **colors**, not the live light/dark variant, an application theme
name, or a release installer. The default produces the same application files
as before the selector was introduced.

## Add or switch a source

1. Supply both palettes in a new file such as
   `home/.chezmoidata/my-theme.yml`, under `color.my-theme`. JSON is also supported.
   The structure is `color` → source identifier → `dark` / `light` → role → hex
   string. Supply every role listed below; partial palettes are not supported.
2. Change `theme.source` to `my-theme` in `theme.yml`.
3. Run the checks below and review the normal chezmoi diff before your own apply.
   Rendering requires neither a downloaded release nor installed theme artifacts.

The provider-specific envelope is the same as the existing
`color.achroma.dark/light` interface. Do not copy a palette into the selector or
into each application template. A provider with a different native schema needs
an explicit role mapping before it can implement this interface.

**Filenames do not namespace chezmoi data.** Chezmoi recursively merges their
contents. Each `color.<source>` must be owned by exactly one data file, including
both variants. Never put another provider's values under `color.achroma`, even
in a differently named file: that would overwrite or partially merge the
verified Achroma snapshot. Keep `.achroma` release metadata exclusively in the
generated `achroma.json` too. Ownership tests detect overlapping definitions,
including partial overlays that would otherwise render successfully.

## Personal palette contract v1

Each `color.<source>` has exactly two maps, `dark` and `light`. Each map contains
exactly these 66 case-sensitive roles:

```text
acc00 acc01 acc02 acc03 acc04 acc05 acc06 acc07 acc08
accDim00 accDim01 accDim02 accDim03 accDim04 accDim05 accDim06 accDim07 accDim08
base blue crust flamingo green lavender mantle maroon mauve
mixBlue25 mixGreen10 mixGreen25 mixMauve25 mixPeach25 mixRed10 mixRed25 mixSky25
mono00 mono04 mono06 mono08 mono10 mono12 mono14 mono16 mono18 mono20
mono22 mono23 mono24 mono25
overlay0 overlay1 overlay2 peach pink red rosewater sapphire sky
subtext0 subtext1 surface0 surface1 surface2 teal text yellow
```

All values must be strings matching `^#[0-9a-f]{6}$`: lowercase, opaque RGB.
Values such as `reset`, alpha colors and three-digit hex are not palette colors.
Non-color application values remain in the local adapters.

Roles retain the existing surface/foreground and accent meanings in each
variant; see [the palette design guidance](achroma-design.md). A schema-valid
palette is not necessarily readable: contrast and visual acceptance remain the
provider author's responsibility. The interface deliberately retains the current
role vocabulary rather than assuming arbitrary upstream palettes share it.

`home/.chezmoitemplates/theme-palettes` is the local contract implementation.
It selects from merged render-time data, validates the selected source, and
returns both palettes as JSON. An invalid selector, source, variant, role or
color fails rendering; there is no silent Achroma fallback. Unselected sources
are not validated at render time. This local v1 contract has no release pin or
provider-specific mapping fields and is independent of Stylus's vendored contract.

Personal wrappers consume it once:

```text
{{- $palettes := includeTemplate "theme-palettes" . | fromJson -}}
{{- template "jjui-achroma.toml" (dict
      "c" $palettes.light
      "ink" (dict "border" $palettes.light.mono10)) -}}
```

Keep application-specific ink overrides and variant settings in these adapters.
In particular, light ANSI whites intentionally borrow the selected source's
**dark** warm accents; they must not fall back to Achroma's palette.

## Stable names and light/dark switching

`achroma`, `achroma-light`, `achroma-current`, `ACHROMA_VARIANT`, existing
`*-achroma.*` template names and `~/.config/achroma/{variants,current}` are
**compatibility names**, not a requirement that personal colors come from Achroma.
App-facing names, including tuxedo's `Achroma` and Starship's `noidilin`, stay
unchanged when the source changes. No filename or symlink migration is required.

`theme light` / `theme dark` still changes OS appearance, refreshes the same
session variables, moves the same pointer and reloads herdr. It does not select a
palette provider. Both variant trees remain rendered in advance; `chezmoi apply`
does not own or reset `current`. Existing shell-start, next-launch and
next-prompt behavior is unchanged. See [the switching runbook](achroma.md).

## Stylus remains pinned to Achroma

`home/.chezmoidata/achroma.json` remains a generated, noneditable release snapshot.
It is not a generic editable palette file. Update it and its pin only through
`scripts/achroma/update.py` after reviewing a release.

`home/dot_config/achroma/snapshot.json.tmpl` intentionally reads
`.color.achroma` and `.achroma`, never `theme.source`. The existing Achroma
installer, verifier, platform wrappers, installed release paths and browser
candidate artifacts are unchanged. Selecting a different personal source does
**not** recolor or rebuild Stylus or change the installed release. Browser/site
appearance, not the shell variant, still selects Stylus light/dark mode. See
[the pinned Stylus runbook](achroma-stylus.md).

## Explicit exceptions

This is palette-input selection, not a universal recoloring engine. Preserved
exceptions include:

- Intentional literal colors in OpenCode's theme (info and dark diff surfaces),
  Zed's dark ANSI yellow, and Zebar's light crust.
- Leaf's built-in syntax/base choices, application `reset` values and other
  non-palette settings. Existing ink/ANSI overrides stay intact.
- Fixed colors in `jj/config.toml.tmpl`, Zsh syntax highlighting in
  `zsh/integrations.zsh`, Nushell `config/menus.nu`, OpenCode agent colors and
  GlazeWM borders. They are not selector consumers.
- `style-carapace` still writes its original fixed dark colors into app state;
  invoking it can modify a pointer-selected variant. It is not a provider adapter.
- Legacy Blender and ShareX assets, Firefox/browser extension exports and other
  fixed external application settings.
- Neovim and WezTerm palettes in their separate repositories; changing this
  selector does not change those repositories or the terminal's own colors.

The Linux-only Fcitx5 template does consume the selected palette, but native
Linux desktop acceptance is still pending. Existing Windows execution gaps and
OS appearance permissions are not changed by this refactor. Fixed-color
exceptions or runtime compatibility-name migrations require separate changes.

## Checks

From the repository root:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s scripts/theme -v
ACHROMA_TEST_ARCHIVE=/path/to/reviewed/achroma-0.1.0.zip \
  PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s scripts/achroma -v
```

The theme suite validates the configured selector, failure cases, single-file
palette ownership and an isolated synthetic alternate provider. All 57 personal
renders must change with the alternate provider while the release snapshot
remains byte-identical. The Achroma suite continues checking all 57 renders
against the pre-extraction palette with the Achroma source explicitly selected,
plus offline installation/repair and unchanged pointer behavior. Tests use
scratch homes, not live apply, browser state or appearance changes.
