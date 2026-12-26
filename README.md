# Dotfiles

Multi-platform dotfiles managed with chezmoi.

## Quick Start

Automated bootstrap scripts are available for all supported platforms. These scripts will install all prerequisites, configure 1Password, and apply your dotfiles automatically.

**Prerequisites for all platforms:**

- Internet access and GitHub connectivity
- 1Password account (for SSH authentication)

**After bootstrap completes:**

- Restart your shell to load new configurations
- Run `chezmoi apply` again to retry any failed setup scripts
- Check `~/.config` for your configurations

---

### Windows

```powershell
irm https://raw.githubusercontent.com/noidilin/dotfiles/main/init/win.ps1 | iex
```

**What it does:**

- Installs Scoop package manager
- Installs bootstrap tools (git, chezmoi, age, gsudo)
- Enables Developer Mode and symlink privileges
- Installs and configures 1Password
- Runs `chezmoi init --apply`
- Downloads Rime language model (optional)

**Time:** ~10-15 minutes (includes manual 1Password setup and symlink configuration)

---

### macOS

> [!CAUTION]
> This script must be run locally (not via pipe) because:
>
> - Homebrew installation needs to prompt for sudo password
> - 1Password configuration requires manual steps with user interaction
> - Script pauses at checkpoints and waits for your input

```bash
curl -fsSL https://raw.githubusercontent.com/noidilin/dotfiles/main/init/darwin.sh > init.sh && bash init.sh
```

**What it does:**

- Installs Homebrew package manager
- Installs bootstrap tools (git, chezmoi, age)
- Installs and configures 1Password
- Runs `chezmoi init --apply`
- Installs Fcitx5-Rime and optionally downloads the Rime language model

**Time:** ~5-10 minutes (includes Xcode CLT installation and manual 1Password setup)

> [!TIP]
> The host name displayed in terminal can be further set with
> `sudo scutil --set HostName <new host name>`

---

### Arch Linux (WSL2)

> [!NOTE]
> **Prerequisites:** This script assumes you've already completed Windows setup using `init/win.ps1`,
> which installs and configures 1Password. WSL2 accesses 1Password via Windows interop.

```bash
curl -fsSL https://raw.githubusercontent.com/noidilin/dotfiles/main/init/wsl.sh | bash
```

**What it does:**

- Verifies 1Password access via Windows interop
- Updates system packages
- Installs bootstrap tools (git, base-devel, openssh, chezmoi, age, yay)
- Runs `chezmoi init --apply`

**Time:** ~5-10 minutes (includes yay AUR helper build)

---

## Supported Platforms

- **Windows**: Primary platform with full configuration
- **Arch Linux (WSL2)**: CLI tools only, uses Windows interop for SSH/GPG
- **Arch Linux (Native)**: Planned support with desktop environment (minimal setup for now)
- **macOS**: Homebrew, Nushell, desktop configuration, and bootstrap automation

Configs are automatically filtered based on platform and environment detection via chezmoi templates.

## How It Works

### Bootstrap Scripts (`init/`)

