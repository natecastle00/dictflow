"""Windows: gancho de teclado Win32 (Ctrl+Win / F8), digitação via SendInput, app em foco."""
import ctypes
import logging
import os
import sys
import threading
import time
from ctypes import wintypes

logger = logging.getLogger("DictFlow")

HOTKEY_LABEL = "Ctrl+Win"


def setup_env():
    """Garante System32 e a pasta do Python no PATH e nas DLLs."""
    # DPI: sem isso o Windows desenha o HUD em tela virtual (ex.: 1280x720 num monitor 1920x1080 a 150%) e estica a janela: borrada e fora de posicao.
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    sys_dir = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
    py_dir = os.path.dirname(sys.executable)
    if "PATH" in os.environ:
        os.environ["PATH"] = f"{sys_dir};{py_dir};" + os.environ["PATH"]
    else:
        os.environ["PATH"] = f"{sys_dir};{py_dir}"
    if hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(sys_dir)
            os.add_dll_directory(py_dir)
        except Exception:
            pass


def open_file(path):
    os.startfile(path)


def paste():
    """Solta modificadores físicos e cola com Ctrl+V."""
    import keyboard
    import pyautogui
    for k in ["ctrl", "alt", "shift", "windows"]:
        try:
            keyboard.release(k)
        except Exception:
            pass
    time.sleep(0.05)
    pyautogui.hotkey("ctrl", "v")


user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
MAGIC = 0x4D4F4F4E  # marca eventos injetados por nós (o gancho ignora)

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT


def _key(vk=0, scan=0, flags=0):
    i = INPUT()
    i.type = 1
    i.u.ki = KEYBDINPUT(vk, scan, flags, 0, MAGIC)
    return i


def _send(events):
    if not events:
        return
    arr = (INPUT * len(events))(*events)
    user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


