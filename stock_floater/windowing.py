import ctypes
import os
import sys
from dataclasses import dataclass
from pathlib import Path


_INSTANCE_MUTEX = None
_INSTANCE_LOCK_FILE = None
_WAKE_EVENT = None
_EVENT_MODIFY_STATE = 0x0002
_SYNCHRONIZE = 0x00100000
_WAIT_OBJECT_0 = 0x00000000
# Set ASTOCK_INSTANCE_SUFFIX to run a second copy side by side (tests, debugging).
_INSTANCE_SUFFIX = os.environ.get("ASTOCK_INSTANCE_SUFFIX", "").strip().replace("\\", "")
WAKE_EVENT_NAME = (
    f"Local\\AStockFloaterWakeEvent-{_INSTANCE_SUFFIX}" if _INSTANCE_SUFFIX else "Local\\AStockFloaterWakeEvent"
)


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height


def enable_windows_dpi_awareness() -> None:
    if not sys.platform.startswith("win"):
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


def acquire_single_instance(name: str) -> bool:
    global _INSTANCE_MUTEX, _INSTANCE_LOCK_FILE
    if not sys.platform.startswith("win"):
        return True
    try:
        import msvcrt

        lock_dir = Path(os.environ.get("APPDATA", Path.home())) / "AStockFloater"
        lock_dir.mkdir(parents=True, exist_ok=True)
        _INSTANCE_LOCK_FILE = (lock_dir / "app.lock").open("a+b")
        try:
            msvcrt.locking(_INSTANCE_LOCK_FILE.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            _INSTANCE_LOCK_FILE.close()
            _INSTANCE_LOCK_FILE = None
            return False
    except OSError:
        pass
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            return True
        if kernel32.GetLastError() == 183:
            kernel32.CloseHandle(handle)
            return False
        _INSTANCE_MUTEX = handle
    except (AttributeError, OSError):
        return True
    return True


def _kernel32():
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.OpenEventW.restype = wintypes.HANDLE
    kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.SetEvent.argtypes = [wintypes.HANDLE]
    kernel32.SetEvent.restype = wintypes.BOOL
    kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
    kernel32.ResetEvent.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


def create_wake_event() -> bool:
    """Create the named event used by a second launch to wake this instance."""
    global _WAKE_EVENT
    if not sys.platform.startswith("win"):
        return False
    try:
        kernel32 = _kernel32()
        handle = kernel32.OpenEventW(_EVENT_MODIFY_STATE | _SYNCHRONIZE, False, WAKE_EVENT_NAME)
        if not handle:
            handle = kernel32.CreateEventW(None, True, False, WAKE_EVENT_NAME)
        if not handle:
            return False
        kernel32.ResetEvent(handle)
        _WAKE_EVENT = handle
        return True
    except (AttributeError, OSError):
        return False


def signal_existing_instance() -> bool:
    """Ask the already-running instance to restore and focus its window."""
    if not sys.platform.startswith("win"):
        return False
    try:
        kernel32 = _kernel32()
        handle = kernel32.OpenEventW(_EVENT_MODIFY_STATE, False, WAKE_EVENT_NAME)
        if not handle:
            handle = kernel32.CreateEventW(None, True, False, WAKE_EVENT_NAME)
        if not handle:
            return False
        kernel32.SetEvent(handle)
        kernel32.CloseHandle(handle)
        return True
    except (AttributeError, OSError):
        return False


def consume_wake_request() -> bool:
    global _WAKE_EVENT
    if not _WAKE_EVENT:
        return False
    try:
        kernel32 = _kernel32()
        if kernel32.WaitForSingleObject(_WAKE_EVENT, 0) != _WAIT_OBJECT_0:
            return False
        kernel32.ResetEvent(_WAKE_EVENT)
        return True
    except (AttributeError, OSError):
        return False


def close_wake_event() -> None:
    global _WAKE_EVENT
    if not _WAKE_EVENT:
        return
    try:
        _kernel32().CloseHandle(_WAKE_EVENT)
    except (AttributeError, OSError):
        pass
    _WAKE_EVENT = None


def virtual_screen_bounds(root) -> Rect:
    if sys.platform.startswith("win"):
        try:
            user32 = ctypes.windll.user32
            x = int(user32.GetSystemMetrics(76))
            y = int(user32.GetSystemMetrics(77))
            width = int(user32.GetSystemMetrics(78))
            height = int(user32.GetSystemMetrics(79))
            if width > 0 and height > 0:
                return Rect(x, y, width, height)
        except (AttributeError, OSError):
            pass
    return Rect(0, 0, int(root.winfo_screenwidth()), int(root.winfo_screenheight()))


def clamp_window_position(
    x: int,
    y: int,
    window_width: int,
    window_height: int,
    bounds: Rect,
    padding: int = 20,
) -> tuple[int, int]:
    min_x = bounds.x + padding
    min_y = bounds.y + padding
    max_x = bounds.right - padding - max(1, window_width)
    max_y = bounds.bottom - padding - max(1, window_height)

    clamped_x = min_x if max_x < min_x else min(max(x, min_x), max_x)
    clamped_y = min_y if max_y < min_y else min(max(y, min_y), max_y)
    return clamped_x, clamped_y


def snap_window_position(
    x: int,
    y: int,
    window_width: int,
    window_height: int,
    neighbors: list[Rect],
    gap: int = 8,
    threshold: int = 16,
) -> tuple[int, int]:
    snapped_x = x
    snapped_y = y
    window_right = x + window_width
    window_bottom = y + window_height

    for neighbor in neighbors:
        vertically_close = window_bottom >= neighbor.y - threshold and y <= neighbor.bottom + threshold
        horizontally_close = window_right >= neighbor.x - threshold and x <= neighbor.right + threshold

        if vertically_close:
            if abs(window_right - (neighbor.x - gap)) <= threshold:
                snapped_x = neighbor.x - gap - window_width
            elif abs(x - (neighbor.right + gap)) <= threshold:
                snapped_x = neighbor.right + gap

        if horizontally_close:
            if abs(window_bottom - (neighbor.y - gap)) <= threshold:
                snapped_y = neighbor.y - gap - window_height
            elif abs(y - (neighbor.bottom + gap)) <= threshold:
                snapped_y = neighbor.bottom + gap

        if abs(y - neighbor.y) <= threshold:
            snapped_y = neighbor.y
        elif abs(window_bottom - neighbor.bottom) <= threshold:
            snapped_y = neighbor.bottom - window_height

        if abs(x - neighbor.x) <= threshold:
            snapped_x = neighbor.x
        elif abs(window_right - neighbor.right) <= threshold:
            snapped_x = neighbor.right - window_width

    return snapped_x, snapped_y


STARTUP_VALUE_NAME = "AStockFloater"
_STARTUP_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup_command() -> str:
    """Build the registry Run value for the current executable."""
    executable = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        return f'"{executable}"'
    script = Path(sys.argv[0]).resolve()
    if script.suffix.lower() == ".py":
        return f'"{executable}" "{script}"'
    return f'"{executable}"'


def is_startup_enabled(name: str = STARTUP_VALUE_NAME) -> bool:
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _STARTUP_KEY_PATH) as key:
            value, _ = winreg.QueryValueEx(key, name)
            return bool(value)
    except (OSError, ImportError):
        return False


