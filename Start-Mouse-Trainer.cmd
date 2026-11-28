@echo off
title Mouse Trainer Launcher
echo Loading the RTX 4060 practice window. Please wait...
"E:\Anaconda\Anaconda3\Scripts\conda.exe" run --no-capture-output --prefix "E:\Anaconda\Anaconda3\envs\mouse-trainer" python -B -s -E "%~dp0mouse_trainer.py"
if errorlevel 1 pause
