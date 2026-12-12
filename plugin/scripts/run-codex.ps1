[CmdletBinding()]
param(
    [string]$TargetPath='',
    [ValidateSet('read-only','write')][string]$Mode='write',
    [ValidateSet('low','medium','high','xhigh','max','ultra','persistent')][string]$Effort='medium',
    [ValidateSet('inherit','fast','standard')][string]$Speed='inherit',
    [string]$Model='', [string]$Prompt='', [string]$PromptFile='',
    [string]$ResumeSessionId='', [switch]$InPlace, [string]$DispatchId='',
    [ValidateSet('','read-only','workspace-write','full-access',IgnoreCase=$false)][string]$Sandbox='',
    [string]$CodexPath=''
)
$ErrorActionPreference = 'Stop'
if (-not $Sandbox) {
    $Sandbox = if ($Mode -eq 'read-only') { 'read-only' }
        elseif ($null -eq $env:ANTIGRAVITY_MONITOR_WRITE_SANDBOX) { 'full-access' }
        elseif ($env:ANTIGRAVITY_MONITOR_WRITE_SANDBOX -cin @('workspace-write','full-access')) { $env:ANTIGRAVITY_MONITOR_WRITE_SANDBOX }
        else { throw 'ANTIGRAVITY_MONITOR_WRITE_SANDBOX must be workspace-write or full-access' }
}
if ($Mode -eq 'read-only' -and $Sandbox -ne 'read-only') { throw 'Read-only mode requires the read-only sandbox' }
if ($PSBoundParameters.ContainsKey('DispatchId')) {
    if (-not $DispatchId -or $DispatchId -match '[\s\p{Cc}]' -or
        ($DispatchId -replace '[\uD800-\uDBFF][\uDC00-\uDFFF]', '_').Length -gt 128) {
        throw 'Invalid dispatch ID'
    }
} else { $DispatchId = [guid]::NewGuid().ToString() }
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$OutputEncoding = [Text.UTF8Encoding]::new($false)
if (-not $CodexPath) {
    $CodexPath = (Get-Command codex -ErrorAction SilentlyContinue).Source
    if (-not $CodexPath) {
        foreach ($candidate in @((Join-Path $env:APPDATA 'npm/codex.cmd'), (Join-Path $env:LOCALAPPDATA 'Programs/OpenAI/Codex/bin/codex.exe'), (Join-Path $env:USERPROFILE '.local/bin/codex.exe'))) {
            if (Test-Path -LiteralPath $candidate -PathType Leaf) { $CodexPath = $candidate; break }
        }
    }
}
if (-not $CodexPath) { throw 'codex not found' }
if ($PromptFile) { $Prompt = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $PromptFile).Path, [Text.Encoding]::UTF8) }
if (-not $Prompt.Trim()) { throw 'Provide -Prompt or -PromptFile' }

function Resolve-ScratchPath([string]$Path, [int]$LinkDepth=0) {
    $parent = [IO.Path]::GetDirectoryName($Path)
    if (-not $parent) { return $Path }
    $parent = Resolve-ScratchPath $parent $LinkDepth
    $Path = [IO.Path]::Combine($parent, [IO.Path]::GetFileName($Path))
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        $link = @($item.Target)[0]
        if (-not $link -or $LinkDepth -ge 40) { throw 'TargetPath must be a directory' }
        $linkPath = [IO.Path]::GetFullPath([IO.Path]::Combine($parent, $link))
        return (Resolve-ScratchPath $linkPath ($LinkDepth + 1))
    }
    return $Path
}