class Typer:
    """Digita texto Unicode no app em foco. Solta Ctrl/Win físicos durante a digitação."""

    def __init__(self, held_fn):
        # held_fn() -> lista de VKs de modificadores fisicamente pressionados (ex.: [0xA2, 0x5B])
        self.held_fn = held_fn
        self.lock = threading.Lock()

    def type_text(self, text):
        if not text:
            return
        units = text.encode("utf-16-le")
        codes = [int.from_bytes(units[i:i + 2], "little") for i in range(0, len(units), 2)]
        with self.lock:
            held = list(self.held_fn())
            _send([_key(vk=v, flags=KEYEVENTF_KEYUP) for v in held])
            ev = []
            for c in codes:
                ev.append(_key(scan=c, flags=KEYEVENTF_UNICODE))
                ev.append(_key(scan=c, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
            for k in range(0, len(ev), 200):
                _send(ev[k:k + 200])
            # restaura só o que ainda está fisicamente pressionado
            still = set(self.held_fn())
            _send([_key(vk=v) for v in held if v in still])


# Win32 Constants

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_CONTROL = 0x11
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_F8 = 0x77


def vk_from_name(name):
    """'f9' -> 0x78. Só F1-F24; vazio, 'off' ou valor inválido -> None (atalho desligado)."""
    name = (name or "").strip().lower()
    if name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
        return 0x70 + int(name[1:]) - 1
    return None


_NAMED_KEYS = {"scrolllock": 0x91, "scroll": 0x91, "insert": 0x2D, "ins": 0x2D, "pause": 0x13}
_MOD_ALIASES = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt"}
_WIN_NAMES = {"win", "windows", "cmd", "super", "meta"}
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x4000


def parse_hotkey(text):
    """'ctrl+shift+f9' -> (frozenset({'ctrl','shift'}), 0x78); inválido, '' ou 'off' -> None.

    Aceita "[ctrl+][shift+][alt+]tecla" (tecla = F1-F24, letra, ScrollLock, Insert ou Pause); 'f9' sozinho vale.
    Recusa: Win (Ctrl+Win é a gravação), F8 (alterna a gravação), Alt+F4, Ctrl+C/V/X/Z/A e Alt+letra / Ctrl+Alt+letra (AltGr do ABNT2).
    Letra sozinha ou só com Shift também é recusada: digitaria o texto.
    """
    parts = [p.strip() for p in (text or "").strip().lower().split("+")]
    if not parts or any(not p for p in parts):
        return None
    key, mods = parts[-1], set()
    for m in parts[:-1]:
        if m in _WIN_NAMES or m not in _MOD_ALIASES:
            return None
        mods.add(_MOD_ALIASES[m])
    if key in _WIN_NAMES:
        return None
    letter = len(key) == 1 and "a" <= key <= "z"
    vk = vk_from_name(key)
    if vk is None:
        vk = _NAMED_KEYS.get(key)
    if vk is None and letter:
        vk = ord(key.upper())
    if vk is None or vk == VK_F8:
        return None
    if letter and ("ctrl" not in mods or "alt" in mods):
        return None
    if vk == 0x73 and "alt" in mods:                       # Alt+F4 fecha a janela
        return None
    if letter and "ctrl" in mods and key in "cvxza":       # Ctrl+C/V/X/Z/A são de todo app
        return None
    return frozenset(mods), vk


def hotkey_matches(spec, vk, ctrl, shift, alt, win):
    """True só se a tecla e EXATAMENTE os modificadores do atalho estão pressionados (sem Win)."""
    return (spec is not None and not win and vk == spec[1] and ("ctrl" in spec[0]) == ctrl
            and ("shift" in spec[0]) == shift and ("alt" in spec[0]) == alt)


def probe_hotkey(text):
    """Pergunta ao Windows (RegisterHotKey, registra e desregistra na hora) se outro programa já usa o atalho.

    Retorna 'free', 'busy' (já em uso por outro programa) ou 'invalid'.
    """
    spec = parse_hotkey(text)
    if spec is None:
        return "invalid"
    mods, vk = spec
    flags = MOD_NOREPEAT | (MOD_CONTROL if "ctrl" in mods else 0) | (MOD_SHIFT if "shift" in mods else 0) \
        | (MOD_ALT if "alt" in mods else 0)
    hid = 0x7A11
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    if user32.RegisterHotKey(None, hid, flags, vk):
        user32.UnregisterHotKey(None, hid)
        return "free"
    return "busy"


def foreground_hwnd():
    try:
        return int(user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def pid_of_hwnd(hwnd):
    try:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0


def foreground_info():
    try:
        hwnd = user32.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)
        app = ""
        if h:
            n = wintypes.DWORD(260)
            b2 = ctypes.create_unicode_buffer(260)
            if kernel32.QueryFullProcessImageNameW(h, 0, b2, ctypes.byref(n)):
                app = os.path.basename(b2.value)
            kernel32.CloseHandle(h)
        return app, buf.value
    except Exception:
        return "", ""


_SHIFT_VKS = (0x10, 0xA0, 0xA1)
_ALT_VKS = (0x12, 0xA4, 0xA5)
_REPORTED_KEYS = {0x0D: 0x0D, 0x1B: 0x1B, 0x08: 0x08}  # Enter, Esc, Backspace; as demais viram 0 (não guardamos qual tecla)


# Low-Level Kernel Keyboard Hook (Ctrl + Win, F8 e atalho de correção)
class Hotkeys:
    def __init__(self, on_press_both, on_release_both, on_f8, secondary=None, on_correct=None,
                 correct_hotkey="ctrl+shift+f9", on_user_key=None):
        self.on_press_both = on_press_both
        self.on_release_both = on_release_both
        self.on_f8 = on_f8
        self.on_correct = on_correct
        # on_user_key(vk): chamado DENTRO do gancho para toda tecla física que não é modificador; vk só vem para
        # Enter/Esc/Backspace (as outras chegam como 0). Tem de ser instantâneo: sem I/O.
        self.on_user_key = on_user_key
        self.last_user_input = 0.0  # time.monotonic() da última tecla física (não modificador)
        self.correct_spec = None
        self.set_correct_hotkey(correct_hotkey)
        self.ctrl_down = False
        self.shift_down = False
        self.alt_down = False
        self.win_down = False
        self._swallow_up = None
        self.hook = None
        self.thread = None
        self.stop_event = threading.Event()
        self._hook_proc_ref = None
        self.ctrl_vk = VK_LCONTROL
        self.win_vk = VK_LWIN

    @property
    def correct_vk(self):
        return self.correct_spec[1] if self.correct_spec else None

    def set_correct_hotkey(self, text):
        """Troca o atalho de correção em tempo de execução. True se válido; senão desliga e avisa no log."""
        spec = parse_hotkey(text)
        self.correct_spec = spec
        if spec is None:
            if (text or "").strip().lower() in ("", "off"):
                logger.info("correct_hotkey desligado.")
            else:
                logger.warning("correct_hotkey inválido (%r): use [ctrl+][shift+][alt+]F1-F24/letra/ScrollLock/Insert/Pause "
                               "(sem Win, sem F8, sem Alt+letra, sem Alt+F4, sem Ctrl+C/V/X/Z/A), \"\" ou \"off\". Atalho desligado.", text)
        return spec is not None

    def held_modifiers(self):
        out = []
        if self.ctrl_down:
            out.append(self.ctrl_vk)
        if self.win_down:
            out.append(self.win_vk)
        return out

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("vkCode", wintypes.DWORD),
                ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)
            ]

        HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]

        def hook_proc(nCode, wParam, lParam):
            if nCode >= 0:
                kb = KBDLLHOOKSTRUCT.from_address(lParam)
                vk = kb.vkCode
                if kb.dwExtraInfo == MAGIC:
                    return user32.CallNextHookEx(None, nCode, wParam, lParam)
                is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                is_up = wParam in (WM_KEYUP, WM_SYSKEYUP)

                if self._swallow_up is not None and vk == self._swallow_up and is_up:
                    self._swallow_up = None
                    return 1  # solta junto a tecla do atalho que engolimos

                prev_both = self.ctrl_down and self.win_down

                if vk in (VK_CONTROL, VK_LCONTROL, VK_RCONTROL):
                    self.ctrl_down = is_down
                    if is_down:
                        self.ctrl_vk = vk if vk != VK_CONTROL else VK_LCONTROL
                elif vk in (VK_LWIN, VK_RWIN):
                    self.win_down = is_down
                    if is_down:
                        self.win_vk = vk
                elif vk in _SHIFT_VKS:
                    self.shift_down = is_down
                elif vk in _ALT_VKS:
                    self.alt_down = is_down
                elif is_down:
                    # tecla física (não modificador): só "houve digitação" + Enter/Esc/Backspace
                    self.last_user_input = time.monotonic()
                    cb = self.on_user_key
                    if cb:
                        try:
                            cb(_REPORTED_KEYS.get(vk, 0))
                        except Exception:
                            pass

                curr_both = self.ctrl_down and self.win_down

                # Transition to BOTH down
                if not prev_both and curr_both:
                    threading.Thread(target=self.on_press_both, daemon=True).start()
                    # Returning 0 ensures Windows knows Ctrl is down, so Start menu never opens!
                    return 0

                # Transition to RELEASE of either key
                elif prev_both and not curr_both:
                    threading.Thread(target=self.on_release_both, daemon=True).start()
                    return 0

                # F8 Toggle
                elif vk == VK_F8 and is_down:
                    threading.Thread(target=self.on_f8, daemon=True).start()
                    return 1

                # Corrigir última fala: só com EXATAMENTE os modificadores pedidos (não engole Ctrl+F9 etc. de outros apps)
                elif self.on_correct and is_down:
                    if hotkey_matches(self.correct_spec, vk, self.ctrl_down, self.shift_down, self.alt_down, self.win_down):
                        self._swallow_up = vk
                        threading.Thread(target=self.on_correct, daemon=True).start()
                        return 1

            return user32.CallNextHookEx(None, nCode, wParam, lParam)

        self._hook_proc_ref = HOOKPROC(hook_proc)
        self.hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc_ref, None, 0)
        if not self.hook:
            logger.error(f"Falha ao instalar gancho Win32: {ctypes.GetLastError()}")
            return

        logger.info("Gancho Win32 (Ctrl + Win, F8 e atalho de correção) ativo.")
        msg = wintypes.MSG()
        while not self.stop_event.is_set():
            if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            else:
                time.sleep(0.01)

        user32.UnhookWindowsHookEx(self.hook)
        self.hook = None
