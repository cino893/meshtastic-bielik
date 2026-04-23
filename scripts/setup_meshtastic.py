"""
Konfiguracja węzła Meshtastic "Bielik" przez CLI `meshtastic`.
Użycie:  python -m scripts.setup_meshtastic [--port COM5]
"""
import argparse
import os
import subprocess
import sys

from src import config


def run(args: list[str], retries: int = 3, sleep_between: float = 6.0):
    import time
    cmd = ["meshtastic", *args]
    try:
        print(">>", " ".join(cmd))
    except UnicodeEncodeError:
        sys.stdout.buffer.write((">> " + " ".join(cmd) + "\n").encode("utf-8", errors="replace"))
    last_out = ""
    for attempt in range(1, retries + 1):
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        last_out = out
        if r.returncode == 0:
            tail = "\n".join(out.strip().splitlines()[-3:])
            if tail:
                print(tail)
            return 0
        print(f"[retry {attempt}/{retries}] exit={r.returncode}, waiting {sleep_between}s…")
        time.sleep(sleep_between)
    print(last_out[-1000:])
    print(f"[FAIL] {' '.join(cmd)}")
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=os.getenv("BIELIK_SERIAL_PORT", config.SERIAL_PORT))
    args = ap.parse_args()
    P = ["--port", args.port]

    steps: list[tuple[str, list[str]]] = [
        ("Owner",          ["--set-owner", config.BOT_LONG_NAME, "--set-owner-short", config.BOT_SHORT_NAME]),
        ("LoRa EU868/MF",  ["--set", "lora.region", "EU_868",
                            "--set", "lora.modem_preset", "MEDIUM_FAST",
                            "--set", "lora.use_preset", "true",
                            "--set", "lora.tx_enabled", "true",
                            "--set", "lora.hop_limit", "3",
                            "--set", "lora.ok_to_mqtt", "true"]),
        ("Channel 0",      ["--ch-index", "0",
                            "--ch-set", "name", config.MENTION_CHANNEL_NAME,
                            "--ch-set", "psk", "default",
                            "--ch-set", "uplink_enabled", "true",
                            "--ch-set", "downlink_enabled", "false"]),
        ("MQTT LoraNet",   ["--set", "mqtt.enabled", "true",
                            "--set", "mqtt.address", "loranet.pl",
                            "--set", "mqtt.username", "",
                            "--set", "mqtt.password", "",
                            "--set", "mqtt.root", "msh/PL",
                            "--set", "mqtt.encryption_enabled", "true",
                            "--set", "mqtt.json_enabled", "false",
                            "--set", "mqtt.tls_enabled", "false",
                            "--set", "mqtt.map_reporting_enabled", "false",
                            "--set", "mqtt.proxy_to_client_enabled", "false"]),
        ("Device 3h info", ["--set", "device.node_info_broadcast_secs", "10800",
                            "--set", "device.role", "CLIENT",
                            "--set", "device.serial_enabled", "false"]),
        ("Telemetry off",  ["--set", "telemetry.device_update_interval", "4294967295",
                            "--set", "telemetry.environment_update_interval", "4294967295",
                            "--set", "telemetry.environment_measurement_enabled", "false",
                            "--set", "telemetry.environment_screen_enabled", "false",
                            "--set", "telemetry.power_measurement_enabled", "false",
                            "--set", "telemetry.power_update_interval", "4294967295",
                            "--set", "telemetry.power_screen_enabled", "false",
                            "--set", "telemetry.air_quality_enabled", "false",
                            "--set", "telemetry.air_quality_interval", "4294967295"]),
        ("Position off",   ["--set", "position.gps_mode", "DISABLED",
                            "--set", "position.position_broadcast_secs", "4294967295",
                            "--set", "position.position_broadcast_smart_enabled", "false"]),
        ("Modules off",    ["--set", "neighbor_info.enabled", "false",
                            "--set", "store_forward.enabled", "false",
                            "--set", "range_test.enabled", "false",
                            "--set", "detection_sensor.enabled", "false"]),
    ]
    for label, extra in steps:
        print(f"\n=== {label} ===")
        run(P + extra)
        import time; time.sleep(2)

    print("\n=== Info ===")
    run(P + ["--info"])


if __name__ == "__main__":
    sys.exit(main())
