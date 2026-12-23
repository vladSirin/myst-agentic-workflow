# bump.ps1 -- verify CHANGELOG.md and set both plugin versions:
# plugins/myst-dev-kit/plugin.json (Antigravity)
# plugins/myst-dev-kit/.codex-plugin/plugin.json (Codex)
# PS 5.1-clean, ASCII only. Without -Commit, print next steps.
#
#   .\bump.ps1 -Version 5.0.0            # verify and edit both manifests
#   .\bump.ps1 -Version 5.0.0 -Commit    # also: git add + commit + tag v5.0.0
param(
    [Parameter(Mandatory = $true)][string] $Version,
    [switch] $Commit
)

$ErrorActionPreference = 'Stop'

if ($Version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') {
    Write-Error "Version must be X.Y.Z (got '$Version')"
    exit 1
}

$repo = $PSScriptRoot
$manifestRelPaths = @(
    'plugins/myst-dev-kit/plugin.json',
    'plugins/myst-dev-kit/.codex-plugin/plugin.json'
)
$manifests = foreach ($path in $manifestRelPaths) { Join-Path $repo $path }

# CHANGELOG section gate first: tag it or don't bump it, and release.yml now
# hard-fails on a missing section -- catch that here, before anything is edited.
$changelog = Join-Path $repo 'CHANGELOG.md'
$escaped = [regex]::Escape($Version)
$section = "^## \[$escaped\]"
if ($Commit) {
    try {
        $headChangelog = git -C $repo show "HEAD:CHANGELOG.md" 2>$null
        $inHead = $LASTEXITCODE -eq 0 -and ($headChangelog -match $section)
    } catch {
        # Windows PowerShell 5.1 can throw on redirected Git stderr.
        $inHead = $false
    }
    if (-not $inHead) {
        Write-Error "Could not verify '## [$Version]' in HEAD:CHANGELOG.md. Commit CHANGELOG.md before running bump.ps1 -Commit."
        exit 1
    }
}
$found = Select-String -Path $changelog -Pattern $section -Quiet
if (-not $found) {
    Write-Error "CHANGELOG.md has no '## [$Version]' section. Write it first."
    exit 1
}

# Validate both inputs before writing either file. Replace only the version
# string so formatting and unrelated fields survive the bump.
$versionPattern = [regex]'("version"\s*:\s*")[^"]+(")'
$prepared = foreach ($m in $manifests) {
    if (-not (Test-Path -LiteralPath $m -PathType Leaf)) {
        Write-Error "Missing plugin manifest: $m"
        exit 1
    }
    $raw = [IO.File]::ReadAllText($m)
    $manifest = ConvertFrom-Json -InputObject $raw
    if ($manifest -isnot [pscustomobject] -or $manifest.version -isnot [string] -or
        $versionPattern.Matches($raw).Count -ne 1) {
        Write-Error "Expected one version string in $m"
        exit 1
    }
    $new = $versionPattern.Replace($raw, ('${1}' + $Version + '${2}'), 1)
    if ((ConvertFrom-Json -InputObject $new).version -cne $Version) {
        Write-Error "No version field replaced in $m"
        exit 1
    }
    [pscustomobject]@{ Path = $m; Original = $raw; Updated = $new; TempPath = $null }
}

$replaced = @()
try {
    foreach ($item in $prepared) {
        $tmp = $item.Path + '.bump-' + [guid]::NewGuid().ToString('N') + '.tmp'
        $item.TempPath = $tmp
        [IO.File]::WriteAllText($tmp, $item.Updated)
    }
    foreach ($item in $prepared) {
        # PowerShell converts $null to an empty backup path for string parameters.
        [IO.File]::Replace($item.TempPath, $item.Path, [NullString]::Value)
        $replaced += $item
    }
} catch {
    foreach ($item in $replaced) {
        try {
            [IO.File]::WriteAllText($item.Path, $item.Original)
        } catch {
            Write-Warning "Failed to restore $($item.Path): $_"
        }
    }
    throw
} finally {
    foreach ($item in $prepared) {
        $t = $item.TempPath
        if ($t -and (Test-Path -LiteralPath $t)) {
            Remove-Item -LiteralPath $t -Force -ErrorAction SilentlyContinue
        }
    }
}
foreach ($m in $manifests) {
    Write-Host ("set {0} -> {1}" -f $m, $Version)
}

$tag = 'v' + $Version
if ($Commit) {
    git -C $repo add -- $manifests
    if ($LASTEXITCODE -ne 0) { exit 1 }
    git -C $repo commit -m "chore: bump version to $Version" -- $manifests
    if ($LASTEXITCODE -ne 0) { exit 1 }
    git -C $repo tag -a "v$Version" -m "Release v$Version"
    if ($LASTEXITCODE -ne 0) { exit 1 }
    Write-Host ("committed and tagged {0}. Push with: git push origin main {0}" -f $tag)
} else {
    Write-Host 'Manifests updated. To finish:'
    $paths = $manifestRelPaths -join ' '
    Write-Host "  git add -- $paths"
    Write-Host ('  git commit -m "chore: bump version to {0}" -- {1}' -f $Version, $paths)
    Write-Host ('  git tag -a "{0}" -m "Release {0}"' -f $tag)
    Write-Host "  git push origin main $tag"
}
exit 0
