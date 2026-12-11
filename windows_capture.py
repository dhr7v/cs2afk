"""In-memory Windows screen sampling and foreground-only mouse input."""

import ctypes
import sys
from ctypes import wintypes
from typing import NamedTuple


class Target(NamedTuple):
    window: int
    x: int
    y: int


def find_button(pixels, width, height, step):
    """Find a centered solid-green, button-shaped region in a BGRA image."""
    green = set()
    for y in range(0, height, step):
        for x in range(0, width, step):
            i = (y * width + x) * 4
            b, g, r = pixels[i:i + 3]
            if 35 <= r <= 80 and 150 <= g <= 215 and 50 <= b <= 115:
                green.add((x // step, y // step))

    best = None
    while green:
        component = [green.pop()]
        for x, y in component:
            for point in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if point in green:
                    green.remove(point)
                    component.append(point)
        if len(component) < 12:
            continue
        xs = [p[0] for p in component]
        ys = [p[1] for p in component]
        left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
        columns, rows = right - left + 1, bottom - top + 1
        ratio = columns / rows
        fill = len(component) / (columns * rows)
        center_x = (left + right) * step / 2
        center_y = (top + bottom) * step / 2
        if (2 <= ratio <= 12 and fill >= 0.68
                and width * 0.1 <= columns * step <= width * 0.75
                and height * 0.02 <= rows * step <= height * 0.22
                and abs(center_x - width / 2) <= width * 0.16):
            if best is None or len(component) > best[0]:
                best = (len(component), round(center_x), round(center_y))
    return None if best is None else best[1:]


class BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_uint32), ("width", ctypes.c_int32),
        ("height", ctypes.c_int32), ("planes", ctypes.c_uint16),
        ("bit_count", ctypes.c_uint16), ("compression", ctypes.c_uint32),
        ("image_size", ctypes.c_uint32), ("x_pixels_per_meter", ctypes.c_int32),
        ("y_pixels_per_meter", ctypes.c_int32), ("colors_used", ctypes.c_uint32),
        ("colors_important", ctypes.c_uint32),
    ]


class BitmapInfo(ctypes.Structure):
    _fields_ = [("header", BitmapInfoHeader), ("colors", ctypes.c_uint32 * 3)]


class MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_int32), ("dy", ctypes.c_int32),
        ("mouse_data", ctypes.c_uint32), ("flags", ctypes.c_uint32),
        ("time", ctypes.c_uint32), ("extra_info", ctypes.c_size_t),
    ]


