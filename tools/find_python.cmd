@echo off
rem หา Python 3.10 ขึ้นไปที่เปิดได้จริง ให้ไฟล์ .bat ทั้ง 4 ตัวของระบบตรวจเล่มเรียก (อัปเดต 1.25.2 เจ้าของสั่ง 3 ธ.ค. 2569)
rem ผลลัพธ์: ETHESIS_PY (+ ETHESIS_PY_ARGS) = ตัวที่ใช้รัน tools\run_local.py · หาไม่ได้ = ไม่ตั้ง และพิมพ์สาเหตุให้แล้ว
rem ลองเปิดสั้น ๆ ทีละตัว: py -3 → python → python.exe ที่ติดตั้งไว้ · ตัวแรกที่เปิดได้และรุ่นถึงใช้ตัวนั้น
rem Windows เปิดทางลัด py.exe / python.exe ใน WindowsApps ไม่ได้เป็นบางครั้ง (เครื่องเจ้าของ 3 ธ.ค. 2569:
rem "The system cannot execute the specified program.") — ตัวที่ผ่านคืน python.exe ตัวจริง (sys.executable) มาใช้รัน
set "ETHESIS_PY="
set "ETHESIS_PY_ARGS="
set "_ETH_OLD="
set "_ETH_BROKEN="
set "_ETH_TMP=%TEMP%\ethesis-find-python-%RANDOM%%RANDOM%.txt"
set "_ETH_HAS=0"
where py >nul 2>nul && set "_ETH_HAS=1"
call :try %_ETH_HAS% py -3
set "_ETH_HAS=0"
for /f "delims=" %%P in ('where python 2^>nul') do call :outside_windowsapps "%%P"
call :try %_ETH_HAS% python
for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-3.*" "%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "%LOCALAPPDATA%\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3*") do if exist "%%~D\python.exe" call :try 1 "%%~D\python.exe"
if exist "%_ETH_TMP%" del "%_ETH_TMP%" >nul 2>nul
if defined ETHESIS_PY goto :done
if defined _ETH_BROKEN (
  echo พบ Python ในเครื่องนี้แต่ Windows เปิดไม่ได้ — ลองเปิดใหม่อีกครั้ง ถ้ายังไม่ได้ ให้ติดตั้ง Python 3.10 ขึ้นไปจาก python.org
  goto :done
)
if defined _ETH_OLD (
  echo Python ในเครื่องนี้เป็นรุ่นเก่าเกินไป — ระบบต้องใช้ Python 3.10 ขึ้นไป ติดตั้งจาก python.org แล้วเปิดใหม่
  goto :done
)
echo ไม่พบ Python ในเครื่องนี้ — ติดตั้ง Python 3.10 ขึ้นไปจาก python.org แล้วเปิดใหม่
:done
set "_ETH_OLD="
set "_ETH_BROKEN="
set "_ETH_TMP="
set "_ETH_HAS="
set "_ETH_L1="
set "_ETH_L2="
goto :eof

rem call :try <1 = มีตัวนี้ในเครื่อง, 0 = ไม่แน่ใจ> <โปรแกรม> [อาร์กิวเมนต์]
rem เปิดแล้วพิมพ์ ok/old + python.exe ตัวจริง · ไม่ได้อะไรกลับมา = เปิดไม่ได้ (นับว่า "พบแต่เปิดไม่ได้" เฉพาะตัวที่มีในเครื่อง)
rem ใช้ call เพราะ py / python อาจเป็นไฟล์ .bat/.cmd (เรียกตรง ๆ แล้วไม่กลับมาที่ไฟล์นี้)
:try
if defined ETHESIS_PY goto :eof
set "_ETH_L1="
set "_ETH_L2="
if exist "%_ETH_TMP%" del "%_ETH_TMP%" >nul 2>nul
call "%~2" %~3 -c "import sys; ok = sys.version_info >= (3, 10); sys.stdout.write('ok\n' if ok else 'old\n'); sys.stdout.flush(); ok and sys.stdout.buffer.write(sys.executable.encode('utf-8'))" >"%_ETH_TMP%" 2>nul
if exist "%_ETH_TMP%" (
  <"%_ETH_TMP%" (
    set /p _ETH_L1=
    set /p _ETH_L2=
  )
)
if "%_ETH_L1%"=="old" set "_ETH_OLD=1"
if "%_ETH_L1%"=="old" goto :eof
if not "%_ETH_L1%"=="ok" (
  if "%~1"=="1" set "_ETH_BROKEN=1"
  goto :eof
)
if defined _ETH_L2 if exist "%_ETH_L2%" (
  set "ETHESIS_PY=%_ETH_L2%"
  goto :eof
)
set "ETHESIS_PY=%~2"
set "ETHESIS_PY_ARGS=%~3"
goto :eof

rem พบ python ที่ไม่ใช่ทางลัดใน WindowsApps (ทางลัดของ Microsoft Store มีอยู่ทุกเครื่องแม้ยังไม่ได้ติดตั้ง Python)
:outside_windowsapps
set "_ETH_P=%~1"
if /i "%_ETH_P:\Microsoft\WindowsApps\=%"=="%_ETH_P%" set "_ETH_HAS=1"
set "_ETH_P="
goto :eof
