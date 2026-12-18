param([string]$OutputDir = "$PSScriptRoot\release")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
function Invoke-BuildStep {
    param($Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE) { throw "Build failed: $Program" }
}
$python = ".desktop\Scripts\python.exe"
Invoke-BuildStep uv @("venv","--allow-existing","--python","3.12.16",".desktop")
Invoke-BuildStep uv @("pip","sync","--python",$python,"requirements-desktop.txt")
if (Get-Command npm.cmd -ErrorAction Ignore) {
    Invoke-BuildStep npm.cmd @("ci")
} elseif (!(Test-Path node_modules/vite)) {
    throw "Install Node.js and npm first."
}
Invoke-BuildStep node @("node_modules/typescript/bin/tsc","--noEmit")
Invoke-BuildStep node @("node_modules/vite/bin/vite.js","build")
Invoke-BuildStep $python @("-m","PyInstaller","--noconfirm","--windowed","--onedir",
    "--name","ProjectPlanner","--icon","assets/Planner-Mixed.ico",
    "--add-data","assets:assets","--add-data","dist:dist",
    "--distpath",$OutputDir,"--specpath",".","--log-level","WARN","desktop.py")
