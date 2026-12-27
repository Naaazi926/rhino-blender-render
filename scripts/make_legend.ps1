# make_legend.ps1 - draw a zone colour-swatch legend PNG from a JSON description.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File make_legend.ps1 `
#       -DataPath C:/work/aroma/legend_data.json -OutPath D:/deliver/legend.png
#
# Input JSON (see references/config-schema.md, "legend_data"):
#   { "title": "...", "subtitle": "...",
#     "headers": ["色块", "编号", "分区 / 图层名称", "HEX", "对象数", "说明"],
#     "sections": [ { "title": "...", "rows": [["#RRGGBB","R01","name","14","desc"], ...] } ],
#     "footer": "..." }
#
# Why the temp-file dance: GDI+ (System.Drawing) on Windows cannot save to a path
# containing non-ASCII characters reliably. We always render to an ASCII temp file
# and then move it to OutPath (which may contain Chinese characters / spaces).
param(
  [Parameter(Mandatory = $true)][string]$DataPath,
  [Parameter(Mandatory = $true)][string]$OutPath
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$json = [IO.File]::ReadAllText($DataPath, [Text.Encoding]::UTF8)
$data = $json | ConvertFrom-Json

$W = 1760
$padX = 56
$titleH = 132
$secH = 46
$rowH = 44
if ($data.width) { $W = [int]$data.width }
$nRows = 0
$nSecs = $data.sections.Count
foreach ($s in $data.sections) { $nRows += $s.rows.Count }
# subtitle (1-2 lines) + divider + sections + rows + footer block
$H = $titleH + ($nSecs * ($secH + 40)) + ($nRows * $rowH) + 124 + $(if ($data.subtitle_lines) { [int]$data.subtitle_lines * 22 } else { 0 })

$bmp = New-Object System.Drawing.Bitmap $W, $H
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.Clear([System.Drawing.Color]::FromArgb(250, 247, 242))

function New-Font([string]$name, [float]$size, [bool]$bold) {
  $style = if ($bold) { [System.Drawing.FontStyle]::Bold } else { [System.Drawing.FontStyle]::Regular }
  try { return New-Object System.Drawing.Font($name, $size, $style, [System.Drawing.GraphicsUnit]::Pixel) }
  catch { return New-Object System.Drawing.Font('Segoe UI', $size, $style, [System.Drawing.GraphicsUnit]::Pixel) }
}
function Get-Brush([string]$hex) {
  $c = [System.Drawing.ColorTranslator]::FromHtml($hex)
  return New-Object System.Drawing.SolidBrush $c
}
function Draw-Text([string]$text, $font, $brush, [float]$x, [float]$y) {
  $g.DrawString($text, $font, $brush, $x, $y)
}

$ink = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(46, 40, 34))
$inkSoft = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(104, 92, 80))
$inkFaint = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(140, 128, 114))
$linePen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(226, 216, 202)), 1
$borderPen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(178, 166, 150)), 1

$fTitle = New-Font 'Microsoft YaHei' 40 $true
$fSub = New-Font 'Microsoft YaHei' 17 $false
$fSec = New-Font 'Microsoft YaHei' 19 $true
$fHead = New-Font 'Microsoft YaHei' 16 $true
$fCode = New-Font 'Segoe UI' 21 $true
$fName = New-Font 'Microsoft YaHei' 19 $true
$fHex = New-Font 'Consolas' 18 $true
$fNum = New-Font 'Segoe UI' 18 $true
$fDesc = New-Font 'Microsoft YaHei' 16 $false
$fFoot = New-Font 'Microsoft YaHei' 15 $false

# header
Draw-Text ([string]$data.title) $fTitle $ink $padX 30
Draw-Text ([string]$data.subtitle) $fSub $inkSoft $padX 90
$g.DrawLine($linePen, $padX, 122, $W - $padX, 122)

$xSwatch = $padX
$xCode = $padX + 108
$xName = $padX + 182
$xHex = $padX + 574
$xNum = $padX + 724
$xDesc = $padX + 812

$y = 132
foreach ($sec in $data.sections) {
  $band = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(241, 234, 222))
  $g.FillRectangle($band, $padX, $y, $W - 2 * $padX, $secH - 8)
  Draw-Text ([string]$sec.title) $fSec $ink ($padX + 14) ($y + 7)
  $y += $secH
  foreach ($hdr in @(@($data.headers[1], $xCode), @($data.headers[2], $xName), @($data.headers[3], $xHex), @($data.headers[4], $xNum), @($data.headers[5], $xDesc))) {
    Draw-Text ([string]$hdr[0]) $fHead $inkFaint $hdr[1] ($y + 6)
  }
  Draw-Text ([string]$data.headers[0]) $fHead $inkFaint ($xSwatch + 2) ($y + 6)
  $y += 28
  $g.DrawLine($linePen, $padX, $y, $W - $padX, $y)
  foreach ($r in $sec.rows) {
    $hex = [string]$r[0]; $code = [string]$r[1]; $name = [string]$r[2]; $num = [string]$r[3]; $desc = [string]$r[4]
    $rect = New-Object System.Drawing.RectangleF ($xSwatch + 2), ($y + 7), 86, 30
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $rr = 7.0
    $path.AddArc($rect.X, $rect.Y, $rr, $rr, 180, 90)
    $path.AddArc($rect.Right - $rr, $rect.Y, $rr, $rr, 270, 90)
    $path.AddArc($rect.Right - $rr, $rect.Bottom - $rr, $rr, $rr, 0, 90)
    $path.AddArc($rect.X, $rect.Bottom - $rr, $rr, $rr, 90, 90)
    $path.CloseFigure()
    $g.FillPath((Get-Brush $hex), $path)
    $g.DrawPath($borderPen, $path)
    Draw-Text $code $fCode $ink $xCode ($y + 8)
    Draw-Text $name $fName $ink $xName ($y + 7)
    Draw-Text $hex.ToUpper() $fHex $inkSoft $xHex ($y + 10)
    Draw-Text $num $fNum $inkSoft $xNum ($y + 8)
    Draw-Text $desc $fDesc $inkSoft $xDesc ($y + 9)
    $y += $rowH
    $g.DrawLine($linePen, $padX, $y, $W - $padX, $y)
  }
  $y += 12
}

# footer
$g.DrawLine($linePen, $padX, $y, $W - $padX, $y)
$y += 12
$footRect = New-Object System.Drawing.RectangleF $padX, $y, ($W - 2 * $padX), 60
$g.DrawString([string]$data.footer, $fFoot, $inkFaint, $footRect)

# ASCII temp path (GDI+ cannot save directly to non-ASCII paths on Windows)
$tmpDir = Join-Path ([IO.Path]::GetTempPath()) 'rbr_legend'
if (-not (Test-Path $tmpDir)) { New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null }
$tmpPng = Join-Path $tmpDir ('legend_' + [Guid]::NewGuid().ToString('N').Substring(0, 8) + '.png')
$bmp.Save($tmpPng, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()

$outDir = Split-Path -Parent $OutPath
if ($outDir -and -not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }
if (Test-Path $OutPath) { Remove-Item $OutPath -Force }
Move-Item -Path $tmpPng -Destination $OutPath -Force
Write-Output ("LEGEND_SAVED " + $OutPath + " " + (Get-Item $OutPath).Length + " bytes " + $W + "x" + $H)