def set_startup_enabled(
    enabled: bool, command: str, name: str = STARTUP_VALUE_NAME
) -> bool:
    """Add or remove this app from the current user's startup items."""
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            _STARTUP_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
        return True
    except (OSError, ImportError):
        return False


# ---------------------------------------------------------------------------
# Native background translucency
# ---------------------------------------------------------------------------
# Tk's own `-alpha` fades the whole window, text included, which nobody wants
# for a quote panel. Windows instead offers per-window composition effects that
# only touch the area behind the window's own pixels:
#   * Windows 11  -> DwmSetWindowAttribute(DWMWA_SYSTEMBACKDROP_TYPE) = Acrylic
#                    plus DWMWA_USE_IMMERSIVE_DARK_MODE for the tint
#   * Windows 10  -> SetWindowCompositionAttribute(ACCENT_ENABLE_ACRYLICBLURBEHIND)
# The Tk window itself must be painted with a transparent color key so those
# effects can show through, and the alpha below controls how strong they are.

_ACCENT_DISABLED = 0
_ACCENT_ENABLE_BLURBEHIND = 3
_ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_SYSTEMBACKDROP_TYPE = 38
_DWMSBT_MAINWINDOW = 2
_DWMSBT_TRANSIENTWINDOW = 3


def _dwm():
    from ctypes import wintypes

    dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
    dwm.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    dwm.DwmSetWindowAttribute.restype = ctypes.c_long
    return dwm


