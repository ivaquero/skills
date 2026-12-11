# 像素级图像取证工具：主色直方图 + 局部放大裁剪（Windows PowerShell 5.1 可用）
# 用法一（取前 N 个主色，可限定矩形区域）：
#   pwsh -File extract_colors.ps1 -Image path\to.png [-Top 12] [-X 0 -Y 0 -W 200 -H 120]
# 用法二（把局部区域最近邻放大 N 倍存 PNG，人眼判型/读刻度/看箭头指向）：
#   pwsh -File extract_colors.ps1 -Image path\to.png -X 300 -Y 250 -W 80 -H 60 -Zoom 3 -OutPng out_crop.png
param(
    [Parameter(Mandatory = $true)][string]$Image,
    [int]$Top = 12,
    [int]$X = -1, [int]$Y = -1, [int]$W = 0, [int]$H = 0,
    [int]$Zoom = 0,
    [string]$OutPng = ''
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$bmp = [System.Drawing.Bitmap]::new((Resolve-Path $Image).Path)
try {
    'size: {0}x{1}' -f $bmp.Width, $bmp.Height
    # 区域默认全图；越界即报错，防止静默取半块
    if ($X -lt 0) { $X = 0 }; if ($Y -lt 0) { $Y = 0 }
    if ($W -le 0) { $W = $bmp.Width - $X }; if ($H -le 0) { $H = $bmp.Height - $Y }
    if (($X + $W) -gt $bmp.Width -or ($Y + $H) -gt $bmp.Height) { throw 'crop out of bounds' }

    if ($Zoom -gt 1 -and $OutPng) {
        $out = [System.Drawing.Bitmap]::new($W * $Zoom, $H * $Zoom)
        $g = [System.Drawing.Graphics]::FromImage($out)
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::NearestNeighbor
        $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::Half
        $g.DrawImage($bmp, (New-Object System.Drawing.Rectangle 0, 0, ($W * $Zoom), ($H * $Zoom)),
            (New-Object System.Drawing.Rectangle $X, $Y, $W, $H), [System.Drawing.GraphicsUnit]::Pixel)
        $g.Dispose(); $out.Save($OutPng, [System.Drawing.Imaging.ImageFormat]::Png); $out.Dispose()
        "saved: $OutPng"
        return
    }

    $hist = @{}
    for ($j = $Y; $j -lt ($Y + $H); $j += 2) {
        for ($i = $X; $i -lt ($X + $W); $i += 2) {
            $c = $bmp.GetPixel($i, $j)
            # 量化到 8 的网格，合并抗锯齿噪声
            $k = '#{0:X2}{1:X2}{2:X2}' -f (($c.R -band 248)), (($c.G -band 248)), (($c.B -band 248))
            if ($hist.ContainsKey($k)) { $hist[$k] += 1 } else { $hist[$k] = 1 }
        }
    }
    $total = ($hist.Values | Measure-Object -Sum).Sum
    $hist.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First $Top | ForEach-Object {
        '{0}  {1,6:P1}' -f $_.Key, ($_.Value / $total)
    }
} finally {
    $bmp.Dispose()
}
