@echo off
title Local Assignment Agent
echo Loading the local RTX 4060 vision model. Please wait...
"E:\Anaconda\Anaconda3\Scripts\conda.exe" run --no-capture-output --prefix "E:\Anaconda\Anaconda3\envs\mouse-trainer" python -X utf8 -B -s -E "%~dp0gui_agent.py" demo
if errorlevel 1 pause
