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

$ModLockPath = Join-Path $BenchRoot "mod_lock.json"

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

function Read-JsonShared([string]$Path) {
    $raw = Read-TextShared $Path
    if (-not $raw) { return $null }
    try { return ($raw | ConvertFrom-Json) } catch { return $null }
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

function Get-TierTag([string]$TierJob, [int]$Rows, [string]$CurJob, [string]$CurState, [bool]$RwRunning, [bool]$NextStageActive) {
    if ($TierJob -eq $CurJob -and $CurState -eq "completed") { return "[完成]" }
    if ($NextStageActive -and $Rows -gt 0) { return "[完成]" }
    if ($TierJob -eq $CurJob -and $CurState -eq "paused_for_restart") { return "[重启续跑中]" }
    if ($TierJob -eq $CurJob -and $RwRunning) { return "[运行中]" }
    if ($Rows -gt 0) { return "[已暂停-可续跑]" }
    return "[待运行]"
}

$Samples = New-Object System.Collections.Generic.List[object]

while ($true) {
    $now = [DateTime]::UtcNow
    $st = Read-JsonShared $StatusPath
    $lockObj = Read-JsonShared $ModLockPath
    $modCountLabel = if ($lockObj -and $lockObj.activeModCount) { "$($lockObj.activeModCount)-Mod" } else { "RimBench" }

    $jobId = if ($st) { [string]$st.JobId } else { "unknown" }
    $state = if ($st) { [string]$st.State } else { "idle" }
    $phase = if ($st) { [string]$st.Phase } else { "-" }
    $detail = if ($st) { [string]$st.Detail } else { "-" }
    $stepDone = if ($st) { [int]$st.CompletedSteps } else { 0 }
    $stepTotal = if ($st) { [int]$st.TotalSteps } else { 0 }

    # Dynamic cumulative progress for ANY job (supports CSV resume across session restarts)
    $curJobDir = if ($jobId -and $jobId -ne "unknown") { Join-Path $OutboxRoot $jobId } else { $null }
    $curArenaCsv = if ($curJobDir) { Join-Path $curJobDir "arena_matches.csv" } else { $null }
    $curRangeCsv = if ($curJobDir) { Join-Path $curJobDir "range_results.csv" } else { $null }
    $curCsvRows = if ($curArenaCsv -and (Test-Path $curArenaCsv)) {
        Count-CsvRows $curArenaCsv
    } elseif ($curRangeCsv -and (Test-Path $curRangeCsv)) {
        Count-CsvRows $curRangeCsv
    } else {
        0
    }
    $curSpec = if ($curJobDir) { Read-JsonShared (Join-Path $curJobDir "job_spec.json") } else { $null }
    $sessionCap = if ($curSpec -and $curSpec.MaxTrialsPerSession -and [int]$curSpec.MaxTrialsPerSession -gt 0) {
        [int]$curSpec.MaxTrialsPerSession
    } else {
        $stepTotal
    }

    $remaining = [Math]::Max(0, $stepTotal - $stepDone)
    $cumDone = [Math]::Max($curCsvRows, $stepDone)
    $cumTotal = if ($stepTotal -gt 0) { $cumDone + $remaining } else { $cumDone }
    if ($state -eq "completed" -and $curCsvRows -gt 0) {
        $cumDone = $curCsvRows
        $cumTotal = $curCsvRows
        $remaining = 0
    }

    # 180s sliding window speed tracked on cumulative progress (survives session restarts cleanly)
    if ($Samples.Count -gt 0 -and ($Samples[$Samples.Count - 1].Job -ne $jobId -or $cumDone -lt $Samples[$Samples.Count - 1].Done)) {
        $Samples.Clear()
    }
    $Samples.Add([PSCustomObject]@{ Time = $now; Done = $cumDone; Job = $jobId })
    while ($Samples.Count -gt 2 -and (($now - $Samples[0].Time).TotalSeconds -gt 180)) {
        $Samples.RemoveAt(0)
    }
    $ratePerSec = 0.0
    if ($Samples.Count -ge 2) {
        $dt = ($now - $Samples[0].Time).TotalSeconds
        $dd = $cumDone - $Samples[0].Done
        if ($dt -ge 1.0 -and $dd -ge 0) {
            $ratePerSec = $dd / $dt
        }
    }
    $ratePerMin = $ratePerSec * 60.0
    $etaSec = if ($ratePerSec -gt 0.0001) { $remaining / $ratePerSec } else { 0 }

    $pct = if ($cumTotal -gt 0) { ($cumDone / [double]$cumTotal) * 100.0 } else { 0.0 }
    $bar = Format-Bar $pct 36

    $rw = Get-Process -Name "RimWorld*" -ErrorAction SilentlyContinue | Select-Object -First 1
    $rwRunning = $null -ne $rw
    $procInfo = if ($rw) {
        $gb = [Math]::Round($rw.WorkingSet64 / 1GB, 2)
        "RimWorld PID=$($rw.Id) | 内存=${gb} GB | CPU=$([Math]::Round($rw.CPU,1))s | 响应=$($rw.Responding)"
    } else {
        "RimWorld 未运行"
    }

    # Tri-tier pipeline overview
    $staticOk = Test-Path (Join-Path $OutboxRoot "tri_tier_static\static_baseline.json")
    $fidelityFile = Get-ChildItem (Join-Path $OutboxRoot "rimbench_fidelity_*\fidelity_check.json") -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $t1500Rows = Count-CsvRows (Join-Path $OutboxRoot "tri_tier_1500_midcover\arena_matches.csv")
    $t5500Rows = Count-CsvRows (Join-Path $OutboxRoot "tri_tier_5500_midcover\arena_matches.csv")
    $t10000Rows = Count-CsvRows (Join-Path $OutboxRoot "tri_tier_10000_midcover\arena_matches.csv")
    $reportOk = Test-Path (Join-Path $OutboxRoot "tri_tier_merged_report\report\dashboard.html")

    $t1500Tag = Get-TierTag "tri_tier_1500_midcover" $t1500Rows $jobId $state $rwRunning ($t5500Rows -gt 0 -or $t10000Rows -gt 0 -or $reportOk)
    $t5500Tag = Get-TierTag "tri_tier_5500_midcover" $t5500Rows $jobId $state $rwRunning ($t10000Rows -gt 0 -or $reportOk)
    $t10000Tag = Get-TierTag "tri_tier_10000_midcover" $t10000Rows $jobId $state $rwRunning $reportOk

    $displayState = if ($state -eq "paused_for_restart") { "RESTARTING" } elseif (-not $rwRunning -and $state -eq "running") { "PAUSED" } else { $state.ToUpper() }

    if (-not $Once) { Clear-Host }
    Write-Host "========================================================================" -ForegroundColor Cyan
    Write-Host ("  RimBench {0} 零 Token 本地实时进度监控  ({1})" -f $modCountLabel, (Get-Date -Format 'HH:mm:ss')) -ForegroundColor White
    Write-Host "========================================================================" -ForegroundColor Cyan
    Write-Host ""
    Write-Host ("  当前任务 : {0}  [{1}]" -f $jobId, $displayState) -ForegroundColor Yellow
    Write-Host ("  当前阶段 : {0}" -f $phase)
    Write-Host ("  当前明细 : {0}" -f $detail)
    Write-Host ""
    Write-Host ("  总进度   : {0} {1,6:N2}%  ({2} / {3})" -f $bar, $pct, $cumDone, $cumTotal) -ForegroundColor Green
    Write-Host ("  本轮会话 : {0} / {1}  |  剩余队列: {2}  |  速度: {3:N2} trials/min  |  预计剩余: {4}" -f $stepDone, $sessionCap, $remaining, $ratePerMin, (Format-Duration $etaSec))
    Write-Host ("  进程状态 : {0}" -f $procInfo) -ForegroundColor Gray
    Write-Host ""
    Write-Host "------------------------- 三档评测全流程总览 ---------------------------" -ForegroundColor DarkCyan
    Write-Host ("  [Stage 0]  静态四档快筛 (tri_tier_static)         : {0}" -f $(if ($staticOk) { "已完成" } else { "待运行" }))
    Write-Host ("  [Stage 1]  实机保真门禁 (fidelity)                : {0}" -f $(if ($fidelityFile) { "已完成 ($($fidelityFile.Directory.Name))" } else { "待运行" }))
    Write-Host ("  [Stage 2A] 1500pt MidCover (tri_tier_1500)        : {0} 局  {1}" -f $t1500Rows, $t1500Tag)
    Write-Host ("  [Stage 2B] 5500pt MidCover (tri_tier_5500)        : {0} 局  {1}" -f $t5500Rows, $t5500Tag)
    Write-Host ("  [Stage 2C] 10000pt MidCover (tri_tier_10000)      : {0} 局  {1}" -f $t10000Rows, $t10000Tag)
    Write-Host ("  [Stage 4]  三档合并报告 (tri_tier_merged_report)  : {0}" -f $(if ($reportOk) { "已完成" } else { "待运行" }))
    Write-Host "========================================================================" -ForegroundColor Cyan

    if ($state -eq "completed" -and -not $rwRunning) {
        Write-Host ""
        Write-Host "  [提示] 当前批次 ($jobId) 已完成并干净退出 RimWorld！" -ForegroundColor Green
    } elseif ($state -eq "paused_for_restart") {
        Write-Host ""
        Write-Host "  [提示] 会话达到重启阈值，正在干净重启并从 CSV 自动续跑..." -ForegroundColor Cyan
    } elseif ($state -ne "completed" -and -not $rwRunning -and $curCsvRows -gt 0) {
        Write-Host ""
        Write-Host "  [提示] 当前任务已暂停（已完成 $curCsvRows 局），重跑相同命令即可自动续跑（勿加 --no-resume）。" -ForegroundColor Yellow
    }

    if ($Once) { break }
    Write-Host "  按 Ctrl+C 退出监控（不影响后台测试继续运行）..." -ForegroundColor DarkGray
    Start-Sleep -Seconds $IntervalSeconds
}
