<#
.SYNOPSIS
  Link the Tutor v10 skill into folders scanned by common AI coding agents.

.DESCRIPTION
  Creates directory junctions (no admin needed on Windows) pointing back to
  this skill directory so every agent reads the same source of truth.

  Default targets (user level):
    ~/.agents/skills/tutor       Cursor, Codex, Antigravity (.agents/skills standard)
    ~/.claude/skills/tutor       Claude Code
    ~/.codex/skills/tutor        Codex CLI

  Optional flags:
    -Cursor        Also ~/.cursor/skills/tutor (and DIR/.cursor/skills/tutor with -Project)
    -Antigravity   Also ~/.gemini/antigravity/skills/tutor (+ ~/.gemini/config/skills/tutor if present)
    -All           Default + -Cursor + -Antigravity
    -Project DIR   Also DIR/.agents/skills/tutor and DIR/.claude/skills/tutor
    -Check         Read-only status check (ok|self|missing|conflict|broken)
    -DryRun        Print planned actions without modifying the filesystem
    -Uninstall     Remove only links that point to this skill directory
    -Help          Show this usage message and exit 0

  Exit codes:
    0  Success (or all targets ok/self under -Check)
    1  Conflict, broken link, error, or missing target under -Check
    2  Invalid arguments, missing SKILL.md, or invalid -Project path

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -All
  powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -Check -All
  powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -DryRun -All
  powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -Project D:\work\repo -Cursor
  powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -Uninstall -All
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [switch]$Cursor,
    [switch]$Antigravity,
    [switch]$All,
    [string]$Project,
    [switch]$Check,
    [switch]$DryRun,
    [switch]$Uninstall,
    [switch]$Help,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = 'Stop'

function Show-Usage {
    @"
Usage: install.ps1 [-Cursor] [-Antigravity] [-All] [-Project DIR] [-Check] [-DryRun] [-Uninstall] [-Help]

Targets:
  Default:      ~/.agents/skills/tutor, ~/.claude/skills/tutor, ~/.codex/skills/tutor
  -Cursor       Add ~/.cursor/skills/tutor (and DIR/.cursor/skills/tutor with -Project)
  -Antigravity  Add ~/.gemini/antigravity/skills/tutor (+ ~/.gemini/config/skills/tutor if config dir exists)
  -All          Include default + -Cursor + -Antigravity
  -Project DIR  Add DIR/.agents/skills/tutor, DIR/.claude/skills/tutor (+ .cursor if -Cursor/-All)

Modes:
  -Check        Read-only status (ok|self|missing|conflict|broken); exit 0 iff all ok/self
  -DryRun       Preview actions with zero filesystem mutations
  -Uninstall    Remove ONLY links pointing to this skill directory
  -Help         Show this message and exit 0
"@
}

if ($ExtraArgs -and $ExtraArgs.Count -gt 0) {
    if ($ExtraArgs.Count -eq 1 -and ($ExtraArgs[0] -eq '--help' -or $ExtraArgs[0] -eq '-h')) {
        Show-Usage
        exit 0
    }
    [Console]::Error.WriteLine("ERROR unexpected argument(s): $($ExtraArgs -join ' ')")
    Show-Usage | ForEach-Object { [Console]::Error.WriteLine($_) }
    exit 2
}

if ($Help) {
    Show-Usage
    exit 0
}

if ($Check -and $Uninstall) {
    [Console]::Error.WriteLine("ERROR -Check and -Uninstall cannot be combined")
    exit 2
}