def _set_accent(hwnd: int, accent_state: int, tint: int, alpha: int) -> bool:
    """SetWindowCompositionAttribute with a gradient tint; Win10 fallback."""
    from ctypes import wintypes

    class AccentPolicy(ctypes.Structure):
        _fields_ = [
            ("AccentState", ctypes.c_int),
            ("AccentFlags", ctypes.c_int),
            ("GradientColor", ctypes.c_uint),
            ("AnimationId", ctypes.c_int),
        ]

    class WindowCompositionAttributeData(ctypes.Structure):
        _fields_ = [
            ("Attribute", ctypes.c_int),
            ("Data", ctypes.c_void_p),
            ("SizeOfData", ctypes.c_size_t),
        ]

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        setter = user32.SetWindowCompositionAttribute
    except (AttributeError, OSError):
        return False
    setter.argtypes = [wintypes.HWND, ctypes.POINTER(WindowCompositionAttributeData)]
    setter.restype = wintypes.BOOL

    # GradientColor is 0xAABBGGRR — alpha first, then BGR.
    gradient = ((alpha & 0xFF) << 24) | (tint & 0x00FFFFFF)
    policy = AccentPolicy(accent_state, 2, gradient, 0)
    data = WindowCompositionAttributeData(
        19, ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p), ctypes.sizeof(policy)
    )
    return bool(setter(hwnd, ctypes.byref(data)))


def apply_background_blur(hwnd: int, opacity: float) -> bool:
    """Apply acrylic/blur translucency to the area behind `hwnd`.

    `opacity` is 0.0-1.0 and only controls the tint strength; text drawn by Tk
    stays fully opaque. Returns True when a native effect was applied.
    """
    if not sys.platform.startswith("win") or not hwnd:
        return False
    opacity = max(0.0, min(1.0, opacity))
    # Keep a floor so 0% is still a readable frosted panel, not a hole.
    strength = int(round((0.10 + 0.90 * opacity) * 255))
    applied = False

    try:
        dwm = _dwm()
        version = ctypes.c_int(0)
        dwm.DwmSetWindowAttribute(
            hwnd, _DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(version), ctypes.sizeof(version)
        )
        dark = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(
            hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), ctypes.sizeof(dark)
        )
        backdrop = ctypes.c_int(_DWMSBT_TRANSIENTWINDOW)
        result = dwm.DwmSetWindowAttribute(
            hwnd, _DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop), ctypes.sizeof(backdrop)
        )
        applied = result == 0
    except (AttributeError, OSError):
        applied = False

    accent_ok = _set_accent(hwnd, _ACCENT_ENABLE_ACRYLICBLURBEHIND, 0x00101820, strength)
    if not accent_ok:
        accent_ok = _set_accent(hwnd, _ACCENT_ENABLE_BLURBEHIND, 0x00101820, strength)
    return applied or accent_ok


def clear_background_blur(hwnd: int) -> None:
    if not sys.platform.startswith("win") or not hwnd:
        return
    _set_accent(hwnd, _ACCENT_DISABLED, 0, 0)


def window_handle(root) -> int:
    """Win32 HWND of the *top level* window behind a Tk root/Toplevel.

    `winfo_id()` returns the Tk child window, but DWM attributes and the
    composition accent only work on the real top level window, so walk up the
    parent chain (and fall back to the owner) until we reach it.
    """
    try:
        hwnd = int(root.winfo_id())
    except Exception:
        return 0
    if not hwnd:
        return 0
    if not sys.platform.startswith("win"):
        return hwnd
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        # GA_ROOT = 2 -> the topmost ancestor, skipping owner chains.
        ancestor = user32.GetAncestor(hwnd, 2)
        if ancestor:
            hwnd = int(ancestor)
    except (AttributeError, OSError):
        pass
    return hwnd


SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
GW_HWNDNEXT = 2
GW_HWNDPREV = 3


