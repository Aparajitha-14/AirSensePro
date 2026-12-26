@echo off
echo ============================================
echo   AirSensePro Serial Bridge - Live Device Data
echo ============================================
echo.

REM Install dependencies if needed
pip install pyserial requests -q

REM Start the serial bridge on COM5
python serial_bridge.py --port COM5 --baud 115200 --backend http://localhost:8000

pause