function Normalize-WinPath([string]$p) {
    if ([string]::IsNullOrWhiteSpace($p)) { return $null }
    $s = $p.Trim()
    if ($s.StartsWith('\\?\UNC\')) {
        $s = '\\' + $s.Substring(8)
    } elseif ($s.StartsWith('\??\UNC\')) {
        $s = '\\' + $s.Substring(8)
    } elseif ($s.StartsWith('\\?\')) {
        $s = $s.Substring(4)
    } elseif ($s.StartsWith('\??\')) {
        $s = $s.Substring(4)
    }
    try {
        $s = [System.IO.Path]::GetFullPath($s)
    } catch {
        # Keep cleaned string if path syntax cannot be resolved
    }
    if ($s.Length -gt 3) {
        $s = $s.TrimEnd('\', '/')
    }
    return $s
}

function Paths-Equal([string]$a, [string]$b) {
    if (-not $a -or -not $b) { return $false }
    return [string]::Equals($a, $b, [System.StringComparison]::OrdinalIgnoreCase)
}

$srcRaw = Join-Path $PSScriptRoot '..'
$src = Normalize-WinPath (Resolve-Path -LiteralPath $srcRaw).Path

if (-not (Test-Path -LiteralPath (Join-Path $src 'SKILL.md') -PathType Leaf)) {
    [Console]::Error.WriteLine("ERROR SKILL.md not found next to scripts/: $src")
    exit 2
}

if (-not $Check -and -not $Uninstall -and $src.StartsWith('\\')) {
    [Console]::Error.WriteLine("ERROR Windows directory junctions cannot target a UNC/network path: $src")
    exit 2
}

$useCursor = [bool]($Cursor -or $All)
$useAntigravity = [bool]($Antigravity -or $All)

$homeDir = Normalize-WinPath $HOME
$rawTargets = [System.Collections.Generic.List[string]]::new()
$rawTargets.Add((Join-Path $homeDir '.agents\skills\tutor'))
$rawTargets.Add((Join-Path $homeDir '.claude\skills\tutor'))
$rawTargets.Add((Join-Path $homeDir '.codex\skills\tutor'))

if ($useCursor) {
    $rawTargets.Add((Join-Path $homeDir '.cursor\skills\tutor'))
}

if ($useAntigravity) {
    $rawTargets.Add((Join-Path $homeDir '.gemini\antigravity\skills\tutor'))
    $geminiCfg = Join-Path $homeDir '.gemini\config'
    if (Test-Path -LiteralPath $geminiCfg -PathType Container) {
        $rawTargets.Add((Join-Path $geminiCfg 'skills\tutor'))
    }
}

if ($PSBoundParameters.ContainsKey('Project')) {
    if ([string]::IsNullOrWhiteSpace($Project)) {
        [Console]::Error.WriteLine("ERROR -Project requires a non-empty existing directory path")
        exit 2
    }
    if (-not (Test-Path -LiteralPath $Project -PathType Container)) {
        [Console]::Error.WriteLine("ERROR -Project directory does not exist: $Project")
        exit 2
    }
    $proj = Normalize-WinPath (Resolve-Path -LiteralPath $Project).Path
    $rawTargets.Add((Join-Path $proj '.agents\skills\tutor'))
    $rawTargets.Add((Join-Path $proj '.claude\skills\tutor'))
    if ($useCursor) {
        $rawTargets.Add((Join-Path $proj '.cursor\skills\tutor'))
    }
}

# Deduplicate normalized targets while preserving order
$seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
$targets = [System.Collections.Generic.List[string]]::new()
foreach ($rt in $rawTargets) {
    $norm = Normalize-WinPath $rt
    if ($seen.Add($norm)) {
        $targets.Add($norm)
    }
}

function Inspect-Target([string]$targetPath) {
    if (Paths-Equal $targetPath $src) {
        return [pscustomobject]@{ State = 'self'; Target = $src; RawTarget = $src; IsLink = $false }
    }
    $item = Get-Item -LiteralPath $targetPath -Force -ErrorAction SilentlyContinue
    if (-not $item) {
        return [pscustomobject]@{ State = 'missing'; Target = $null; RawTarget = $null; IsLink = $false }
    }
    $isLink = [bool]($item.LinkType -or ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint))
    if (-not $isLink) {
        return [pscustomobject]@{ State = 'conflict-dir'; Target = $null; RawTarget = $null; IsLink = $false }
    }
    $raw = $null
    if ($item.Target) {
        $raw = @($item.Target)[0]
    }
    $resolvedTarget = $null
    if ($raw) {
        $cleanRaw = $raw
        if ($cleanRaw.StartsWith('\\?\UNC\')) { $cleanRaw = '\\' + $cleanRaw.Substring(8) }
        elseif ($cleanRaw.StartsWith('\??\UNC\')) { $cleanRaw = '\\' + $cleanRaw.Substring(8) }
        elseif ($cleanRaw.StartsWith('\\?\')) { $cleanRaw = $cleanRaw.Substring(4) }
        elseif ($cleanRaw.StartsWith('\??\')) { $cleanRaw = $cleanRaw.Substring(4) }
        if (-not [System.IO.Path]::IsPathRooted($cleanRaw)) {
            $cleanRaw = Join-Path (Split-Path -Parent $targetPath) $cleanRaw
        }
        $resolvedTarget = Normalize-WinPath $cleanRaw
    }
    $exists = $false
    if ($resolvedTarget) {
        $exists = Test-Path -LiteralPath $resolvedTarget
    }
    if (-not $exists) {
        return [pscustomobject]@{ State = 'broken'; Target = $resolvedTarget; RawTarget = $raw; IsLink = $true }
    }
    if (Paths-Equal $resolvedTarget $src) {
        return [pscustomobject]@{ State = 'ok'; Target = $resolvedTarget; RawTarget = $raw; IsLink = $true }
    }
    return [pscustomobject]@{ State = 'conflict-link'; Target = $resolvedTarget; RawTarget = $raw; IsLink = $true }
}

$hadError = $false

foreach ($t in $targets) {
    $info = Inspect-Target $t

    if ($Check) {
        switch ($info.State) {
            'self'          { Write-Host "self     $t" }
            'ok'            { Write-Host "ok       $t -> $($info.Target)" }
            'missing'       { Write-Host "missing  $t"; $hadError = $true }
            'broken'        { Write-Host "broken   $t -> $($info.RawTarget)"; $hadError = $true }
            'conflict-link' { Write-Host "conflict $t -> $($info.Target) (different source)"; $hadError = $true }
            'conflict-dir'  { Write-Host "conflict $t (real folder)"; $hadError = $true }
        }
        continue
    }

    if ($Uninstall) {
        switch ($info.State) {
            'self' {
                Write-Host "self     $t (source directory, not touched)"
            }
            'ok' {
                if ($DryRun) {
                    Write-Host "[dry-run] remove  $t"
                } else {
                    try {
                        # Directory.Delete on a junction/dir-symlink removes only the link
                        [System.IO.Directory]::Delete($t, $false)
                        Write-Host "removed  $t"
                    } catch {
                        [Console]::Error.WriteLine("ERROR failed to remove link ${t}: $_")
                        $hadError = $true
                    }
                }
            }
            'broken' {
                Write-Host "skip     $t -> $($info.RawTarget) (broken link to other target, not touched)"
            }
            'conflict-link' {
                Write-Host "skip     $t -> $($info.Target) (different source, not touched)"
            }
            'conflict-dir' {
                Write-Host "skip     $t (real folder, not touched)"
            }
            'missing' {
                Write-Host "absent   $t"
            }
        }
        continue
    }

    # Default install mode
    switch ($info.State) {
        'self' {
            Write-Host "self     $t"
        }
        'ok' {
            Write-Host "ok       $t"
        }
        'broken' {
            Write-Host "broken   $t -> $($info.RawTarget) (remove it first)"
            $hadError = $true
        }
        'conflict-link' {
            Write-Host "conflict $t -> $($info.Target) (different source; remove it first)"
            $hadError = $true
        }
        'conflict-dir' {
            Write-Host "conflict $t (real folder; move it away first)"
            $hadError = $true
        }
        'missing' {
            if ($DryRun) {
                Write-Host "[dry-run] link    $t -> $src"
            } else {
                try {
                    $parent = Split-Path -Parent $t
                    if (-not (Test-Path -LiteralPath $parent)) {
                        New-Item -ItemType Directory -Force -Path $parent | Out-Null
                    }
                    New-Item -ItemType Junction -Path $t -Target $src | Out-Null
                    Write-Host "linked   $t -> $src"
                } catch {
                    [Console]::Error.WriteLine("ERROR failed to link ${t} -> ${src}: $_")
                    $hadError = $true
                }
            }
        }
    }
}

if (-not $Check -and -not $Uninstall -and -not $DryRun -and -not $hadError) {
    Write-Host ""
    Write-Host "Invoke with: /tutor 继续   (or: 用 tutor skill，继续)"
    Write-Host "If an agent does not list the skill, tell it: 读 $src\SKILL.md"
}

if ($hadError) { exit 1 }
exit 0
