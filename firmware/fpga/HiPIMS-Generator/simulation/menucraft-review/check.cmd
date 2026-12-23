@echo off
rem Host check of the generated menu C code: traversal direction, list
rem boundaries, INT8_MIN/MAX and Enable rotation.
rem Generated menu headers have empty stub structs (MSVC C2016), so a patched
rem snapshot is refreshed by ..\update-host-headers.cmd and used via -I.
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
call "%~dp0..\update-host-headers.cmd"
if errorlevel 1 exit /b 1
pushd "%~dp0"
set "LCD=..\..\..\..\STM32F103C8T6\LCD_Menu"
cl /nologo /std:c11 /Iinclude check.c "%LCD%\src\menu\menu_navigate.c" "%LCD%\src\menu\menu_data_tree.c" "%LCD%\src\menu\menu_edit.c" /Fe:check.exe
if errorlevel 1 exit /b 1
"%~dp0check.exe"
exit /b %errorlevel%
