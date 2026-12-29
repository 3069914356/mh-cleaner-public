[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function New-UnicodeText([int[]]$CodePoints) {
    return -join ($CodePoints | ForEach-Object { [char]$_ })
}

$AppName = New-UnicodeText @(0x68A6,0x5E7B,0x8D26,0x53F7,0x6210,0x957F,0x6295,0x8D44,0x52A9,0x624B)
$BrowserName = (New-UnicodeText @(0x68A6,0x5E7B,0x52A9,0x624B)) + 'WebView2'
$ProjectRoot = [System.IO.Path]::GetFullPath($PSScriptRoot)
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$Icon = Join-Path $ProjectRoot 'assets\icons\dream-account-assistant.ico'
$ActivityFacts = Join-Path $ProjectRoot 'src\mh_growth_assistant\activity_facts_v1.json'
$ActivityScheduleRules = Join-Path $ProjectRoot 'src\mh_growth_assistant\activity_schedule_rules_v2.json'
$ChinaPracticalDecisionProfile = Join-Path $ProjectRoot 'src\mh_growth_assistant\china_practical_decision_profile_v51.json'
$ReleaseRoot = Join-Path $ProjectRoot 'release'
$AppDirectory = Join-Path $ReleaseRoot $AppName
$BuildRoot = Join-Path $ProjectRoot '.build\windows-release'
$SeedRoot = Join-Path $AppDirectory 'seed_data\production'
$InstallGuideName = (New-UnicodeText @(0x5B89,0x88C5,0x8BF4,0x660E)) + '.txt'
$InstallGuide = Join-Path (Join-Path $ProjectRoot 'installer') $InstallGuideName

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project Python is missing: $Python"
}
if (-not (Test-Path -LiteralPath $Icon -PathType Leaf)) {
    throw "Application icon is missing: $Icon"
}
if (-not (Test-Path -LiteralPath $ActivityFacts -PathType Leaf)) {
    throw "Activity facts resource is missing: $ActivityFacts"
}
if (-not (Test-Path -LiteralPath $ChinaPracticalDecisionProfile -PathType Leaf)) {
    throw "China practical decision profile resource is missing: $ChinaPracticalDecisionProfile"
}

& $Python -c "import PyInstaller, tkinter, sqlite3, openai, docx, pypdf, openpyxl"
if ($LASTEXITCODE -ne 0) { throw 'Packaging dependencies are missing.' }

New-Item -ItemType Directory -Path $ReleaseRoot -Force | Out-Null
New-Item -ItemType Directory -Path $BuildRoot -Force | Out-Null

$MainArgs = @(
    '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--onedir',
    '--name', $AppName, '--icon', $Icon,
    '--paths', (Join-Path $ProjectRoot 'src'), '--distpath', $ReleaseRoot,
    '--add-data', ($ActivityFacts + ';mh_growth_assistant'),
    '--add-data', ($ActivityScheduleRules + ';mh_growth_assistant'),
    '--add-data', ($ChinaPracticalDecisionProfile + ';mh_growth_assistant'),
    '--workpath', (Join-Path $BuildRoot 'app'), '--specpath', $BuildRoot,
    (Join-Path $ProjectRoot 'run_account_manager.py')
)
& $Python @MainArgs
if ($LASTEXITCODE -ne 0) { throw 'Main application packaging failed.' }

$BrowserArgs = @(
    '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--onefile',
    '--name', $BrowserName, '--icon', $Icon,
    '--paths', (Join-Path $ProjectRoot 'src'), '--collect-all', 'webview',
    '--hidden-import', 'clr', '--hidden-import', 'pythonnet',
    '--distpath', $BuildRoot, '--workpath', (Join-Path $BuildRoot 'webview2'),
    '--specpath', $BuildRoot, (Join-Path $ProjectRoot 'run_webview2_host.py')
)
& $Python @BrowserArgs
if ($LASTEXITCODE -ne 0) { throw 'WebView2 host packaging failed.' }

Copy-Item -LiteralPath (Join-Path $BuildRoot ($BrowserName + '.exe')) -Destination $AppDirectory -Force

& $Python (Join-Path $ProjectRoot 'scripts\prepare_installer_seed_data.py') `
    --source (Join-Path $ProjectRoot 'data\production') `
    --destination $SeedRoot
if ($LASTEXITCODE -ne 0) { throw 'Installer seed data preparation failed.' }
Copy-Item -LiteralPath $InstallGuide -Destination (Join-Path $AppDirectory $InstallGuideName) -Force

$AppExe = Join-Path $AppDirectory ($AppName + '.exe')
$BrowserExe = Join-Path $AppDirectory ($BrowserName + '.exe')
if (-not (Test-Path -LiteralPath $AppExe -PathType Leaf)) { throw 'Main EXE was not generated.' }
if (-not (Test-Path -LiteralPath $BrowserExe -PathType Leaf)) { throw 'Browser EXE was not generated.' }

# A frozen-build compatibility gate prevents another EXE/schema mismatch.
# The isolated data root is unique per build, so this never reads or changes
# the user's LocalAppData databases.
$CompatibilityDataRoot = Join-Path $BuildRoot ('schema-v3-smoke-' + [guid]::NewGuid().ToString('N'))
$PreviousDataRoot = [Environment]::GetEnvironmentVariable('MH_ASSISTANT_DATA_ROOT', 'Process')
try {
    [Environment]::SetEnvironmentVariable('MH_ASSISTANT_DATA_ROOT', $CompatibilityDataRoot, 'Process')
    & $AppExe --ui-smoke-test --environment production
    if ($LASTEXITCODE -ne 0) {
        throw "Frozen application failed the schema compatibility smoke test: exit $LASTEXITCODE"
    }
}
finally {
    [Environment]::SetEnvironmentVariable('MH_ASSISTANT_DATA_ROOT', $PreviousDataRoot, 'Process')
}

Write-Output 'WINDOWS_RELEASE_OK'
Write-Output "APP_EXE=$AppExe"
Write-Output "BROWSER_EXE=$BrowserExe"
Write-Output "SEED_ROOT=$SeedRoot"
