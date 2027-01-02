@echo off
title Odin - Install
color 0E
echo.
echo   ============================================
echo     ODIN - Make your own AI
echo   ============================================
echo.
echo   This will install Odin on your PC.
echo   No admin rights needed. Nothing is changed
echo   outside your own user account.
echo.
echo   You need: internet, and Python.
echo   If Python is missing, get it free from
echo   https://www.python.org/downloads/
echo   (tick "Add python.exe to PATH" while installing)
echo.
echo   Press any key to start installing...
pause >nul
echo.
echo   Installing Odin. This can take a few minutes.
echo   Please keep this window open.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/srijeetcoder/odin.build/main/install.ps1 | iex"
if errorlevel 1 goto failed
echo.
echo   Odin closed. To open it again any time,
echo   open PowerShell and type:  odin
echo.
pause
exit /b 0

:failed
echo.
echo   ============================================
echo     Odin could not install.
echo   ============================================
echo.
echo   Check these three things, then double-click
echo   this file again:
echo     1. Your internet is working.
echo     2. Python is installed (python.org).
echo     3. You ticked "Add python.exe to PATH".
echo.
echo   Still stuck? Open PowerShell and run:
echo     py --version
echo   If that shows an error, Python is the problem.
echo.
pause
exit /b 1
