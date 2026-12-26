#!/bin/bash
echo "============================================"
echo "  AirSensePro Serial Bridge - Live Device Data"
echo "============================================"
echo ""

# Install dependencies if needed
pip install pyserial requests -q

# Start the serial bridge (auto-detect port)
python serial_bridge.py --backend http://localhost:8000

