<#
.SYNOPSIS
    Helper wrapper to invoke the local OpenAI Codex CLI cleanly from Windows PowerShell 5.1.
#>
[CmdletBinding()]
param(
    [ValidateSet('exec', 'review', 'status')]
    [string]$Mode = 'exec',

    [string]$Prompt,

    [string]$PromptFile,

    [string]$WorkDir = (Get-Location).Path,

    [ValidateSet('read-only', 'workspace-write', 'danger-full-access')]
    [string]$Sandbox = 'read-only',

    [string]$Model,

    [ValidateSet('', 'low', 'medium', 'high', 'xhigh', 'max')]
    [string]$ReasoningEffort = '',

    [switch]$Ephemeral,

    [string]$OutputFile,

    [switch]$RawOutput,

    [string[]]$Image,

    [switch]$Uncommitted,

    [string]$Base,

    [string]$Commit,

    [string]$Title
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Ensure UTF-8 without BOM across PowerShell 5.1 pipelines and console streams
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = $utf8NoBom
try {
    [Console]::OutputEncoding = $utf8NoBom
    [Console]::InputEncoding = $utf8NoBom
}
catch {
    # Non-interactive hosts without a console handle can throw; $OutputEncoding still applies.
}

function Resolve-PromptText {
    param(
        [string]$InlinePrompt,
        [string]$FilePath,
        [System.Text.Encoding]$Encoding
    )

    if (-not [string]::IsNullOrEmpty($FilePath)) {
        if (-not (Test-Path -LiteralPath $FilePath -PathType Leaf)) {
            throw "PromptFile not found: $FilePath"
        }
        return [System.IO.File]::ReadAllText($FilePath, $Encoding)
    }

    return $InlinePrompt
}

function Format-CliOutput {
    param([object[]]$Lines)

    if ($null -eq $Lines -or $Lines.Count -eq 0) {
        return ''
    }

    $stringLines = foreach ($item in $Lines) {
        if ($null -ne $item) {
            $item.ToString()
        }
    }
    return ($stringLines -join [Environment]::NewLine)
}

function Invoke-NativeCodex {
    param(
        [string[]]$Arguments,
        [string]$StdinText
    )

    $prevPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        if ($PSBoundParameters.ContainsKey('StdinText') -and -not [string]::IsNullOrEmpty($StdinText)) {
            $lines = $StdinText | & codex @Arguments 2>&1
        }
        else {
            $lines = & codex @Arguments 2>&1
        }
        $code = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevPreference
    }

    return [PSCustomObject]@{
        ExitCode = $code
        Output   = (Format-CliOutput -Lines $lines)
    }
}

# Pre-flight check: ensure standalone codex CLI is available in PATH
$codexCmd = Get-Command codex -ErrorAction SilentlyContinue
if ($null -eq $codexCmd) {
    [Console]::Error.WriteLine('Error: `codex` CLI was not found in PATH. Install it with: npm install -g @openai/codex')
    exit 1
}