def place_window_behind(child_hwnd: int, anchor_hwnd: int) -> bool:
    """Insert ``child`` directly below ``anchor``, without moving/resizing either.

    ``wm lower`` is unusable for the two-window translucency trick: when both
    windows are top-most Tk may push the backdrop to the bottom of the whole
    z-order, and any later restack (geometry change, alpha change, activation)
    can leave it *above* the text window — the panel then looks like a plain
    gray sheet with no text on it. Anchoring the backdrop to the main window
    with ``SetWindowPos`` is deterministic and repeatable.
    """
    if not child_hwnd or not anchor_hwnd:
        return False
    if not sys.platform.startswith("win"):
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        return bool(
            user32.SetWindowPos(
                int(child_hwnd),
                int(anchor_hwnd),
                0,
                0,
                0,
                0,
                SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE,
            )
        )
    except (AttributeError, OSError):
        return False


def window_is_above(upper_hwnd: int, lower_hwnd: int) -> bool | None:
    """True when ``upper`` is stacked above ``lower``; None when unknown."""
    if not upper_hwnd or not lower_hwnd:
        return None
    if not sys.platform.startswith("win"):
        return None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        # Walk from `lower` towards the top of the z-order.
        hwnd = int(lower_hwnd)
        for _ in range(512):
            hwnd = int(user32.GetWindow(hwnd, GW_HWNDPREV) or 0)
            if not hwnd:
                return False
            if hwnd == int(upper_hwnd):
                return True
        return False
    except (AttributeError, OSError):
        return None


SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
CLR_INVALID = 0xFFFFFFFF


def _virtual_screen() -> tuple[int, int, int, int]:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        metrics = user32.GetSystemMetrics
        return (
            int(metrics(SM_XVIRTUALSCREEN)),
            int(metrics(SM_YVIRTUALSCREEN)),
            int(metrics(SM_CXVIRTUALSCREEN)),
            int(metrics(SM_CYVIRTUALSCREEN)),
        )
    except (AttributeError, OSError):
        return (0, 0, 0, 0)


def desktop_luma_near(
    x: int,
    y: int,
    width: int,
    height: int,
    margin: int = 26,
    per_edge: int = 7,
) -> tuple[float, float] | None:
    """Brightness of the desktop ring just outside a window rect.

    Returns ``(mean, spread)`` in 0-255 units, or None when nothing could be
    sampled. The floater itself covers the pixels behind it, so the surrounding
    desktop is sampled instead: ``mean`` decides whether the frosted panel must
    be light or dark, and ``spread`` tells how busy that background is (a busy
    wallpaper needs a denser glass for the text to stay readable).
    """
    if not sys.platform.startswith("win"):
        return None
    if width <= 0 or height <= 0:
        return None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    except (AttributeError, OSError):
        return None

    left, top = int(x), int(y)
    right, bottom = left + int(width), top + int(height)
    points: list[tuple[int, int]] = []
    offsets = (margin, margin * 2)
    for offset in offsets:
        for step in range(per_edge):
            ratio = (step + 0.5) / per_edge
            points.append((int(left + (right - left) * ratio), top - offset))
            points.append((int(left + (right - left) * ratio), bottom + offset))
            points.append((left - offset, int(top + (bottom - top) * ratio)))
            points.append((right + offset, int(top + (bottom - top) * ratio)))
    # Corners give a better read on a split desktop.
    points.append((left - margin, top - margin))
    points.append((right + margin, top - margin))
    points.append((left - margin, bottom + margin))
    points.append((right + margin, bottom + margin))

    screen_x, screen_y, screen_w, screen_h = _virtual_screen()
    try:
        hdc = user32.GetDC(0)
    except (AttributeError, OSError):
        return None
    if not hdc:
        return None
    total = 0.0
    squares = 0.0
    valid = 0
    try:
        for px, py in points:
            if screen_w and screen_h:
                if not (screen_x <= px < screen_x + screen_w):
                    continue
                if not (screen_y <= py < screen_y + screen_h):
                    continue
            if left <= px < right and top <= py < bottom:
                continue
            color = int(gdi32.GetPixel(hdc, int(px), int(py)))
            if color == CLR_INVALID or color < 0:
                continue
            red = color & 0xFF
            green = (color >> 8) & 0xFF
            blue = (color >> 16) & 0xFF
            luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
            total += luma
            squares += luma * luma
            valid += 1
    finally:
        try:
            user32.ReleaseDC(0, hdc)
        except (AttributeError, OSError):
            pass
    if valid < 4:
        return None
    mean = total / valid
    variance = max(0.0, squares / valid - mean * mean)
    return (mean, variance**0.5)