**Recommended:** Use the automated bootstrap scripts (see [Quick Start](#quick-start) above).

- `init/win.ps1` - Windows bootstrap automation
- `init/darwin.sh` - macOS bootstrap automation  
- `init/wsl.sh` - Arch Linux WSL2 bootstrap automation

These scripts handle initial setup before chezmoi can run.

Rime model downloads use temporary sibling files and publish only after a
successful transfer plus grammar-header and minimum-size checks. The mutable LTS
asset is not pinned to an upstream digest: these are plausibility checks, not
cryptographic integrity or authenticity verification. Invalid existing models are
retried rather than treated as complete based only on file existence.

### Chezmoi Scripts (`home/.chezmoiscripts/`)

After dotfiles are applied, chezmoi automatically runs platform-specific scripts to install packages and configure your system:

**Execution order:**

1. Before scripts run in filename order (prerequisites and directory setup).
2. **Dotfiles are applied to target directories.**
3. After scripts run in filename order (symlinks, package installation, and setup).

`run_once` records each successfully executed script content; `run_onchange`
reruns when its rendered content differs from its last successful run. These prefixes do not create separate ordering phases.
Legacy key decryption is disabled unless explicitly enabled (see below).

**Package installation:**

- `10-*-pkgs` - System packages (Scoop/Homebrew/Pacman)
- `20-mise-tools` - Runtime version managers (Node, Python, etc.)
- `21-cargo-pkgs` - Rust packages
- `22-pnpm-pkgs` - Node.js global packages
- `23-uv-pkgs` - Python packages

Package lists are defined in `home/.chezmoidata/pm/*.yml` and automatically installed when changed.
Package scripts attempt all requested packages, summarize failures, and return a
nonzero status if any required installation fails. Run `chezmoi apply` again after
fixing the cause; failed scripts are not marked complete. Set `DOTFILES_STRICT=1`
to stop on the first package failure instead.

Symlink setup preserves existing non-link targets in uniquely named sibling
backups before linking. Review the printed backup paths before removing anything.
A failed link operation must not discard the original data.

> [!NOTE]
> **XDG Base Directory Support**
>
> Dotfiles follow XDG Base Directory specification:
>
> - `XDG_CONFIG_HOME` = `~/.config` (configuration files)
> - `XDG_DATA_HOME` = `~/.local/share` (data files)
> - `XDG_CACHE_HOME` = `~/.cache` (cache files)
>
> Most modern CLI tools respect these variables. For apps that don't (like some GUI apps), platform-specific `run_onchange_after_05-setup-symlinks` scripts create symlinks.
Nushell and mise use the shared `env.path` list, including Cargo's executable
directory; Nushell also provides those paths without active mise integration.

### Configuration versus reference backups

`home/` contains applied configuration. Historical Resolve project databases and
the keyboard utility ZIP are retained under [`archive/`](archive/README.md),
outside the chezmoi source root. They require manual recovery and are not copied
into a new home. Existing live copies are not deleted by this migration.

The retired `setup-win` directory and manual bootstrap guide are no longer part
of this repository. Use the supported scripts in `init/`; Windows application
setup notes remain in [`docs/win.md`](docs/win.md).

### Validation

```bash
python3 -m unittest discover -s scripts/theme -v
python3 -m unittest discover -s scripts/achroma -p test_integration.py -v
python3 -m unittest discover -s scripts/bootstrap -v
```

These checks use scratch homes or mocks, not a live `chezmoi apply`. GitHub Actions
runs regression and template checks. Achroma archive installation tests additionally
require `ACHROMA_TEST_ARCHIVE` pointing to the release ZIP matching the committed
pin; see [`docs/achroma-stylus.md`](docs/achroma-stylus.md).

---

## Age Bootstrap Status

> [!CAUTION]
> This repo currently contains no repo-managed encrypted secrets. Legacy `age`
> configuration and key decryption are disabled by default. A normal setup does
> not require an age passphrase. Enable legacy support explicitly before adding
> encrypted files.

Reference: [Encryption - chezmoi](https://www.chezmoi.io/user-guide/frequently-asked-questions/encryption/)

The current `age` bootstrap stack is still present in the repo:

1. `home/.chezmoi.toml.tmpl`
   Configures `chezmoi` to use `age` with a local identity file only when the
   boolean `[data] legacyAge = true` is enabled.
2. `home/chezmoi-crypto-key.txt.age`
   Stores a passphrase-protected bootstrap copy of the `age` identity.
3. `home/.chezmoiscripts/*/run_once_before_01-decrypt-private-key.*`
   Restores the local identity file only when legacy age support is enabled.
   Disabled scripts do not prompt for a passphrase.

This setup only matters if encrypted files are added back to the repo with `chezmoi add --encrypt`.

To opt in, run `chezmoi edit-config` and set `legacyAge = true` in the existing
`[data]` section (use a boolean, not a quoted string). Then run `chezmoi init`
without `--apply` to regenerate the encryption configuration and review it before
applying. Set it to `false` and run `chezmoi init` again to disable legacy support.
Existing installations can also run `chezmoi init` to remove the old unconditional
age settings. Neither disabling the feature nor regenerating config deletes an
existing identity file.

### Historical Workflow

The old workflow was:

1. Generate an `age` private key for `chezmoi` secret encryption.
2. Save an encrypted bootstrap copy of that key in the repo.
3. Use bootstrap scripts to restore the key on a new machine.
4. Add encrypted files with `chezmoi add --encrypt {file}`.

The bootstrap remains available for explicit opt-in; it is not needed for any
currently checked-in configuration. Keep new secrets in an appropriate secret
manager unless there is a specific need for encrypted repository files.
