@echo off
cd /d "%~dp0"
"E:\Anaconda\Anaconda3\Scripts\conda.exe" run --no-capture-output --prefix "E:\Anaconda\Anaconda3\envs\mouse-trainer" python -X utf8 -B -s -E label_cases.py %*
if errorlevel 1 pause
