@echo off
rem Host check of hipims_menu_glue.c (SPI v3 glue, no board required).
rem Generated menu headers have empty stub structs (MSVC C2016), so a patched
rem snapshot is refreshed by ..\update-host-headers.cmd and used via -I.
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
call "%~dp0..\update-host-headers.cmd"
if errorlevel 1 exit /b 1
pushd "%~dp0"
set "LCD=..\..\..\..\STM32F103C8T6\LCD_Menu"
cl /nologo /std:c11 /Gy /I"menu-include" /I"%LCD%\include" check.c "%LCD%\src\hipims_menu_glue.c" /Fe:check.exe /link /OPT:REF
if errorlevel 1 exit /b 1
"%~dp0check.exe"
exit /b %errorlevel%
