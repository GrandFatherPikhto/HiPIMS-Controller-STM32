@echo off
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
pushd "%~dp0"
cl /nologo /std:c11 /Iinclude check.c menu_navigate.c menu_data_tree.c menu_edit.c /Fe:check.exe
if errorlevel 1 exit /b 1
"%~dp0check.exe"
exit /b %errorlevel%
