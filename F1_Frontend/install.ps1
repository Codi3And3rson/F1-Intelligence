param(
    [Parameter(Mandatory)][string]$Configuration,
    [string]$Destination = "$env:LOCALAPPDATA\Programs\F1 Intelligence",
    [switch]$Preview
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item $PSScriptRoot).Parent.FullName
$link = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'F1 Intelligence.lnk'
$config = Get-Content -LiteralPath $Configuration -Raw | ConvertFrom-Json
$files = git -C $root ls-files -- 'LICENSE' 'THIRD_PARTY_NOTICES.md' 'F1_Frontend/app/*.py' 'F1_Frontend/main.py' 'F1_Frontend/desktop.pyw' 'F1_Prediction_Engine/f1engine/*.py' 'F1_Prediction_Engine/f1engine/seat_changes.json' ':(exclude)**/benchmark.py' ':(exclude)**/reference_kernel.py'
if ($LASTEXITCODE -or $files -notcontains 'F1_Frontend/desktop.pyw') { throw 'Missing tracked runtime files' }
if ($Preview) {
    foreach ($file in $files) {
        [pscustomobject]@{Path=$file; Bytes=(Get-Item -LiteralPath (Join-Path $root $file)).Length}
    }
    [pscustomobject]@{Path='local.json'; Bytes=(Get-Item -LiteralPath $Configuration).Length}
    return
}
if ((Test-Path -LiteralPath $Destination) -or (Test-Path -LiteralPath $link)) { throw 'Installation or shortcut already exists' }
foreach ($item in @($config.pythonw,$config.engine_python,$config.data,$config.cache)) {
    if (!(Test-Path -LiteralPath $item)) { throw "Missing dependency $item" }
}
foreach ($file in $files) {
    $out = Join-Path $Destination $file
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $out))
    Copy-Item -LiteralPath (Join-Path $root $file) -Destination $out
}
Copy-Item -LiteralPath $Configuration -Destination (Join-Path $Destination 'local.json')
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$shortcut.TargetPath = $config.pythonw
$shortcut.Arguments = '-B "F1_Frontend\desktop.pyw"'
$shortcut.WorkingDirectory = $Destination
$shortcut.Description = 'F1 Intelligence | View > Ask F1 Intelligence (Ctrl+Shift+A)'
$shortcut.Save()
