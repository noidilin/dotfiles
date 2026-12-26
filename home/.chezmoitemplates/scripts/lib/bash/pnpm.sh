declare -a PNPM_INSTALLED=()
pnpm_cache_loaded=0

pnpm_load_packages() {
	if [[ $pnpm_cache_loaded -eq 1 ]]; then
		return
	fi

	pnpm_cache_loaded=1
	local output
	if ! output=$(mise exec -- pnpm ls -g --depth=0 --json 2>/dev/null); then
		print_error "Failed to query installed pnpm packages"
		record_failed "pnpm" "list"
		PNPM_INSTALLED=()
		return
	fi

	if ! output=$(printf '%s\n' "$output" | jq -r '.[].dependencies // {} | keys[]'); then
		print_error "Failed to parse installed pnpm packages (jq is required)"
		record_failed "pnpm" "list-parse"
		return
	fi

	while IFS= read -r pkg; do
		if [[ -n "$pkg" ]]; then
			PNPM_INSTALLED+=("$pkg")
		fi
	done <<<"$output"
}

pnpm_package_installed() {
	local package="$1"
	pnpm_load_packages

	for existing in "${PNPM_INSTALLED[@]:-}"; do
		if [[ "$existing" == "$package" ]]; then
			return 0
		fi
	done

	return 1
}

pnpm_install_package() {
	local package="$1"

	if pnpm_package_installed "$package"; then
		print_skip "$package is already installed via pnpm (skipping)"
		record_skipped
		return
	fi

	print_info "Installing (pnpm): $package"
	if mise exec -- pnpm add -g "$package"; then
		record_installed
	else
		print_error "Failed to install $package (pnpm)"
		record_failed "pnpm" "$package"
	fi
}
