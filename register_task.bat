@echo off
REM ============================================================
REM  注册到 Windows 任务计划程序，每 3 小时自动运行一次
REM  （比长驻 run_scheduler.py 更稳，关机重启后也会自动跑）
REM ============================================================
chcp 65001 >nul

set TASK_NAME=DouyinBeautyScheduler
set SCRIPT_DIR=%~dp0
set PYTHON_EXE=python

REM 删旧任务（如果存在）
schtasks /Query /TN "%TASK_NAME%" >nul 2>&1
if %errorlevel% == 0 (
    echo [i] 检测到旧任务，先删除...
    schtasks /Delete /TN "%TASK_NAME%" /F
)

REM 注册新任务：每 3 小时跑一次 run_scheduler.py --once
schtasks /Create ^
    /SC HOURLY /MO 3 ^
    /TN "%TASK_NAME%" ^
    /TR "cmd /c cd /d \"%SCRIPT_DIR%\" && %PYTHON_EXE% run_scheduler.py --once >> scheduler_logs\\task_stdout.log 2>&1" ^
    /RL LIMITED ^
    /F

if %errorlevel% == 0 (
    echo.
    echo [✓] 任务已注册：%TASK_NAME%
    echo     - 每 3 小时跑一次 run_scheduler.py --once
    echo     - 日志：%SCRIPT_DIR%scheduler_logs\
    echo.
    echo 常用命令：
    echo   立即跑一次：  schtasks /Run /TN "%TASK_NAME%"
    echo   查看状态：    schtasks /Query /TN "%TASK_NAME%" /V /FO LIST
    echo   暂停/启用：   schtasks /Change /TN "%TASK_NAME%" /DISABLE
    echo                 schtasks /Change /TN "%TASK_NAME%" /ENABLE
    echo   删除任务：    schtasks /Delete /TN "%TASK_NAME%" /F
) else (
    echo [✗] 注册失败，请用管理员权限重新运行此 bat
)
pause
