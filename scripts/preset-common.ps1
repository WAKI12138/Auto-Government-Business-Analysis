Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-GovPipelineContext {
    param([string]$DshHome)
    $repoRoot = Split-Path -Parent $PSScriptRoot
    if ([string]::IsNullOrWhiteSpace($DshHome)) {
        if (-not [string]::IsNullOrWhiteSpace($env:DSH_HOME)) { $DshHome = $env:DSH_HOME }
        else { $DshHome = Join-Path $HOME '.dsh' }
    }
    $source = Join-Path $repoRoot 'distribution\gov-pipeline'
    [pscustomobject]@{ RepoRoot=$repoRoot; DshHome=$DshHome; Source=$source }
}

function Assert-GovPipelineSource {
    param($Context)
    foreach ($relative in @('agent.cordis.yml','preset.yml','skills\responsibility-decomposition\SKILL.md','skills\digital-support-analysis\SKILL.md','skills\swimlane-generation\SKILL.md','skills\governance-pipeline\SKILL.md','skills\workflow-evidence-research\SKILL.md')) {
        $path = Join-Path $Context.Source $relative
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "缺少发布源文件：$path" }
    }
    foreach ($skill in Get-ChildItem -LiteralPath (Join-Path $Context.Source 'skills') -Directory) {
        $canonical = Join-Path $Context.RepoRoot "pipeline\skills\$($skill.Name)\SKILL.md"
        $published = Join-Path $skill.FullName 'SKILL.md'
        if (-not (Test-Path -LiteralPath $canonical -PathType Leaf)) { throw "缺少 Skill 源文件：$canonical" }
        if ((Get-FileHash -LiteralPath $canonical -Algorithm SHA256).Hash -ne (Get-FileHash -LiteralPath $published -Algorithm SHA256).Hash) {
            throw "Skill 源文件与发布副本不一致：$($skill.Name)。请同步后重新验证。"
        }
    }
    foreach ($script in @('evidence_research.py','research_to_swimlane.py','export_research_package.py')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Context.RepoRoot "pipeline\src\$script") -PathType Leaf)) { throw "缺少流程补证与交付工具：$script" }
    }
}

function Set-TextFileUtf8NoBom {
    param([string]$Path, [string]$Value)
    [System.IO.File]::WriteAllText($Path, $Value, (New-Object System.Text.UTF8Encoding($false)))
}

function Get-TreeDigest {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) { return $null }
    $rows = Get-ChildItem -LiteralPath $Path -File -Recurse | Where-Object { $_.Name -ne 'pipeline-root.txt' } | Sort-Object FullName | ForEach-Object {
        $relative = $_.FullName.Substring($Path.Length).TrimStart('\')
        "$relative`t$((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash)"
    }
    $text = $rows -join "`n"
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($text)
        ([System.BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-','').ToLowerInvariant()
    } finally { $sha.Dispose() }
}