if ($Mode -eq 'status') {
    Write-Output "codex path: $($codexCmd.Source)"
    $versionRes = Invoke-NativeCodex -Arguments @('--version')
    Write-Output "codex version: $($versionRes.Output)"

    $codexHome = Join-Path $env:USERPROFILE '.codex'
    $configPath = Join-Path $codexHome 'config.toml'
    if (Test-Path -LiteralPath $configPath -PathType Leaf) {
        Write-Output "config.toml (non-secret settings):"
        $configLines = [System.IO.File]::ReadAllLines($configPath, $utf8NoBom)
        foreach ($line in $configLines) {
            if ($line -match '^\s*(model|model_provider|model_reasoning_effort|model_catalog_json)\s*=') {
                Write-Output "  $($line.Trim())"
            }
        }
    }
    else {
        Write-Output "config.toml: not found at $configPath"
    }

    $catalogPath = Join-Path $codexHome 'cc-switch-model-catalog.json'
    if (Test-Path -LiteralPath $catalogPath -PathType Leaf) {
        try {
            $catalogRaw = [System.IO.File]::ReadAllText($catalogPath, $utf8NoBom)
            $catalog = $catalogRaw | ConvertFrom-Json
            if ($null -ne $catalog.models) {
                Write-Output "model catalog:"
                foreach ($m in $catalog.models) {
                    Write-Output "  - $($m.slug) ($($m.display_name))"
                }
            }
        }
        catch {
            Write-Output "model catalog: failed to parse $catalogPath"
        }
    }

    Write-Output "note: 'codex login status' may report 'Not logged in' when model_provider = `"custom`"; this is normal."
    exit 0
}

if (-not (Test-Path -LiteralPath $WorkDir -PathType Container)) {
    [Console]::Error.WriteLine("Error: WorkDir does not exist: $WorkDir")
    exit 1
}

$promptText = Resolve-PromptText -InlinePrompt $Prompt -FilePath $PromptFile -Encoding $utf8NoBom

if ($Mode -eq 'exec') {
    if ([string]::IsNullOrWhiteSpace($promptText)) {
        [Console]::Error.WriteLine('Error: -Prompt or -PromptFile is required when -Mode exec is used.')
        exit 1
    }

    $tempOutFile = $null
    $effectiveOutFile = $OutputFile
    if ([string]::IsNullOrWhiteSpace($effectiveOutFile)) {
        $tempOutFile = [System.IO.Path]::GetTempFileName()
        $effectiveOutFile = $tempOutFile
    }

    try {
        $codexArgs = New-Object System.Collections.Generic.List[string]
        $codexArgs.Add('exec')
        $codexArgs.Add('-C')
        $codexArgs.Add($WorkDir)
        $codexArgs.Add('-s')
        $codexArgs.Add($Sandbox)
        $codexArgs.Add('--color')
        $codexArgs.Add('never')
        $codexArgs.Add('--skip-git-repo-check')

        if (-not [string]::IsNullOrWhiteSpace($Model)) {
            $codexArgs.Add('-m')
            $codexArgs.Add($Model)
        }
        if (-not [string]::IsNullOrWhiteSpace($ReasoningEffort)) {
            $codexArgs.Add('-c')
            $codexArgs.Add("model_reasoning_effort=$ReasoningEffort")
        }
        if ($Ephemeral) {
            $codexArgs.Add('--ephemeral')
        }
        if ($null -ne $Image) {
            foreach ($imgPath in $Image) {
                if (-not [string]::IsNullOrWhiteSpace($imgPath)) {
                    $codexArgs.Add('-i')
                    $codexArgs.Add($imgPath)
                }
            }
        }

        $codexArgs.Add('-o')
        $codexArgs.Add($effectiveOutFile)
        $codexArgs.Add('-')

        $execRes = Invoke-NativeCodex -Arguments $codexArgs.ToArray() -StdinText $promptText
        $exitCode = $execRes.ExitCode
        $rawLog = $execRes.Output

        if ($exitCode -ne 0) {
            if (-not [string]::IsNullOrEmpty($rawLog)) {
                [Console]::Error.WriteLine($rawLog)
            }
            exit $exitCode
        }

        if ($RawOutput) {
            if (-not [string]::IsNullOrEmpty($rawLog)) {
                Write-Output $rawLog
            }
            exit 0
        }

        $finalMessage = ''
        if (Test-Path -LiteralPath $effectiveOutFile -PathType Leaf) {
            $finalMessage = [System.IO.File]::ReadAllText($effectiveOutFile, $utf8NoBom)
        }

        if (-not [string]::IsNullOrWhiteSpace($finalMessage)) {
            Write-Output $finalMessage.TrimEnd("`r", "`n")
        }
        elseif (-not [string]::IsNullOrEmpty($rawLog)) {
            Write-Output $rawLog
        }
        exit 0
    }
    finally {
        if ($null -ne $tempOutFile -and (Test-Path -LiteralPath $tempOutFile -PathType Leaf)) {
            Remove-Item -LiteralPath $tempOutFile -Force -ErrorAction SilentlyContinue
        }
    }
}

if ($Mode -eq 'review') {
    $codexArgs = New-Object System.Collections.Generic.List[string]
    $codexArgs.Add('review')

    if (-not [string]::IsNullOrWhiteSpace($Model)) {
        $codexArgs.Add('-c')
        $codexArgs.Add("model=$Model")
    }
    if (-not [string]::IsNullOrWhiteSpace($ReasoningEffort)) {
        $codexArgs.Add('-c')
        $codexArgs.Add("model_reasoning_effort=$ReasoningEffort")
    }
    if ($Uncommitted) {
        $codexArgs.Add('--uncommitted')
    }
    if (-not [string]::IsNullOrWhiteSpace($Base)) {
        $codexArgs.Add('--base')
        $codexArgs.Add($Base)
    }
    if (-not [string]::IsNullOrWhiteSpace($Commit)) {
        $codexArgs.Add('--commit')
        $codexArgs.Add($Commit)
    }
    if (-not [string]::IsNullOrWhiteSpace($Title)) {
        $codexArgs.Add('--title')
        $codexArgs.Add($Title)
    }

    Push-Location -LiteralPath $WorkDir
    try {
        if (-not [string]::IsNullOrWhiteSpace($promptText)) {
            $codexArgs.Add('-')
            $reviewRes = Invoke-NativeCodex -Arguments $codexArgs.ToArray() -StdinText $promptText
        }
        else {
            $reviewRes = Invoke-NativeCodex -Arguments $codexArgs.ToArray()
        }
        $exitCode = $reviewRes.ExitCode
        $reviewOut = $reviewRes.Output
        if (-not [string]::IsNullOrEmpty($reviewOut)) {
            if ($exitCode -ne 0) {
                [Console]::Error.WriteLine($reviewOut)
            }
            else {
                Write-Output $reviewOut
            }
        }
        exit $exitCode
    }
    finally {
        Pop-Location
    }
}
