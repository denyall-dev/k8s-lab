@echo off
rem PowerShell and cmd: .\lab <command>. Git Bash and macOS run ./lab directly.
rem No parenthesised blocks around %*, so arguments may contain ")".
py -3 -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && goto py
python -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && goto python
echo lab: needs Python 3.9 or newer as "py -3" or "python" on PATH 1>&2
exit /b 1
:py
py -3 "%~dp0lab" %*
exit /b %errorlevel%
:python
python "%~dp0lab" %*
exit /b %errorlevel%
