"""
Virtual Display Manager — utrzymuje GPU aktywne bez fizycznego monitora.

Używa VirtualDrivers/Virtual-Display-Driver (VDD by MTT) zainstalowanego
via winget. Steruje urządzeniem przez PowerShell PnP cmdlets (wymaga admina).
"""
from __future__ import annotations

import logging
import subprocess
import sys

from . import config

log = logging.getLogger("vdisplay")

_INSTANCE_ID = config.VDD_INSTANCE_ID
# Wzorce InstanceId monitorów wirtualnych (pomijamy przy sprawdzaniu fizycznych)
_VIRTUAL_MONITOR_PATTERNS = ("TMV", "MTT", "VDD", "INTELVDD")


def _ps(script: str, timeout: int = 10) -> tuple[bool, str]:
    """Uruchom krótki skrypt PowerShell, zwróć (ok, stdout)."""
    try:
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True, text=True, timeout=timeout, **kwargs,
        )
        return r.returncode == 0, r.stdout.strip()
    except Exception as e:
        return False, str(e)


# ── Publiczne API ──

def is_vdd_installed() -> bool:
    """Czy urządzenie VDD istnieje w systemie."""
    ok, out = _ps(
        f'(Get-PnpDevice -InstanceId "{_INSTANCE_ID}" '
        f'-ErrorAction SilentlyContinue) -ne $null'
    )
    return ok and out.strip().lower() == "true"


def is_vdd_enabled() -> bool:
    """Czy VDD jest aktualnie włączony (Status OK)."""
    ok, out = _ps(
        f'(Get-PnpDevice -InstanceId "{_INSTANCE_ID}" '
        f'-ErrorAction SilentlyContinue).Status'
    )
    return ok and out.strip().lower() == "ok"


def has_physical_monitor() -> bool:
    """Sprawdź czy jest podłączony fizyczny monitor (nie-wirtualny)."""
    patterns = "|".join(_VIRTUAL_MONITOR_PATTERNS)
    ok, out = _ps(
        "Get-PnpDevice -Class Monitor -Status OK "
        f"| Where-Object {{ $_.InstanceId -notmatch '{patterns}' }} "
        "| Measure-Object | Select-Object -ExpandProperty Count"
    )
    try:
        return int(out) > 0
    except (ValueError, TypeError):
        return True  # domyślnie zakładamy że jest


def enable_vdd() -> bool:
    """Włącz wirtualny ekran VDD."""
    if not is_vdd_installed():
        log.warning("VDD nie jest zainstalowany")
        return False
    if is_vdd_enabled():
        log.debug("VDD już włączony")
        return True

    log.info("Włączam VDD...")
    ok, out = _ps(
        f'Enable-PnpDevice -InstanceId "{_INSTANCE_ID}" -Confirm:$false'
    )
    if ok:
        log.info("VDD włączony")
    else:
        log.error("Nie udało się włączyć VDD: %s", out)
    return ok


def disable_vdd() -> bool:
    """Wyłącz wirtualny ekran VDD."""
    if not is_vdd_enabled():
        log.debug("VDD już wyłączony")
        return True

    log.info("Wyłączam VDD...")
    ok, out = _ps(
        f'Disable-PnpDevice -InstanceId "{_INSTANCE_ID}" -Confirm:$false'
    )
    if ok:
        log.info("VDD wyłączony")
    else:
        log.error("Nie udało się wyłączyć VDD: %s", out)
    return ok


def ensure_display() -> bool:
    """Upewnij się że GPU ma podłączony jakiś ekran (fizyczny lub wirtualny).
    Włącza VDD tylko gdy nie ma fizycznego monitora. Zwraca True jeśli OK."""
    if has_physical_monitor():
        return True
    if is_vdd_enabled():
        return True
    log.info("Brak fizycznego monitora — włączam wirtualny ekran VDD")
    return enable_vdd()
