param(
    [string]$Message = "chore: update guide, prompt, or tools"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

$gitCmd = Get-Command git -ErrorAction SilentlyContinue
$git = if ($gitCmd) { $gitCmd.Source } elseif (Test-Path "$env:ProgramFiles\Git\cmd\git.exe") { "$env:ProgramFiles\Git\cmd\git.exe" } else { throw "git.exe not found in PATH or Program Files" }

Write-Host "[1/3] Running sensitive data audit..."
python "$RepoRoot\tools\audit_sensitive.py"
if ($LASTEXITCODE -ne 0) {
    throw "Sensitive data audit failed! Push aborted."
}

Write-Host "[2/3] Staging & committing changes..."
& $git add -A
$status = & $git status --porcelain
if (-not $status) {
    Write-Host "Nothing to commit; working tree clean."
    exit 0
}
& $git commit -m $Message

Write-Host "[3/3] Pushing to origin..."
& $git push
