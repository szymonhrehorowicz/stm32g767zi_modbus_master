#!/usr/bin/env python3
"""Simple Tkinter GUI for a Modbus RTU slave that exposes one toggleable bit.

This tool listens on a serial port and responds to Modbus RTU function code 3
(read holding registers) requests. A single bit in the first register can be
flipped from the GUI; the STM32 will see the updated value on the next poll.
"""

import argparse
import threading
import time
import tkinter as tk
from tkinter import messagebox

import serial


class ModbusSlaveGUI(tk.Tk):
    def __init__(self, default_port: str, default_baud: int, default_unit: int):
        super().__init__()
        self.title("Modbus Bit Toggle")
        self.geometry("420x320")

        self.default_port = default_port
        self.default_baud = default_baud
        self.default_unit = default_unit

        self.serial_port = None
        self.serial_thread = None
        self.running = False
        self.unit_id = default_unit
        self.bit_state = False
        self.lock = threading.Lock()

        self._build_ui()

    def _build_ui(self) -> None:
        self.port_var = tk.StringVar(value=self.default_port)
        self.baud_var = tk.StringVar(value=str(self.default_baud))
        self.unit_var = tk.StringVar(value=str(self.default_unit))
        self.status_var = tk.StringVar(value="Disconnected")
        self.bit_var = tk.StringVar(value="Current bit: 0")

        tk.Label(self, text="Serial port").grid(
            row=0, column=0, sticky="w", padx=10, pady=8
        )
        tk.Entry(self, textvariable=self.port_var, width=24).grid(
            row=0, column=1, padx=10, pady=8
        )

        tk.Label(self, text="Baud rate").grid(
            row=1, column=0, sticky="w", padx=10, pady=8
        )
        tk.Entry(self, textvariable=self.baud_var, width=24).grid(
            row=1, column=1, padx=10, pady=8
        )

        tk.Label(self, text="Unit ID").grid(
            row=2, column=0, sticky="w", padx=10, pady=8
        )
        tk.Entry(self, textvariable=self.unit_var, width=24).grid(
            row=2, column=1, padx=10, pady=8
        )

        tk.Button(self, text="Connect", command=self.connect).grid(
            row=3, column=0, padx=10, pady=10
        )
        tk.Button(self, text="Disconnect", command=self.disconnect).grid(
            row=3, column=1, padx=10, pady=10
        )

        tk.Label(self, textvariable=self.status_var, fg="blue").grid(
            row=4, column=0, columnspan=2, pady=(0, 8)
        )

        tk.Button(
            self, text="Toggle bit", command=self.toggle_bit, width=20, height=2
        ).grid(row=5, column=0, columnspan=2, pady=10)
        tk.Label(self, textvariable=self.bit_var, font=("Arial", 12, "bold")).grid(
            row=6, column=0, columnspan=2, pady=6
        )

        self.log_box = tk.Text(self, height=10, width=48)
        self.log_box.grid(row=7, column=0, columnspan=2, padx=10, pady=8)
        self.log_box.insert(tk.END, "Waiting for connection...\n")
        self.log_box.config(state="disabled")

    def connect(self) -> None:
        if self.running:
            return

        try:
            baud = int(self.baud_var.get())
            self.unit_id = int(self.unit_var.get())
            self.serial_port = serial.Serial(
                port=self.port_var.get(),
                baudrate=baud,
                bytesize=8,
                stopbits=1,
                parity="N",
                timeout=0.2,
            )
        except Exception as exc:
            messagebox.showerror("Serial error", str(exc))
            return

        self.running = True
        self.status_var.set(f"Connected to {self.port_var.get()} at {baud} baud")
        self.log("Connected")
        self.serial_thread = threading.Thread(target=self._serial_loop, daemon=True)
        self.serial_thread.start()

    def disconnect(self) -> None:
        self.running = False
        if self.serial_port is not None:
            try:
                self.serial_port.close()
            except Exception:
                pass
            self.serial_port = None
        self.status_var.set("Disconnected")
        self.log("Disconnected")

    def toggle_bit(self) -> None:
        with self.lock:
            self.bit_state = not self.bit_state
            self.bit_var.set(f"Current bit: {int(self.bit_state)}")
        self.log(f"Bit toggled to {int(self.bit_state)}")

    def log(self, message: str) -> None:
        if not self.winfo_exists():
            return
        self.after(0, self._append_log, message)

    def _append_log(self, message: str) -> None:
        self.log_box.config(state="normal")
        self.log_box.insert(tk.END, message + "\n")
        self.log_box.see(tk.END)
        self.log_box.config(state="disabled")

    def _serial_loop(self) -> None:
        while self.running:
            try:
                if self.serial_port is None:
                    break
                data = self.serial_port.read(1)
                if not data:
                    continue
                buffer = bytearray(data)
                while len(buffer) < 8 and self.running:
                    chunk = self.serial_port.read(1)
                    if not chunk:
                        break
                    buffer.extend(chunk)

                if len(buffer) < 8:
                    continue

                if buffer[0] == self.unit_id and buffer[1] == 0x03:
                    count = (buffer[4] << 8) | buffer[5]
                    response = self._build_response(buffer[0], buffer[1], count)
                    self.serial_port.write(response)
                    self.log(f"Responded with {response.hex()}")
            except serial.SerialException as exc:
                self.log(f"Serial error: {exc}")
                self.running = False
                break
            except Exception as exc:
                self.log(f"Unexpected error: {exc}")
                time.sleep(0.05)

        if self.serial_port is not None:
            try:
                self.serial_port.close()
            except Exception:
                pass
            self.serial_port = None
        self.status_var.set("Disconnected")

    def _build_response(self, unit_id: int, function_code: int, count: int) -> bytes:
        count = max(1, min(count, 10))
        values = [0x0000] * count
        values[0] = 0x0001 if self.bit_state else 0x0000
        payload = [unit_id, function_code, count * 2]
        for value in values:
            payload.append((value >> 8) & 0xFF)
            payload.append(value & 0xFF)
        data = bytes(payload)
        crc = self._crc16(data)
        return data + crc.to_bytes(2, "little")

    @staticmethod
    def _crc16(data: bytes) -> int:
        crc = 0xFFFF
        for byte in data:
            crc ^= byte
            for _ in range(8):
                if crc & 1:
                    crc = (crc >> 1) ^ 0xA001
                else:
                    crc >>= 1
        return crc & 0xFFFF


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Tkinter Modbus RTU slave GUI")
    parser.add_argument("--port", default="/dev/ttyACM0", help="Serial port")
    parser.add_argument("--baudrate", type=int, default=115200, help="Baud rate")
    parser.add_argument("--unit", type=int, default=1, help="Modbus unit ID")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    app = ModbusSlaveGUI(args.port, args.baudrate, args.unit)
    app.mainloop()


if __name__ == "__main__":
    main()
