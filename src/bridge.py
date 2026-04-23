"""
Bielik on Meshtastic – bridge.
Listens on COM6 via meshtastic-python, forwards DMs and @bielik mentions
to a local llama-server, and publishes truncated replies back to Meshtastic.
"""
from __future__ import annotations

import logging
import queue
import re
import signal
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

from pubsub import pub
from meshtastic.serial_interface import SerialInterface

from . import config
from .llm_client import LLMClient

# ---------- Logging ----------
_logging_configured = False


def setup_logging():
    """Configure logging for standalone (non-GUI) mode."""
    global _logging_configured
    if _logging_configured:
        return
    _logging_configured = True

    config.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    root_log = logging.getLogger()
    root_log.setLevel(config.LOG_LEVEL)
    _fmt = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"
    )
    _sh = logging.StreamHandler(sys.stdout)
    _sh.setFormatter(_fmt)
    root_log.addHandler(_sh)
    _fh = RotatingFileHandler(
        config.LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    _fh.setFormatter(_fmt)
    root_log.addHandler(_fh)

    for _lib in (
        "urllib3", "meshtastic.mesh_interface", "meshtastic.stream_interface",
        "meshtastic.serial_interface", "meshtastic",
    ):
        logging.getLogger(_lib).setLevel(
            logging.WARNING if _lib == "urllib3" else logging.INFO
        )

log = logging.getLogger("bridge")

# ---------- Globals ----------
MENTION_RE = re.compile(config.MENTION_REGEX)

# Simple statistics
STATS = {
    "received_total": 0,
    "dm_total": 0,
    "mention_total": 0,
    "ignored_total": 0,
    "queued_total": 0,
    "dropped_overload": 0,
    "replies_sent": 0,
    "llm_errors": 0,
    "tps_samples": [],   # list of floats
}

# Message history for GUI display (append-only, trimmed to last 100)
MESSAGE_HISTORY: list[dict] = []


class Bridge:
    def __init__(self):
        self.q: queue.Queue = queue.Queue(maxsize=config.QUEUE_MAX_SIZE)
        self.iface: SerialInterface | None = None
        self.my_node_num: int | None = None
        self.llm = LLMClient()
        self.stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None

    CONNECT_TIMEOUT_S = 30

    # ---------- Meshtastic ----------
    def _check_port_available(self):
        """Quick check if the serial port can be opened at all."""
        import serial
        try:
            s = serial.Serial(config.SERIAL_PORT, baudrate=115200, timeout=2)
            s.close()
            return True
        except serial.SerialException as e:
            log.error("Port %s niedostępny: %s", config.SERIAL_PORT, e)
            return False

    def connect(self):
        log.info("Connecting to Meshtastic on %s…", config.SERIAL_PORT)

        if not self._check_port_available():
            raise ConnectionError(
                f"Port {config.SERIAL_PORT} jest niedostępny — "
                f"odłącz i podłącz USB, lub sprawdź czy inny program go używa"
            )

        result: dict = {}

        def _do_connect():
            try:
                iface = SerialInterface(devPath=config.SERIAL_PORT)
                result["iface"] = iface
            except Exception as e:
                result["error"] = e

        t = threading.Thread(target=_do_connect, daemon=True)
        t.start()
        t.join(timeout=self.CONNECT_TIMEOUT_S)

        if t.is_alive():
            raise TimeoutError(
                f"SerialInterface nie odpowiedział w {self.CONNECT_TIMEOUT_S}s "
                f"— sprawdź port {config.SERIAL_PORT}"
            )
        if "error" in result:
            raise result["error"]

        self.iface = result["iface"]
        # wait for nodeInfo
        for _ in range(50):
            if self.iface.myInfo and self.iface.myInfo.my_node_num:
                break
            time.sleep(0.1)
        self.my_node_num = self.iface.myInfo.my_node_num if self.iface.myInfo else None
        if not self.my_node_num:
            log.warning("Połączono, ale nie uzyskano my_node_num — spróbuj ponownie")
        log.info("Connected. my_node_num=%s (!%08x)",
                 self.my_node_num, self.my_node_num or 0)
        # Log channel list
        try:
            for ch in self.iface.localNode.channels:
                if ch.role != 0:  # not DISABLED
                    log.info("Channel idx=%s role=%s name=%r",
                             ch.index, ch.role, ch.settings.name)
        except Exception as e:
            log.debug("channel enumeration failed: %s", e)

        pub.subscribe(self._on_receive, "meshtastic.receive.text")
        pub.subscribe(self._on_connection, "meshtastic.connection.established")
        pub.subscribe(self._on_any, "meshtastic.receive")

    def _on_connection(self, interface, topic=pub.AUTO_TOPIC):
        log.info("Meshtastic connection established.")

    def _on_any(self, packet, interface):
        try:
            d = packet.get("decoded", {}) or {}
            port = d.get("portnum", "?")
            frm = packet.get("fromId") or packet.get("from")
            to = packet.get("toId") or packet.get("to")
            ch = packet.get("channel", 0)
            if port != "TEXT_MESSAGE_APP":
                log.info("ANY port=%s from=%s to=%s ch=%s", port, frm, to, ch)
        except Exception:
            pass

    # ---------- Message handler ----------
    def _on_receive(self, packet, interface):
        try:
            STATS["received_total"] += 1
            decoded = packet.get("decoded", {})
            text: str = decoded.get("text", "") or ""
            from_num = packet.get("from")
            to_num = packet.get("to")
            channel_idx = packet.get("channel", 0)
            from_id = packet.get("fromId") or f"!{from_num:08x}" if from_num else "?"

            # Channel name (best effort)
            ch_name = "?"
            try:
                node = self.iface.localNode
                ch = node.channels[channel_idx]
                ch_name = ch.settings.name or f"idx{channel_idx}"
            except Exception:
                pass

            is_dm = (to_num == self.my_node_num)
            is_mention = (not is_dm) and ch_name == config.MENTION_CHANNEL_NAME and \
                         bool(MENTION_RE.search(text))

            log.info("RX TEXT from=%s to=%s ch=%s(%s) dm=%s mention=%s text=%r",
                      from_id, to_num, channel_idx, ch_name, is_dm, is_mention, text[:100])

            if not (is_dm or is_mention):
                STATS["ignored_total"] += 1
                return

            if is_dm:
                STATS["dm_total"] += 1
            else:
                STATS["mention_total"] += 1

            # Prepare message context
            prompt = MENTION_RE.sub("", text).strip() if is_mention else text.strip()
            if not prompt:
                prompt = "Przedstaw się krótko."

            # Enqueue, drop with overload reply if full
            try:
                self.q.put_nowait({
                    "prompt": prompt,
                    "to": from_num,
                    "channel": channel_idx,
                    "is_dm": is_dm,
                    "rx_ts": time.time(),
                    "original": text,
                    "from_id": from_id,
                    "src_pkt_id": packet.get("id"),
                })
                STATS["queued_total"] += 1
                log.info("Enqueued (qsize=%d) from=%s dm=%s: %r",
                         self.q.qsize(), from_id, is_dm, prompt[:80])
            except queue.Full:
                STATS["dropped_overload"] += 1
                log.warning("Queue full, dropping+overload reply to %s", from_id)
                self._send_reply(config.OVERLOAD_REPLY, from_num, channel_idx, is_dm)
        except Exception as e:
            log.exception("error in on_receive: %s", e)

    # ---------- Worker ----------
    def worker(self):
        log.info("Worker started.")
        while not self.stop_event.is_set():
            try:
                msg = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                age = time.time() - msg["rx_ts"]
                log.info("Processing (age=%.1fs) from=%s: %r",
                         age, msg["from_id"], msg["prompt"][:80])
                reply, stats = self.llm.chat(msg["prompt"])
                STATS["tps_samples"].append(stats["tokens_per_sec"])
                reply = self._sanitize(reply)
                self._send_reply(reply, msg["to"], msg["channel"], msg["is_dm"],
                                 reply_id=msg.get("src_pkt_id"))
                MESSAGE_HISTORY.append({
                    "ts": time.time(), "from_id": msg["from_id"],
                    "is_dm": msg["is_dm"], "prompt": msg["original"],
                    "reply": reply, "llm_stats": stats,
                })
                if len(MESSAGE_HISTORY) > 100:
                    MESSAGE_HISTORY[:] = MESSAGE_HISTORY[-100:]
            except Exception as e:
                STATS["llm_errors"] += 1
                log.exception("LLM/send failure: %s", e)
                try:
                    self._send_reply("Bielik padl na chwile, sprobuj ponownie.",
                                     msg["to"], msg["channel"], msg["is_dm"],
                                     reply_id=msg.get("src_pkt_id"))
                except Exception:
                    pass
            finally:
                self.q.task_done()

    # ---------- Send ----------
    _DIACRITICS = str.maketrans(
        "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ",
        "acelnoszzACELNOSZZ",
    )

    @classmethod
    def _sanitize(cls, text: str) -> str:
        text = text.strip()
        for tok in ("<|im_end|>", "<|im_start|>", "<s>", "</s>"):
            text = text.replace(tok, "")
        text = re.sub(r"\s+", " ", text).strip()
        text = text.translate(cls._DIACRITICS)
        if len(text) > config.MAX_REPLY_CHARS:
            text = text[: config.MAX_REPLY_CHARS - 3].rstrip() + "..."
        return text or "(pusta odpowiedz)"

    @staticmethod
    def _split_message(text: str) -> list[str]:
        """Split text into chunks of MAX_PACKET_CHARS, breaking at spaces."""
        limit = config.MAX_PACKET_CHARS
        if len(text) <= limit:
            return [text]
        parts = []
        while text:
            if len(text) <= limit:
                parts.append(text)
                break
            # szukamy ostatniej spacji przed limitem
            cut = text.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit
            parts.append(text[:cut].rstrip())
            text = text[cut:].lstrip()
        return parts

    def _send_reply(self, text: str, to_num: int, channel_idx: int, is_dm: bool,
                    reply_id: int | None = None):
        parts = self._split_message(text)
        for i, part in enumerate(parts):
            tag = f" [{i+1}/{len(parts)}]" if len(parts) > 1 else ""
            log.info("TX%s -> %s (dm=%s, ch=%s, %d chars, reply_id=%s): %s",
                     tag, f"!{to_num:08x}" if to_num else "?", is_dm, channel_idx,
                     len(part), reply_id, part)
            kwargs = {"text": part, "wantAck": True}
            if is_dm:
                kwargs["destinationId"] = to_num
            else:
                kwargs["channelIndex"] = channel_idx
                if reply_id:
                    kwargs["replyId"] = reply_id
            try:
                self.iface.sendText(**kwargs)
                STATS["replies_sent"] += 1
            except TypeError:
                kwargs.pop("replyId", None)
                try:
                    self.iface.sendText(**kwargs)
                    STATS["replies_sent"] += 1
                except Exception as e:
                    log.exception("sendText failed: %s", e)
            except Exception as e:
                log.exception("sendText failed: %s", e)
            # pauza między częściami żeby nie kolidowały na LoRa
            if i < len(parts) - 1:
                time.sleep(config.SPLIT_DELAY_S)

    # ---------- Lifecycle ----------
    @property
    def is_connected(self) -> bool:
        return self.iface is not None and self.my_node_num is not None

    def start(self):
        """Non-blocking start: connect serial + start worker thread."""
        self.stop_event.clear()
        self.connect()
        self._worker_thread = threading.Thread(target=self.worker, daemon=True)
        self._worker_thread.start()

    def stop(self):
        """Stop bridge cleanly."""
        log.info("Stopping bridge…")
        self.stop_event.set()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=5)
        # Unsubscribe pubsub to prevent callbacks after close
        try:
            pub.unsubAll()
        except Exception:
            pass
        try:
            if self.iface:
                self.iface.close()
        except Exception:
            pass
        self.iface = None
        self.my_node_num = None
        log.info("Bridge stopped. Stats=%s", STATS)

    def run(self):
        """Blocking run (standalone CLI mode)."""
        self.start()

        def handle_sig(*_):
            log.info("Stop signal received.")
            self.stop_event.set()

        signal.signal(signal.SIGINT, handle_sig)
        signal.signal(signal.SIGTERM, handle_sig)

        log.info("Bridge running. Ctrl-C to stop.")
        while not self.stop_event.is_set():
            time.sleep(1)

        self.stop()


def main():
    setup_logging()
    if not LLMClient().health():
        log.error("llama-server not reachable at %s. Start it first.",
                  config.LLAMA_SERVER_URL)
        sys.exit(2)
    Bridge().run()


if __name__ == "__main__":
    main()
