# Legacy compatibility fixtures

This baseline was copied from repository commit `530cad9` when the
Achroma palette/generator was extracted. Tests read these checked-in files;
no Git history, local configuration, network, or installed release is needed.

- `legacy-colors.yml`: the old `home/.chezmoidata/colors.yml`. Every discovered
  personal theme consumer renders against this data and the release snapshot,
  and the outputs must match.

Keep the baseline independent of the current generated snapshot. Updating a
baseline is an intentional compatibility change, not a way to fix a test count.
