@echo off
title Keyboard Practice Launcher
echo Loading the Alt / F practice window. Please wait...
"E:\Anaconda\Anaconda3\Scripts\conda.exe" run --no-capture-output --prefix "E:\Anaconda\Anaconda3\envs\mouse-trainer" python -B -s -E "%~dp0mouse_trainer.py" --keyboard
if errorlevel 1 pause
