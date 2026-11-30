"""
RGB / Hex picker overlay for Windows (v2).

* Shows the color of the pixel under the mouse in a small always-on-top box
  at the bottom-right corner of the screen.
* Press Ctrl+C anywhere: the HEX value (e.g. #FF8800) is copied to the clipboard.
* Hold Alt: a circular magnifier appears on the mouse. The screen is frozen
  while Alt is held (a snapshot is taken when you press it), and the readout
  uses that snapshot.
* Right-click the box to quit.

No third-party packages and no tkinter needed -- only the standard library.
"""

import ctypes
import sys
import time
from ctypes import wintypes

if sys.platform != "win32":
    sys.exit("This version only works on Windows.")

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
MARGIN = 16           # gap between the box and the screen / taskbar edge (px at 100% scale)
INTERVAL_MS = 16      # refresh rate
MAGNIFIER_VK = 0x12   # key that shows the magnifier: 0x12 = Alt, 0x10 = Shift, 0x11 = Ctrl
LENS_PIXELS = 21      # how many screen pixels the magnifier shows across (odd number)
ZOOM = 8              # magnification (at 100% display scaling)
COPY_DELAY = 0.10     # seconds to wait so our copy lands after the active app's own Ctrl+C
COPIED_FLASH = 1.0    # how long the "Copied!" label stays visible (seconds)

# --------------------------------------------------------------------------
# DPI awareness, so cursor coordinates match real screen pixels
# --------------------------------------------------------------------------
user32 = ctypes.WinDLL("user32")
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

try:
    SCALE = user32.GetDpiForSystem() / 96.0
except Exception:
    SCALE = 1.0

# --------------------------------------------------------------------------
# Win32 types and function signatures
# --------------------------------------------------------------------------
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", wintypes.HDC),
        ("fErase", wintypes.BOOL),
        ("rcPaint", wintypes.RECT),
        ("fRestore", wintypes.BOOL),
        ("fIncUpdate", wintypes.BOOL),
        ("rgbReserved", ctypes.c_byte * 32),
    ]


def declare(fn, restype, *argtypes):
    fn.restype = restype
    fn.argtypes = list(argtypes)


P = ctypes.POINTER
INT = ctypes.c_int

