#!/usr/bin/env bash
# Chay test logic tren may tinh (khong can phan cung). Dung chung cho local va CI.
set -euo pipefail
cd "$(dirname "$0")"
OUT="$(mktemp -d)"
g++ -std=c++17 -Wall -Wextra -I mock -I ../../src test_gate.cpp ../../src/gate_fsm.cpp ../../src/cmd_handler.cpp -o "$OUT/t_gate"
g++ -std=c++17 -Wall -Wextra -I mock -I ../../src test_slots.cpp ../../src/slot_manager.cpp -o "$OUT/t_slots"
"$OUT/t_gate" | grep -v '^\['
"$OUT/t_slots" | grep -v '^\['
