"""
CameraCommunication.py – High‑level driver for the RS‑232 camera
interface, refactored to follow the same layout as *Calibrator4181.py*:

1. Initialization & command reference
2. Low‑level I/O helpers
3. High‑level convenience wrappers

Usage example
-------------
from CameraCommunication import CameraCommunication

with CameraCommunication('/dev/ttyUSB0') as cam:
    cam.auto_focus()
    cam.enter_monitor_mode()
    print("Status:", cam.status_request())
"""

from __future__ import annotations
import serial
from typing import Dict, Optional

# -----------------------------------------------------------------------------
# Command reference (place‑holders {…} are filled by helper methods)
# -----------------------------------------------------------------------------

COMMON_COMMAND_NAMES: list[str] = [
    "auto_focus",
    "alarm_settings",
    "set_value_limit",
    "set_emissivity",
    "cancel_monitor_mode",
    "enter_monitor_mode",
    "status_request",
    "average",
    "measurement_start",
    "normal",
    "peak",
    "valley",
]

COMMAND_MAP: Dict[str, str] = {
    # --- Initialisation / setup ---------------------------------------
    "auto_focus":                "AF",
    "alarm_settings":               "AR",
    "set_value_limit":           "AS&S{upper}S{lower}S",   # upper & lower limits
    "set_emissivity":            "ES&{value:.2f}",
    "cancel_monitor_mode":       "CE",
    "enter_monitor_mode":        "CS",
    "status_request":            "SR",

    # --- Measurement ---------------------------------------------------
    "average":                   "AVRG",
    "measurement_start":         "MS",
    "normal":                    "NRML",
    "peak":                      "PEAK",
    "valley":                    "VLLY",
}

# -----------------------------------------------------------------------------
# Main class
# -----------------------------------------------------------------------------

class CameraCommunication:
    """Context‑manager wrapper for talking to the camera via RS‑232."""

    EOL: bytes = b"\r\n"              # The camera terminates lines with CR/LF
    DEFAULT_BAUD: int = 4800

    def __init__(
        self,
        port: str = "/dev/ttyUSB0",
        baud: int = DEFAULT_BAUD,
        timeout: float = 1.0,
    ) -> None:
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self._ser: Optional[serial.Serial] = None

    # ------------------------------------------------------------------
    # Context‑manager hooks
    # ------------------------------------------------------------------

    def __enter__(self) -> "CameraCommunication":
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Serial‑port control
    # ------------------------------------------------------------------

    def open(self) -> None:
        """Open the serial connection (idempotent)."""
        if self._ser and self._ser.is_open:
            return
        self._ser = serial.Serial(
            self.port,
            baudrate=self.baud,
            bytesize=serial.SEVENBITS,
            parity=serial.PARITY_EVEN,
            stopbits=serial.STOPBITS_TWO,
            timeout=self.timeout,
        )
        self._ser.reset_input_buffer()

    def close(self) -> None:
        """Close the port if it is open."""
        if self._ser and self._ser.is_open:
            self._ser.close()
        self._ser = None

    # ------------------------------------------------------------------
    # Low‑level I/O
    # ------------------------------------------------------------------

    def write(self, cmd: str) -> None:
        """Send *cmd* (no response expected)."""
        if not self._ser or not self._ser.is_open:
            raise RuntimeError("Serial port not open")
        self._ser.write(cmd.encode("ascii") + self.EOL)

    def query(self, cmd: str) -> str:
        """Send *cmd* and return the camera's reply string (CR/LF stripped)."""
        self.write(cmd)
        reply = self._ser.readline().decode("ascii").strip()
        self._raise_on_error(reply)
        return reply

    # ------------------------------------------------------------------
    # Convenience wrappers matching COMMAND_MAP keys
    # ------------------------------------------------------------------

    # → initialisation / setup -----------------------------------------
    def auto_focus(self) -> None:
        self.write(COMMAND_MAP["auto_focus"])

    def alarm_settings(self) -> None:
        self.write(COMMAND_MAP["alarm_settings"])

#    def set_value_limit(self, upper: int, lower: int) -> None:
#        self.write(COMMAND_MAP["set_value_limit"].format(upper=upper, lower=lower))

    def set_value_limit(self, upper: int, lower: int) -> None:
        print(upper, lower)
        upper_s = str(upper).rjust(4, " ")
        lower_s = str(lower).rjust(4, " ")

        cmd = COMMAND_MAP["set_value_limit"].format(
            upper=upper_s,
            lower=lower_s
        )
        print(cmd)
        self.query(cmd)

    def set_emissivity(self, value: float) -> None:
        if not 0.80 <= value <= 1.00:
            raise ValueError("Emissivity must be 0.80 - 1.00")
        cmd = COMMAND_MAP["set_emissivity"].format(value=value)
        self.write(cmd)

    def cancel_monitor_mode(self) -> None:
        self.write(COMMAND_MAP["cancel_monitor_mode"])

    def enter_monitor_mode(self) -> None:
        self.write(COMMAND_MAP["enter_monitor_mode"])

    def status_request(self) -> str:
        return self.query(COMMAND_MAP["status_request"])

    # → measurement -----------------------------------------------------
    def average(self) -> None:
        return self.query(COMMAND_MAP["average"])

    def measurement_start(self) -> None:
        return self.query(COMMAND_MAP["measurement_start"])

    def normal(self) -> None:
        return self.query(COMMAND_MAP["normal"])

    def peak(self) -> None:
        return self.query(COMMAND_MAP["peak"])

    def valley(self) -> None:
        return self.query(COMMAND_MAP["valley"])

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _raise_on_error(resp: str) -> None:
        """Raise *RuntimeError* if the camera returned an E32/33/34 error."""
        ERRORS = {
            "E32": "Data longer than 32 characters were received.",
            "E33": "Delimiter code error.",
            "E34": "Unacceptable command and/or data were input.",
        }
        if resp in ERRORS:
            raise RuntimeError(f"{resp}: {ERRORS[resp]}")
