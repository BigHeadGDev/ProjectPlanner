param([switch]$UseInstalled, [switch]$Promote, [string]$Candidate)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$release = Join-Path $PSScriptRoot "release"
$current = Join-Path $release "Current"
$version = (Select-String -Path planner.py -Pattern '^VERSION = "([0-9]+\.[0-9]+\.[0-9]+)"$').Matches.Groups[1].Value
if (!$version) { throw "Missing version" }
function Invoke-BuildStep {
    param($Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE) { throw "Build failed: $Program" }
}
if (!$Candidate) {
    $Candidate = "Candidate-$version-$([guid]::NewGuid().ToString('N'))"
} elseif (!$Promote) { throw "Use -Promote for an existing tested candidate." }
if ($Candidate -notmatch ('^Candidate-' + [regex]::Escape($version) + '-[a-f0-9]{32}$')) { throw "Invalid candidate" }
$output = Join-Path $release $Candidate
$exe = Join-Path $output "ProjectPlanner\ProjectPlanner.exe"
if (!(Test-Path -LiteralPath $output)) {
    if ($Promote) { throw "Build and check candidate before promotion" }
    $compiler = if ($env:ISCC) { $env:ISCC } else { (Get-Command ISCC.exe -ErrorAction Stop).Source }
    $python = ".desktop\Scripts\python.exe"
    if (!$UseInstalled) {
        Invoke-BuildStep uv @("venv","--allow-existing","--python","3.12.16",".desktop")
        Invoke-BuildStep uv @("pip","sync","--python",$python,"requirements-desktop.txt")
        if (Get-Command npm.cmd -ErrorAction Ignore) { Invoke-BuildStep npm.cmd @("ci") }
    }
    Invoke-BuildStep node @("node_modules/typescript/bin/tsc","--noEmit")
    Invoke-BuildStep node @("node_modules/vite/bin/vite.js","build")
    $savedPath = $env:Path
    try {
        $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
        Invoke-BuildStep $python @("-I","-B","-m","PyInstaller","--clean","--noconfirm",
            "--distpath",$output,"--log-level","WARN","windows.spec")
    } finally {
        $env:Path = $savedPath
    }
    if (!(Test-Path -LiteralPath $exe)) { throw "Missing executable" }
    Invoke-BuildStep $python @("-I","-B","package_release.py",$output,$version)
    Invoke-BuildStep $compiler @("/Qp","/DVersion=$version","/DCandidate=$output","installer.iss")
    if (!(Test-Path -LiteralPath (Join-Path $output "ProjectPlanner-Setup-v$version.exe"))) { throw "Missing installer" }
    $checksums = foreach ($file in @("ProjectPlanner-Setup-v$version.exe","ProjectPlanner-Portable-v$version.zip")) {
        $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $output $file)).Hash.ToLowerInvariant()
        "$hash  $file"
    }
    Set-Content -LiteralPath (Join-Path $output "SHA256SUMS.txt") -Value $checksums -Encoding ascii
    Set-Content -LiteralPath (Join-Path $output "VERSION") -Value $version
    Write-Output "Check $exe then run .\package.ps1 -Promote -Candidate $Candidate"
    return
}
if (!$Promote -or !(Test-Path -LiteralPath $exe) -or (Get-Content -LiteralPath (Join-Path $output "VERSION")) -ne $version) { throw "Invalid build" }
foreach ($dir in @($release,$output,$current,(Join-Path $release "Archive"))) {
    if ((Test-Path -LiteralPath $dir) -and ((Get-Item -LiteralPath $dir).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Unexpected release link" }
}
$running = Get-Process -Name ProjectPlanner -ErrorAction SilentlyContinue
foreach ($app in $running) {
    if (!$app.Path -or $app.Path -eq $exe -or $app.Path -eq (Join-Path $current "ProjectPlanner\ProjectPlanner.exe")) { throw "Close the running release before switching" }
}
$archive = $null
if (Test-Path -LiteralPath $current) {
    $old = Get-Content -LiteralPath (Join-Path $current "VERSION")
    if ($old -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') { throw "Invalid previous version" }
    $archive = Join-Path $release "Archive\$old"
    if (Test-Path -LiteralPath $archive) { $archive += "-$([guid]::NewGuid().ToString('N'))" }
    [void][IO.Directory]::CreateDirectory((Join-Path $release "Archive"))
    [IO.Directory]::Move($current,$archive)
}
try {
    [IO.Directory]::Move($output,$current)
} catch {
    if ($archive -and !(Test-Path -LiteralPath $current)) { [IO.Directory]::Move($archive,$current) }
    throw
}
Write-Output "Current $version at $current\ProjectPlanner\ProjectPlanner.exe"
