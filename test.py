#!/usr/bin/env python3
"""combined_ui.py  -Simple three‑tab GUI for connecting & controlling
both the Fluke418x IR furnace ("Furnace") and the camera.

Tabs
====
1. **Connection**    - connect to both devices and see live LEDs + log
2. **Camera**        - all camera commands + monitor‑mode LED
3. **Furnace**       - all furnace commands + heater LED & units label
4. **Data collcection will start collecting data from both samples

The look‑and‑feel, button layout, and indicators are lifted directly from
*TestCamera.py* and *TestCalibrator4181.py* but condensed into a single
window so a student can run the whole lab from one script.
"""

from __future__ import annotations
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import queue, threading, sys
import csv
import time
import pathlib
from CameraComunication1 import CameraCommunication
from Calibrator4181 import Calibrator4181
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.dates import DateFormatter
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import re
import pandas as pd
from datetime import timedelta




# ---------------------------------------------------------------------
# Thread‑safe logger helper
# ---------------------------------------------------------------------
class GuiLogger:
    def __init__(self, widget: scrolledtext.ScrolledText) -> None:
        self.widget = widget
        self.q: queue.Queue[str] = queue.Queue()
        widget.after(100, self._pump)

    def post(self, msg: str) -> None:
        self.q.put(msg)

    def _pump(self):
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
# Main app
# ---------------------------------------------------------------------
class App(tk.Tk):
    BTN = "Rounded.TButton"

    MEAS_MAP = {
        "Average": ("average", "AvgTemp"),
        "Normal":  ("normal",  "NormTemp"),
        "Peak":    ("peak",    "PeakTemp"),
        "Valley":  ("valley",  "ValleyTemp"),
        "Mesurment": ("measurement_start","Mesurment")
        }

    def __init__(self) -> None:
        super().__init__()
        self.title("Camera & Furnace Control")
        self.geometry("900x850")

        # --- Modern ttk style like original files --------------------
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
            background=[("active", "#008dff"), ("disabled", "#003057")],
        )
        

        # Notebook with 3 tabs
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self.nb = nb

        # Device handles and threads
        self.cam: CameraCommunication | None = None
        self.fur: Calibrator4181         | None = None
        self.threads: list[threading.Thread] = []

        # Build pages
        self._build_tab_connect()
        self._build_tab_camera()
        self._build_tab_furnace()
        self._build_tab_data_colection()
        self._build_tab_data_analysis()
        self._build_tab_lastn_data_analysis()
        self._build_tab_lastt_data_analysis()
        

        # Disable control pages until devices connect
        
        #nb.tab(1, state="disabled")
        nb.tab(2, state="disabled")
        nb.tab(3, state ="disabled")


        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # =================================================================
    # TAB 1  -CONNECT
    # =================================================================
    def _build_tab_connect(self):
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Connection")

        # Camera connection ------------------------------------------------
        cam_frame = ttk.LabelFrame(page, text="Camera", padding=10)
        cam_frame.pack(fill="x", padx=6, pady=(10,4))

        ttk.Label(cam_frame, text="Serial port:").grid(row=0, column=0, sticky="w")
        self.ent_cam_port = ttk.Entry(cam_frame, width=18)
        self.ent_cam_port.insert(0, "/dev/ttyUSB1" if sys.platform!="win32" else "COM4")
        self.ent_cam_port.grid(row=0, column=1, padx=4)
        ttk.Button(cam_frame, text="Connect", style=self.BTN, width=12,
                   command=self._click_connect_cam).grid(row=0, column=2, padx=6)
        self.cnv_cam_conn = tk.Canvas(cam_frame, width=16, height=16, highlightthickness=0)
        self.led_cam_conn = self.cnv_cam_conn.create_oval(2,2,14,14,fill="#ff3b30")
        self.cnv_cam_conn.grid(row=0, column=3)

        # Furnace connection ----------------------------------------------
        fur_frame = ttk.LabelFrame(page, text="Furnace(Fluke418x)", padding=10)
        fur_frame.pack(fill="x", padx=6, pady=(4,10))

        ttk.Label(fur_frame, text="Serial port:").grid(row=0, column=0, sticky="w")
        self.ent_fur_port = ttk.Entry(fur_frame, width=18)
        self.ent_fur_port.insert(0, "/dev/ttyUSB0" if sys.platform!="win32" else "COM3")
        self.ent_fur_port.grid(row=0, column=1, padx=4)
        ttk.Button(fur_frame, text="Connect", style=self.BTN, width=12,
                   command=self._click_connect_fur).grid(row=0, column=2, padx=6)
        self.cnv_fur_conn = tk.Canvas(fur_frame, width=16, height=16, highlightthickness=0)
        self.led_fur_conn = self.cnv_fur_conn.create_oval(2,2,14,14,fill="#ff3b30")
        self.cnv_fur_conn.grid(row=0, column=3)

        # Shared log -------------------------------------------------------
        log = scrolledtext.ScrolledText(page, state="disabled", height=10, font=("Consolas", 9))
        log.pack(fill="both", expand=True, padx=6, pady=6)
        self.log_conn = GuiLogger(log)

    # -----------------------------------------------------------------
    # Connection helpers
    # -----------------------------------------------------------------
    def _click_connect_cam(self):
        port = self.ent_cam_port.get().strip()
        if not port:
            messagebox.showwarning("Port required", "Enter camera port.")
            return
        t = threading.Thread(target=self._worker_connect_cam, args=(port,), daemon=True)
        t.start(); self.threads.append(t)

    def _worker_connect_cam(self, port: str):
        self.log_conn.post(f"[GUI] Connecting CAMERA at {port} …")
        try:
            cam = CameraCommunication(port)
            cam.open()
            status = cam.status_request()
            self.cam = cam
            self.log_conn.post(f"[CAM] Status → {status}")
            self.after(0, lambda: self._set_led(self.cnv_cam_conn, self.led_cam_conn, True))
            self.after(0, lambda: self.nb.tab(1, state="normal"))
            self.after(0, self._maybe_enable_control_tab)
        except Exception as e:
            self.log_conn.post(f"[ERROR] Camera: {e}")
            self.after(0, lambda: self._set_led(self.cnv_cam_conn, self.led_cam_conn, False))

    def _click_connect_fur(self):
        port = self.ent_fur_port.get().strip()
        if not port:
            messagebox.showwarning("Port required", "Enter furnace port.")
            return
        t = threading.Thread(target=self._worker_connect_fur, args=(port,), daemon=True)
        t.start(); self.threads.append(t)

    def _worker_connect_fur(self, port: str):
        self.log_conn.post(f"[GUI] Connecting FURNACE at {port} …")
        try:
            fur = Calibrator4181(port)
            fur.open()
            idn = fur.idn()
            self.fur = fur
            self.log_conn.post(f"[FUR] {idn}")
            self.after(0, lambda: self._set_led(self.cnv_fur_conn, self.led_fur_conn, True))
            self.after(0, lambda: self.nb.tab(2, state="normal"))
            self.after(0, self._maybe_enable_control_tab)
        except Exception as e:
            self.log_conn.post(f"[ERROR] Furnace: {e}")
            self.after(0, lambda: self._set_led(self.cnv_fur_conn, self.led_fur_conn, False))

    def _set_led(self, canvas: tk.Canvas, item: int, on: bool):
        canvas.itemconfig(item, fill="#34c759" if on else "#ff3b30")

    def _maybe_enable_control_tab(self):
        # only enable tab 3 when both camera and furnace are connected
        if (self.cam is not None) and (self.fur is not None):
            self.nb.tab(3, state="normal")


    # =================================================================
    # TAB 2  -CAMERA control
    # =================================================================
    def _build_tab_camera(self):
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Camera")

        # Monitor‑mode LED on top bar
        top_bar = ttk.Frame(page, padding=(10,4))
        top_bar.pack(fill="x")
        ttk.Label(top_bar, text="Monitor Mode:").pack(side="left")
        self.cnv_mon = tk.Canvas(top_bar, width=16, height=16, highlightthickness=0)
        self.led_mon = self.cnv_mon.create_oval(2,2,14,14,fill="#ff3b30")
        self.cnv_mon.pack(side="left", padx=(4,0))

        # 3‑column command layout (from original)
        columns = ttk.Frame(page, padding=10)
        columns.pack(fill="both", expand=False)
        lf_init = ttk.LabelFrame(columns, text="Initialization", padding=8)
        lf_setup = ttk.LabelFrame(columns, text="Setup",        padding=8)
        lf_meas  = ttk.LabelFrame(columns, text="Monitor Mode",  padding=8)
        lf_init.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        lf_setup.grid(row=0, column=1, sticky="nsew", padx=(0,8))
        lf_meas.grid(row=0, column=2, sticky="nsew")
        for c in range(3):
            columns.columnconfigure(c, weight=1)

        # -- Init buttons
        row = 0
        self._add_btn(lf_init, "Auto Focus",      self._cam_cmd_auto_focus,   row); row+=1
        self._add_btn(lf_init, "Alarm Settings",  self._cam_cmd_alarm_settings,row); row+=1
        self._add_btn(lf_init, "Enter Monitor",   self._cam_cmd_enter_monitor,row); row+=1
        self._add_btn(lf_init, "Cancel Monitor",  self._cam_cmd_cancel_monitor,row); row+=1
        self._add_btn(lf_init, "Status",          self._cam_cmd_status,       row); row+=1

        # -- Setup buttons
        row = 0
        frm_limits = ttk.Frame(lf_setup)
        frm_limits.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_limits, text="Set Limits", style=self.BTN, width=15,
                   command=self._cam_cmd_set_limits).grid(row=0, column=0, padx=(0,4))
        self.ent_upper = ttk.Entry(frm_limits, width=6); self.ent_upper.insert(0,"100")
        self.ent_upper.grid(row=0, column=1, padx=(0,4))
        self.ent_lower = ttk.Entry(frm_limits, width=6); self.ent_lower.insert(0,"0")
        self.ent_lower.grid(row=0, column=2)
        row += 1
        frm_em = ttk.Frame(lf_setup)
        frm_em.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_em, text="Set Emissivity", style=self.BTN, width=15,
                   command=self._cam_cmd_set_emissivity).grid(row=0, column=0, padx=(0,4))
        self.ent_em = ttk.Entry(frm_em, width=5); self.ent_em.insert(0,"0.97")
        self.ent_em.grid(row=0, column=1)
        
        # ── Clear camera buffer: send status 50× ────────────────────
        row += 1
        frm_clear = ttk.Frame(lf_setup)
        frm_clear.grid(row=row, column=0, sticky="w", pady=(8,0))
        ttk.Button(
            frm_clear,
            text="Clear camera buffer",
            style=self.BTN,
            width=18,
            command=self._cam_cmd_clear_buffer
        ).pack(side="left")

        # -- Measurement buttons
        row = 0
        for label,method in [("Average","average"),("Start","measurement_start"),
                             ("Normal","normal"),("Peak","peak"),("Valley","valley")]:
            self._add_btn(lf_meas, label,
                           lambda m=method,l=label: self._cam_run_driver(m,l), row)
            row += 1

        # Log for this tab
        log = scrolledtext.ScrolledText(page, state="disabled", height=10, font=("Consolas",9))
        log.pack(fill="both", expand=True, padx=6, pady=(8,6))
        self.log_cam = GuiLogger(log)

    # --- Camera command wrappers ------------------------------------
    def _cam_cmd_clear_buffer(self):
        """Send 50 status requests to the camera to flush its buffer."""
        if not self.cam:
            messagebox.showinfo("Not connected", "Connect camera first.")
            return

        def task():
            for i in range(1, 51):
                # block=True runs synchronously in this thread and still logs
                self._cam_run_driver("status_request", f"Status #{i}", block=True)
            # final note
            self.after(0, lambda: self.log_cam.post("[CAM] Buffer clear complete"))

        threading.Thread(target=task, daemon=True).start()

    def _cam_cmd_auto_focus(self):      self._cam_run_driver("auto_focus", "AutoFocus")
    def _cam_cmd_alarm_settings(self):  self._cam_run_driver("alarm_settings", "AlarmSettings")
    def _cam_cmd_enter_monitor(self):   self._cam_run_driver("enter_monitor_mode", "EnterMonitor",
                                             gui_callback=lambda: self._set_led(self.cnv_mon, self.led_mon, True))
    def _cam_cmd_cancel_monitor(self):  self._cam_run_driver("cancel_monitor_mode", "CancelMonitor",
                                             gui_callback=lambda: self._set_led(self.cnv_mon, self.led_mon, False))
    def _cam_cmd_status(self):          self._cam_run_driver("status_request", "Status")

    def _cam_cmd_set_limits(self):
        if not self.cam:
            messagebox.showinfo("Not connected", "Connect camera first.")
            return
        try:
            upper = float(self.ent_upper.get().strip()); lower = float(self.ent_lower.get().strip())
        except ValueError:
            messagebox.showwarning("Limits", "Enter numeric upper & lower")
            return
        def task():
            try:
                self.cam.set_value_limit(int(upper), int(lower))
                self.log_cam.post("[CAM] SetLimits → OK")
            except Exception as e:
                self.log_cam.post(f"[ERROR] SetLimits: {e}")
        threading.Thread(target=task, daemon=True).start()

    def _cam_cmd_set_emissivity(self):
        if not self.cam:
            messagebox.showinfo("Not connected", "Connect camera first.")
            return
        try:
            em = float(self.ent_em.get().strip())
        except ValueError:
            messagebox.showwarning("Emissivity", "Enter numeric emissivity 0.80‑1.00")
            return
        self._cam_run_driver("set_emissivity", f"SetEmissivity {em}", value=em)

    #def _cam_run_driver(self, method_name, label, *, value=None, gui_callback=None):
    def _cam_run_driver(
            self,
            method_name: str,
            label: str,
            *,
            value=None,
            gui_callback=None,
            result_callback=None,
            block: bool = False          # <-- NEW
        ):
        """Call a camera method.
        • block=False  -> run in a background thread (keeps GUI responsive)
        • block=True   -> run *now* and return the value (use in worker threads)
        """

        if not self.cam:
            messagebox.showinfo("Not connected", "Connect camera first.")
            return None

        def task():
            try:
                fn  = getattr(self.cam, method_name)
                res = fn(value) if value is not None else fn()
                log = f"[CAM] {label} → {res if res is not None else 'OK'}"
            except Exception as e:
                res, log = e, f"[ERROR] {label}: {e}"

            # logging is always done in the GUI thread
            self.after(0, lambda m=log: self.log_cam.post(m))

            # optional hooks
            if gui_callback:
                self.after(0, gui_callback)
            if result_callback:
                self.after(0, lambda r=res: result_callback(r))

            return res

        # ── choose sync or async ────────────────────────────────────────────
        if block:
            return task()                       # execute now, give caller the value
        else:
            threading.Thread(target=task, daemon=True).start()
            return None                         # async call returns immediately


    # =================================================================
    # TAB 3  -FURNACE control
    # =================================================================
    def _build_tab_furnace(self):
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Furnace")

        columns = ttk.Frame(page, padding=10)
        columns.pack(fill="both", expand=False)
        lf_init  = ttk.LabelFrame(columns, text="Initialization", padding=8)
        lf_setup = ttk.LabelFrame(columns, text="Setup",          padding=8)
        lf_meas  = ttk.LabelFrame(columns, text="Measurements",   padding=8)
        lf_init.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        lf_setup.grid(row=0, column=1, sticky="nsew", padx=(0,8))
        lf_meas.grid(row=0, column=2, sticky="nsew")
        for c in range(3): columns.columnconfigure(c, weight=1)

        # Heater LED
        self.cnv_htr = tk.Canvas(lf_init, width=14, height=14, highlightthickness=0)
        self.led_htr = self.cnv_htr.create_oval(2,2,12,12,fill="#ff3b30")

        # -- Init buttons
        row=0
        self._add_btn(lf_init, "Identify", lambda: self._fur_run_driver("idn","Identify"), row); row+=1
        frm_htr = ttk.Frame(lf_init)
        frm_htr.grid(row=row, column=0, sticky="w", pady=4)
        ttk.Button(frm_htr, text="Heater On", style=self.BTN,
                   command=lambda: self._fur_cmd_heater(True)).grid(row=0,column=0, pady=2)
        ttk.Button(frm_htr, text="Heater Off", style=self.BTN,
                   command=lambda: self._fur_cmd_heater(False)).grid(row=1,column=0, pady=2)
        self.cnv_htr.grid(row=0,column=1,rowspan=2,padx=6)
        row+=1
        frm_units = ttk.Frame(lf_init)
        frm_units.grid(row=row,column=0,sticky="w", pady=4)
        ttk.Button(frm_units, text="Set Units", style=self.BTN,
                   command=self._fur_cmd_set_units).grid(row=0,column=0,padx=(0,4))
        self.ent_units = ttk.Entry(frm_units, width=4); self.ent_units.insert(0,"C")
        self.ent_units.grid(row=0,column=1,padx=(0,4))
        self.var_units = tk.StringVar(value="—")
        ttk.Label(frm_units, textvariable=self.var_units, font=("Segoe UI",10,"bold")).grid(row=0,column=2)
        row+=1
        self._add_btn(lf_init, "Beep", lambda: self._fur_run_driver("beep","Beep"), row); row+=1
        self._add_btn(lf_init, "Last Error", lambda: self._fur_run_driver("last_error","LastError"), row)

        # -- Setup buttons
        row=0
        frm_sp = ttk.Frame(lf_setup)
        frm_sp.grid(row=row,column=0,sticky="w", pady=4)
        ttk.Button(frm_sp, text="Set Set‑point", style=self.BTN,
                   command=self._fur_cmd_set_setpoint).grid(row=0,column=0,padx=(0,4))
        self.ent_sp = ttk.Entry(frm_sp, width=6); self.ent_sp.insert(0,"50.0")
        self.ent_sp.grid(row=0,column=1)
        row+=1
        frm_em = ttk.Frame(lf_setup)
        frm_em.grid(row=row,column=0,sticky="w", pady=4)
        ttk.Button(frm_em, text="Set Emissivity", style=self.BTN,
                   command=self._fur_cmd_set_emiss).grid(row=0,column=0,padx=(0,4))
        self.ent_em_fur = ttk.Entry(frm_em, width=5); self.ent_em_fur.insert(0,"0.97")
        self.ent_em_fur.grid(row=0,column=1)

        # -- Measurement buttons
        row=0
        meas_btns=[("Read Temp","read_temperature"),("Read Block","read_block_temp"),
                   ("Get Set‑point","get_setpoint"),("Heater Duty","heater_duty"),
                   ("Is Stable?","is_stable")]
        for lbl,meth in meas_btns:
            self._add_btn(lf_meas, lbl,
                           lambda m=meth,l=lbl: self._fur_run_driver(m,l), row)
            row+=1

        # Log
        log = scrolledtext.ScrolledText(page, state="disabled", height=10, font=("Consolas",9))
        log.pack(fill="both", expand=True, padx=6, pady=(8,6))
        self.log_fur = GuiLogger(log)

    # --- Furnace command helpers ------------------------------------
    def _fur_cmd_heater(self, on: bool):
        label="HeaterOn" if on else "HeaterOff"; method="heater_on" if on else "heater_off"
        self._fur_run_driver(method,label, gui_callback=lambda: self._set_led(self.cnv_htr, self.led_htr, on))

    def _fur_cmd_set_units(self):
        units=self.ent_units.get().strip().upper()
        if units not in ("C","F"):
            messagebox.showwarning("Units","Enter C or F"); return
        self._fur_run_driver("set_units",f"SetUnits {units}", value=units,
                              gui_callback=lambda:self.var_units.set(units))

    def _fur_cmd_set_setpoint(self):
        try: sp=float(self.ent_sp.get().strip())
        except ValueError:
            messagebox.showwarning("Set‑point","Enter numeric set‑point"); return
        self._fur_run_driver("set_setpoint",f"SetSetpoint {sp}", value=sp)

    def _fur_cmd_set_emiss(self):
        try: em=float(self.ent_em_fur.get().strip())
        except ValueError:
            messagebox.showwarning("Emissivity","Enter numeric emissivity 0.90‑1.00"); return
        self._fur_run_driver("set_emissivity",f"SetEmissivity {em}", value=em)

    def _fur_run_driver(
            self,
            method_name: str,
            label: str,
            *,
            value=None,
            gui_callback=None,
            result_callback=None,
            block: bool = False
        ):
        """Call a furnace method like camera: sync or async with logging."""
        if not self.fur:
            messagebox.showinfo("Not connected", "Connect furnace first.")
            return None

        def task():
            try:
                fn = getattr(self.fur, method_name)
                res = fn(value) if value is not None else fn()
                log_msg = f"[FUR] {label} → {res if res is not None else 'OK'}"
            except Exception as e:
                res, log_msg = e, f"[ERROR] {label}: {e}"

            self.after(0, lambda m=log_msg: self.log_fur.post(m))
            if gui_callback:
                self.after(0, gui_callback)
            if result_callback:
                self.after(0, lambda r=res: result_callback(r))
            return res

        if block:
            return task()
        else:
            threading.Thread(target=task, daemon=True).start()
            return None

    # ------------------------------------------------------------------
    #  Global mapping ‒ camera measurement → (driver method, CSV column)
    # ------------------------------------------------------------------
    

    # ------------------------------------------------------------------
    # TAB 4  - DATA COLLECTION  (inputs on row‑1, buttons on row‑2)
    # ------------------------------------------------------------------

    def _build_tab_data_colection(self):
        """
        Adds a *Data* tab with:
        • Row1 - file‑path, sample‑time, camera‑value dropdown
        • Row2 - Start / Stop buttons and recording LED
        • A scrolling log underneath
        """
        
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Data Collection")

        # ---------- Row1: file path, sample time, camera value ----------
        row1 = ttk.Frame(page, padding=(10, 6))
        row1.pack(fill="x")

        ttk.Label(row1, text="CSV path:").pack(side="left")
        self.ent_csv = ttk.Entry(row1, width=28)
        self.ent_csv.insert(0, "./DATA_COLLECTED.csv")
        self.ent_csv.pack(side="left", padx=(2, 12))

        ttk.Label(row1, text="Sample time [s]:").pack(side="left")
        self.ent_dt = ttk.Entry(row1, width=6)
        self.ent_dt.insert(0, "0.1")
        self.ent_dt.pack(side="left", padx=(2, 12))

        ttk.Label(row1, text="Camera value:").pack(side="left")
        self.cmb_meas = ttk.Combobox(
            row1, values=list(self.MEAS_MAP.keys()), state="readonly", width=10)
        self.cmb_meas.current(4)  # default = "Average"
        self.cmb_meas.pack(side="left")

        # ---------- Row2: buttons + LED ---------------------------------
        row2 = ttk.Frame(page, padding=(10, 0))
        row2.pack(fill="x")

        ttk.Button(row2, text="Start Capture", style=self.BTN, width=15,
                command=self._data_start_capture).pack(side="left", padx=4)
        ttk.Button(row2, text="Stop Capture",  style=self.BTN, width=15,
                command=self._data_stop_capture).pack(side="left", padx=4)

        ttk.Label(row2, text="Recording:").pack(side="left", padx=(12, 2))
        self.cnv_rec = tk.Canvas(row2, width=16, height=16, highlightthickness=0)
        self.led_rec = self.cnv_rec.create_oval(2, 2, 14, 14, fill="#ff3b30")
        self.cnv_rec.pack(side="left")

        # ---------- Log widget -------------------------------------------
        log = scrolledtext.ScrolledText(
            page, state="disabled", height=12, font=("Consolas", 9))
        log.pack(fill="both", expand=True, padx=6, pady=6)
        self.log_data = GuiLogger(log)

        # Background‑thread handle
        self._data_thread: threading.Thread | None = None
        self._data_stop_flag = threading.Event()

    # ------------------------------------------------------------------
    # DATA‑COLLECTION helpers
    # ------------------------------------------------------------------
    def _parse_cam_value(self, raw: str) -> float:
        """
        Strip the 3-letter tag and return only the numeric part as a float.
        E.g. 'LVC 20.9'   →  20.9
            'LOC1005'    →  1005.0
        """
        raw = raw.strip()
        # if it starts with three letters, just drop them:
        if len(raw) > 3 and raw[:3].isalpha():
            num_str = raw[3:].strip()
        else:
            # fallback: find the first number (int or decimal) anywhere
            m = re.search(r'[-+]?\d*\.?\d+|[-+]?\d+', raw)
            if not m:
                print(f"No numeric data found in reply: {raw!r}")
                num_str = 0
            else:
                num_str = m.group()

        try:
            return float(num_str)
        except ValueError as e:
            raise ValueError(f"Could not convert {num_str!r} to float") from e
        
    def _data_start_capture(self):
        """Begin CSV capture only if devices are connected."""
        if self._data_thread and self._data_thread.is_alive():
            messagebox.showinfo("Capture", "Already running.")
            return
        if not getattr(self, 'cam', None):
            messagebox.showwarning("Not connected", "Connect camera first.")
            return
        if not getattr(self, 'fur', None):
            messagebox.showwarning("Not connected", "Connect furnace first.")
            return

        csv_path = pathlib.Path(self.ent_csv.get().strip() or "./DATA_COLLECTED.csv")
        try:
            dt = float(self.ent_dt.get().strip())
            if dt <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Sample time", "Enter a positive number.")
            return

        sel = self.cmb_meas.get() or "Normal"
        self._meas_method, self._meas_label = self.MEAS_MAP.get(sel, self.MEAS_MAP["Normal"])

        csv_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._data_csv = open(csv_path, "w", newline="")
        except OSError as e:
            messagebox.showerror("File error", f"Cannot open file:\n{e}")
            return
        self._csv_writer = csv.writer(self._data_csv)
        self._csv_writer.writerow(["timestamp", self._meas_label, "BlockTemp", "FurnaceTemp"])

        self._data_stop_flag.clear()
        self._data_thread = threading.Thread(target=self._acquire_loop, args=(dt,), daemon=True)
        self._data_thread.start()

        self._set_led(self.cnv_rec, self.led_rec, True)
        self.log_data.post(f"[DATA] Capture started → {csv_path}  (dt={dt}s, {sel})")



    def _data_stop_capture(self):
        """Stop capture: signal worker, wait briefly, then close file when done."""
        if not (self._data_thread and self._data_thread.is_alive()):
            return

        # Signal the loop to exit
        self._data_stop_flag.set()

        # Immediate UI feedback
        self._set_led(self.cnv_rec, self.led_rec, False)
        self.log_data.post("[DATA] Stopping capture...")

        # Give the thread a short time to finish
        self._data_thread.join(timeout=1.5)

        if self._data_thread.is_alive():
            # Still alive: don't close file yet, warn user
            #self.log_data.post("[DATA] Warning: capture thread didn’t exit promptly. File remains open.")
            self.log_data.post("[DATA] Capture stopped. Thread force")
            self._data_csv.close()
        else:
            try:
                self._data_csv.close()
            except Exception:
                pass
            self.log_data.post("[DATA] Capture stopped.")

        # Worker thread cleanup will happen in its own loop exit code
    
    def _acquire_loop(self, dt: float):
        """Worker thread — polls devices and appends to CSV with full timestamp + ms."""
        from datetime import datetime
        while not self._data_stop_flag.is_set():
            now = datetime.now()
            ts_str = now.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

            raw = self._cam_run_driver(
                method_name=self._meas_method,
                label=self._meas_label,
                block=True
            )
            cam_val = self._parse_cam_value(raw)

            blk_tmp = self._fur_run_driver(
                method_name="read_block_temp",
                label="BlockTemp",
                block=True
            )
            fur_tmp = self._fur_run_driver(
                method_name="read_temperature",
                label="FurnaceTemp",
                block=True
            )

            self._csv_writer.writerow([ts_str, cam_val, blk_tmp, fur_tmp])
            self.log_data.post(
                f"[DATA] {ts_str} {self._meas_label}={cam_val}  BlockTemp={blk_tmp}  FurnaceTemp={fur_tmp}"
            )

            time.sleep(dt)

        # cleanup after loop exits
        try:
            self._data_csv.close()
        except Exception:
            pass
        # final UI log
        self.after(0, lambda: self.log_data.post("[DATA] Capture stopped."))



    # ------------------------------------------------------------------
    # Tab 5 DATA COLLECTION
    # ------------------------------------------------------------------


    def _build_tab_data_analysis(self):
        """
        Adds a *Data Analysis* tab with:
        • Row1: CSV path entry + Load button
        • Row2: Index range selectors + Apply + Clear + Show Mean toggle
        • Row3: Statistic buttons (Mean, Std Dev, Min/Max, Median, Corr)
        • Row4: Results display + Count label
        • Row5: Embedded matplotlib canvas
        """
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Data Analysis")

        # ---------- Row1: CSV path + Load + Count ------------------------
        row1 = ttk.Frame(page, padding=(10,6))
        row1.pack(fill="x")
        ttk.Label(row1, text="CSV path:").pack(side="left")
        self.ent_analysis_csv = ttk.Entry(row1, width=40)
        self.ent_analysis_csv.insert(0, "./DATA_COLLECTED.csv")
        self.ent_analysis_csv.pack(side="left", padx=(2,8))
        ttk.Button(row1, text="Load", style=self.BTN,command=self._load_analysis_data).pack(side="left")

        # Count label on right
        self.lbl_count_num = ttk.Label(row1, text="Number of all elements in dataset: 0")
        self.lbl_count_num.pack(side="right")

        # ---------- Row2: Index range + controls ------------------------
        row2 = ttk.Frame(page, padding=(10,6))
        row2.pack(fill="x")

        # --- index selectors + apply/clear as before ---
        ttk.Label(row2, text="Index from:").pack(side="left")
        self.ent_idx_start = ttk.Entry(row2, width=5)
        self.ent_idx_start.insert(0, "0")
        self.ent_idx_start.pack(side="left", padx=(2,8))
        ttk.Label(row2, text="to:").pack(side="left")
        self.ent_idx_end = ttk.Entry(row2, width=5)
        self.ent_idx_end.insert(0, "0")
        self.ent_idx_end.pack(side="left", padx=(2,8))
        ttk.Button(row2, text="Apply", style=self.BTN, width=8, command=self._apply_analysis_range).pack(side="left", padx=4)
        ttk.Button(row2, text="Clear",style=self.BTN, width=8, command=self._clear_analysis_selection).pack(side="left", padx=4)

        # --- new sub‐frame for the three toggles ---
        toggles = ttk.Frame(row2)
        toggles.pack(side="left", padx=(20,0))

        self.show_mean_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(toggles, text="Show Mean",
                        variable=self.show_mean_var,
                        command=self._update_plot).pack(side="left")

        self.show_min_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(toggles, text="Show Min",
                        variable=self.show_min_var,
                        command=self._update_plot).pack(side="left", padx=(8,0))

        self.show_max_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(toggles, text="Show Max",
                        variable=self.show_max_var,
                        command=self._update_plot).pack(side="left", padx=(8,0))


        # ---------- Row3: Statistic Buttons -------------------------
        row3 = ttk.Frame(page, padding=(10,6))
        row3.pack(fill="x")
        stats = [("Mean", "mean"), ("Std Dev", "std"),
                 ("Min/Max", "minmax"), ("Median", "median"),
                 ("Corr Matrix", "corr")]
        for label, key in stats:
            ttk.Button(row3, text=label,style=self.BTN, width=12,
                       command=lambda k=key: self._compute_analysis_stat(k)
            ).pack(side="left", padx=4)

        # ---------- Row4: Results + Count ---------------------------
        row4 = ttk.Frame(page, padding=(10,6))
        row4.pack(fill="both", expand=False)
        self.lbl_count = ttk.Label(row4, text="Number of selected\n elements: 0")
        self.lbl_count.pack(side="left", padx=(0,12))
        self.txt_analysis = scrolledtext.ScrolledText(
            row4, state="disabled", height=6, font=("Consolas",10)
        )
        self.txt_analysis.pack(fill="both", expand=True)

        # ---------- Row5: Plot area ----------------------------------
        frame_plot = ttk.Frame(page, padding=(10,6))
        frame_plot.pack(fill="both", expand=True)
        self.fig_analysis = Figure(figsize=(6,4), dpi=100)
        self.ax_analysis = self.fig_analysis.add_subplot(111)
        self.canvas_analysis = FigureCanvasTkAgg(self.fig_analysis, master=frame_plot)
        self.canvas_analysis.get_tk_widget().pack(fill="both", expand=True)

        # Internal storage
        self._analysis_df = None
        self._current_df = None  # for range selection
    
    def _compute_analysis_stat(self, stat_key: str):
        """Computes statistics on loaded data and displays in text box"""
        if self._analysis_df is None:
            print("No data loaded. Please load a CSV first.")
            return
        
        if self._current_df is None:
            self._current_df = self._analysis_df
        df = self._current_df
        cols = [self._meas_label, 'BlockTemp', 'FurnaceTemp']
        out = []

        if stat_key == 'minmax':
            for c in cols:
                out.append(f"{c}: min={df[c].min():.3f}, max={df[c].max():.3f}")
        elif stat_key == 'corr':
            corr = df[cols].corr()
            out.append("Correlation matrix:")
            out.extend(corr.to_string().splitlines())
        else:
            func = getattr(df[cols], stat_key)
            res = func()
            for c in cols:
                out.append(f"{c}: {res[c]:.3f}")

        self.txt_analysis.config(state='normal')
        self.txt_analysis.delete('1.0', tk.END)
        self.txt_analysis.insert(tk.END, "\n".join(out))
        self.txt_analysis.config(state='disabled')

    def _clear_analysis_selection(self):
        """Reset index entries, use full DataFrame, clear stats/text and replot."""
        self.ent_idx_start.delete(0, tk.END)
        self.ent_idx_end.delete(0, tk.END)
        self._current_df = self._analysis_df.copy()
        self.lbl_count.config(text=f"Number of selected\n elements: {len(self._analysis_df) if self._analysis_df is not None else 0}")
        self.txt_analysis.config(state='normal')
        self.ent_idx_start.insert(0,"0")
        if self._analysis_df is not None:
            self.ent_idx_start.delete(0, tk.END)
            self.ent_idx_start.insert(0,"0")
            self.ent_idx_end.delete(0, tk.END)
            self.ent_idx_end.insert(0,str(len(self._analysis_df)))
        

        
        self.txt_analysis.delete('1.0', tk.END)
        self.txt_analysis.config(state='disabled')
        self._update_plot()

    def _load_analysis_data(self):
        """Load CSV, build DataFrame, update count, clear selection and plot full."""
        path = self.ent_analysis_csv.get().strip()
        if not path:
            print("Please enter a CSV file path.")
            return
        try:
            with open(path, 'r', newline='') as f:
                reader = csv.reader(f)
                headers = next(reader)
                self._meas_label = headers[1]
                rows = list(reader)
        except Exception as e:
            print(f"Error reading file: {e}")
            return
        df = pd.DataFrame(rows, columns=headers)
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        for col in [self._meas_label, 'BlockTemp', 'FurnaceTemp']:
            df[col] = pd.to_numeric(df[col], errors='coerce')

        self._analysis_df = df
        self.lbl_count_num.config(text=f"Number of all elements in dataset: {len(self._analysis_df)}")
        self._clear_analysis_selection()

    def _apply_analysis_range(self):
        """Filter DataFrame by entered start/end indices, update count and plot."""
        if self._analysis_df is None:
            return
        try:
            start = int(self.ent_idx_start.get())
            end = int(self.ent_idx_end.get()) + 1
        except ValueError:
            return
        self._current_df = self._analysis_df.iloc[start:end]
        self.lbl_count.config(text=f"Number of selected\n elements: {len(self._current_df)}")
        self._update_plot()

    def _update_plot(self):
        """Redraw plot with optional mean line and min/max markers, add title,
           and pin the legend at the top right."""
        if self._current_df is None:
            return

        df = self._current_df
        self.ax_analysis.clear()

        # Plot the three series
        self.ax_analysis.plot(df['timestamp'], df[self._meas_label], label=self._meas_label)
        self.ax_analysis.plot(df['timestamp'], df['BlockTemp'],           label='BlockTemp')
        self.ax_analysis.plot(df['timestamp'], df['FurnaceTemp'],        label='FurnaceTemp')

        # Show mean as a dashed line
        if self.show_mean_var.get():
            m = df[self._meas_label].mean()
            self.ax_analysis.axhline(m, linestyle='--', label='Mean')

        # Show min marker as a red X
        if self.show_min_var.get():
            idx_min = df[self._meas_label].idxmin()
            t_min  = df.at[idx_min, 'timestamp']
            y_min  = df.at[idx_min, self._meas_label]
            self.ax_analysis.plot(
                t_min, y_min,
                marker='x', linestyle='',
                markersize=10, markeredgewidth=2,
                color='red', label='Minimum value'
            )

        # Show max marker as a red O
        if self.show_max_var.get():
            idx_max = df[self._meas_label].idxmax()
            t_max  = df.at[idx_max, 'timestamp']
            y_max  = df.at[idx_max, self._meas_label]
            self.ax_analysis.plot(
                t_max, y_max,
                marker='o', linestyle='',
                markersize=8, markeredgewidth=2,
                color='red', label='Maximum value'
            )

        # Title
        self.ax_analysis.set_title("Displayed data",
                                   fontsize=14,
                                   fontweight='bold',
                                   pad=15)   # pad moves title away from top edge

        # Axis labels
        self.ax_analysis.set_xlabel('Time [H:M:S]',
                                    fontsize=12,
                                    fontweight='bold',
                                    labelpad=10)  # labelpad moves xlabel down
        self.ax_analysis.set_ylabel('Value',
                                    fontsize=12,
                                    fontweight='bold',
                                    labelpad=10)  # y-label pad

        # Format X-axis timestamps
        self.ax_analysis.xaxis.set_major_formatter(DateFormatter('%H:%M:%S'))
        self.fig_analysis.autofmt_xdate()

        # Make room on right for legend and room at top for title
        self.fig_analysis.subplots_adjust(right=0.75, top=0.85)

        # Legend outside, top-right aligned with top of plot
        self.ax_analysis.legend(
            loc='upper left',
            bbox_to_anchor=(1.02, 1.0),
            borderaxespad=0
        )

        # Redraw canvas
        self.canvas_analysis.draw()


    # -----------------------------------------------------------------
    # Misc helpers
    # -----------------------------------------------------------------
    def _add_btn(self, parent, text, cmd, row):
        ttk.Button(parent, text=text, style=self.BTN, width=15, command=cmd)\
            .grid(row=row, column=0, sticky="w", pady=4, padx=(0,4))

    def _on_close(self):
        for t in self.threads:
            t.join(timeout=0.1)
        if self.cam: self.cam.close()
        if self.fur: self.fur.close()
        self.destroy()


    # ------------------------------------------------------------------
    # Tab 6: LAST-N DATA ANALYSIS (with disabling of too-big buttons)
    # ------------------------------------------------------------------

    def _build_tab_lastn_data_analysis(self):
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Last-N Analysis")

        # Row1: CSV path + Load + total row count
        row1 = ttk.Frame(page, padding=(10,6)); row1.pack(fill="x")
        ttk.Label(row1, text="CSV path:").pack(side="left")
        self.ent_lastn_csv = ttk.Entry(row1, width=40)
        self.ent_lastn_csv.insert(0, "./DATA_COLLECTED.csv")
        self.ent_lastn_csv.pack(side="left", padx=(2,8))
        ttk.Button(row1, text="Load",style=self.BTN, command=self._load_lastn_data).pack(side="left")
        self.lbl_lastn_total = ttk.Label(row1, text="Total measurements: 0")
        self.lbl_lastn_total.pack(side="right")

        # Row2: All Last-N buttons + Clear
        row2 = ttk.Frame(page, padding=(10,6)); row2.pack(fill="x")

        # keep handles here:
        self.lastn_buttons = {}

        for n in (5, 10, 20, 50):
            btn = ttk.Button(
                row2, text=f"Last {n}",style=self.BTN, width=8,
                command=lambda n=n: self._apply_last_n(n)
            )
            btn.pack(side="left", padx=4)
            self.lastn_buttons[n] = btn


                # Row2: All Last-N buttons + Clear
        row25 = ttk.Frame(page, padding=(10,6)); row25.pack(fill="x")

        # keep handles here:
        self.lastn_buttons = {}

        for n in (100, 200, 500, 1000):
            btn = ttk.Button(
                row25, text=f"Last {n}",style=self.BTN, width=8,
                command=lambda n=n: self._apply_last_n(n)
            )
            btn.pack(side="left", padx=4)
            self.lastn_buttons[n] = btn


        ttk.Button(
            row25, text="Select all",style=self.BTN, width=8,
            command=self._clear_lastn_selection
        ).pack(side="left", padx=(20,0))

        # Row3: Show Mean/Min/Max toggles
        row3 = ttk.Frame(page, padding=(10,6)); row3.pack(fill="x")
        self.show_mean_var_lastn = tk.BooleanVar(value=False)
        self.show_min_var_lastn  = tk.BooleanVar(value=False)
        self.show_max_var_lastn  = tk.BooleanVar(value=False)
        ttk.Checkbutton(row3, text="Show Mean",
                        variable=self.show_mean_var_lastn,
                        command=self._update_lastn_plot).pack(side="left")
        ttk.Checkbutton(row3, text="Show Min",
                        variable=self.show_min_var_lastn,
                        command=self._update_lastn_plot).pack(side="left", padx=(8,0))
        ttk.Checkbutton(row3, text="Show Max",
                        variable=self.show_max_var_lastn,
                        command=self._update_lastn_plot).pack(side="left", padx=(8,0))

        # Row4: Statistic Buttons (same as Tab 5)
        row4 = ttk.Frame(page, padding=(10,6)); row4.pack(fill="x")
        stats = [("Mean","mean"),("Std Dev","std"),
                 ("Min/Max","minmax"),("Median","median"),
                 ("Corr Matrix","corr")]
        for label,key in stats:
            ttk.Button(
                row4, text=label,style=self.BTN, width=12,
                command=lambda k=key: self._compute_lastn_stat(k)
            ).pack(side="left", padx=4)

        # Row5: Results display + selected count
        row5 = ttk.Frame(page, padding=(10,6)); row5.pack(fill="both", expand=False)
        self.lbl_lastn_selected = ttk.Label(row5, text="Samples selected: 0")
        self.lbl_lastn_selected.pack(side="left", padx=(0,12))
        self.txt_lastn = scrolledtext.ScrolledText(
            row5, state="disabled", height=6, font=("Consolas",10)
        )
        self.txt_lastn.pack(fill="both", expand=True)

        # Row6: Plot area (identical to Tab 5, but on its own figure)
        frame_plot = ttk.Frame(page, padding=(10,6)); frame_plot.pack(fill="both", expand=True)
        self.fig_lastn = Figure(figsize=(6,4), dpi=100)
        self.ax_lastn  = self.fig_lastn.add_subplot(111)
        self.canvas_lastn = FigureCanvasTkAgg(self.fig_lastn, master=frame_plot)
        self.canvas_lastn.get_tk_widget().pack(fill="both", expand=True)

        # internal storage
        self._lastn_df = None
        self.last_stat_key = None


    def _load_lastn_data(self):
        """Load CSV via existing loader, then update total & button states."""
        self.last_stat_key = None
        self._load_analysis_data()   # fills self._analysis_df
        if self._analysis_df is None:
            return
        total = len(self._analysis_df)
        self.lbl_lastn_total.config(text=f"Total measurements: {total}")
        # enable/disable Last-N buttons
        self._update_lastn_buttons()
        # initialize selection = full
        self._clear_lastn_selection()
        self._update_lastn_plot()
        if self.last_stat_key is not None:
            self._compute_lastn_stat(self.last_stat_key)


    def _update_lastn_buttons(self):
        """Enable only those Last-N buttons where N <= Total measurements."""
        if self._analysis_df is None:
            return
        total = len(self._analysis_df)
        for n, btn in self.lastn_buttons.items():
            if total >= n:
                btn.config(state='normal')
            else:
                btn.config(state='disabled')
        self._update_lastn_plot()
        if self.last_stat_key is not None:
            self._compute_lastn_stat(self.last_stat_key)
        


    def _apply_last_n(self, n: int):
        """Select the last n rows (n guaranteed <= total after disabling)."""
        if self._analysis_df is None:
            return
        self._lastn_df = self._analysis_df.tail(n)
        self.lbl_lastn_selected.config(text=f"Samples selected: {len(self._lastn_df)}")
        self._update_lastn_plot()
        if self.last_stat_key is not None:
            self._compute_lastn_stat(self.last_stat_key)
        


    def _clear_lastn_selection(self):
        """Reset to full dataset, clear stats/text, and replot."""
        if self._analysis_df is None:
            return
        self._lastn_df = self._analysis_df.copy()
        self.lbl_lastn_selected.config(text=f"Samples selected: {len(self._lastn_df)}")
        self.txt_lastn.config(state='normal')
        self.txt_lastn.delete('1.0', tk.END)
        self.txt_lastn.config(state='disabled')
        self._update_lastn_plot()
        if self.last_stat_key is not None:
            self._compute_lastn_stat(self.last_stat_key)
        



    def _compute_lastn_stat(self, stat_key: str):
        """Compute stats on last-N selection and display in its text box."""
        self.last_stat_key = stat_key
        print(self.last_stat_key)

        if self._lastn_df is None:
            return
        df = self._lastn_df
        cols = [self._meas_label, 'BlockTemp', 'FurnaceTemp']
        out = []
        if self.last_stat_key == 'minmax':
            for c in cols:
                out.append(f"{c}: min={df[c].min():.3f}, max={df[c].max():.3f}")
        elif self.last_stat_key == 'corr':
            corr = df[cols].corr()
            out.append("Correlation matrix:")
            out.extend(corr.to_string().splitlines())
        else:
            func = getattr(df[cols], self.last_stat_key)
            res = func()
            for c in cols:
                out.append(f"{c}: {res[c]:.3f}")

        self.txt_lastn.config(state='normal')
        self.txt_lastn.delete('1.0', tk.END)
        self.txt_lastn.insert(tk.END, "\n".join(out))
        self.txt_lastn.config(state='disabled')


    def _update_lastn_plot(self):
        """Redraw Tab 6 plot with optional mean/min/max markers."""
        if self._lastn_df is None:
            return
        df = self._lastn_df
        ax = self.ax_lastn
        ax.clear()

        # plot data series
        ax.plot(df['timestamp'], df[self._meas_label], label=self._meas_label)
        ax.plot(df['timestamp'], df['BlockTemp'],           label='BlockTemp')
        ax.plot(df['timestamp'], df['FurnaceTemp'],        label='FurnaceTemp')

        # mean line
        if self.show_mean_var_lastn.get():
            m = df[self._meas_label].mean()
            ax.axhline(m, linestyle='--', label='Mean')

        # min marker
        if self.show_min_var_lastn.get():
            idx = df[self._meas_label].idxmin()
            t, y = df.at[idx, 'timestamp'], df.at[idx, self._meas_label]
            ax.plot(t, y, marker='x', linestyle='',
                    markersize=10, markeredgewidth=2,
                    color='red', label='Min')

        # max marker
        if self.show_max_var_lastn.get():
            idx = df[self._meas_label].idxmax()
            t, y = df.at[idx, 'timestamp'], df.at[idx, self._meas_label]
            ax.plot(t, y, marker='o', linestyle='',
                    markersize=8, markeredgewidth=2,
                    color='red', label='Max')

        # title & axes
        ax.set_title("Displayed data", fontsize=14, fontweight='bold', pad=15)
        ax.set_xlabel('Time [H:M:S]', fontsize=12, fontweight='bold', labelpad=10)
        ax.set_ylabel('Value', fontsize=12, fontweight='bold', labelpad=10)
        ax.xaxis.set_major_formatter(DateFormatter('%H:%M:%S'))
        self.fig_lastn.autofmt_xdate()

        # room for legend
        self.fig_lastn.subplots_adjust(right=0.75, top=0.85)
        ax.legend(loc='upper left', bbox_to_anchor=(1.02, 1.0), borderaxespad=0)

        self.canvas_lastn.draw()

        # ------------------------------------------------------------------
    # Tab 7: LAST-TIME DATA ANALYSIS (with disabling of too-big buttons)
    # ------------------------------------------------------------------

    def _build_tab_lastt_data_analysis(self):
        page = ttk.Frame(self.nb)
        self.nb.add(page, text="Last-Time Analysis")

        # Row1: CSV path + Load + total duration
        row1 = ttk.Frame(page, padding=(10,6)); row1.pack(fill="x")
        ttk.Label(row1, text="CSV path:").pack(side="left")
        self.ent_lastt_csv = ttk.Entry(row1, width=40)
        self.ent_lastt_csv.insert(0, "./DATA_COLLECTED.csv")
        self.ent_lastt_csv.pack(side="left", padx=(2,8))
        ttk.Button(
            row1, text="Load", style=self.BTN, 
            command=self._load_lastt_data
        ).pack(side="left")
        self.lbl_lastt_total = ttk.Label(row1, text="Total duration: 0 s")
        self.lbl_lastt_total.pack(side="right")

        # Row2: time-window buttons + Clear
        row2 = ttk.Frame(page, padding=(10,6)); row2.pack(fill="x")
        self.lastt_buttons = {}
        # define windows in seconds
        windows = [5, 10, 30, 60, 120, 300, 600]
        for sec in windows:
            label = f"Last {sec}s" if sec < 60 else f"Last {sec//60} m"
            btn = ttk.Button(
                row2, text=label, style=self.BTN, width=10,
                command=lambda sec=sec: self._apply_last_t(sec)
            )
            btn.pack(side="left", padx=4)
            self.lastt_buttons[sec] = btn

        ttk.Button(
            row2, text="Select all", style=self.BTN, width=10,
            command=self._clear_lastt_selection
        ).pack(side="left", padx=(20,0))

        # Row3: Show Mean/Min/Max toggles
        row3 = ttk.Frame(page, padding=(10,6)); row3.pack(fill="x")
        self.show_mean_var_lastt = tk.BooleanVar(value=False)
        self.show_min_var_lastt  = tk.BooleanVar(value=False)
        self.show_max_var_lastt  = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            row3, text="Show Mean",
            variable=self.show_mean_var_lastt,
            command=self._update_lastt_plot
        ).pack(side="left")
        ttk.Checkbutton(
            row3, text="Show Min",
            variable=self.show_min_var_lastt,
            command=self._update_lastt_plot
        ).pack(side="left", padx=(8,0))
        ttk.Checkbutton(
            row3, text="Show Max",
            variable=self.show_max_var_lastt,
            command=self._update_lastt_plot
        ).pack(side="left", padx=(8,0))

        # Row4: statistic buttons
        row4 = ttk.Frame(page, padding=(10,6)); row4.pack(fill="x")
        stats = [("Mean","mean"),("Std Dev","std"),
                ("Min/Max","minmax"),("Median","median"),
                ("Corr Matrix","corr")]
        for label,key in stats:
            ttk.Button(
                row4, text=label, style=self.BTN, width=12,
                command=lambda k=key: self._compute_lastt_stat(k)
            ).pack(side="left", padx=4)

        # Row5: results + selected count
        row5 = ttk.Frame(page, padding=(10,6)); row5.pack(fill="both", expand=False)
        self.lbl_lastt_selected = ttk.Label(row5, text="Samples selected: 0")
        self.lbl_lastt_selected.pack(side="left", padx=(0,12))
        self.txt_lastt = scrolledtext.ScrolledText(
            row5, state="disabled", height=6, font=("Consolas",10)
        )
        self.txt_lastt.pack(fill="both", expand=True)

        # Row6: plot area
        frame_plot = ttk.Frame(page, padding=(10,6)); frame_plot.pack(fill="both", expand=True)
        self.fig_lastt = Figure(figsize=(6,4), dpi=100)
        self.ax_lastt  = self.fig_lastt.add_subplot(111)
        self.canvas_lastt = FigureCanvasTkAgg(self.fig_lastt, master=frame_plot)
        self.canvas_lastt.get_tk_widget().pack(fill="both", expand=True)

        # internal storage
        self._lastt_df      = None
        self.lastt_stat_key = None


    def _load_lastt_data(self):
        """Load CSV via existing loader, update duration & button states."""
        self.lastt_stat_key = None
        self._load_analysis_data()   # fills self._analysis_df
        if self._analysis_df is None:
            return
        df = self._analysis_df
        # compute total duration (in seconds)
        total_secs = (df['timestamp'].iloc[-1] - df['timestamp'].iloc[0]).total_seconds()
        self.lbl_lastt_total.config(text=f"Total duration: {int(total_secs)} s")
        self._update_lastt_buttons()
        self._clear_lastt_selection()
        self._update_lastt_plot()
        if self.lastt_stat_key:
            self._compute_lastt_stat(self.lastt_stat_key)


    def _update_lastt_buttons(self):
        """Enable only those time-window buttons where window ≤ total duration."""
        if self._analysis_df is None:
            return
        df = self._analysis_df
        total_secs = (df['timestamp'].iloc[-1] - df['timestamp'].iloc[0]).total_seconds()
        for sec, btn in self.lastt_buttons.items():
            btn.config(state='normal' if total_secs >= sec else 'disabled')
        self._update_lastt_plot()
        if self.lastt_stat_key:
            self._compute_lastt_stat(self.lastt_stat_key)


    def _apply_last_t(self, sec: int):
        """Select the last sec seconds worth of data."""
        if self._analysis_df is None:
            return
        df = self._analysis_df
        cutoff = df['timestamp'].max() - timedelta(seconds=sec)
        self._lastt_df = df[df['timestamp'] >= cutoff]
        self.lbl_lastt_selected.config(
            text=f"Samples selected: {len(self._lastt_df)}"
        )
        self._update_lastt_plot()
        if self.lastt_stat_key:
            self._compute_lastt_stat(self.lastt_stat_key)


    def _clear_lastt_selection(self):
        """Reset to full dataset, clear stats/text, and replot."""
        if self._analysis_df is None:
            return
        self._lastt_df = self._analysis_df.copy()
        self.lbl_lastt_selected.config(
            text=f"Samples selected: {len(self._lastt_df)}"
        )
        self.txt_lastt.config(state='normal')
        self.txt_lastt.delete('1.0', tk.END)
        self.txt_lastt.config(state='disabled')
        self._update_lastt_plot()
        if self.lastt_stat_key:
            self._compute_lastt_stat(self.lastt_stat_key)

    def _compute_lastt_stat(self, stat_key: str):
        """Compute stats on last-T selection and display in its text box."""
        self.lastt_stat_key = stat_key
        if self._lastt_df is None:
            return

        df = self._lastt_df
        cols = [self._meas_label, 'BlockTemp', 'FurnaceTemp']
        out = []

        if stat_key == 'minmax':
            for c in cols:
                out.append(f"{c}: min={df[c].min():.3f}, max={df[c].max():.3f}")
        elif stat_key == 'corr':
            corr = df[cols].corr()
            out.append("Correlation matrix:")
            out.extend(corr.to_string().splitlines())
        else:
            func = getattr(df[cols], stat_key)
            res = func()
            for c in cols:
                out.append(f"{c}: {res[c]:.3f}")

        # dump into your Last-T text box
        self.txt_lastt.config(state='normal')
        self.txt_lastt.delete('1.0', tk.END)
        self.txt_lastt.insert(tk.END, "\n".join(out))
        self.txt_lastt.config(state='disabled')


    def _update_lastt_plot(self):
        """Redraw Tab 7 plot with optional mean/min/max markers."""
        if self._lastt_df is None:
            return

        df = self._lastt_df
        ax = self.ax_lastt
        ax.clear()

        # your three series
        ax.plot(df['timestamp'], df[self._meas_label], label=self._meas_label)
        ax.plot(df['timestamp'], df['BlockTemp'],    label='BlockTemp')
        ax.plot(df['timestamp'], df['FurnaceTemp'],  label='FurnaceTemp')

        # optional mean line
        if self.show_mean_var_lastt.get():
            m = df[self._meas_label].mean()
            ax.axhline(m, linestyle='--', label='Mean')

        # optional min marker
        if self.show_min_var_lastt.get():
            idx = df[self._meas_label].idxmin()
            t, y = df.at[idx, 'timestamp'], df.at[idx, self._meas_label]
            ax.plot(t, y, marker='x', linestyle='', markersize=10, markeredgewidth=2, color='red', label='Min')

        # optional max marker
        if self.show_max_var_lastt.get():
            idx = df[self._meas_label].idxmax()
            t, y = df.at[idx, 'timestamp'], df.at[idx, self._meas_label]
            ax.plot(t, y, marker='o', linestyle='', markersize=8, markeredgewidth=2, color='red', label='Max')

        # title/axes formatting
        ax.set_title("Displayed data", fontsize=14, fontweight='bold', pad=15)
        ax.set_xlabel('Time [H:M:S]', fontsize=12, fontweight='bold', labelpad=10)
        ax.set_ylabel('Value',      fontsize=12, fontweight='bold', labelpad=10)
        ax.xaxis.set_major_formatter(DateFormatter('%H:%M:%S'))
        self.fig_lastt.autofmt_xdate()

        # legend to the side
        self.fig_lastt.subplots_adjust(right=0.75, top=0.85)
        ax.legend(loc='upper left', bbox_to_anchor=(1.02, 1.0), borderaxespad=0)

        self.canvas_lastt.draw()



# ---------------------------------------------------------------------
if __name__ == "__main__":
    App().mainloop()
