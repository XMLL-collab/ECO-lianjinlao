@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "RUN_ID=%RANDOM%-%RANDOM%"
for %%M in (pink gold) do (
  python -X utf8 skills\cs2-tradeup-ev\scripts\auto_recipe.py %%M --demo --count 2 --out "demo-%%M-%RUN_ID%.html"
  if errorlevel 1 goto :failed
)
echo Demo reports created in %CD%
pause
exit /b 0
:failed
echo Demo failed. Check Python 3.10+ and the messages above.
pause
exit /b 1
