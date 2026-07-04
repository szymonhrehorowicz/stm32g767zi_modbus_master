#!/usr/bin/env python3
"""Minimal Modbus RTU slave that replies to the STM32 master's request.

This script listens on a serial port and responds to a request like:
    01 03 00 00 00 0a c5 cd
with a valid read-registers response containing 10 registers.
"""

import argparse
import logging
import serial
import threading
import time
from typing import List

logging.basicConfig(level=logging.INFO)
_log = logging.getLogger(__name__)


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def build_response(
    unit_id: int, function_code: int, start_addr: int, count: int
) -> bytes:
    values = [
        0x1234,
        0x5678,
        0x0ABC,
        0x0F0F,
        0x0001,
        0x0002,
        0x0003,
        0x0004,
        0x0005,
        0x0006,
    ]
    if count > 10:
        count = 10
    payload = [unit_id, function_code, count * 2]
    for i in range(count):
        value = values[i % len(values)]
        payload.append((value >> 8) & 0xFF)
        payload.append(value & 0xFF)
    data = bytes(payload)
    crc = crc16(data)
    return data + crc.to_bytes(2, "little")


def main() -> None:
    parser = argparse.ArgumentParser(description="Minimal Modbus RTU slave")
    parser.add_argument("--port", default="/dev/ttyACM0", help="Serial port")
    parser.add_argument("--baudrate", type=int, default=115200)
    parser.add_argument("--bytesize", type=int, default=8)
    parser.add_argument("--stopbits", type=int, default=1)
    parser.add_argument("--parity", default="N", choices=["N", "E", "O"])
    parser.add_argument("--timeout", type=float, default=0.2)
    parser.add_argument("--unit", type=int, default=1)
    args = parser.parse_args()

    ser = serial.Serial(
        port=args.port,
        baudrate=args.baudrate,
        bytesize=args.bytesize,
        stopbits=args.stopbits,
        parity=args.parity,
        timeout=args.timeout,
    )
    _log.info("Listening on %s at %s baud", args.port, args.baudrate)

    while True:
        try:
            data = ser.read(1)
            if not data:
                continue
            # Wait for a complete frame with a small timeout; for this test we read until a few bytes.
            buffer = bytearray(data)
            while len(buffer) < 8:
                chunk = ser.read(1)
                if not chunk:
                    break
                buffer.extend(chunk)
            if len(buffer) < 8:
                continue
            if len(buffer) >= 8:
                # Basic request parsing for 01 03 00 00 00 0a c5 cd
                if buffer[0] == 0x01 and buffer[1] == 0x03 and len(buffer) >= 8:
                    unit_id = buffer[0]
                    function_code = buffer[1]
                    start_addr = (buffer[2] << 8) | buffer[3]
                    count = (buffer[4] << 8) | buffer[5]
                    response = build_response(unit_id, function_code, start_addr, count)
                    ser.write(response)
                    _log.info(
                        "Responded to request: addr=%s count=%s", start_addr, count
                    )
                    continue
        except KeyboardInterrupt:
            break
        except Exception as exc:
            _log.exception("Serial error: %s", exc)
            time.sleep(0.1)


if __name__ == "__main__":
    main()
