@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "PY=py"
where %PY% >nul 2>nul || set "PY=python"

set "TAG=tri_tier_%DATE:~0,4%%DATE:~5,2%%DATE:~8,2%"
set "FID_ID=tri_tier_fidelity"
set "OUT_STATIC=BenchData\outbox\tri_tier_static\static_baseline.json"
set "SESSION_TRIALS=250"
set "BUDGET_MS=250"
set "WIN_SIZE=640x480"
set "MAX_TICKS=4800"

echo [RimBench] Starting standalone tri-tier benchmark runner in %CD%
echo [RimBench] Launching progress monitor window...
start "RimBench Progress Monitor" "%~dp0watch_progress.bat"

if not exist "BenchData\mod_lock.json" (
    echo [Stage 0A] Creating mod_lock.json and freezing ACF...
    %PY% scripts\rimbench_lock.py lock --tag "%TAG%" --freeze-acf || goto :fail
) else (
    echo [Stage 0A] Verifying existing mod_lock.json...
    %PY% scripts\rimbench_lock.py verify || goto :fail
)

if not exist "%OUT_STATIC%" (
    echo [Stage 0B] Running offline 4-profile static scanner...
    %PY% scripts\rimbench_static.py --out "%OUT_STATIC%" || goto :fail
) else (
    echo [Stage 0B] Reusing existing %OUT_STATIC%
)

if not exist "BenchData\outbox\%FID_ID%\fidelity_check.json" (
    echo [Stage 1] Running FastStepper fidelity gate ^(%FID_ID%^)...
    %PY% scripts\rimbench_cli.py --preset fidelity --job-id "%FID_ID%" --enable-mod --window-size %WIN_SIZE% --budget-ms %BUDGET_MS% --skip-analyze || goto :fail
) else (
    echo [Stage 1] Reusing existing BenchData\outbox\%FID_ID%\fidelity_check.json
)

echo [Stage 2A] Running 1500pt MidCover single round-robin...
%PY% scripts\rimbench_cli.py --preset arena-10k-rr --tiers 1500 --terrains MidCover --job-id tri_tier_1500_midcover --seed 20261221 --budget-ms %BUDGET_MS% --max-match-ticks %MAX_TICKS% --session-trials %SESSION_TRIALS% --window-size %WIN_SIZE% --skip-static --skip-analyze --enable-mod || goto :fail

echo [Stage 2B] Running 5500pt MidCover single round-robin...
%PY% scripts\rimbench_cli.py --preset arena-10k-rr --tiers 5500 --terrains MidCover --job-id tri_tier_5500_midcover --seed 20261222 --budget-ms %BUDGET_MS% --max-match-ticks %MAX_TICKS% --session-trials %SESSION_TRIALS% --window-size %WIN_SIZE% --skip-static --skip-analyze --enable-mod || goto :fail

echo [Stage 2C] Running 10000pt MidCover single round-robin...
%PY% scripts\rimbench_cli.py --preset arena-10k-rr --tiers 10000 --terrains MidCover --job-id tri_tier_10000_midcover --seed 20261223 --budget-ms %BUDGET_MS% --max-match-ticks %MAX_TICKS% --session-trials %SESSION_TRIALS% --window-size %WIN_SIZE% --skip-static --skip-analyze --enable-mod || goto :fail

echo [Stage 4] Merging fidelity + static + tri-tier results into report...
%PY% scripts\rimbench_analyze.py --outboxes "BenchData\outbox\%FID_ID%" "BenchData\outbox\tri_tier_1500_midcover" "BenchData\outbox\tri_tier_5500_midcover" "BenchData\outbox\tri_tier_10000_midcover" --out-report "BenchData\outbox\tri_tier_merged_report\report" || goto :fail

echo [Stage 4] Unfreezing Steam ACF...
%PY% scripts\rimbench_lock.py unfreeze-acf

echo.
echo [RimBench] ALL STAGES COMPLETED SUCCESSFULLY.
echo [RimBench] Report: BenchData\outbox\tri_tier_merged_report\report\dashboard.html
pause
exit /b 0

:fail
echo.
echo [RimBench] ERROR: Stage failed with exit code %ERRORLEVEL%. Re-run run_tri_tier.cmd to resume from CSV.
pause
exit /b %ERRORLEVEL%
