@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
call tools\find_python.cmd
if not defined ETHESIS_PY (
  pause
  exit /b 1
)
(
  "%ETHESIS_PY%" %ETHESIS_PY_ARGS% tools\run_local.py --stop
  if errorlevel 1 (pause) else (timeout /t 3 >nul)
  exit /b
)
rem ----------------------------------------------------------------------------------------------------------
timeout /t 3 >nul
exit /b
rem ปิดระบบตรวจเล่มที่รันเบื้องหลัง (ดับเบิลคลิก) — งานจริงอยู่ที่ tools\run_local.py --stop
rem ---- ด้านบน: บรรทัดปิดท้ายสำหรับไฟล์รุ่นเก่า (1.25.1 ลงไป) ที่ถูกเขียนทับด้วยไฟล์นี้ระหว่างอัปเดต ----
rem cmd อ่านไฟล์ .bat ทีละบรรทัดจากตำแหน่งเดิม — ไฟล์เก่าที่กำลังรันอยู่จะอ่านต่อตรงบรรทัดนั้นพอดี (อัปเดต 1.25.2)
rem ไฟล์นี้เอง: หา Python ด้วย tools\find_python.cmd แล้วรันในวงเล็บเดียวกับ exit /b — cmd อ่านวงเล็บทั้งก้อนไว้แล้ว
rem ไฟล์ถูกเขียนทับระหว่างรันก็ไม่อ่านต่อ
