#!/usr/bin/env python3
# TestCameraCommunication1.py – Three‑column Tk GUI for CameraCommunication1

from __future__ import annotations
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import queue, threading, sys
from CameraComunication1 import CameraCommunication

# ---------------------------------------------------------------------
# Small helper for thread‑safe logging to a ScrolledText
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
# Main application
# ---------------------------------------------------------------------
class App(tk.Tk):
    BTN = "Rounded.TButton"

    def __init__(self) -> None:
        super().__init__()
        self.title("Camera Control")
        self.geometry("800x580")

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

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self.nb = nb

        self.cam: CameraCommunication | None = None
        self.threads: list[threading.Thread] = []

        # Build tabs
        self._build_tab_connect()
        self._build_tab_control()
        # Disable control tab until connected
        # self.nb.tab(1, state="disabled")

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # CONNECT TAB
    # ------------------------------------------------------------------
    def _build_tab_connect(self) -> None:
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Connect")

        top = ttk.Frame(page, padding=12)
        top.pack(fill="x")

        ttk.Label(top, text="Serial port:").grid(row=0, column=0, sticky="w")
        self.ent_port = ttk.Entry(top, width=18)
        self.ent_port.insert(0, "/dev/ttyUSB0" if sys.platform != "win32" else "COM4")
        self.ent_port.grid(row=0, column=1, padx=4)

        btn = ttk.Button(top, text="Connect", style=self.BTN, width=15, command=self._click_connect)
        btn.grid(row=0, column=2, padx=6)

        # LED for connection state
        self.cnv_conn = tk.Canvas(top, width=16, height=16, highlightthickness=0)
        self.led_conn = self.cnv_conn.create_oval(2, 2, 14, 14, fill="#ff3b30")
        self.cnv_conn.grid(row=0, column=3)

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
            cam = CameraCommunication(port)
            cam.open()
            status = cam.status_request()
            self.cam = cam
            self.log_conn.post(f"[DEVICE] Status → {status}")
            self.after(0, self._on_connected)
        except Exception as e:
            self.log_conn.post(f"[ERROR] {e}")
            self.after(0, self._set_conn_led, False)

    def _on_connected(self) -> None:
        self.nb.tab(1, state="normal")
        self._set_conn_led(True)

    def _set_conn_led(self, on: bool) -> None:
        self.cnv_conn.itemconfig(self.led_conn, fill="#34c759" if on else "#ff3b30")

    # ------------------------------------------------------------------
    # CONTROL TAB
    # ------------------------------------------------------------------
    def _build_tab_control(self) -> None:
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Control")

        # Monitor Mode indicator
        status_frame = ttk.Frame(page, padding=(10, 4))
        status_frame.pack(fill="x")
        ttk.Label(status_frame, text="Monitor Mode:").pack(side="left")
        self.cnv_mon = tk.Canvas(status_frame, width=16, height=16, highlightthickness=0)
        self.led_mon = self.cnv_mon.create_oval(2, 2, 14, 14, fill="#ff3b30")
        self.cnv_mon.pack(side="left", padx=(4, 0))

        columns = ttk.Frame(page, padding=10)
        columns.pack(fill="both", expand=False)

        lf_init = ttk.LabelFrame(columns, text="Initialization", padding=8)
        lf_setup = ttk.LabelFrame(columns, text="Setup", padding=8)
        lf_meas  = ttk.LabelFrame(columns, text="Measurements", padding=8)

        lf_init.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        lf_setup.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        lf_meas.grid(row=0, column=2, sticky="nsew")
        for c in range(3):
            columns.columnconfigure(c, weight=1)

        # Initialization commands
        row = 0
        self._add_button(lf_init, "Auto Focus", self._cmd_auto_focus, row);       row += 1
        self._add_button(lf_init, "Alarm Settings", self._cmd_alarm_settings, row); row += 1
        self._add_button(lf_init, "Enter Monitor", self._cmd_enter_monitor, row);   row += 1
        self._add_button(lf_init, "Cancel Monitor", self._cmd_cancel_monitor, row); row += 1
        self._add_button(lf_init, "Status", self._cmd_status, row);                row += 1

        # Setup commands
        row = 0
        frm_limits = ttk.Frame(lf_setup)
        frm_limits.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_limits, text="Set Limits", style=self.BTN, width=15,
                   command=self._cmd_set_limits).grid(row=0, column=0, padx=(0, 4))
        self.ent_upper = ttk.Entry(frm_limits, width=6)
        self.ent_upper.insert(0, "100")
        self.ent_upper.grid(row=0, column=1, padx=(0, 4))
        self.ent_lower = ttk.Entry(frm_limits, width=6)
        self.ent_lower.insert(0, "0")
        self.ent_lower.grid(row=0, column=2)
        row += 1

        frm_em = ttk.Frame(lf_setup)
        frm_em.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_em, text="Set Emissivity", style=self.BTN, width=15,
                   command=self._cmd_set_emissivity).grid(row=0, column=0, padx=(0, 4))
        self.ent_em = ttk.Entry(frm_em, width=5)
        self.ent_em.insert(0, "0.97")
        self.ent_em.grid(row=0, column=1)
        row += 1

        # Measurement commands
        row = 0
        for label, method in [("Average", "average"),
                              ("Start",   "measurement_start"),
                              ("Normal",  "normal"),
                              ("Peak",    "peak"),
                              ("Valley",  "valley")]:
            self._add_button(lf_meas, label,
                             lambda m=method, l=label: self._run_driver(m, l), row)
            row += 1

        log = scrolledtext.ScrolledText(page, state="disabled", height=10, font=("Consolas", 9))
        log.pack(fill="both", expand=True, padx=6, pady=(8, 6))
        self.log_ctrl = GuiLogger(log)

    def _add_button(self, parent, text, cmd, row) -> None:
        ttk.Button(parent, text=text, style=self.BTN, width=15, command=cmd) \
            .grid(row=row, column=0, sticky="w", pady=4, padx=(0, 4))

    # Command callbacks
    def _cmd_auto_focus(self) -> None:
        self._run_driver("auto_focus", "AutoFocus")

    def _cmd_alarm_settings(self) -> None:
        self._run_driver("alarm_settings", "AlarmSettings")

    def _cmd_enter_monitor(self) -> None:
        self._run_driver("enter_monitor_mode", "EnterMonitorMode", gui_callback=lambda: self._set_mon_led(True))

    def _cmd_cancel_monitor(self) -> None:
        self._run_driver("cancel_monitor_mode", "CancelMonitorMode", gui_callback=lambda: self._set_mon_led(False))

    def _cmd_status(self) -> None:
        self._run_driver("status_request", "Status")

    def _cmd_set_limits(self) -> None:
        if not self.cam:
            messagebox.showinfo("Not connected", "Connect to the device first.")
            return
        try:
            upper = float(self.ent_upper.get().strip())
            lower = float(self.ent_lower.get().strip())
        except ValueError:
            messagebox.showwarning("Limits", "Enter numeric upper and lower limits")
            return
        def task():
            try:
                self.cam.set_value_limit(upper, lower)
                self.log_ctrl.post(f"[DEVICE] SetLimits → OK")
            except Exception as e:
                self.log_ctrl.post(f"[ERROR] SetLimits: {e}")
        t = threading.Thread(target=task, daemon=True)
        t.start()
        self.threads.append(t)

    def _cmd_set_emissivity(self) -> None:
        if not self.cam:
            messagebox.showinfo("Not connected", "Connect to the device first.")
            return
        try:
            em = float(self.ent_em.get().strip())
        except ValueError:
            messagebox.showwarning("Emissivity", "Enter a numeric emissivity 0.80–1.00")
            return
        self._run_driver("set_emissivity", f"SetEmissivity {em}", value=em)

    def _run_driver(self, method_name: str, label: str, *, value=None, gui_callback=None) -> None:
        if not self.cam:
            messagebox.showinfo("Not connected", "Connect to the device first.")
            return
        def task():
            try:
                func = getattr(self.cam, method_name)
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

    def _set_mon_led(self, on: bool) -> None:
        self.cnv_mon.itemconfig(self.led_mon, fill="#34c759" if on else "#ff3b30")

    def _on_close(self) -> None:
        for t in self.threads:
            t.join(timeout=0.1)
        if self.cam:
            self.cam.close()
        self.destroy()

if __name__ == "__main__":
    App().mainloop()
