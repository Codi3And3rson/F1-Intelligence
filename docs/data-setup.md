# Set up the local historical database

Download **f1db-sqlite.zip** from [F1DB v2026.23.0](https://github.com/f1db/f1db/releases/tag/v2026.23.0). Keep it zipped. F1DB is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the app uses selected records and computes derived statistics.

From the cloned repository in PowerShell, adjust the first line if your download is elsewhere:

```powershell
$download = Join-Path $HOME 'Downloads\f1db-sqlite.zip'
$expected = '07ab1ff7725546e0dccb656f374ba4503ec27d66ed4d257d377866a240d993bc'
$archive = Get-Item -LiteralPath $download -ErrorAction Stop
$actual = (Get-FileHash -LiteralPath $archive.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $expected -or $archive.Length -ne 15759428) { throw 'Wrong archive or checksum mismatch' }

$root = Join-Path (Get-Location) 'local-data'
New-Item -ItemType Directory -Force (Join-Path $root 'DATA'), (Join-Path $root 'MANIFESTS') | Out-Null
Copy-Item -LiteralPath $archive.FullName -Destination (Join-Path $root 'DATA\f1db-sqlite.zip')
$record = @{
    source_id = 'F1-SRC-008'; version = 'v2026.23.0'; license = 'CC BY 4.0'
    url = 'https://github.com/f1db/f1db/releases/download/v2026.23.0/f1db-sqlite.zip'
    status = 'VERIFIED'; local_path = 'DATA/f1db-sqlite.zip'
    sha256 = $expected; bytes = $archive.Length
}
ConvertTo-Json -InputObject @($record) |
    Set-Content -LiteralPath (Join-Path $root 'MANIFESTS\F1-SRC-008.json') -Encoding utf8

Push-Location F1_Prediction_Engine
try { .\.venv\Scripts\python.exe -m f1engine --data-root $root inspect }
finally { Pop-Location }
```

In the desktop app, open **Open Advanced Workspace → System Configuration**. Set **Data root** to the `local-data` directory and point the engine setting to the sibling `F1_Prediction_Engine` directory. Inspection builds the local SQLite cache. Then return to Ask F1 and choose **Try a demo**.

The hash checks identify the retrospective archive; they do not establish when any individual grid or result revision was published. Keep this local folder out of Git.
