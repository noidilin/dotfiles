# Legacy compatibility fixtures

These small baselines were copied from repository commit `530cad9` when the
Achroma palette/generator was extracted. Tests read these checked-in files;
no Git history, local configuration, network, or installed release is needed.

- `legacy-colors.yml`: the old `home/.chezmoidata/colors.yml`. Every discovered
  personal theme consumer renders against this data and the release snapshot,
  and the outputs must match.
- `legacy-style-carapace.nu`: only the unchanged `style-carapace` definition from
  `home/dot_config/nushell/autoload/commands/colors.nu`, not the removed generator.

Keep these baselines independent of the current generated snapshot. Updating a
baseline is an intentional compatibility change, not a way to fix a test count.
