<#
.SYNOPSIS
  Re-renders docs\*.html one-pagers to single-page PDFs with headless Microsoft Edge.
.DESCRIPTION
  Edit docs\microsoft-advantages.html or docs\at-a-glance.html (for example the date line), then run:
    powershell -ExecutionPolicy Bypass -File scripts\render_onepagers.ps1
  Uses a throwaway Edge profile and stops only the Edge processes it started.
#>
[CmdletBinding()]
param(
    [string[]]$Name = @('microsoft-advantages', 'at-a-glance'),
    [string]$EdgePath = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $EdgePath)) { throw "Microsoft Edge not found at $EdgePath. Pass -EdgePath." }
$docs = Join-Path (Split-Path -Parent $PSScriptRoot) 'docs'

foreach ($n in $Name) {
    $html = Join-Path $docs "$n.html"
    $pdf = Join-Path $docs "$n.pdf"
    if (-not (Test-Path -LiteralPath $html)) { throw "Missing $html" }
    $before = if (Test-Path -LiteralPath $pdf) { (Get-Item -LiteralPath $pdf).LastWriteTimeUtc } else { [datetime]::MinValue }
    $profileDir = Join-Path $env:TEMP ('onepager-edge-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    $uri = ([System.Uri]$html).AbsoluteUri
    $arguments = "--headless --disable-gpu `"--user-data-dir=$profileDir`" `"--print-to-pdf=$pdf`" --no-pdf-header-footer $uri"
    Start-Process -FilePath $EdgePath -ArgumentList $arguments -WindowStyle Hidden | Out-Null
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        if ((Test-Path -LiteralPath $pdf) -and (Get-Item -LiteralPath $pdf).LastWriteTimeUtc -gt $before) { break }
        Start-Sleep -Milliseconds 500
    }
    Start-Sleep -Seconds 2
    $leaf = Split-Path -Leaf $profileDir
    Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" |
        Where-Object { $_.CommandLine -like "*$leaf*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 1
    Remove-Item -LiteralPath $profileDir -Recurse -Force -ErrorAction SilentlyContinue
    if (-not (Test-Path -LiteralPath $pdf) -or (Get-Item -LiteralPath $pdf).LastWriteTimeUtc -le $before) { throw "Edge did not write $pdf" }
    $text = [System.Text.Encoding]::GetEncoding(28591).GetString([System.IO.File]::ReadAllBytes($pdf))
    $pages = ([regex]::Matches($text, '/Type\s*/Page[^s]')).Count
    if ($pages -ne 1) { Write-Warning "$n.pdf has $pages pages; shorten the HTML to keep it to one page." }
    Write-Output ("{0}.pdf: {1} page(s)" -f $n, $pages)
}
