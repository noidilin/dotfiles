function Expand-SymlinkPath {
    param([string]$Path)

    $prefixes = [ordered]@{
        '$PROFILE.CurrentUserAllHosts' = [string]$PROFILE.CurrentUserAllHosts
        '$env:LOCALAPPDATA' = [string]$env:LOCALAPPDATA
        '$env:APPDATA' = [string]$env:APPDATA
        '${HOME}' = [string]$HOME
        '$HOME' = [string]$HOME
        '~' = [string]$HOME
    }
    foreach ($prefix in $prefixes.Keys) {
        if ($Path -eq $prefix -or $Path.StartsWith($prefix + '\') -or $Path.StartsWith($prefix + '/')) {
            if ([string]::IsNullOrEmpty($prefixes[$prefix])) {
                throw "Missing path prerequisite: $prefix"
            }
            return $prefixes[$prefix] + $Path.Substring($prefix.Length)
        }
    }
    return $Path
}

function New-SymbolicLinkSafe {
    param([string]$Target, [string]$Source)

    $Target = Expand-SymlinkPath $Target
    $Source = Expand-SymlinkPath $Source
    if ([string]::IsNullOrWhiteSpace($Target) -or [string]::IsNullOrWhiteSpace($Source) -or
        -not [IO.Path]::IsPathRooted($Target) -or -not [IO.Path]::IsPathRooted($Source)) {
        throw 'Invalid source/target: absolute paths are required.'
    }
    $Target = [IO.Path]::GetFullPath($Target)
    $Source = [IO.Path]::GetFullPath($Source)
    if ($Target -eq [IO.Path]::GetPathRoot($Target) -or $Target -eq $HOME) {
        throw "Unsafe link target: $Target"
    }
    if (-not (Test-Path -LiteralPath $Source -ErrorAction Stop)) {
        throw "Source missing: $Source"
    }
    $existingItem = Get-Item -LiteralPath $Target -Force -ErrorAction SilentlyContinue
    if ($existingItem -and $existingItem.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {
        if (($existingItem.Target -join '') -eq $Source) {
            Write-Host "Already linked: $Target" -ForegroundColor DarkGray
            return
        }
    }
    if ($Source -eq $Target -or $Source.StartsWith($Target.TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Source overlaps target: $Target -> $Source"
    }
    $parent = Split-Path -Path $Target -Parent
    if (-not (Test-Path -LiteralPath $parent -PathType Container -ErrorAction Stop)) {
        New-Item -ItemType Directory -Path $parent -Force -ErrorAction Stop | Out-Null
    }
    $backup = $null
    if ($existingItem) {
        $backup = "$Target.chezmoi-backup.$([Guid]::NewGuid().ToString('N'))"
        New-Item -ItemType Directory -Path $backup -ErrorAction Stop | Out-Null
        Move-Item -LiteralPath $Target -Destination (Join-Path $backup 'original') -ErrorAction Stop
        Write-Host "Backed up: $Target -> $backup\original" -ForegroundColor White
    }
    try {
        if (-not (Test-Path -LiteralPath $Source -ErrorAction Stop)) {
            throw "Source disappeared after backup: $Source"
        }
        New-Item -ItemType SymbolicLink -Path $Target -Target $Source -ErrorAction Stop | Out-Null
    } catch {
        $linkError = $_
        if ($backup -and -not (Get-Item -LiteralPath $Target -Force -ErrorAction SilentlyContinue)) {
            try {
                Move-Item -LiteralPath (Join-Path $backup 'original') -Destination $Target -ErrorAction Stop
            } catch {
                Write-Host "Failed to restore target; backup preserved at $backup\original : $_" -ForegroundColor Red
            }
        }
        throw $linkError
    }
    Write-Host "Linked: $Target -> $Source" -ForegroundColor White
}
