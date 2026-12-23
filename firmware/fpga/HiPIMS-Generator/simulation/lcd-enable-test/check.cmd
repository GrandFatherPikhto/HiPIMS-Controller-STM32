@echo off
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
pushd "%~dp0"
cl /nologo /std:c11 /Gy /I"menu-include" /I"..\..\LCD_Menu\include" check.c "..\..\LCD_Menu\src\hipims_menu_glue.c" /Fe:check.exe /link /OPT:REF
if errorlevel 1 exit /b 1
check.exe
exit /b %errorlevel%
