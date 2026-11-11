#!/usr/bin/env python3
"""PC gia (thay TV3) de test UART/USB hai chieu voi YoloUNO.  pip install pyserial
Chay:  python fake_pc.py COM5      (Linux/Mac: python3 fake_pc.py /dev/ttyACM0)
  - Che do PC_LINK_USB=1: COM5 la cong cua CHINH board (cap USB). DONG Serial Monitor truoc khi chay.
  - Che do PC_LINK_USB=0: COM5 la cong cua module USB-UART.
Go roi Enter:  o = OPEN,  c = CLOSE,  p1 / p2 / p3 = gui bien so mau cho o P1 / P2 / P3,  q = thoat
Chay duoc tren Windows (doc ban phim bang thread, khong dung select).
"""
import json, sys, threading, time, uuid
import serial

if len(sys.argv) < 2:
    sys.exit("Dung: python fake_pc.py <cong COM>   vi du: python fake_pc.py COM5")

ser = serial.Serial()
ser.port = sys.argv[1]
ser.baudrate = 115200
ser.timeout = 0.1
ser.dtr = True      # DTR=1 de YoloUNO biet co PC dang mo cong (USB CDC)
ser.rts = False     # tranh keo chan reset cua board
ser.open()

lock = threading.Lock()
running = True

def send(o):
    with lock:
        ser.write((json.dumps(o, separators=(",", ":")) + "\n").encode())

def reader():
    buf = b""
    while running:
        buf += ser.read(256)
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            if line.strip():
                print("<<", line.decode(errors="replace"))

def keyboard():
    global running
    while running:
        try:
            c = input().strip().lower()
        except EOFError:
            break
        if c == "o":
            send({"type": "command", "command_id": str(uuid.uuid4())[:30], "action": "OPEN", "ttl_ms": 5000})
        elif c == "c":
            send({"type": "command", "command_id": str(uuid.uuid4())[:30], "action": "CLOSE", "ttl_ms": 5000})
        elif c in ("p1", "p2", "p3", "p"):
            slot = "P2" if c == "p" else c.upper()
            plates = {"P1": "59C-11111", "P2": "51A-12345", "P3": "30F-98765"}
            send({"type": "plate_result", "frame_id": {"node_id": 1, "boot_id": 1, "frame_seq": 1},
                  "slot": slot, "plate": plates[slot], "conf": 0.93})
        elif c == "q":
            running = False

threading.Thread(target=reader, daemon=True).start()
threading.Thread(target=keyboard, daemon=True).start()

send({"type": "hello", "role": "gateway", "session": 1})
print("Da ket noi. o=OPEN  c=CLOSE  p1/p2/p3=bien so cho tung o  q=thoat")
last_hb = 0
try:
    while running:
        if time.time() - last_hb > 2:           # heartbeat moi 2 s de YoloUNO biet PC online
            send({"type": "heartbeat"}); last_hb = time.time()
        time.sleep(0.1)
finally:
    ser.close()