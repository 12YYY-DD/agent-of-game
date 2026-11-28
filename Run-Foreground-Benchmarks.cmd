@echo off
chcp 65001 >nul
setlocal EnableExtensions

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "CONDA_EXE=E:\Anaconda\Anaconda3\Scripts\conda.exe"
set "ENV_PREFIX=E:\Anaconda\Anaconda3\envs\mouse-trainer"
set "SUITE_DIR=%ROOT%\artifacts\foreground-suite"

if not exist "%SUITE_DIR%" mkdir "%SUITE_DIR%"
set "FAILED=0"

echo ========================================================================
echo   HSR Local GUI Agent - Host Foreground Benchmark Suite (Part B)
echo   Output directory: %SUITE_DIR%
echo ========================================================================
echo.
echo [Notice] All 5 foreground steps take ~3-4 minutes total.
echo          Please keep hands off mouse/keyboard and let windows stay
echo          in the foreground until the final summary appears.
echo          Press Esc at any time to emergency-stop a running window.
echo.
timeout /t 3 /nobreak >nul

echo [1/5] Running native Alt / F / Focus-loss verification (verify_keyboard.py)...
"%CONDA_EXE%" run --no-capture-output --prefix "%ENV_PREFIX%" python -X utf8 -B -s -E "%ROOT%\verify_keyboard.py"
set "RC1=%errorlevel%"
if exist "%ROOT%\artifacts\keyboard-verification.json" copy /y "%ROOT%\artifacts\keyboard-verification.json" "%SUITE_DIR%\keyboard-verification.json" >nul
if not "%RC1%"=="0" set "FAILED=1"

echo.
echo [2/5] Running 100-ball native mouse regression (mouse_trainer.py --benchmark)...
"%CONDA_EXE%" run --no-capture-output --prefix "%ENV_PREFIX%" python -X utf8 -B -s -E "%ROOT%\mouse_trainer.py" --benchmark --report "%SUITE_DIR%\mouse-regression.json"
set "RC2=%errorlevel%"
if not "%RC2%"=="0" set "FAILED=1"

echo.
echo [3/5] Running foreground demo benchmark: legacy...
"%CONDA_EXE%" run --no-capture-output --prefix "%ENV_PREFIX%" python -X utf8 -B -s -E "%ROOT%\gui_agent.py" demo --workflow legacy --benchmark --output "%SUITE_DIR%\demo-legacy"
set "RC3=%errorlevel%"
if not "%RC3%"=="0" set "FAILED=1"

echo.
echo [4/5] Running foreground demo benchmark: hsr_sim...
"%CONDA_EXE%" run --no-capture-output --prefix "%ENV_PREFIX%" python -X utf8 -B -s -E "%ROOT%\gui_agent.py" demo --workflow hsr_sim --benchmark --output "%SUITE_DIR%\demo-hsr-sim"
set "RC4=%errorlevel%"
if not "%RC4%"=="0" set "FAILED=1"

echo.
echo [5/5] Running foreground demo benchmark: daily_training...
"%CONDA_EXE%" run --no-capture-output --prefix "%ENV_PREFIX%" python -X utf8 -B -s -E "%ROOT%\gui_agent.py" demo --workflow daily_training --benchmark --output "%SUITE_DIR%\demo-daily"
set "RC5=%errorlevel%"
if not "%RC5%"=="0" set "FAILED=1"

echo.
echo ========================================================================
echo   Step exit codes: keyboard=%RC1% mouse=%RC2% legacy=%RC3% hsr_sim=%RC4% daily=%RC5%
if "%FAILED%"=="0" (
  echo   ALL 5 FOREGROUND BENCHMARKS PASSED!
  echo PASS> "%SUITE_DIR%\suite-status.txt"
) else (
  echo   SOME FOREGROUND BENCHMARKS FAILED. Check reports in: %SUITE_DIR%
  echo FAIL> "%SUITE_DIR%\suite-status.txt"
)
echo ========================================================================
pause
exit /b %FAILED%
