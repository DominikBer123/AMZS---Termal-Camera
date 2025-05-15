"""
Calibrator4181.py – High‑level driver for Fluke 4180 / 4181 dry‑block
calibrators over their Chapter‑7 RS‑232 (“Digital Communication Interface”).

Usage example
-------------
from Calibrator4181 import Calibrator4181

with Calibrator4181('/dev/ttyUSB0') as cal:
    print("Connected to:", cal.idn())
    cal.set_setpoint(50.0)              # 50 °C
    cal.heater_on()
    while not cal.is_stable():
        time.sleep(1)
    print("Stable at", cal.read_temperature(), "°C")
"""

from __future__ import annotations
import serial
import time
from typing import Dict, List, Optional

# -----------------------------------------------------------------------------
# Command reference (place‑holders {…} are filled by helper methods)
# -----------------------------------------------------------------------------

COMMON_COMMAND_NAMES: list[str] = [
    "Identify",
    "ReadTemperature",
    "ReadBlockTemp",
    "SetSetpoint",
    "GetSetpoint",
    "IsStable",
    "HeaterOn",
    "HeaterOff",
    "HeaterState",      # OUTP:STAT?
    "HeaterDuty",
    "SetEmissivity",
    "SetUnits",
    "LastError",
    "LoginPassword",
    "Logout",
    "SetBaud",
    "ToggleLinefeed",
    "FirmwareVersion",
    "Beep",
]

COMMAND_MAP: Dict[str, str] = {
    "identify":             "*IDN?",
    "read_temperature":     "SOUR:SENS:DATA?",
    "read_block_temp":      "SOUR:SENS:BLOC?",
    "set_setpoint":         "SOUR:SPO {value}",
    "get_setpoint":         "SOUR:SPO?",
    "is_stable":            "SOUR:STAB:TEST?",
    "heater_on":            "OUTP:STAT 1",
    "heater_off":           "OUTP:STAT 0",
    "heater_duty":          "OUTP:DATA?",
    "set_emissivity":       "SOUR:EMIS {value}",
    "set_units":            "UNIT:TEMP {value}",
    "last_error":           "SYST:ERR?",
    "login_password":       "SYST:PASS:CEN 1234",
    "logout":               "SYST:PASS:CDIS",
    "set_baud":             "SYST:COMM:SER:BAUD {baud}",
    "toggle_linefeed":      "SYST:COMM:SER:LIN {0|1}",
    "firmware_version":     "SYST:COD:VERS?",
    "beep":                 "SYST:BEEP:IMM",
}

# -----------------------------------------------------------------------------
# Main class
# -----------------------------------------------------------------------------

class Calibrator4181:
    """Context‑manager wrapper for talking to a Fluke 418x calibrator."""

    EOL: bytes = b"\r"        # Instrument accepts CR or CR+LF; CR only is fine.
    DEFAULT_BAUD: int = 9600

    def __init__(self,port: str = "/dev/ttyUSB0", baud: int = DEFAULT_BAUD, timeout: float = 1.0,) -> None:
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self._ser: Optional[serial.Serial] = None

    # ------------------------------------------------------------------
    # Context‑manager hooks
    # ------------------------------------------------------------------

    def __enter__(self) -> "Calibrator4181":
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
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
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
        self._ser.write(cmd.encode() + self.EOL)            # mogoče treba dodati bytes() ali encode("ascii")
 
    def query(self, cmd: str) -> str:
        """Send *cmd* and return the instrument's reply."""
        self.write(cmd)
        reply = self._ser.readline().decode().strip()
        return reply

    # ------------------------------------------------------------------
    # Convenience wrappers matching COMMAND_MAP keys
    # ------------------------------------------------------------------

    # → identification --------------------------------------------------

    def idn(self) -> str:
        return self.query(COMMAND_MAP["identify"])

    # → temperature readings -------------------------------------------

    def read_temperature(self) -> float:
        return float(self.query(COMMAND_MAP["read_temperature"]))

    def read_block_temp(self) -> float:
        return float(self.query(COMMAND_MAP["read_block_temp"]))

    # → set‑point handling ---------------------------------------------

    def set_setpoint(self, value: float) -> None:
        self.write(COMMAND_MAP["set_setpoint"].format(value=value))

    def get_setpoint(self) -> float:
        return float(self.query(COMMAND_MAP["get_setpoint"]))

    # → stability check -------------------------------------------------

    def is_stable(self) -> bool:
        return self.query(COMMAND_MAP["is_stable"]) == "1"

    # → heater / output -------------------------------------------------

    def heater_on(self) -> None:
        self.write(COMMAND_MAP["heater_on"])

    def heater_off(self) -> None:
        self.write(COMMAND_MAP["heater_off"])

    def heater_duty(self) -> float:
        return float(self.query(COMMAND_MAP["heater_duty"]))

    # → misc settings ---------------------------------------------------

    def set_emissivity(self, value: float) -> None:
        if not 0.9 <= value <= 1.00:
            raise ValueError("Emissivity must be 0.90 – 1.00")
        self.write(COMMAND_MAP["set_emissivity"].format(value=value))

    def set_units(self, units: str = "C") -> None:
        if units.upper() not in ("C", "F"):
            raise ValueError("Units must be 'C' or 'F'")
        self.write(COMMAND_MAP["set_units"].format(value = units)[0:])  # keeps fmt

    # → diagnostics -----------------------------------------------------

    def last_error(self) -> str:
        return self.query(COMMAND_MAP["last_error"])

    def firmware_version(self) -> str:
        return self.query(COMMAND_MAP["firmware_version"])

    def beep(self) -> None:
        self.write(COMMAND_MAP["beep"])

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def wait_until_stable(self, poll_period: float = 1.0, timeout: float = 600.0) -> None:
        """Block until the instrument reports stable or *timeout* seconds pass."""
        start = time.time()
        while not self.is_stable():
            if time.time() - start > timeout:
                raise TimeoutError("Calibrator did not stabilise in allotted time")
            time.sleep(poll_period)
