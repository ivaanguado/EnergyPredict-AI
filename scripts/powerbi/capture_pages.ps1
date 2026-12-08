<#
.SYNOPSIS
  Captures every report page of the open Power BI Desktop window (visual validation).

.DESCRIPTION
  Maximises Power BI Desktop, clicks each page tab and saves a PNG per page. Optionally
  crops the image to the report canvas (README screenshots). Uses only Windows APIs
  (System.Drawing + user32); nothing to install.

  Tab and crop positions depend on the screen and the Desktop layout. They are expressed
  in a reference frame RefWidth pixels wide (the window is rescaled to it), so they only
  need recalibrating if the layout changes: take one capture, read the tab positions on
  it and pass them through -TabX / -TabY.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\powerbi\capture_pages.ps1 -OutDir reports\powerbi_check
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\powerbi\capture_pages.ps1 -OutDir docs\images -Crop
#>
param(
    [Parameter(Mandatory = $true)][string]$OutDir,
    [string[]]$Names = @('powerbi_prediction', 'powerbi_comparison', 'powerbi_performance',
                         'powerbi_benchmark', 'powerbi_demand', 'powerbi_service'),
    [double[]]$TabX = @(90, 133, 177, 219, 258, 293),
    [double]$TabY = 549,
    [int]$RefWidth = 1400,
    [switch]$Crop,
    # Canvas bounds as fractions of the window (left, top, right, bottom)
    [double[]]$CropBox = @(0.1235, 0.124, 0.7265, 0.948),
    [int]$MaxWidth = 1600,
    [int]$WaitSeconds = 6
)

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class PbiWin {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(int f, int x, int y, int d, int e);
  public struct RECT { public int L, T, R, B; }
}
"@
[PbiWin]::SetProcessDPIAware() | Out-Null
if ($Names.Count -ne $TabX.Count) { throw 'Names and TabX must have the same length.' }

$p = Get-Process PBIDesktop -ErrorAction Stop | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
$h = $p.MainWindowHandle
[PbiWin]::ShowWindow($h, 3) | Out-Null          # SW_MAXIMIZE
[PbiWin]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 1500
$r = New-Object PbiWin+RECT
[PbiWin]::GetWindowRect($h, [ref]$r) | Out-Null
$w = $r.R - $r.L; $hh = $r.B - $r.T
$k = $w / $RefWidth
New-Item -ItemType Directory -Force $OutDir | Out-Null

for ($i = 0; $i -lt $Names.Count; $i++) {
    [PbiWin]::SetForegroundWindow($h) | Out-Null
    Start-Sleep -Milliseconds 500
    if ([PbiWin]::GetForegroundWindow() -ne $h) { throw "Power BI Desktop is not in the foreground; aborting so no other window is captured." }
    [PbiWin]::SetCursorPos([int]($r.L + $TabX[$i] * $k), [int]($r.T + $TabY * $k)) | Out-Null
    [PbiWin]::mouse_event(2, 0, 0, 0, 0); [PbiWin]::mouse_event(4, 0, 0, 0, 0)   # left click
    # Park the cursor over the ribbon (inside the window, away from visuals and the taskbar)
    [PbiWin]::SetCursorPos([int]($r.L + $w / 2), [int]($r.T + 12 * $k)) | Out-Null
    Start-Sleep -Seconds $WaitSeconds

    if ([PbiWin]::GetForegroundWindow() -ne $h) { throw "Power BI Desktop lost the foreground; aborting so no other window is captured." }
    $bmp = New-Object System.Drawing.Bitmap $w, $hh
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size)
    $src = New-Object System.Drawing.Rectangle 0, 0, $w, $hh
    if ($Crop) {
        $src = New-Object System.Drawing.Rectangle ([int]($CropBox[0] * $w)), ([int]($CropBox[1] * $hh)),
            ([int](($CropBox[2] - $CropBox[0]) * $w)), ([int](($CropBox[3] - $CropBox[1]) * $hh))
    }
    $scale = [Math]::Min(1.0, $MaxWidth / $src.Width)
    $out = New-Object System.Drawing.Bitmap ([int]($src.Width * $scale)), ([int]($src.Height * $scale))
    $g2 = [System.Drawing.Graphics]::FromImage($out)
    $g2.InterpolationMode = 'HighQualityBicubic'
    $g2.DrawImage($bmp, (New-Object System.Drawing.Rectangle 0, 0, $out.Width, $out.Height), $src,
        [System.Drawing.GraphicsUnit]::Pixel)
    $file = Join-Path $OutDir "$($Names[$i]).png"
    $out.Save($file, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $g2.Dispose(); $bmp.Dispose(); $out.Dispose()
    "Saved $file"
}