# user32
declare(user32.DefWindowProcW, LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
declare(user32.RegisterClassW, wintypes.ATOM, P(WNDCLASSW))
declare(user32.CreateWindowExW, wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
        wintypes.DWORD, INT, INT, INT, INT,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
declare(user32.ShowWindow, wintypes.BOOL, wintypes.HWND, INT)
declare(user32.DestroyWindow, wintypes.BOOL, wintypes.HWND)
declare(user32.PostQuitMessage, None, INT)
declare(user32.GetMessageW, wintypes.BOOL, P(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
declare(user32.TranslateMessage, wintypes.BOOL, P(wintypes.MSG))
declare(user32.DispatchMessageW, LRESULT, P(wintypes.MSG))
declare(user32.SetTimer, ctypes.c_size_t, wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p)
declare(user32.InvalidateRect, wintypes.BOOL, wintypes.HWND, ctypes.c_void_p, wintypes.BOOL)
declare(user32.BeginPaint, wintypes.HDC, wintypes.HWND, P(PAINTSTRUCT))
declare(user32.EndPaint, wintypes.BOOL, wintypes.HWND, P(PAINTSTRUCT))
declare(user32.FillRect, INT, wintypes.HDC, P(wintypes.RECT), wintypes.HBRUSH)
declare(user32.FrameRect, INT, wintypes.HDC, P(wintypes.RECT), wintypes.HBRUSH)
declare(user32.DrawTextW, INT, wintypes.HDC, wintypes.LPCWSTR, INT, P(wintypes.RECT), wintypes.UINT)
declare(user32.GetCursorPos, wintypes.BOOL, P(wintypes.POINT))
declare(user32.LoadCursorW, wintypes.HANDLE, wintypes.HINSTANCE, ctypes.c_void_p)
declare(user32.GetDC, wintypes.HDC, wintypes.HWND)
declare(user32.ReleaseDC, INT, wintypes.HWND, wintypes.HDC)
declare(user32.GetSystemMetrics, INT, INT)
declare(user32.SystemParametersInfoW, wintypes.BOOL, wintypes.UINT, wintypes.UINT, P(wintypes.RECT), wintypes.UINT)
declare(user32.SetWindowPos, wintypes.BOOL, wintypes.HWND, wintypes.HWND, INT, INT, INT, INT, wintypes.UINT)
declare(user32.SetWindowRgn, INT, wintypes.HWND, wintypes.HRGN, wintypes.BOOL)
declare(user32.SetLayeredWindowAttributes, wintypes.BOOL, wintypes.HWND, wintypes.DWORD, wintypes.BYTE, wintypes.DWORD)
declare(user32.GetAsyncKeyState, ctypes.c_short, INT)
declare(user32.OpenClipboard, wintypes.BOOL, wintypes.HWND)
declare(user32.EmptyClipboard, wintypes.BOOL)
declare(user32.SetClipboardData, wintypes.HANDLE, wintypes.UINT, wintypes.HANDLE)
declare(user32.CloseClipboard, wintypes.BOOL)

# gdi32
declare(gdi32.GetPixel, wintypes.DWORD, wintypes.HDC, INT, INT)
declare(gdi32.CreateSolidBrush, wintypes.HBRUSH, wintypes.DWORD)
declare(gdi32.CreatePen, wintypes.HPEN, INT, INT, wintypes.DWORD)
declare(gdi32.GetStockObject, wintypes.HGDIOBJ, INT)
declare(gdi32.Ellipse, wintypes.BOOL, wintypes.HDC, INT, INT, INT, INT)
declare(gdi32.CreateEllipticRgn, wintypes.HRGN, INT, INT, INT, INT)
declare(gdi32.CreateFontW, wintypes.HFONT,
        INT, INT, INT, INT, INT,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR)
declare(gdi32.SelectObject, wintypes.HGDIOBJ, wintypes.HDC, wintypes.HGDIOBJ)
declare(gdi32.DeleteObject, wintypes.BOOL, wintypes.HGDIOBJ)
declare(gdi32.CreateCompatibleDC, wintypes.HDC, wintypes.HDC)
declare(gdi32.CreateCompatibleBitmap, wintypes.HBITMAP, wintypes.HDC, INT, INT)
declare(gdi32.DeleteDC, wintypes.BOOL, wintypes.HDC)
declare(gdi32.BitBlt, wintypes.BOOL, wintypes.HDC, INT, INT, INT, INT,
        wintypes.HDC, INT, INT, wintypes.DWORD)
declare(gdi32.StretchBlt, wintypes.BOOL, wintypes.HDC, INT, INT, INT, INT,
        wintypes.HDC, INT, INT, INT, INT, wintypes.DWORD)
declare(gdi32.SetStretchBltMode, INT, wintypes.HDC, INT)
declare(gdi32.SetTextColor, wintypes.DWORD, wintypes.HDC, wintypes.DWORD)
declare(gdi32.SetBkMode, INT, wintypes.HDC, INT)

# kernel32
declare(kernel32.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR)
declare(kernel32.GlobalAlloc, wintypes.HGLOBAL, wintypes.UINT, ctypes.c_size_t)
declare(kernel32.GlobalLock, wintypes.LPVOID, wintypes.HGLOBAL)
declare(kernel32.GlobalUnlock, wintypes.BOOL, wintypes.HGLOBAL)
declare(kernel32.GlobalFree, wintypes.HGLOBAL, wintypes.HGLOBAL)

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
WM_DESTROY, WM_PAINT, WM_ERASEBKGND = 0x0002, 0x000F, 0x0014
WM_TIMER, WM_RBUTTONUP = 0x0113, 0x0205
WS_POPUP = 0x80000000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x00000008, 0x00000080, 0x08000000
WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x00080000, 0x00000020
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SWP_NOSIZE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0001, 0x0010, 0x0040
HWND_TOPMOST = -1
LWA_ALPHA = 0x00000002
SRCCOPY = 0x00CC0020
COLORONCOLOR = 3       # crisp, un-smoothed pixels when magnifying
NULL_BRUSH = 5
DT_NOPREFIX = 0x0800
CLR_INVALID = 0xFFFFFFFF
VK_CONTROL, VK_C = 0x11, 0x43
CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002
CLASS_MAIN, CLASS_LENS = "RGBHexPickerOverlay", "RGBHexPickerLens"


def px(value):
    return int(value * SCALE)


# --------------------------------------------------------------------------
# Layout (computed once)
# --------------------------------------------------------------------------
W, H = px(320), px(92)
PAD = px(10)
SWATCH_W = px(60)

ZOOM_PX = max(2, round(ZOOM * SCALE))   # on-screen size of one magnified pixel
HALF = LENS_PIXELS // 2
DIAM = LENS_PIXELS * ZOOM_PX            # magnifier diameter

work = wintypes.RECT()
if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0):  # SPI_GETWORKAREA
    work.right = user32.GetSystemMetrics(0)
    work.bottom = user32.GetSystemMetrics(1)
WIN_X = work.right - W - px(MARGIN)    # bottom-right, above the taskbar
WIN_Y = work.bottom - H - px(MARGIN)

# --------------------------------------------------------------------------
# Shared GDI objects and state
# --------------------------------------------------------------------------
screen_dc = user32.GetDC(None)
snap_dc = gdi32.CreateCompatibleDC(screen_dc)       # holds the frozen screen while Alt is down
bg_brush = gdi32.CreateSolidBrush(0x202020)
border_brush = gdi32.CreateSolidBrush(0x909090)
white_brush = gdi32.CreateSolidBrush(0xFFFFFF)
black_brush = gdi32.CreateSolidBrush(0x000000)
font = gdi32.CreateFontW(-px(18), 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 4, 49, "Consolas")

wins = {}   # "main" and "lens" window handles

# Latest reading. "colorref" is a Windows COLORREF: 0x00BBGGRR.
state = {"colorref": 0, "x": 0, "y": 0, "copied_until": 0.0}
# Magnifier: snapshot of the whole virtual screen, taken when the key goes down.
mag = {"active": False, "bmp": None, "old": None, "ox": 0, "oy": 0, "w": 0, "h": 0, "pos": None}
# Ctrl+C edge detection and the copy that is waiting to happen.
keys = {"ctrl_c": False, "pending": None, "pending_at": 0.0}


def rgb_of(colorref):
    return colorref & 0xFF, (colorref >> 8) & 0xFF, (colorref >> 16) & 0xFF


def key_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


# --------------------------------------------------------------------------
# Clipboard
# --------------------------------------------------------------------------
def copy_text(hwnd, text):
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    for _ in range(10):                      # the clipboard may be busy for a moment
        if user32.OpenClipboard(hwnd):
            break
        time.sleep(0.01)
    else:
        return False
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            return False
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            kernel32.GlobalFree(handle)
            return False
        ctypes.memmove(ptr, data, size)
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            return False
        return True
    finally:
        user32.CloseClipboard()


# --------------------------------------------------------------------------
# Magnifier snapshot
# --------------------------------------------------------------------------
def start_magnifier():
    ox, oy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)   # virtual-screen origin
    w, h = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)     # virtual-screen size
    bmp = gdi32.CreateCompatibleBitmap(screen_dc, w, h)
    if not bmp:
        return
    mag["old"] = gdi32.SelectObject(snap_dc, bmp)
    gdi32.BitBlt(snap_dc, 0, 0, w, h, screen_dc, ox, oy, SRCCOPY)
    mag.update(active=True, bmp=bmp, ox=ox, oy=oy, w=w, h=h, pos=None)


def stop_magnifier():
    if wins.get("lens"):
        user32.ShowWindow(wins["lens"], SW_HIDE)
    gdi32.SelectObject(snap_dc, mag["old"])
    gdi32.DeleteObject(mag["bmp"])
    mag.update(active=False, bmp=None, old=None, pos=None)


# --------------------------------------------------------------------------
# Drawing
# --------------------------------------------------------------------------
def paint_box(hwnd):
    ps = PAINTSTRUCT()
    hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))

    # Draw into an off-screen bitmap first to avoid flicker.
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
    old_bmp = gdi32.SelectObject(mem, bmp)

    user32.FillRect(mem, ctypes.byref(wintypes.RECT(0, 0, W, H)), bg_brush)

    # Color swatch with a thin border
    sw = wintypes.RECT(PAD, PAD, PAD + SWATCH_W, H - PAD)
    bd = px(2)
    outer = wintypes.RECT(sw.left - bd, sw.top - bd, sw.right + bd, sw.bottom + bd)
    user32.FillRect(mem, ctypes.byref(outer), border_brush)
    color_brush = gdi32.CreateSolidBrush(state["colorref"])
    user32.FillRect(mem, ctypes.byref(sw), color_brush)
    gdi32.DeleteObject(color_brush)

    # Text
    r, g, b = rgb_of(state["colorref"])
    copied = state["copied_until"] > time.monotonic()
    lines = [
        f"RGB: {r}, {g}, {b}",
        f"HEX: #{r:02X}{g:02X}{b:02X}" + ("  Copied!" if copied else ""),
        f"Pos: ({state['x']}, {state['y']})",
    ]
    old_font = gdi32.SelectObject(mem, font)
    gdi32.SetBkMode(mem, 1)  # TRANSPARENT
    gdi32.SetTextColor(mem, 0xFFFFFF)
    text_rect = wintypes.RECT(PAD * 2 + SWATCH_W, PAD + px(3), W - PAD, H - PAD)
    user32.DrawTextW(mem, "\n".join(lines), -1, ctypes.byref(text_rect), DT_NOPREFIX)
    gdi32.SelectObject(mem, old_font)

    gdi32.BitBlt(hdc, 0, 0, W, H, mem, 0, 0, SRCCOPY)

    gdi32.SelectObject(mem, old_bmp)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.EndPaint(hwnd, ctypes.byref(ps))


