@echo off
rem Refreshes the host-check header snapshots from the current generated menu
rem headers (firmware/STM32F103C8T6/LCD_Menu/src/menu/include) and patches the
rem two empty stub structs so MSVC can compile them in C mode (C2016).
rem Called by lcd-menu-nav\check.cmd, lcd-enable-test\check.cmd and
rem menucraft-review\check.cmd.
setlocal
pushd "%~dp0"
set "LCD=..\..\..\STM32F103C8T6\LCD_Menu\src\menu\include"
if not exist "lcd-menu-nav\include" mkdir "lcd-menu-nav\include"
if not exist "lcd-enable-test\menu-include" mkdir "lcd-enable-test\menu-include"
if not exist "menucraft-review\include" mkdir "menucraft-review\include"
copy /y "%LCD%\*.h" "lcd-menu-nav\include\" >nul
copy /y "%LCD%\*.h" "lcd-enable-test\menu-include\" >nul
copy /y "%LCD%\*.h" "menucraft-review\include\" >nul
powershell -NoProfile -Command "foreach($d in @('lcd-menu-nav\include','lcd-enable-test\menu-include','menucraft-review\include')){ foreach($n in @('menu_config.h','menu_value.h')){ $p=Join-Path $d $n; if(Test-Path $p){ $t=[IO.File]::ReadAllText((Resolve-Path $p)); $t=$t.Replace('typedef struct s_stub_config_t {}','typedef struct s_stub_config_t { char unused; }'); $t=$t.Replace('typedef struct stub_value_t {}','typedef struct stub_value_t { char unused; }'); [IO.File]::WriteAllText((Resolve-Path $p),$t,(New-Object System.Text.UTF8Encoding($false))) } } }"
if errorlevel 1 exit /b 1
popd
endlocal
