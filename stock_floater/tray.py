"""Native Windows tray; callbacks are drained by Tk on its own thread."""
import ctypes as c
from ctypes import wintypes as w
from collections import deque

u = c.WinDLL('user32', use_last_error=True)
s = c.WinDLL('shell32', use_last_error=True)
k = c.WinDLL('kernel32', use_last_error=True)
PROC = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

class WC(c.Structure):
    _fields_ = [('style', w.UINT), ('proc', PROC), ('extra', c.c_int),
                ('window_extra', c.c_int), ('instance', w.HINSTANCE),
                ('icon', w.HICON), ('cursor', w.HANDLE), ('brush', w.HBRUSH),
                ('menu', w.LPCWSTR), ('name', w.LPCWSTR)]

class NID(c.Structure):
    _fields_ = [('size', w.DWORD), ('hwnd', w.HWND), ('id', w.UINT),
                ('flags', w.UINT), ('message', w.UINT), ('icon', w.HICON),
                ('tip', w.WCHAR * 128), ('state', w.DWORD), ('mask', w.DWORD),
                ('info', w.WCHAR * 256), ('version', w.UINT),
                ('title', w.WCHAR * 64), ('info_flags', w.DWORD),
                ('guid', c.c_byte * 16), ('balloon', w.HICON)]

def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, args
    return fn

default = api(u, 'DefWindowProcW', c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
register = api(u, 'RegisterClassW', w.ATOM, c.POINTER(WC))
create = api(u, 'CreateWindowExW', w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR,
             w.DWORD, c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p)
notify = api(s, 'Shell_NotifyIconW', w.BOOL, w.DWORD, c.POINTER(NID))
load = api(u, 'LoadImageW', w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, c.c_int, c.c_int, w.UINT)
destroy = api(u, 'DestroyWindow', w.BOOL, w.HWND)
destroy_icon = api(u, 'DestroyIcon', w.BOOL, w.HICON)
unregister = api(u, 'UnregisterClassW', w.BOOL, w.LPCWSTR, w.HINSTANCE)
module = api(k, 'GetModuleHandleW', w.HMODULE, w.LPCWSTR)
register_message = api(u, 'RegisterWindowMessageW', w.UINT, w.LPCWSTR)
popup = api(u, 'CreatePopupMenu', w.HMENU)
append = api(u, 'AppendMenuW', w.BOOL, w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR)
track = api(u, 'TrackPopupMenu', w.UINT, w.HMENU, w.UINT, c.c_int, c.c_int, c.c_int, w.HWND, c.c_void_p)
destroy_menu = api(u, 'DestroyMenu', w.BOOL, w.HMENU)
foreground = api(u, 'SetForegroundWindow', w.BOOL, w.HWND)
position = api(u, 'GetCursorPos', w.BOOL, c.POINTER(w.POINT))
post = api(u, 'PostMessageW', w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

class TrayIcon:
    MESSAGE = 0x8001

    def __init__(self, icon_path):
        self.events = deque()
        self.hwnd = self.icon = None
        self.ready = False
        self.instance = module(None)
        self.name = 'AStockFloaterTray_' + str(id(self))
        self.restart = register_message('TaskbarCreated')
        self.callback = PROC(self._procedure)
        self.wc = WC(0, self.callback, 0, 0, self.instance, None, None, None, None, self.name)
        if not register(c.byref(self.wc)):
            raise c.WinError(c.get_last_error())
        try:
            self.hwnd = create(0, self.name, self.name, 0, 0, 0, 0, 0, None, None, self.instance, None)
            self.icon = load(None, str(icon_path), 1, 0, 0, 0x10 | 0x40)
            if not self.hwnd or not self.icon:
                raise c.WinError(c.get_last_error())
            self.data = NID()
            self.data.size = c.sizeof(NID)
            self.data.hwnd, self.data.id = self.hwnd, 1
            self.data.flags, self.data.message = 7, self.MESSAGE
            self.data.icon, self.data.tip = self.icon, 'A股盯盘小窗 · 点击恢复，右键菜单'
            if not self.ensure():
                raise OSError('Windows 未能创建托盘图标')
        except Exception:
            self.close()
            raise

    def ensure(self):
        self.ready = bool(notify(1 if self.ready else 0, c.byref(self.data)))
        if not self.ready:
            self.ready = bool(notify(0, c.byref(self.data)))
        return self.ready

    def _procedure(self, hwnd, msg, wp, lp):
        if msg == self.restart and hasattr(self, 'data'):
            self.ready = False
            if not self.ensure():
                self.events.append('show')
        elif msg == self.MESSAGE:
            if lp in (0x202, 0x203):
                self.events.append('show')
            elif lp == 0x205:
                menu = popup()
                try:
                    append(menu, 0, 1, '显示窗口')
                    append(menu, 0, 2, '隐藏窗口')
                    append(menu, 0x800, 0, None)
                    append(menu, 0, 3, '退出')
                    point = w.POINT()
                    position(c.byref(point))
                    foreground(hwnd)
                    selected = track(menu, 0x100 | 2, point.x, point.y, 0, hwnd, None)
                    post(hwnd, 0, 0, 0)
                    if selected in (1, 2, 3):
                        self.events.append({1: 'show', 2: 'hide', 3: 'exit'}[selected])
                finally:
                    destroy_menu(menu)
            return 0
        return default(hwnd, msg, wp, lp)

    def close(self):
        if hasattr(self, 'data'):
            notify(2, c.byref(self.data))
        self.ready = False
        if self.hwnd:
            destroy(self.hwnd)
            self.hwnd = None
        if self.icon:
            destroy_icon(self.icon)
            self.icon = None
        unregister(self.name, self.instance)
