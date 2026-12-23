@echo off
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
pushd "%~dp0"
cl /nologo /std:c11 /Iinclude check.c "..\..\LCD_Menu\src\menu\menu_navigate.c" "..\..\LCD_Menu\src\menu\menu_data_tree.c" "..\..\LCD_Menu\src\menu\menu_edit.c" /Fe:check.exe
if errorlevel 1 exit /b 1
check.exe
exit /b %errorlevel%


