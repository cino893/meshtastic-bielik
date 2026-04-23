"""
🦅 Bielik Meshtastic LoRa Bridge — GUI Dashboard

Combines LLM server management, Meshtastic bridge, live stats,
message history and log viewer in one window.

Run:  python -m src.gui   (or  python -m src)
"""
from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import timedelta
from logging.handlers import RotatingFileHandler
from tkinter import ttk

import requests

from . import config
from .bridge import Bridge, MESSAGE_HISTORY, STATS
from .llm_client import LLMClient
from . import vdisplay

try:
    import serial.tools.list_ports

    def _list_com_ports() -> list[str]:
        ports = sorted(p.device for p in serial.tools.list_ports.comports())
        return ports or [config.SERIAL_PORT]
except ImportError:

    def _list_com_ports() -> list[str]:
        return [config.SERIAL_PORT]


# ───────────────── Theme (Catppuccin Mocha) ─────────────────
C = dict(
    bg="#1e1e2e",
    surface="#2d2d3f",
    surface2="#363649",
    text="#cdd6f4",
    subtext="#a6adc8",
    muted="#6c7086",
    green="#a6e3a1",
    yellow="#f9e2af",
    red="#f38ba8",
    blue="#89b4fa",
    peach="#fab387",
    lavender="#b4befe",
)
FONT = ("Segoe UI", 11)
FONT_B = ("Segoe UI", 11, "bold")
FONT_L = ("Segoe UI", 16, "bold")
FONT_M = ("Consolas", 10)


# ───────────────── Log → Queue handler ─────────────────
class _QueueHandler(logging.Handler):
    """Routes log records to a queue for GUI consumption."""

    def __init__(self, q: queue.Queue):
        super().__init__()
        self.q = q

    def emit(self, record):
        try:
            self.q.put_nowait((record.levelno, self.format(record)))
        except Exception:
            pass


# ───────────────── Main GUI ─────────────────
_PID_FILE = config.ROOT / ".bielik_gui.pid"


