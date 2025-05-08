#!/usr/bin/env python3
# gui418x.py  – Three‑column Tk GUI for Fluke 418x

from __future__ import annotations
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import queue, threading, time, sys
from Calibrator4181 import Calibrator4181          # driver module

# ---------------------------------------------------------------------
# Small helper for thread‑safe logging to a ScrolledText  -------------
# ---------------------------------------------------------------------
class GuiLogger:
    def __init__(self, widget: scrolledtext.ScrolledText) -> None:
        self.widget = widget
        self.q: queue.Queue[str] = queue.Queue()
        widget.after(100, self._pump)

    def post(self, msg: str) -> None:
        self.q.put(msg)

    def _pump(self) -> None:
        while True:
            try:
                msg = self.q.get_nowait()
            except queue.Empty:
                break
            self.widget.configure(state="normal")
            self.widget.insert("end", msg + "\n")
            self.widget.see("end")
            self.widget.configure(state="disabled")
        self.widget.after(100, self._pump)

# ---------------------------------------------------------------------
# Main application ----------------------------------------------------
# ---------------------------------------------------------------------
class App(tk.Tk):
    BTN = "Rounded.TButton"

    def __init__(self) -> None:
        super().__init__()
        self.title("Fluke 418x Control")
        self.geometry("800x580")

        # --- ttk “modern” look ---------------------------------------
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            self.BTN,
            padding=6,
            relief="flat",
            borderwidth=0,
            background="#006cbe",
            foreground="#ffffff",
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            self.BTN,
            background=[("active", "#008dff"), ("disabled", "#7aa5c7")],
        )

        # ----------------------------------------------------------------
        # Notebook with Connect / Control
        # ----------------------------------------------------------------
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self.nb = nb

        self.cal: Calibrator4181 | None = None
        self.threads: list[threading.Thread] = []

        #   Connect tab
        self._build_tab_connect()
        #   Control tab (disabled until connected)
        self._build_tab_control()
        #nb.tab(1, state="disabled")

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ==================================================================
    # CONNECT TAB
    # ==================================================================
    def _build_tab_connect(self) -> None:
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Connect")

        top = ttk.Frame(page, padding=12)
        top.pack(fill="x")

        ttk.Label(top, text="Serial port 4181:").grid(row=0, column=0, sticky="w")
        self.ent_port = ttk.Entry(top, width=18)
        self.ent_port.insert(0, "/dev/ttyUSB0" if sys.platform != "win32" else "COM4")
        self.ent_port.grid(row=0, column=1, padx=4)

        btn = ttk.Button(
            top, text="Connect", style=self.BTN, command=self._click_connect
        )
        btn.grid(row=0, column=2, padx=6)

        # LED for connection state
        self.cnv_conn = tk.Canvas(top, width=16, height=16, highlightthickness=0)
        self.led_conn = self.cnv_conn.create_oval(2, 2, 14, 14, fill="#ff3b30")
        self.cnv_conn.grid(row=0, column=3)

        # Log pane
        log = scrolledtext.ScrolledText(page, state="disabled", height=10, font=("Consolas", 9))
        log.pack(fill="both", expand=True, padx=6, pady=(8, 6))
        self.log_conn = GuiLogger(log)

    def _click_connect(self) -> None:
        port = self.ent_port.get().strip()
        if not port:
            messagebox.showwarning("Port required", "Enter a serial port first.")
            return
        t = threading.Thread(target=self._worker_connect, args=(port,), daemon=True)
        t.start()
        self.threads.append(t)

    def _worker_connect(self, port: str) -> None:
        self.log_conn.post(f"[GUI] Connecting to {port} …")
        try:
            cal = Calibrator4181(port)
            cal.open()
            idn = cal.idn()
            self.cal = cal
            self.log_conn.post(f"[DEVICE] {idn}")
            self.after(0, self._on_connected)
        except Exception as e:
            self.log_conn.post(f"[ERROR] {e}")
            self.after(0, self._set_conn_led, False)

    def _on_connected(self) -> None:
        self.nb.tab(1, state="normal")
        self._set_conn_led(True)

    def _set_conn_led(self, on: bool) -> None:
        self.cnv_conn.itemconfig(self.led_conn, fill="#34c759" if on else "#ff3b30")

    # ==================================================================
    # CONTROL TAB
    # ==================================================================
    def _build_tab_control(self) -> None:
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Control")

        # Top three‑column section
        columns = ttk.Frame(page, padding=10)
        columns.pack(fill="both", expand=False)

        lf_init  = ttk.LabelFrame(columns, text="Initialization", padding=8)
        lf_setup = ttk.LabelFrame(columns, text="Setup",          padding=8)
        lf_meas  = ttk.LabelFrame(columns, text="Measurements",   padding=8)

        lf_init.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        lf_setup.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        lf_meas.grid(row=0, column=2, sticky="nsew")
        for c in range(3):
            columns.columnconfigure(c, weight=1)

        # --------------------------------------------------------------
        # 1. INITIALISATION column
        # --------------------------------------------------------------
        row = 0
        self._add_button(lf_init, "Identify", self._cmd_identify, row); row += 1

        # Heater On / Off with LED indicator
        frm_htr = ttk.Frame(lf_init)
        frm_htr.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_htr, text="Heater On",  style=self.BTN,
                   command=lambda: self._cmd_heater(True)).grid(row=0, column=0, pady=2)
        ttk.Button(frm_htr, text="Heater Off", style=self.BTN,
                   command=lambda: self._cmd_heater(False)).grid(row=1, column=0, pady=2)
        self.cnv_htr = tk.Canvas(frm_htr, width=14, height=14, highlightthickness=0)
        self.led_htr = self.cnv_htr.create_oval(2, 2, 12, 12, fill="#ff3b30")
        self.cnv_htr.grid(row=0, column=1, rowspan=2, padx=6)
        row += 1

        # SetUnits with entry and live label
        frm_units = ttk.Frame(lf_init)
        frm_units.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_units, text="Set Units", style=self.BTN,
                   command=self._cmd_set_units).grid(row=0, column=0, padx=(0, 4))
        self.ent_units = ttk.Entry(frm_units, width=4)
        self.ent_units.insert(0, "C")
        self.ent_units.grid(row=0, column=1, padx=(0, 4))
        self.var_units = tk.StringVar(value="—")
        ttk.Label(frm_units, textvariable=self.var_units,
                  font=("Segoe UI", 10, "bold")).grid(row=0, column=2)
        row += 1

        self._add_button(lf_init, "Beep",       lambda: self._run_driver("beep", "Beep"), row); row += 1
        self._add_button(lf_init, "Last Error", lambda: self._run_driver("last_error", "LastError"), row); row += 1

        # --------------------------------------------------------------
        # 2. SETUP column
        # --------------------------------------------------------------
        row = 0
        # Set Set‑point
        frm_sp = ttk.Frame(lf_setup)
        frm_sp.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_sp, text="Set Set‑point", style=self.BTN,
                   command=self._cmd_set_setpoint).grid(row=0, column=0, padx=(0, 4))
        self.ent_sp = ttk.Entry(frm_sp, width=6)
        self.ent_sp.insert(0, "50.0")
        self.ent_sp.grid(row=0, column=1)
        row += 1

        # Set Emissivity
        frm_em = ttk.Frame(lf_setup)
        frm_em.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_em, text="Set Emissivity", style=self.BTN,
                   command=self._cmd_set_emiss).grid(row=0, column=0, padx=(0, 4))
        self.ent_em = ttk.Entry(frm_em, width=5)
        self.ent_em.insert(0, "0.97")
        self.ent_em.grid(row=0, column=1)
        row += 1

        # --------------------------------------------------------------
        # 3. MEASUREMENTS column
        # --------------------------------------------------------------
        row = 0
        self._add_button(lf_meas, "Read Temperature",
                         lambda: self._run_driver("read_temperature", "ReadTemperature"), row); row += 1
        self._add_button(lf_meas, "Read Block Temp",
                         lambda: self._run_driver("read_block_temp", "ReadBlockTemp"), row); row += 1
        self._add_button(lf_meas, "Get Set‑point",
                         lambda: self._run_driver("get_setpoint", "GetSetpoint"), row); row += 1
        self._add_button(lf_meas, "Heater Duty",
                         lambda: self._run_driver("heater_duty", "HeaterDuty"), row); row += 1
        self._add_button(lf_meas, "Is Stable?",
                         lambda: self._run_driver("is_stable", "IsStable"), row); row += 1

        # --------------------------------------------------------------
        # Log pane for this tab
        # --------------------------------------------------------------
        log = scrolledtext.ScrolledText(page, state="disabled", height=10, font=("Consolas", 9))
        log.pack(fill="both", expand=True, padx=6, pady=(8, 6))
        self.log_ctrl = GuiLogger(log)

    # === tiny helpers =================================================
    def _add_button(self, parent, text, cmd, row) -> None:
        ttk.Button(parent, text=text, style=self.BTN, command=cmd)\
            .grid(row=row, column=0, sticky="w", pady=4, padx=(0, 4))

    # === command callbacks ============================================
    def _cmd_identify(self) -> None:
        self._run_driver("idn", "Identify")

    def _cmd_heater(self, on: bool) -> None:
        label = "HeaterOn" if on else "HeaterOff"
        method = "heater_on" if on else "heater_off"
        def gui_update():
            self.cnv_htr.itemconfig(self.led_htr, fill="#34c759" if on else "#ff3b30")
        self._run_driver(method, label, gui_callback=gui_update)

    def _cmd_set_units(self) -> None:
        units = self.ent_units.get().strip().upper()
        if units not in ("C", "F"):
            messagebox.showwarning("Units", "Enter C or F")
            return
        def gui_update(): self.var_units.set(units)
        self._run_driver("set_units", f"SetUnits {units}", value=units, gui_callback=gui_update)

    def _cmd_set_setpoint(self) -> None:
        try:
            sp = float(self.ent_sp.get().strip())
        except ValueError:
            messagebox.showwarning("Set‑point", "Enter a numeric set‑point")
            return
        self._run_driver("set_setpoint", f"SetSetpoint {sp}", value=sp)

    def _cmd_set_emiss(self) -> None:
        try:
            em = float(self.ent_em.get().strip())
        except ValueError:
            messagebox.showwarning("Emissivity", "Enter a numeric emissivity 0.90–1.00")
            return
        self._run_driver("set_emissivity", f"SetEmissivity {em}", value=em)

    # === worker runner ===============================================
    def _run_driver(
        self,
        method_name: str,
        label: str,
        *,
        value=None,
        gui_callback=None,
    ) -> None:
        if not self.cal:
            messagebox.showinfo("Not connected", "Connect to the device first.")
            return

        def task():
            try:
                func = getattr(self.cal, method_name)
                result = func(value) if value is not None else func()
                if gui_callback:
                    self.after(0, gui_callback)
                if result is not None:
                    self.log_ctrl.post(f"[DEVICE] {label} → {result}")
                else:
                    self.log_ctrl.post(f"[DEVICE] {label} → OK")
            except Exception as e:
                self.log_ctrl.post(f"[ERROR] {label}: {e}")

        t = threading.Thread(target=task, daemon=True)
        t.start()
        self.threads.append(t)

    # === shutdown =====================================================
    def _on_close(self) -> None:
        for t in self.threads:
            t.join(timeout=0.1)
        if self.cal:
            self.cal.close()
        self.destroy()


# ---------------------------------------------------------------------
if __name__ == "__main__":
    App().mainloop()
