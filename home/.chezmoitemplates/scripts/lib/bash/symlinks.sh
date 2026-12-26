expand_symlink_path() {
	# Match configuration prefixes literally, without executing shell expressions.
	# shellcheck disable=SC2016,SC2088
	case "$1" in
	'~' | '$HOME' | '${HOME}') printf '%s\n' "$HOME" ;;
	'~/'*) printf '%s/%s\n' "$HOME" "${1#\~/}" ;;
	'$HOME/'*) printf '%s/%s\n' "$HOME" "${1#\$HOME/}" ;;
	'${HOME}/'*) printf '%s/%s\n' "$HOME" "${1#\$\{HOME\}/}" ;;
	*) printf '%s\n' "$1" ;;
	esac
}

create_symlink_safe() {
	local target source parent backup="" current_target target_resolved source_resolved
	target=$(expand_symlink_path "$1") || return 1
	source=$(expand_symlink_path "$2") || return 1
	# Only absolute, non-root paths are accepted; never evaluate path contents.
	if [[ "$target" != /* || "$source" != /* || "$target" == / || "$target" == "$HOME" || "$target" == */ || "/$target/" == *'/../'* || "/$target/" == *'/./'* ]]; then
		printf 'Invalid source/target: %s -> %s\n' "$target" "$source" >&2
		return 1
	fi
	if [[ ! -e "$source" ]]; then
		printf 'Source missing: %s\n' "$source" >&2
		return 1
	fi
	if [[ -L "$target" ]]; then
		current_target=$(readlink "$target") || return 1
		if [[ "$current_target" == "$source" || "$target" -ef "$source" ]]; then
			printf 'Already linked: %s\n' "$target"
			return 0
		fi
	fi
	if [[ "$target" -ef "$source" || "$source" == "$target/"* ]]; then
		printf 'Source overlaps target: %s -> %s\n' "$target" "$source" >&2
		return 1
	fi
	parent=$(dirname "$target") || return 1
	mkdir -p -- "$parent" || return 1
	target_resolved="$(cd -- "$parent" && pwd -P)/${target##*/}" || return 1
	if [[ -d "$source" ]]; then
		source_resolved=$(cd -- "$source" && pwd -P) || return 1
	else
		source_resolved="$(cd -- "$(dirname "$source")" && pwd -P)/${source##*/}" || return 1
	fi
	if [[ "$source_resolved" == "$target_resolved" || "$source_resolved" == "$target_resolved/"* ]]; then
		printf 'Source overlaps target: %s -> %s\n' "$target" "$source" >&2
		return 1
	fi
	if [[ -e "$target" || -L "$target" ]]; then
		backup=$(mktemp -d "${target}.chezmoi-backup.XXXXXX") || return 1
		if ! mv -- "$target" "$backup/original"; then
			printf 'Failed to back up target: %s\n' "$target" >&2
			return 1
		fi
		printf 'Backed up: %s -> %s/original\n' "$target" "$backup"
	fi
	if [[ ! -e "$source" ]] || ! ln -s -- "$source" "$target"; then
		printf 'Failed to create link: %s\n' "$target" >&2
		if [[ -n "$backup" && ! -e "$target" && ! -L "$target" ]]; then
			if ! mv -- "$backup/original" "$target"; then
				printf 'Failed to restore target; backup preserved at %s/original\n' "$backup" >&2
			fi
		fi
		return 1
	fi
	printf 'Linked: %s -> %s\n' "$target" "$source"
}
