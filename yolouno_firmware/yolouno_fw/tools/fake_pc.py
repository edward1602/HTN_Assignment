#!/usr/bin/env python3
"""PC gia (thay TV3) de test UART hai chieu voi YoloUNO.  pip install pyserial
Schema theo protocol.py cua TV3.  Vi du:  python fake_pc.py COM5      (hoac /dev/ttyUSB0)
Go trong terminal:  o = OPEN,  c = CLOSE,  p = gui bien so mau (o P2),  q = thoat
"""
import json, sys, threading, time, uuid
import serial

ser = serial.Serial(sys.argv[1], 115200, timeout=0.1)

def send(o):
    ser.write((json.dumps(o, separators=(",", ":")) + "\n").encode())

def reader():
    buf = b""
    while True:
        buf += ser.read(256)
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            if line.strip():
                print("<<", line.decode(errors="replace"))

threading.Thread(target=reader, daemon=True).start()
session = 1
send({"type": "hello", "role": "gateway", "session": session})
last_hb = 0
while True:
    if time.time() - last_hb > 2:
        send({"type": "heartbeat"}); last_hb = time.time()
    try:
        import select
        if select.select([sys.stdin], [], [], 0.2)[0]:
            c = sys.stdin.readline().strip()
            if c == "o": send({"type": "command", "command_id": str(uuid.uuid4()), "action": "OPEN", "ttl_ms": 5000})
            elif c == "c": send({"type": "command", "command_id": str(uuid.uuid4()), "action": "CLOSE", "ttl_ms": 5000})
            elif c == "p": send({"type": "plate_result", "frame_id": {"node_id": 1, "boot_id": 1, "frame_seq": 1},
                                 "slot": "P2", "plate": "51A-12345", "conf": 0.93})
            elif c == "q": break
    except Exception:  # Windows: select tren stdin khong dung duoc
        time.sleep(0.2)