def draw_ring(mem, width, color, inset):
    pen = gdi32.CreatePen(0, width, color)   # PS_SOLID
    old_pen = gdi32.SelectObject(mem, pen)
    gdi32.Ellipse(mem, inset, inset, DIAM - inset, DIAM - inset)
    gdi32.SelectObject(mem, old_pen)
    gdi32.DeleteObject(pen)


def paint_lens(hwnd):
    ps = PAINTSTRUCT()
    hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))

    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, DIAM, DIAM)
    old_bmp = gdi32.SelectObject(mem, bmp)

    user32.FillRect(mem, ctypes.byref(wintypes.RECT(0, 0, DIAM, DIAM)), bg_brush)

    # Magnified pixels around the cursor, taken from the frozen snapshot.
    pos = mag["pos"]
    if mag["active"] and pos:
        cx, cy = pos[0] - mag["ox"], pos[1] - mag["oy"]
        x0, y0 = cx - HALF, cy - HALF
        ix0, iy0 = max(x0, 0), max(y0, 0)
        ix1, iy1 = min(x0 + LENS_PIXELS, mag["w"]), min(y0 + LENS_PIXELS, mag["h"])
        if ix1 > ix0 and iy1 > iy0:   # only the part that is actually on screen
            gdi32.SetStretchBltMode(mem, COLORONCOLOR)
            gdi32.StretchBlt(
                mem,
                (ix0 - x0) * ZOOM_PX, (iy0 - y0) * ZOOM_PX,
                (ix1 - ix0) * ZOOM_PX, (iy1 - iy0) * ZOOM_PX,
                snap_dc, ix0, iy0, ix1 - ix0, iy1 - iy0, SRCCOPY,
            )

    # Frame around the center pixel (black + white so it shows on any color)
    c = HALF * ZOOM_PX
    user32.FrameRect(mem, ctypes.byref(wintypes.RECT(c - 1, c - 1, c + ZOOM_PX + 1, c + ZOOM_PX + 1)), black_brush)
    user32.FrameRect(mem, ctypes.byref(wintypes.RECT(c, c, c + ZOOM_PX, c + ZOOM_PX)), white_brush)

    # Circular border: thick dark ring, thin white ring just inside it
    old_brush = gdi32.SelectObject(mem, gdi32.GetStockObject(NULL_BRUSH))
    b1, b2 = px(5), px(2)
    draw_ring(mem, b1, 0x202020, b1 // 2)
    draw_ring(mem, b2, 0xFFFFFF, b1 + b2 // 2)
    gdi32.SelectObject(mem, old_brush)

    gdi32.BitBlt(hdc, 0, 0, DIAM, DIAM, mem, 0, 0, SRCCOPY)

    gdi32.SelectObject(mem, old_bmp)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.EndPaint(hwnd, ctypes.byref(ps))


# --------------------------------------------------------------------------
# Main tick
# --------------------------------------------------------------------------
def on_timer(hwnd):
    now = time.monotonic()
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))

    # Alt (or whichever key is configured) toggles the magnifier.
    magnify = key_down(MAGNIFIER_VK)
    if magnify and not mag["active"]:
        start_magnifier()
    elif not magnify and mag["active"]:
        stop_magnifier()

    # Read the color. While magnifying, read from the frozen snapshot.
    over_box = WIN_X <= pt.x < WIN_X + W and WIN_Y <= pt.y < WIN_Y + H
    if not over_box:                  # over the box itself: keep the last reading
        if mag["active"]:
            colorref = gdi32.GetPixel(snap_dc, pt.x - mag["ox"], pt.y - mag["oy"])
        else:
            colorref = gdi32.GetPixel(screen_dc, pt.x, pt.y)
        if colorref != CLR_INVALID and \
                (colorref, pt.x, pt.y) != (state["colorref"], state["x"], state["y"]):
            state.update(colorref=colorref, x=pt.x, y=pt.y)
            user32.InvalidateRect(hwnd, None, False)

    # Magnifier follows the cursor, centered on it.
    if mag["active"] and mag["pos"] != (pt.x, pt.y):
        mag["pos"] = (pt.x, pt.y)
        user32.SetWindowPos(
            wins["lens"], HWND_TOPMOST, pt.x - DIAM // 2, pt.y - DIAM // 2, 0, 0,
            SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
        user32.InvalidateRect(wins["lens"], None, False)

    # Ctrl+C: remember the HEX at the moment of the key press ...
    ctrl_c = key_down(VK_CONTROL) and key_down(VK_C)
    if ctrl_c and not keys["ctrl_c"]:
        r, g, b = rgb_of(state["colorref"])
        keys["pending"] = f"#{r:02X}{g:02X}{b:02X}"
        keys["pending_at"] = now + COPY_DELAY
    keys["ctrl_c"] = ctrl_c

    # ... and copy it a moment later, so it lands after the active app's own copy.
    if keys["pending"] and now >= keys["pending_at"]:
        text, keys["pending"] = keys["pending"], None
        if copy_text(hwnd, text):
            state["copied_until"] = now + COPIED_FLASH
            user32.InvalidateRect(hwnd, None, False)

    if state["copied_until"] and now >= state["copied_until"]:
        state["copied_until"] = 0.0
        user32.InvalidateRect(hwnd, None, False)


@WNDPROC
def wnd_proc(hwnd, msg, wparam, lparam):
    if msg == WM_TIMER:
        on_timer(hwnd)
        return 0
    if msg == WM_PAINT:
        paint_box(hwnd)
        return 0
    if msg == WM_ERASEBKGND:
        return 1
    if msg == WM_RBUTTONUP:          # right-click closes the box
        user32.DestroyWindow(hwnd)
        return 0
    if msg == WM_DESTROY:
        user32.PostQuitMessage(0)
        return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


@WNDPROC
def lens_proc(hwnd, msg, wparam, lparam):
    if msg == WM_PAINT:
        paint_lens(hwnd)
        return 0
    if msg == WM_ERASEBKGND:
        return 1
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def register_class(name, proc, hinst):
    wc = WNDCLASSW()
    wc.lpfnWndProc = proc
    wc.hInstance = hinst
    wc.hCursor = user32.LoadCursorW(None, 32512)  # IDC_ARROW
    wc.lpszClassName = name
    if not user32.RegisterClassW(ctypes.byref(wc)):
        raise ctypes.WinError()


def main():
    hinst = kernel32.GetModuleHandleW(None)
    register_class(CLASS_MAIN, wnd_proc, hinst)
    register_class(CLASS_LENS, lens_proc, hinst)

    # Magnifier window: round, click-through, hidden until the key is held.
    lens = user32.CreateWindowExW(
        WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TRANSPARENT,
        CLASS_LENS, "Magnifier", WS_POPUP,
        0, 0, DIAM, DIAM, None, None, hinst, None,
    )
    if not lens:
        raise ctypes.WinError()
    user32.SetLayeredWindowAttributes(lens, 0, 255, LWA_ALPHA)
    user32.SetWindowRgn(lens, gdi32.CreateEllipticRgn(0, 0, DIAM + 1, DIAM + 1), True)
    wins["lens"] = lens

    # Readout box at the bottom-right corner.
    hwnd = user32.CreateWindowExW(
        WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
        CLASS_MAIN, "RGB picker", WS_POPUP,
        WIN_X, WIN_Y, W, H, None, None, hinst, None,
    )
    if not hwnd:
        raise ctypes.WinError()
    wins["main"] = hwnd

    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    user32.SetTimer(hwnd, 1, INTERVAL_MS, None)

    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    try:
        main()
    finally:
        if mag["active"]:
            stop_magnifier()
        gdi32.DeleteDC(snap_dc)
        user32.ReleaseDC(None, screen_dc)
        for obj in (font, bg_brush, border_brush, white_brush, black_brush):
            gdi32.DeleteObject(obj)