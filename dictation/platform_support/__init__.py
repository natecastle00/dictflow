"""Camada de plataforma: atalho global, digitação ao vivo, app em foco, colar e abrir arquivo."""
import sys

if sys.platform == "win32":
    from .win import (HOTKEY_LABEL, Hotkeys, Typer, foreground_hwnd, foreground_info, open_file, parse_hotkey, paste,
                      probe_hotkey, setup_env)
elif sys.platform == "darwin":
    from .mac import HOTKEY_LABEL, Hotkeys, Typer, foreground_info, open_file, paste, setup_env
else:
    raise RuntimeError("DictFlow suporta apenas Windows e macOS.")

__all__ = ["HOTKEY_LABEL", "Hotkeys", "Typer", "foreground_info", "open_file", "paste", "setup_env"]