$userHome = if ($HOME) { $HOME } else { $env:USERPROFILE }
$scratchTask = -not $TargetPath
if ($scratchTask -or -not (Test-Path -LiteralPath $TargetPath)) {
    $scratchRoot = if ($env:ANTIGRAVITY_SCRATCH_DIR) { $env:ANTIGRAVITY_SCRATCH_DIR } else { Join-Path $userHome '.gemini/antigravity/scratch' }
    $scratchRoot = Resolve-ScratchPath ($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($scratchRoot))
    if ($scratchTask) { $TargetPath = Join-Path $scratchRoot 'codex-tasks' }
    $target = Resolve-ScratchPath ($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($TargetPath))
    $separator = [IO.Path]::DirectorySeparatorChar
    $comparison = if ($separator -eq '\') { [StringComparison]::OrdinalIgnoreCase } else { [StringComparison]::Ordinal }
    $scratchPrefix = $scratchRoot.TrimEnd($separator) + $separator
    if (-not ($target.TrimEnd($separator) + $separator).StartsWith($scratchPrefix, $comparison)) {
        throw 'TargetPath must be a directory'
    }
    [IO.Directory]::CreateDirectory($target) | Out-Null
    if ($scratchTask) {
        $stamp = [DateTime]::Now.ToString('yyyyMMdd-HHmmss', [Globalization.CultureInfo]::InvariantCulture)
        $suffix = [guid]::NewGuid().ToString('N').Substring(0,8)
        $parent = [System.Management.Automation.WildcardPattern]::Escape($target)
        $target = (New-Item -ItemType Directory -Path $parent -Name "task-$stamp-$suffix").FullName
    }
} else {
    $target = (Resolve-Path -LiteralPath $TargetPath).Path
    if (-not (Test-Path -LiteralPath $target -PathType Container)) { throw 'TargetPath must be a directory' }
}
$root = $null
$isGit = $false
if (-not $scratchTask -and (Get-Command git -ErrorAction SilentlyContinue)) {
    $old = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $root = & git -C $target rev-parse --show-toplevel 2>$null
        $isGit = ($LASTEXITCODE -eq 0 -and [bool]$root)
    } finally { $ErrorActionPreference = $old }
}
if ($isGit -and -not $InPlace) { $target = $root.Trim() }
$config = 'model_reasoning_effort="{0}"' -f $Effort
if ($PSVersionTable.PSVersion -lt [version]'7.3' -or $PSNativeCommandArgumentPassing -eq 'Legacy' -or
    ($PSNativeCommandArgumentPassing -eq 'Windows' -and $CodexPath -match '\.(cmd|bat|ps1)$')) {
    $config = $config.Replace('"', '\"')
}
$arguments = @('exec')
if (-not $ResumeSessionId -or $InPlace) { $arguments += @('-C',$target) }
if ($Sandbox -eq 'full-access') { $arguments += '--dangerously-bypass-approvals-and-sandbox' }
else { $arguments += @('-s',$Sandbox) }
$arguments += @('-c',$config)
if ($Speed -eq 'fast') { $arguments += @('-c','service_tier=fast') }
if ($Speed -eq 'standard') { $arguments += @('-c','service_tier=default') }
if (-not $isGit) { $arguments += '--skip-git-repo-check' }
if (-not $ResumeSessionId -and $isGit -and $Mode -eq 'write' -and -not $InPlace) { $arguments += '--worktree' }
if ($Model) { $arguments += @('-m',$Model) }
if ($ResumeSessionId) { $arguments += @('resume',$ResumeSessionId) }
$arguments += @('--json','-')
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $userHome '.codex' }
[IO.Directory]::CreateDirectory($codexHome) | Out-Null
$python = $env:ANTIGRAVITY_MONITOR_PYTHON
if (-not $python) {
    $mcpConfig = Join-Path (Split-Path $PSScriptRoot) 'mcp_config.json'
    if (Test-Path -LiteralPath $mcpConfig) {
        $servers = ([IO.File]::ReadAllText($mcpConfig) | ConvertFrom-Json).mcpServers
        $entry = $servers.PSObject.Properties | Where-Object { $_.Value.args -contains '${PLUGIN_ROOT}/server.py' -and $_.Value.args -contains ("--monitor-connection=" + $_.Name) } | Select-Object -First 1
        $python = if ($entry) { $entry.Value.command } else { $servers.monitor.command }
    }
    if (-not $python) { $python = (Get-Command python -ErrorAction Stop).Source }
}
$env:CODEX_HOME = $codexHome
$env:AGCM_PS_PARENT = [string]$PID
$env:AGCM_PS_SPEC = ConvertTo-Json -Depth 4 -Compress -InputObject @{
    shell=(Get-Process -Id $PID).Path; cli=$CodexPath; argv=$arguments
    entry=@{codex_speed=$Speed; dispatch_id=$DispatchId; session_id=$ResumeSessionId; target_root=$target;
            mode=$Mode; sandbox=$Sandbox; model=$Model; effort=$Effort}
}
$Prompt | & $python (Join-Path $PSScriptRoot 'supervise_codex.py') --powershell
exit $LASTEXITCODE
