[CmdletBinding()]
param([string]$ProjectRoot = '')

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function New-UnicodeText([int[]]$CodePoints) {
    return -join ($CodePoints | ForEach-Object { [char]$_ })
}

$AppName = New-UnicodeText @(0x68A6,0x5E7B,0x8D26,0x53F7,0x6210,0x957F,0x6295,0x8D44,0x52A9,0x624B)
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) { $ProjectRoot = $PSScriptRoot }
$ProjectRoot = [System.IO.Path]::GetFullPath($ProjectRoot)
$ExecutablePath = Join-Path (Join-Path (Join-Path $ProjectRoot 'release') $AppName) ($AppName + '.exe')
$IconDirectory = Join-Path $ProjectRoot 'assets\icons'
$AppIconPath = Join-Path $IconDirectory 'dream-account-assistant.ico'
$ChatGptIconPath = Join-Path $IconDirectory 'chatgpt-web.ico'
if (-not (Test-Path -LiteralPath $ExecutablePath -PathType Leaf)) {
    throw "Formal EXE is missing: $ExecutablePath"
}

New-Item -ItemType Directory -Path $IconDirectory -Force | Out-Null
Add-Type -AssemblyName System.Drawing
function New-TextIcon {
    param([string]$Path, [string]$Text, [System.Drawing.Color]$Background, [System.Drawing.Color]$Foreground)
    $bitmap = New-Object System.Drawing.Bitmap 64, 64
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $graphics.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $graphics.Clear([System.Drawing.Color]::Transparent)
    $brush = New-Object System.Drawing.SolidBrush $Background
    $graphics.FillEllipse($brush, 2, 2, 60, 60)
    $font = New-Object System.Drawing.Font('Microsoft YaHei UI', 24, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $textBrush = New-Object System.Drawing.SolidBrush $Foreground
    $format = New-Object System.Drawing.StringFormat
    $format.Alignment = [System.Drawing.StringAlignment]::Center
    $format.LineAlignment = [System.Drawing.StringAlignment]::Center
    $graphics.DrawString($Text, $font, $textBrush, (New-Object System.Drawing.RectangleF 2, 2, 60, 60), $format)
    $icon = [System.Drawing.Icon]::FromHandle($bitmap.GetHicon())
    $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::Create)
    try { $icon.Save($stream) }
    finally {
        $stream.Dispose(); $icon.Dispose(); $format.Dispose(); $textBrush.Dispose()
        $font.Dispose(); $brush.Dispose(); $graphics.Dispose(); $bitmap.Dispose()
    }
}
if (-not (Test-Path -LiteralPath $AppIconPath -PathType Leaf)) {
    New-TextIcon $AppIconPath (New-UnicodeText @(0x68A6)) ([System.Drawing.Color]::FromArgb(38,113,181)) ([System.Drawing.Color]::White)
}
if (-not (Test-Path -LiteralPath $ChatGptIconPath -PathType Leaf)) {
    New-TextIcon $ChatGptIconPath 'AI' ([System.Drawing.Color]::FromArgb(16,126,101)) ([System.Drawing.Color]::White)
}

$Shell = New-Object -ComObject WScript.Shell
$Desktop = $Shell.SpecialFolders.Item('Desktop')
if ([string]::IsNullOrWhiteSpace($Desktop)) { throw 'Desktop path is unavailable.' }
$AppShortcutPath = Join-Path $Desktop ($AppName + '.lnk')
$AppShortcut = $Shell.CreateShortcut($AppShortcutPath)
$AppShortcut.TargetPath = $ExecutablePath
$AppShortcut.Arguments = '--environment production'
$AppShortcut.WorkingDirectory = $ProjectRoot
$AppShortcut.Description = 'MH Account Growth Investment Assistant - Production'
$AppShortcut.IconLocation = "$AppIconPath,0"
$AppShortcut.Save()

$ExplorerPath = Join-Path $env:WINDIR 'explorer.exe'
$ChatGptShortcutPath = Join-Path $Desktop 'ChatGPT.lnk'
$ChatGptShortcut = $Shell.CreateShortcut($ChatGptShortcutPath)
$ChatGptShortcut.TargetPath = $ExplorerPath
$ChatGptShortcut.Arguments = 'https://chatgpt.com/'
$ChatGptShortcut.WorkingDirectory = $Desktop
$ChatGptShortcut.Description = 'Open ChatGPT in the default browser'
$ChatGptShortcut.IconLocation = "$ChatGptIconPath,0"
$ChatGptShortcut.Save()

$Check = $Shell.CreateShortcut($AppShortcutPath)
if ($Check.TargetPath -ne $ExecutablePath -or $Check.Arguments -ne '--environment production') {
    throw 'Application shortcut verification failed.'
}
if ($Check.WorkingDirectory -ne $ProjectRoot) { throw 'Shortcut working directory verification failed.' }
Write-Output 'SHORTCUT_DEPLOYMENT_OK'
Write-Output "APP_SHORTCUT=$AppShortcutPath"
Write-Output "APP_TARGET=$ExecutablePath"
Write-Output "CHATGPT_SHORTCUT=$ChatGptShortcutPath"
