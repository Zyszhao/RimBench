param(
    [switch]$Once,
    [int]$IntervalSeconds = 2
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"

$BenchRoot = Join-Path $PSScriptRoot "BenchData"
if (-not (Test-Path $BenchRoot)) {
    $LegacyRoot = Join-Path $env:USERPROFILE "AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench"
    if (Test-Path $LegacyRoot) { $BenchRoot = $LegacyRoot }
}
$OutboxRoot = Join-Path $BenchRoot "outbox"
$StatusPath = Join-Path $BenchRoot "status.json"

function Read-TextShared([string]$Path) {
    if (-not (Test-Path $Path)) { return $null }
    try {
        $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        try {
            $sr = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
            return $sr.ReadToEnd()
        } finally {
            $fs.Dispose()
        }
    } catch {
        return $null
    }
}

function Count-CsvRows([string]$Path) {
    if (-not (Test-Path $Path)) { return 0 }
    try {
        $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        try {
            $sr = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
            $count = 0
            while ($null -ne $sr.ReadLine()) { $count++ }
            if ($count -gt 0) { return ($count - 1) } else { return 0 }
        } finally {
            $fs.Dispose()
        }
    } catch {
        return 0
    }
}

function Format-Bar([double]$Pct, [int]$Width = 36) {
    $clamped = [Math]::Max(0.0, [Math]::Min(100.0, $Pct))
    $filled = [int][Math]::Round(($clamped / 100.0) * $Width)
    $empty = $Width - $filled
    return ("[" + ("█" * $filled) + ("░" * $empty) + "]")
}

function Format-Duration([double]$Seconds) {
    if ($Seconds -le 0 -or [double]::IsInfinity($Seconds) -or [double]::IsNaN($Seconds)) { return "--:--:--" }
    $ts = [TimeSpan]::FromSeconds([int]$Seconds)
    return "{0:D2}:{1:D2}:{2:D2}" -f ([int]$ts.TotalHours), $ts.Minutes, $ts.Seconds
}

$Samples = New-Object System.Collections.Generic.List[object]

while ($true) {
    $now = [DateTime]::UtcNow
    $rawStatus = Read-TextShared $StatusPath
    $st = $null
    if ($rawStatus) {
        try { $st = $rawStatus | ConvertFrom-Json } catch {}
    }

    $jobId = if ($st) { [string]$st.JobId } else { "unknown" }
    $state = if ($st) { [string]$st.State } else { "idle" }
    $phase = if ($st) { [string]$st.Phase } else { "-" }
    $detail = if ($st) { [string]$st.Detail } else { "-" }
    $stepDone = if ($st) { [int]$st.CompletedSteps } else { 0 }
    $stepTotal = if ($st) { [int]$st.TotalSteps } else { 0 }

    # Total progress accounting for resume baseline
    $rangeAllRows = Count-CsvRows (Join-Path $OutboxRoot "full86_range_all\range_results.csv")
    $rangeLegRows = Count-CsvRows (Join-Path $OutboxRoot "full86_range_legendary_deep\range_results.csv")
    $a1500Rows = Count-CsvRows (Join-Path $OutboxRoot "full86_arena_1500\arena_matches.csv")
    $a4000Rows = Count-CsvRows (Join-Path $OutboxRoot "full86_arena_4000\arena_matches.csv")
    $a10000Rows = Count-CsvRows (Join-Path $OutboxRoot "full86_arena_10000\arena_matches.csv")

    $cumDone = $stepDone
    $cumTotal = $stepTotal
    if ($jobId -eq "full86_range_all") {
        $cumDone = [Math]::Max($rangeAllRows, $stepDone)
        $cumTotal = if ($stepTotal -gt 0) { $rangeAllRows + [Math]::Max(0, $stepTotal - $stepDone) } else { [Math]::Max(18926, $cumDone) }
    } elseif ($jobId -eq "full86_range_legendary_deep") {
        $cumDone = [Math]::Max($rangeLegRows, $stepDone)
        $cumTotal = if ($stepTotal -gt 0) { $rangeLegRows + [Math]::Max(0, $stepTotal - $stepDone) } else { $cumDone }
    } elseif ($jobId -eq "full86_arena_1500") {
        $cumDone = [Math]::Max($a1500Rows, $stepDone)
        $cumTotal = if ($stepTotal -gt 0) { $a1500Rows + [Math]::Max(0, $stepTotal - $stepDone) } else { $cumDone }
    } elseif ($jobId -eq "full86_arena_4000") {
        $cumDone = [Math]::Max($a4000Rows, $stepDone)
        $cumTotal = if ($stepTotal -gt 0) { $a4000Rows + [Math]::Max(0, $stepTotal - $stepDone) } else { $cumDone }
    } elseif ($jobId -eq "full86_arena_10000") {
        $cumDone = [Math]::Max($a10000Rows, $stepDone)
        $cumTotal = if ($stepTotal -gt 0) { $a10000Rows + [Math]::Max(0, $stepTotal - $stepDone) } else { $cumDone }
    }

    # 60s sliding window speed
    $Samples.Add([PSCustomObject]@{ Time = $now; Done = $stepDone; Job = $jobId })
    while ($Samples.Count -gt 2 -and (($now - $Samples[0].Time).TotalSeconds -gt 60 -or $Samples[0].Job -ne $jobId)) {
        $Samples.RemoveAt(0)
    }
    $rate = 0.0
    if ($Samples.Count -ge 2) {
        $dt = ($now - $Samples[0].Time).TotalSeconds
        $dd = $stepDone - $Samples[0].Done
        if ($dt -ge 1.0 -and $dd -ge 0) {
            $rate = $dd / $dt
        }
    }
    $rem = [Math]::Max(0, $stepTotal - $stepDone)
    $etaSec = if ($rate -gt 0.001) { $rem / $rate } else { 0 }

    $pct = if ($cumTotal -gt 0) { ($cumDone / [double]$cumTotal) * 100.0 } else { 0.0 }
    $bar = Format-Bar $pct 36

    $rw = Get-Process -Name "RimWorld*" -ErrorAction SilentlyContinue | Select-Object -First 1
    $procInfo = if ($rw) {
        $gb = [Math]::Round($rw.WorkingSet64 / 1GB, 2)
        "RimWorld PID=$($rw.Id) | 内存=${gb} GB | CPU=$([Math]::Round($rw.CPU,1))s | 响应=$($rw.Responding)"
    } else {
        "RimWorld 未运行"
    }

    $prescanOk = Test-Path (Join-Path $OutboxRoot "full86_prescan\fidelity_check.json")
    $rAllDone = ($jobId -eq "full86_range_all" -and $state -eq "completed") -or ($rangeAllRows -ge 18926)

    if (-not $Once) { Clear-Host }
    Write-Host "========================================================================" -ForegroundColor Cyan
    Write-Host "  RimBench 86-Mod 零 Token 本地实时进度监控  ($(Get-Date -Format 'HH:mm:ss'))" -ForegroundColor White
    Write-Host "========================================================================" -ForegroundColor Cyan
    Write-Host ""
    Write-Host ("  当前任务 : {0}  [{1}]" -f $jobId, $state.ToUpper()) -ForegroundColor Yellow
    Write-Host ("  当前阶段 : {0}" -f $phase)
    Write-Host ("  当前明细 : {0}" -f $detail)
    Write-Host ""
    Write-Host ("  总进度   : {0} {1,6:N2}%  ({2} / {3})" -f $bar, $pct, $cumDone, $cumTotal) -ForegroundColor Green
    Write-Host ("  本轮队列 : {0} / {1}  |  速度: {2:N2} trials/s  |  预计剩余: {3}" -f $stepDone, $stepTotal, $rate, (Format-Duration $etaSec))
    Write-Host ("  进程状态 : {0}" -f $procInfo) -ForegroundColor Gray
    Write-Host ""
    Write-Host "------------------------- 全流程阶段总览 -------------------------------" -ForegroundColor DarkCyan
    Write-Host ("  [Stage 0] 预检+保真 (full86_prescan)            : {0}" -f $(if ($prescanOk) { "已完成" } else { "进行中/待运行" }))
    Write-Host ("  [Stage 1A] 全武器打靶 (full86_range_all)        : {0} / 18926 行 {1}" -f $rangeAllRows, $(if ($rAllDone) { "[完成]" } else { "" }))
    Write-Host ("  [Stage 1B] 传奇深度采样 (range_legendary_deep)  : {0} 行" -f $rangeLegRows)
    Write-Host ("  [Stage 2A] 1500pt 全交叉斗蛐蛐+EvP              : {0} 局" -f $a1500Rows)
    Write-Host ("  [Stage 2B] 4000pt 全交叉斗蛐蛐+EvP              : {0} 局" -f $a4000Rows)
    Write-Host ("  [Stage 2C] 10000pt 全交叉斗蛐蛐+EvP             : {0} 局" -f $a10000Rows)
    Write-Host "========================================================================" -ForegroundColor Cyan

    if ($state -eq "completed" -and -not $rw) {
        Write-Host ""
        Write-Host "  [提示] 当前批次 ($jobId) 已完成并干净退出 RimWorld！" -ForegroundColor Green
    }

    if ($Once) { break }
    Write-Host "  按 Ctrl+C 退出监控（不影响后台测试继续运行）..." -ForegroundColor DarkGray
    Start-Sleep -Seconds $IntervalSeconds
}