class InputUnion(ctypes.Union):
    _fields_ = [("mouse", MouseInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("data", InputUnion)]


class WindowsCapture:
    def __init__(self, dry_run=False):
        if sys.platform != "win32":
            raise RuntimeError("Screen detection requires Windows.")
        self.dry_run = dry_run
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.gdi = ctypes.WinDLL("gdi32", use_last_error=True)
        u, g = self.user, self.gdi
        try:
            u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            if not u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                u.SetProcessDPIAware()
        except AttributeError:
            u.SetProcessDPIAware()
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        u.IsIconic.argtypes = [wintypes.HWND]
        u.GetDC.argtypes = [wintypes.HWND]
        u.GetDC.restype = wintypes.HDC
        u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        u.WindowFromPoint.argtypes = [wintypes.POINT]
        u.WindowFromPoint.restype = wintypes.HWND
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetAncestor.restype = wintypes.HWND
        u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        u.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
        u.SendInput.restype = wintypes.UINT
        g.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g.CreateCompatibleDC.restype = wintypes.HDC
        g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
        g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ
        g.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
        g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                                ctypes.c_void_p, ctypes.POINTER(BitmapInfo), wintypes.UINT]
        g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g.DeleteDC.argtypes = [wintypes.HDC]

    def _foreground(self):
        window = self.user.GetForegroundWindow()
        if not window or self.user.IsIconic(window):
            return None
        title = ctypes.create_unicode_buffer(256)
        self.user.GetWindowTextW(window, title, len(title))
        if title.value != "Counter-Strike 2":
            return None
        rect, origin = wintypes.RECT(), wintypes.POINT(0, 0)
        if not self.user.GetClientRect(window, ctypes.byref(rect)):
            raise OSError("Unable to read the CS2 window size.")
        if not self.user.ClientToScreen(window, ctypes.byref(origin)):
            raise OSError("Unable to locate the CS2 window.")
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width < 400 or height < 300 or width > 10000 or height > 10000:
            raise RuntimeError("Unsupported CS2 window dimensions.")
        return window, origin.x, origin.y, width, height

    def _capture(self, x, y, width, height):
        u, g = self.user, self.gdi
        screen = u.GetDC(None)
        if not screen:
            raise OSError("Unable to access the screen.")
        dc = bitmap = old = None
        try:
            dc = g.CreateCompatibleDC(screen)
            bitmap = g.CreateCompatibleBitmap(screen, width, height)
            if not dc or not bitmap:
                raise OSError("Unable to allocate the screen sample.")
            old = g.SelectObject(dc, bitmap)
            if not old or old == ctypes.c_void_p(-1).value:
                old = None
                raise OSError("Unable to select the screen sample.")
            if not g.BitBlt(dc, 0, 0, width, height, screen, x, y, 0x00CC0020):
                raise OSError("Unable to read the screen sample.")
            g.SelectObject(dc, old)
            old = None
            info = BitmapInfo()
            info.header.size = ctypes.sizeof(BitmapInfoHeader)
            info.header.width = width
            info.header.height = -height
            info.header.planes = 1
            info.header.bit_count = 32
            pixels = (ctypes.c_ubyte * (width * height * 4))()
            if g.GetDIBits(dc, bitmap, 0, height, pixels, ctypes.byref(info), 0) != height:
                raise OSError("Unable to decode the screen sample.")
            return pixels
        finally:
            if old and dc:
                g.SelectObject(dc, old)
            if bitmap:
                g.DeleteObject(bitmap)
            if dc:
                g.DeleteDC(dc)
            u.ReleaseDC(None, screen)

    def _point_is_game(self, window, x, y):
        point_window = self.user.WindowFromPoint(wintypes.POINT(x, y))
        return bool(point_window and self.user.GetAncestor(point_window, 2) == window)

    def probe(self):
        foreground = self._foreground()
        if foreground is None:
            return None
        window, x, y, width, height = foreground
        left, top = x + int(width * 0.2), y + int(height * 0.2)
        sample_width, sample_height = int(width * 0.6), int(height * 0.55)
        if sample_width * sample_height > 12_000_000:
            raise RuntimeError("The CS2 window is too large to sample safely.")
        pixels = self._capture(left, top, sample_width, sample_height)
        point = find_button(pixels, sample_width, sample_height, max(3, height // 180))
        if point is None or self.user.GetForegroundWindow() != window:
            return None
        target = Target(window, left + point[0], top + point[1])
        return target if self._point_is_game(*target) else None

    def click(self, target):
        if self.user.GetForegroundWindow() != target.window or not self._point_is_game(*target):
            raise RuntimeError("CS2 is no longer the foreground window at the target.")
        if self.dry_run:
            return
        if not self.user.SetCursorPos(target.x, target.y):
            raise OSError("Windows could not move the cursor.")
        if self.user.GetForegroundWindow() != target.window or not self._point_is_game(*target):
            raise RuntimeError("CS2 lost focus before the click.")
        inputs = (Input * 2)(
            Input(0, InputUnion(mouse=MouseInput(0, 0, 0, 0x0002, 0, 0))),
            Input(0, InputUnion(mouse=MouseInput(0, 0, 0, 0x0004, 0, 0))),
        )
        sent = self.user.SendInput(2, inputs, ctypes.sizeof(Input))
        if sent != 2:
            if sent == 1:
                self.user.SendInput(1, ctypes.byref(inputs[1]), ctypes.sizeof(Input))
            raise OSError(f"Windows accepted {sent} of 2 mouse events.")