class BielikGUI:
    REFRESH_MS = 400
    HEALTH_INTERVAL_S = 3.0

    @staticmethod
    def _kill_stale_processes():
        """Kill previous GUI + llama-server if still running from a crashed session."""
        # Kill previous GUI process (pythonw) from PID file
        if _PID_FILE.exists():
            try:
                old_pid = int(_PID_FILE.read_text().strip())
                if old_pid != os.getpid():
                    import psutil
                    try:
                        proc = psutil.Process(old_pid)
                        if "python" in proc.name().lower():
                            # Kill entire process tree (GUI + bridge threads)
                            for child in proc.children(recursive=True):
                                child.kill()
                            proc.kill()
                            proc.wait(timeout=5)
                            logging.getLogger("gui").info(
                                "Killed stale GUI process PID %d", old_pid
                            )
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
            except (ValueError, OSError):
                pass
            try:
                _PID_FILE.unlink(missing_ok=True)
            except Exception:
                pass

        # Kill orphaned llama-server processes
        try:
            import psutil
            for proc in psutil.process_iter(["pid", "name", "cmdline"]):
                try:
                    if proc.info["name"] and "llama-server" in proc.info["name"].lower():
                        proc.kill()
                        proc.wait(timeout=5)
                        logging.getLogger("gui").info(
                            "Killed orphaned llama-server PID %d", proc.pid
                        )
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        except ImportError:
            pass

    def __init__(self):
        self._kill_stale_processes()

        self.root = tk.Tk()
        self.root.title("\U0001F985  Bielik Meshtastic LoRa Bridge")
        self.root.geometry("1020x720")
        self.root.minsize(820, 560)
        self.root.configure(bg=C["bg"])
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Save our PID so next launch can clean us up
        try:
            _PID_FILE.write_text(str(os.getpid()))
        except Exception:
            pass

        # ── State ──
        self.llm_process: subprocess.Popen | None = None
        self.bridge: Bridge | None = None
        self.bridge_thread: threading.Thread | None = None
        self.bridge_connecting = False
        self.bridge_error: str | None = None
        self.start_time: float | None = None
        self._closing = False
        self._llm_healthy = False
        self._last_health_ts = 0.0
        self._msg_count_shown = 0
        self._vulkan_crashes = 0
        self._llm_backend = "vulkan"  # "vulkan" or "cpu"

        self.log_queue: queue.Queue = queue.Queue()

        self._setup_logging()
        self._build_ui()

        self.log = logging.getLogger("gui")
        self.log.info("GUI started")

        self._tick()

    # ────────── Logging ──────────
    def _setup_logging(self):
        config.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        root_log = logging.getLogger()
        root_log.setLevel(config.LOG_LEVEL)
        fmt = logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"
        )

        fh = RotatingFileHandler(
            config.LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        root_log.addHandler(fh)

        qh = _QueueHandler(self.log_queue)
        qh.setFormatter(fmt)
        root_log.addHandler(qh)

        for lib in (
            "urllib3",
            "meshtastic.mesh_interface",
            "meshtastic.stream_interface",
            "meshtastic.serial_interface",
            "meshtastic",
        ):
            logging.getLogger(lib).setLevel(
                logging.WARNING if lib == "urllib3" else logging.INFO
            )

    # ────────── UI construction ──────────
    def _build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            fieldbackground=C["surface2"],
            background=C["surface2"],
            foreground=C["text"],
            arrowcolor=C["text"],
            selectbackground=C["blue"],
            selectforeground="#1e1e2e",
            padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", C["surface2"])],
            foreground=[("readonly", C["text"])],
            selectbackground=[("readonly", C["blue"])],
            selectforeground=[("readonly", "#1e1e2e")],
        )
        # Dropdown list styling
        self.root.option_add("*TCombobox*Listbox.background", C["surface2"])
        self.root.option_add("*TCombobox*Listbox.foreground", C["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", C["blue"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#1e1e2e")
        self.root.option_add("*TCombobox*Listbox.font", FONT)

        # Header
        hdr = tk.Frame(self.root, bg=C["surface"], padx=12, pady=8)
        hdr.pack(fill="x")
        tk.Label(
            hdr,
            text="\U0001F985  Bielik Meshtastic LoRa Bridge",
            font=FONT_L,
            fg=C["text"],
            bg=C["surface"],
        ).pack(side="left")

        led_f = tk.Frame(hdr, bg=C["surface"])
        led_f.pack(side="right")
        self.led_llm = self._led(led_f, "LLM")
        self.led_mesh = self._led(led_f, "Mesh")
        self.led_bridge = self._led(led_f, "Bridge")

        # Body — horizontal PanedWindow: sidebar | content
        body = tk.PanedWindow(
            self.root,
            orient="horizontal",
            bg=C["bg"],
            sashwidth=4,
            sashrelief="flat",
        )
        body.pack(fill="both", expand=True, padx=4, pady=4)

        sidebar = self._build_sidebar(body)
        content = self._build_content(body)
        body.add(sidebar, width=265, minsize=230)
        body.add(content, minsize=400)

    # -- helpers --
    def _led(self, parent, label):
        f = tk.Frame(parent, bg=C["surface"])
        f.pack(side="left", padx=8)
        dot = tk.Label(
            f, text="\u25CF", font=("Segoe UI", 13), fg=C["muted"], bg=C["surface"]
        )
        dot.pack(side="left")
        tk.Label(
            f, text=label, font=FONT, fg=C["subtext"], bg=C["surface"]
        ).pack(side="left", padx=(3, 0))
        return dot

    def _set_led(self, led, color: str):
        led.configure(fg=C.get(color, C["muted"]))

    # -- sidebar --
    def _build_sidebar(self, parent):
        side = tk.Frame(parent, bg=C["bg"])

        # ── Stats ──
        sf = tk.LabelFrame(
            side,
            text=" Statystyki ",
            font=FONT_B,
            fg=C["lavender"],
            bg=C["surface"],
            padx=8,
            pady=6,
        )
        sf.pack(fill="x", padx=4, pady=(0, 6))

        self.stat_labels: dict[str, tk.Label] = {}
        for key, label in [
            ("received_total", "\U0001F4E8 Odebrano"),
            ("dm_total", "\U0001F4AC DM"),
            ("mention_total", "\U0001F4E2 @Bielik"),
            ("replies_sent", "\u2709 Wys\u0142ano"),
            ("llm_errors", "\u26A0 B\u0142\u0119dy LLM"),
            ("avg_tps", "\U0001F4CA \u015Ar. t/s"),
            ("queue", "\U0001F4CB Kolejka"),
            ("uptime", "\u23F1 Uptime"),
        ]:
            row = tk.Frame(sf, bg=C["surface"])
            row.pack(fill="x", pady=1)
            tk.Label(
                row,
                text=label,
                font=FONT,
                fg=C["subtext"],
                bg=C["surface"],
                anchor="w",
            ).pack(side="left")
            v = tk.Label(
                row,
                text="\u2014",
                font=FONT_B,
                fg=C["text"],
                bg=C["surface"],
                anchor="e",
            )
            v.pack(side="right")
            self.stat_labels[key] = v

        # ── Controls ──
        cf = tk.LabelFrame(
            side,
            text=" Sterowanie ",
            font=FONT_B,
            fg=C["lavender"],
            bg=C["surface"],
            padx=8,
            pady=6,
        )
        cf.pack(fill="x", padx=4, pady=(0, 6))

        bc = dict(font=FONT, width=22, pady=3, relief="flat", cursor="hand2")
        self.btn_start = tk.Button(
            cf,
            text="\u25B6  Start All",
            bg=C["green"],
            fg="#1e1e2e",
            command=self._start_all,
            **bc,
        )
        self.btn_start.pack(pady=2)
        self.btn_stop = tk.Button(
            cf,
            text="\u23F9  Stop All",
            bg=C["red"],
            fg="#1e1e2e",
            command=self._stop_all,
            **bc,
        )
        self.btn_stop.pack(pady=2)
        self.btn_restart = tk.Button(
            cf,
            text="\U0001F504  Restart Bridge",
            bg=C["yellow"],
            fg="#1e1e2e",
            command=self._restart_bridge,
            **bc,
        )
        self.btn_restart.pack(pady=2)

        tk.Frame(cf, bg=C["muted"], height=1).pack(fill="x", pady=6)

        self.btn_llm_start = tk.Button(
            cf,
            text="\u25B6  LLM Start",
            bg=C["blue"],
            fg="#1e1e2e",
            command=self._start_llm,
            **bc,
        )
        self.btn_llm_start.pack(pady=2)
        self.btn_llm_stop = tk.Button(
            cf,
            text="\u23F9  LLM Stop",
            bg=C["peach"],
            fg="#1e1e2e",
            command=self._stop_llm,
            **bc,
        )
        self.btn_llm_stop.pack(pady=2)

        # ── Settings ──
        sf2 = tk.LabelFrame(
            side,
            text=" Ustawienia ",
            font=FONT_B,
            fg=C["lavender"],
            bg=C["surface"],
            padx=8,
            pady=6,
        )
        sf2.pack(fill="x", padx=4, pady=(0, 6))

        row = tk.Frame(sf2, bg=C["surface"])
        row.pack(fill="x", pady=2)
        tk.Label(
            row, text="Port COM:", font=FONT, fg=C["subtext"], bg=C["surface"]
        ).pack(side="left")
        self.com_var = tk.StringVar(value=config.SERIAL_PORT)
        ports = _list_com_ports()
        if config.SERIAL_PORT not in ports:
            ports.append(config.SERIAL_PORT)
        ttk.Combobox(
            row, textvariable=self.com_var, values=ports, width=10,
            state="readonly", font=FONT,
        ).pack(side="right")

        row2 = tk.Frame(sf2, bg=C["surface"])
        row2.pack(fill="x", pady=2)
        tk.Label(
            row2, text="LLM URL:", font=FONT, fg=C["subtext"], bg=C["surface"]
        ).pack(side="left")
        tk.Label(
            row2,
            text=config.LLAMA_SERVER_URL,
            font=FONT,
            fg=C["muted"],
            bg=C["surface"],
        ).pack(side="right")

        return side

    # -- content (messages + log) --
    def _build_content(self, parent):
        content = tk.PanedWindow(
            parent, orient="vertical", bg=C["bg"], sashwidth=4, sashrelief="flat"
        )

        # Messages
        mf = tk.LabelFrame(
            content,
            text=" Wiadomo\u015Bci ",
            font=FONT_B,
            fg=C["lavender"],
            bg=C["surface"],
        )
        self.msg_text = tk.Text(
            mf,
            bg=C["bg"],
            fg=C["text"],
            font=FONT_M,
            wrap="word",
            state="disabled",
            borderwidth=0,
            padx=6,
            pady=4,
            insertbackground=C["text"],
        )
        sb1 = tk.Scrollbar(mf, command=self.msg_text.yview)
        self.msg_text.configure(yscrollcommand=sb1.set)
        sb1.pack(side="right", fill="y")
        self.msg_text.pack(fill="both", expand=True)
        for tag, fg in [
            ("ts", C["muted"]),
            ("dm", C["blue"]),
            ("mention", C["peach"]),
            ("node", C["lavender"]),
            ("incoming", C["text"]),
            ("reply", C["green"]),
            ("stats", C["muted"]),
        ]:
            self.msg_text.tag_configure(tag, foreground=fg)

        # Log
        lf = tk.LabelFrame(
            content, text=" Log ", font=FONT_B, fg=C["lavender"], bg=C["surface"]
        )
        bar = tk.Frame(lf, bg=C["surface"])
        bar.pack(fill="x")
        tk.Button(
            bar,
            text="Wyczy\u015B\u0107",
            font=("Segoe UI", 8),
            bg=C["surface2"],
            fg=C["subtext"],
            relief="flat",
            command=self._clear_log,
            cursor="hand2",
        ).pack(side="right", padx=4)

        self.log_text = tk.Text(
            lf,
            bg=C["bg"],
            fg=C["text"],
            font=FONT_M,
            wrap="word",
            state="disabled",
            borderwidth=0,
            padx=6,
            pady=4,
            insertbackground=C["text"],
        )
        sb2 = tk.Scrollbar(lf, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y")
        self.log_text.pack(fill="both", expand=True)
        for tag, fg in [
            ("error", C["red"]),
            ("warning", C["yellow"]),
            ("info", C["text"]),
            ("debug", C["muted"]),
        ]:
            self.log_text.tag_configure(tag, foreground=fg)

        content.add(mf, height=260, minsize=100)
        content.add(lf, height=220, minsize=100)
        return content

    def _clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    # ────────── LLM management ──────────
    def _start_llm(self):
        if self.llm_process and self.llm_process.poll() is None:
            self.log.warning("LLM already running (PID %d)", self.llm_process.pid)
            return

        # Włącz VDD przed startem Vulkan (GPU potrzebuje ekranu)
        if self._llm_backend == "vulkan":
            try:
                vdisplay.ensure_display()
            except Exception as e:
                self.log.warning("VDD ensure_display error: %s", e)

        # Already running externally?
        if self._check_llm():
            self.log.info("LLM already reachable at %s", config.LLAMA_SERVER_URL)
            self._llm_healthy = True
            return

        if self._llm_backend == "vulkan":
            exe = config.LLAMA_SERVER_EXE_VULKAN
            args = config.LLAMA_ARGS_VULKAN
        else:
            exe = config.LLAMA_SERVER_EXE_CPU
            args = config.LLAMA_ARGS_CPU

        if not exe.exists():
            self.log.error("llama-server.exe not found: %s", exe)
            return
        if not config.MODEL_PATH.exists():
            self.log.error("Model file not found: %s", config.MODEL_PATH)
            return

        cmd = [str(exe)] + [str(a) for a in args]
        self.log.info("Starting LLM server (%s)\u2026", self._llm_backend.upper())
        try:
            kwargs: dict = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            self.llm_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **kwargs,
            )
            self.log.info("LLM started (PID %d, backend=%s)",
                          self.llm_process.pid, self._llm_backend.upper())
            threading.Thread(target=self._llm_reader, daemon=True).start()
        except Exception as e:
            self.log.exception("LLM start failed: %s", e)

    def _llm_reader(self):
        proc = self.llm_process
        if not proc or not proc.stdout:
            return
        llm_log = logging.getLogger("llama-srv")
        try:
            for raw in proc.stdout:
                line = raw.decode(errors="replace").rstrip()
                if line:
                    llm_log.debug(line)
        except Exception:
            pass

    def _stop_llm(self):
        if not self.llm_process:
            self.log.info("LLM not running (not started by GUI)")
            return
        pid = self.llm_process.pid
        self.log.info("Stopping LLM (PID %d)\u2026", pid)
        self.llm_process.terminate()
        try:
            self.llm_process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.llm_process.kill()
        self.llm_process = None
        self._llm_healthy = False
        self._vulkan_crashes = 0
        self._llm_backend = "vulkan"
        self.log.info("LLM stopped (backend reset to VULKAN)")

        # Wyłącz VDD gdy serwer nie działa (GPU nie potrzebuje ekranu)
        try:
            if not vdisplay.has_physical_monitor():
                vdisplay.disable_vdd()
        except Exception:
            pass

    def _check_llm(self) -> bool:
        try:
            r = requests.get(f"{config.LLAMA_SERVER_URL}/health", timeout=1)
            return r.status_code == 200
        except Exception:
            return False

    # ────────── Bridge management ──────────
    def _start_bridge(self):
        if self.bridge and not self.bridge.stop_event.is_set():
            self.log.warning("Bridge already running")
            return
        config.SERIAL_PORT = self.com_var.get()
        self.bridge_connecting = True
        self.bridge_error = None
        self.bridge_thread = threading.Thread(target=self._bridge_thread, daemon=True)
        self.bridge_thread.start()

    def _bridge_thread(self):
        try:
            b = Bridge()
            b.start()  # blocks during serial connect (~2-3 min)
            self.bridge = b
            self.bridge_connecting = False
            self.start_time = time.time()
        except Exception as e:
            self.bridge_error = str(e)
            self.bridge_connecting = False
            logging.getLogger("gui").exception("Bridge start failed: %s", e)

    def _stop_bridge(self):
        if not self.bridge:
            self.log.info("Bridge not running")
            return
        self.log.info("Stopping bridge\u2026")
        threading.Thread(target=self._bridge_stop_thread, daemon=True).start()

    def _bridge_stop_thread(self):
        try:
            if self.bridge:
                self.bridge.stop()
        except Exception as e:
            logging.getLogger("gui").exception("Bridge stop error: %s", e)
        self.bridge = None
        self.start_time = None
        self.bridge_connecting = False

    def _restart_bridge(self):
        def _do():
            if self.bridge:
                try:
                    self.bridge.stop()
                except Exception:
                    pass
                self.bridge = None
                self.start_time = None
            time.sleep(1)
            self.root.after(0, self._start_bridge)

        threading.Thread(target=_do, daemon=True).start()

    # ────────── Start / Stop All ──────────
    def _start_all(self):
        self._start_llm()

        def _wait_then_bridge():
            for _ in range(60):
                if self._check_llm():
                    break
                time.sleep(1)
            self.root.after(0, self._start_bridge)

        threading.Thread(target=_wait_then_bridge, daemon=True).start()

    def _stop_all(self):
        self._stop_bridge()
        self.root.after(3000, self._stop_llm)

    # ────────── Periodic tick ──────────
    def _tick(self):
        if self._closing:
            return
        self._drain_logs()
        self._refresh_stats()
        self._refresh_messages()

        now = time.time()
        if now - self._last_health_ts >= self.HEALTH_INTERVAL_S:
            self._last_health_ts = now
            threading.Thread(target=self._health_tick, daemon=True).start()

        # Bridge / Mesh LEDs
        if (
            self.bridge
            and self.bridge.is_connected
            and not self.bridge.stop_event.is_set()
        ):
            self._set_led(self.led_bridge, "green")
            self._set_led(self.led_mesh, "green")
        elif self.bridge_connecting:
            self._set_led(self.led_bridge, "yellow")
            self._set_led(self.led_mesh, "yellow")
        else:
            self._set_led(self.led_bridge, "red" if self.bridge_error else "muted")
            self._set_led(self.led_mesh, "muted")

        self.root.after(self.REFRESH_MS, self._tick)

    def _health_tick(self):
        ok = self._check_llm()
        prev_healthy = self._llm_healthy
        self._llm_healthy = ok
        try:
            self.root.after(0, self._set_led, self.led_llm, "green" if ok else "red")
        except Exception:
            pass

        # Detect crash: was healthy, now dead, and process exited
        if prev_healthy and not ok and self.llm_process and self.llm_process.poll() is not None:
            exit_code = self.llm_process.poll()
            self.log.warning("LLM process died (exit=%s, backend=%s)",
                             exit_code, self._llm_backend.upper())
            self.llm_process = None

            if self._llm_backend == "vulkan":
                self._vulkan_crashes += 1
                if self._vulkan_crashes >= config.VULKAN_CRASH_LIMIT:
                    self.log.warning(
                        "Vulkan crashnął %d razy — przełączam na CPU",
                        self._vulkan_crashes)
                    self._llm_backend = "cpu"
                else:
                    self.log.info("Restartuję Vulkan (crash %d/%d)",
                                  self._vulkan_crashes, config.VULKAN_CRASH_LIMIT)

            self.log.info("Auto-restart LLM (%s)…", self._llm_backend.upper())
            self.root.after(0, self._start_llm)

    def _drain_logs(self):
        lines: list[tuple[int, str]] = []
        for _ in range(200):
            try:
                lines.append(self.log_queue.get_nowait())
            except queue.Empty:
                break
        if not lines:
            return

        self.log_text.configure(state="normal")
        for level, msg in lines:
            if level >= logging.ERROR:
                tag = "error"
            elif level >= logging.WARNING:
                tag = "warning"
            elif level >= logging.INFO:
                tag = "info"
            else:
                tag = "debug"
            self.log_text.insert("end", msg + "\n", tag)

        # trim to ~1000 lines
        count = int(self.log_text.index("end-1c").split(".")[0])
        if count > 1000:
            self.log_text.delete("1.0", f"{count - 800}.0")

        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _refresh_stats(self):
        s = STATS
        self.stat_labels["received_total"].config(text=str(s["received_total"]))
        self.stat_labels["dm_total"].config(text=str(s["dm_total"]))
        self.stat_labels["mention_total"].config(text=str(s["mention_total"]))
        self.stat_labels["replies_sent"].config(text=str(s["replies_sent"]))

        errs = s["llm_errors"]
        lbl = self.stat_labels["llm_errors"]
        lbl.config(text=str(errs), fg=C["red"] if errs > 0 else C["text"])

        tps = s["tps_samples"]
        avg = sum(tps[-10:]) / len(tps[-10:]) if tps else 0
        self.stat_labels["avg_tps"].config(text=f"{avg:.1f}")

        qsize = self.bridge.q.qsize() if self.bridge else 0
        self.stat_labels["queue"].config(text=f"{qsize}/{config.QUEUE_MAX_SIZE}")

        if self.start_time:
            dt = timedelta(seconds=int(time.time() - self.start_time))
            self.stat_labels["uptime"].config(text=str(dt))
        else:
            self.stat_labels["uptime"].config(text="\u2014")

    def _refresh_messages(self):
        hist = MESSAGE_HISTORY
        if len(hist) == self._msg_count_shown:
            return
        new = hist[self._msg_count_shown:]
        self._msg_count_shown = len(hist)

        self.msg_text.configure(state="normal")
        for m in new:
            ts = time.strftime("%H:%M:%S", time.localtime(m["ts"]))
            kind = "DM" if m["is_dm"] else "@Bielik"
            ktag = "dm" if m["is_dm"] else "mention"

            self.msg_text.insert("end", f"[{ts}] ", "ts")
            self.msg_text.insert("end", f"{kind} ", ktag)
            self.msg_text.insert("end", f"\u2190 {m['from_id']}: ", "node")
            self.msg_text.insert("end", f"{m['prompt']}\n", "incoming")

            st = m.get("llm_stats", {})
            lat = st.get("latency_s", "?")
            tps_val = st.get("tokens_per_sec", "?")
            self.msg_text.insert("end", f"  \u2192 {m['reply']}", "reply")
            self.msg_text.insert(
                "end",
                f"  ({lat}s, {tps_val} t/s, {len(m['reply'])} zn.)\n\n",
                "stats",
            )

        self.msg_text.see("end")
        self.msg_text.configure(state="disabled")

    # ────────── Cleanup ──────────
    def _on_close(self):
        self._closing = True
        self.log.info("Closing GUI\u2026")

        if self.bridge:
            try:
                self.bridge.stop()
            except Exception:
                pass

        if self.llm_process and self.llm_process.poll() is None:
            self.llm_process.terminate()
            try:
                self.llm_process.wait(timeout=5)
            except Exception:
                self.llm_process.kill()

        try:
            _PID_FILE.unlink(missing_ok=True)
        except Exception:
            pass

        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    BielikGUI().run()


if __name__ == "__main__":
    main()
