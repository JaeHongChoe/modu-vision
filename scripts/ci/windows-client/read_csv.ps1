# Reads every CSV the browsers saved with Windows PowerShell 5.1, which follows the old rule of Windows programs: a
# byte order mark names the encoding, and without one the file is read in the code page of the PC. Run with powershell.exe.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
"Windows PowerShell $($PSVersionTable.PSVersion), code page of this PC: $([Text.Encoding]::Default.CodePage)"
$files = @(Get-ChildItem -Path (Join-Path $env:MV_WINCLIENT_OUT 'downloads') -Recurse -Filter *.csv)
if ($files.Count -lt 1) { throw 'no CSV was saved' }
$photo = [string][char]0xC0AC + [char]0xC9C4
foreach ($file in $files) {
  $bytes = [IO.File]::ReadAllBytes($file.FullName)
  $mark = ($bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF)
  $rows = @(Import-Csv -LiteralPath $file.FullName)
  $heads = @($rows[0].PSObject.Properties.Name)
  $read = @($heads | Where-Object { $_ -like "*$photo*" }).Count -gt 0
  # What a PC with the Korean code page would show if the mark were missing.
  $without = [Text.Encoding]::GetEncoding(949).GetString($bytes, 3, [Math]::Min(60, $bytes.Length - 3)).Split("`n")[0].Trim()
  "$($file.Name): byte order mark $mark, $($rows.Count) rows, Korean headings read $read; the same bytes without the mark on a Korean PC: $without"
  if (-not ($mark -and $read)) { throw "$($file.Name) is not read correctly" }
}
