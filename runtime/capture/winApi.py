"""Windows calls for the capture window (ctypes only, standard library): the window in front, the clipboard
(text, files, picture), a picture of a window (Windows Graphics Capture, then PrintWindow), the address of a
Chromium browser tab (UI Automation), and the popup's own window (DWM corners, dark caption, placement).

Every function fails quietly (None or {}): a missing source never
stops a capture. PNG helpers (pngInfo, dibToPng) are pure and work on every system.
"""

import re
import struct
import sys
import time
import uuid
import zlib
from pathlib import Path

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
IMAGE_PIXEL_LIMIT = 16_777_216  # decoded pixels
IMAGE_LIMIT = 64 * 1024 * 1024  # bytes taken from the clipboard
WGC_TIMEOUT = 2.5
# Process name -> UI Automation class of the address bar (Chromium browsers; Brave subclasses it).
CHROMIUM = {"chrome": "OmniboxViewViews", "msedge": "OmniboxViewViews", "chromium": "OmniboxViewViews",
            "brave": "BraveOmniboxViewViews", "vivaldi": "OmniboxViewViews"}
BROWSER_NAMES = {"chrome": "Google Chrome", "msedge": "Microsoft Edge", "chromium": "Chromium", "brave": "Brave",
                 "vivaldi": "Vivaldi"}
WINDOWS = sys.platform == "win32"


# ---------------------------------------------------------------- PNG (pure)

def pngInfo(data) -> tuple[int, int, int] | None:
    """(width, height, end offset) of a complete PNG at the start of data, else None. Every CRC is checked."""
    if not isinstance(data, (bytes, bytearray, memoryview)) or len(data) > IMAGE_LIMIT:
        return None
    view = memoryview(data)
    if bytes(view[:8]) != PNG_MAGIC:
        return None
    position, size, pixels = 8, None, False
    while position + 12 <= len(view):
        end = position + 12 + int.from_bytes(view[position:position + 4], "big")
        kind = bytes(view[position + 4:position + 8])
        if end > len(view) or zlib.crc32(view[position + 4:end - 4]) != int.from_bytes(view[end - 4:end], "big"):
            return None
        if size is None:
            if kind != b"IHDR" or end - position != 25:
                return None
            size = (int.from_bytes(view[position + 8:position + 12], "big"),
                    int.from_bytes(view[position + 12:position + 16], "big"))
            if not (0 < size[0] and 0 < size[1] and size[0] * size[1] <= IMAGE_PIXEL_LIMIT):
                return None
        elif kind == b"IHDR":
            return None
        elif kind == b"IDAT":
            pixels = True
        elif kind == b"IEND":
            return (size[0], size[1], end) if pixels and end - position == 12 else None
        position = end
    return None


def _chunk(kind: bytes, body: bytes) -> bytes:
    return len(body).to_bytes(4, "big") + kind + body + zlib.crc32(body, zlib.crc32(kind)).to_bytes(4, "big")


def dibToPng(data: bytes, level: int = 2) -> tuple[bytes, int, int] | None:
    """Packed DIB (header, optional masks and colour table, pixels) -> (PNG, width, height); opaque RGB.
    24 and 32 bits, BI_RGB and byte-aligned BI_BITFIELDS, bottom-up and top-down rows. None for other layouts."""
    if len(data) < 40:
        return None
    header, width, height, _planes, bits, compression = struct.unpack_from("<IiiHHI", data, 0)
    used = struct.unpack_from("<I", data, 32)[0]
    rows = abs(height)
    if not (40 <= header <= len(data) and 0 < width <= 65535 and 0 < rows <= 65535
            and width * rows <= IMAGE_PIXEL_LIMIT and bits in (24, 32) and used <= 256):
        return None
    step, start, stride = bits // 8, header + used * 4, (width * bits + 31) // 32 * 4
    red, green, blue = 2, 1, 0
    if compression == 3:  # BI_BITFIELDS
        if bits != 32 or 40 < header < 52 or len(data) < 52:
            return None
        masks = struct.unpack_from("<III", data, 40)
        order = [{0xFF: 0, 0xFF00: 1, 0xFF0000: 2, 0xFF000000: 3}.get(m) for m in masks]
        if None in order or len(set(order)) != 3:
            return None
        red, green, blue = order
        if header == 40 or (data[header:header + 12] == data[40:52] and len(data) >= start + 12 + stride * rows):
            start += 12
    elif compression != 0:
        return None
    if len(data) < start + stride * rows:
        return None
    line = bytearray(1 + width * 3)
    packer = zlib.compressobj(level)
    packed = []
    for index in range(rows):
        at = start + (index if height < 0 else rows - 1 - index) * stride
        row = data[at:at + width * step]
        line[1::3], line[2::3], line[3::3] = row[red::step], row[green::step], row[blue::step]
        packed.append(packer.compress(line))
    packed.append(packer.flush())
    head = struct.pack(">IIBBBBB", width, rows, 8, 2, 0, 0, 0)
    png = PNG_MAGIC + _chunk(b"IHDR", head) + _chunk(b"IDAT", b"".join(packed)) + _chunk(b"IEND", b"")
    return png, width, rows


PROFILE_FOLDERS = {"chrome": "Google/Chrome", "msedge": "Microsoft/Edge", "brave": "BraveSoftware/Brave-Browser",
                   "vivaldi": "Vivaldi", "chromium": "Chromium"}
_profiles: dict = {}


def profileNames(app: str) -> list[str]:
    """The browser's profile names (its 'Local State' file), longest first: Edge puts one in every title."""
    app = (app or "").lower()
    if app not in _profiles:
        import json
        import os
        names = set()
        folder = PROFILE_FOLDERS.get(app)
        if folder and os.environ.get("LOCALAPPDATA"):
            try:
                state = Path(os.environ["LOCALAPPDATA"]) / folder / "User Data" / "Local State"
                cache = json.loads(state.read_text(encoding="utf-8")).get("profile", {}).get("info_cache", {})
                for info in cache.values():
                    names.update(v for k, v in info.items() if k in ("name", "shortcut_name") and isinstance(v, str) and v)
            except (OSError, ValueError, AttributeError):
                pass
        _profiles[app] = sorted(names, key=len, reverse=True)
    return _profiles[app]


def pageTitle(windowTitle: str, app: str, profiles: list[str] | None = None) -> str:
    """The page title from a browser window title: ' - Microsoft Edge', Edge's tab count and the browser profile
    name removed. profiles: for tests (default: read from the browser)."""
    title = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", str(windowTitle or "")).strip()  # Edge: 'Microsoft\u200b Edge'
    brand = BROWSER_NAMES.get((app or "").lower())
    if brand:
        title = re.sub(r"\s+[-\u2013\u2014]\s+" + re.escape(brand) + r"(?:\s+[-\u2013\u2014]\s+.+)?$", "", title,
                       flags=re.I)
        for name in profileNames(app) if profiles is None else profiles:
            if title.endswith(" - " + name):
                title = title[:-len(name) - 3]
                break
        title = re.sub(r"\s+and \d+ more pages?$", "", title.strip())  # Edge: tab count
    return title.strip()


def tabUrl(value: str | None) -> str | None:
    """An address bar text as a link. Chromium hides 'https://' (and 'www.'): a bare host/path gets https://.
    Searches, spaces and other schemes give None."""
    value = (value or "").strip()
    if not value or re.search(r"\s|\\", value):
        return None
    if re.match(r"^https?://", value, re.I):
        return value
    if re.match(r"^[a-z][a-z0-9+.-]*:(?!\d+(?:[/?#]|$))", value, re.I):
        return None  # chrome://, edge://, file://, about:blank (host:port is not a scheme)
    host = value.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].rsplit(":", 1)[0].lower()
    if host != "localhost" and ("." not in host or host.startswith(".") or "@" in host):
        return None
    local = host == "localhost" or re.fullmatch(r"(127|10|192\.168|172\.(1[6-9]|2\d|3[01]))(\.\d+)+", host)
    return ("http://" if local else "https://") + value


def clean(text) -> str:
    """Window text is raw UTF-16: a lone surrogate half becomes U+FFFD."""
    if not isinstance(text, str):
        return ""
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


# ---------------------------------------------------------------- the window in front

def foreground() -> dict:
    """{app, title, hwnd, pid} of the window in front, {} on failure."""
    if not WINDOWS:
        return {}
    import ctypes
    from ctypes import wintypes
    try:
        user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        kernel32.OpenProcess.argtypes, kernel32.OpenProcess.restype = \
            [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = \
            [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        window = user32.GetForegroundWindow()
        if not window:
            return {}
        length = user32.GetWindowTextLengthW(window)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(window, buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        name = ""
        process = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if process:
            try:
                size = wintypes.DWORD(1024)
                path = ctypes.create_unicode_buffer(1024)
                if kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
                    name = clean(Path(path.value).stem)
            finally:
                kernel32.CloseHandle(process)
        return {"app": name, "title": clean(buffer.value), "hwnd": int(window), "pid": pid.value}
    except Exception:
        return {}


# ---------------------------------------------------------------- clipboard

def clipboardSequence() -> int | None:
    if not WINDOWS:
        return None
    import ctypes
    user32 = ctypes.WinDLL("user32")
    user32.GetClipboardSequenceNumber.restype = ctypes.c_uint32
    return user32.GetClipboardSequenceNumber() or None


def clipboard(tries: int = 6) -> dict | None:
    """{text, files, png, sequence} from the clipboard (png: bytes of a PNG, made from the bitmap if needed).
    None when another program holds the clipboard. Closed before any conversion."""
    if not WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.OpenClipboard.argtypes, user32.OpenClipboard.restype = [wintypes.HWND], wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.RegisterClipboardFormatW.argtypes, user32.RegisterClipboardFormatW.restype = [wintypes.LPCWSTR], wintypes.UINT
    user32.GetClipboardData.argtypes, user32.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
    kernel32.GlobalSize.argtypes, kernel32.GlobalSize.restype = [wintypes.HGLOBAL], ctypes.c_size_t
    kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = [wintypes.HGLOBAL], wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    for attempt in range(tries):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02 * (attempt + 1))
    else:
        return None
    found = {"text": "", "files": [], "png": None, "dib": None}

    def take(code):
        if not code or not user32.IsClipboardFormatAvailable(code):
            return None
        handle = user32.GetClipboardData(code)
        size = kernel32.GlobalSize(handle) if handle else 0
        pointer = kernel32.GlobalLock(handle) if 0 < size <= IMAGE_LIMIT else None
        if not pointer:
            return None
        try:
            return ctypes.string_at(pointer, size)
        finally:
            kernel32.GlobalUnlock(handle)
    try:
        before = clipboardSequence()
        raw = take(13)  # CF_UNICODETEXT
        found["text"] = raw.decode("utf-16-le", "replace").split("\0", 1)[0] if raw else ""
        if user32.IsClipboardFormatAvailable(15):  # CF_HDROP: copied files
            handle = user32.GetClipboardData(15)
            if handle:
                shell32 = ctypes.WinDLL("shell32")
                shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
                shell32.DragQueryFileW.restype = wintypes.UINT
                count = shell32.DragQueryFileW(handle, 0xFFFFFFFF, None, 0)
                for i in range(min(count, 20)):
                    length = shell32.DragQueryFileW(handle, i, None, 0)
                    buf = ctypes.create_unicode_buffer(length + 1)
                    shell32.DragQueryFileW(handle, i, buf, length + 1)
                    found["files"].append(buf.value)
        for name in ("PNG", "image/png"):
            found["png"] = found["png"] or take(user32.RegisterClipboardFormatW(name))
        if not (found["png"] and pngInfo(found["png"])):
            found["png"] = None
            found["dib"] = take(8)  # CF_DIB
        found["sequence"] = clipboardSequence()
        if before != found["sequence"]:
            return None  # changed while reading
    finally:
        user32.CloseClipboard()
    if found["png"]:
        info = pngInfo(found["png"])
        found["png"] = found["png"][:info[2]]
    elif found.get("dib"):
        made = dibToPng(found["dib"])
        found["png"] = made[0] if made else None
    found.pop("dib", None)
    files = []
    for f in found["files"]:
        try:
            if f and Path(f).is_file():
                files.append(f)
        except (OSError, ValueError):
            pass
    found["files"] = files
    return found


# ---------------------------------------------------------------- COM helpers

def _call(obj, slot, types=(), args=(), result="hr"):
    import ctypes as C
    if not obj:
        raise OSError("NULL COM interface")
    restype = C.c_int32 if result == "hr" else (C.c_uint32 if result == "ulong" else None)
    table = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    returned = C.WINFUNCTYPE(restype, C.c_void_p, *types)(table[slot])(obj, *args)
    if result == "hr" and returned < 0:
        raise OSError("COM HRESULT 0x%08X" % (returned & 0xffffffff))
    return returned


def _types():
    import ctypes as C
    from types import SimpleNamespace

    class GUID(C.Structure):
        _fields_ = [("a", C.c_uint32), ("b", C.c_uint16), ("c", C.c_uint16), ("d", C.c_ubyte * 8)]

    class SIZE(C.Structure):
        _fields_ = [("width", C.c_int32), ("height", C.c_int32)]

    class SAMPLE(C.Structure):
        _fields_ = [("Count", C.c_uint32), ("Quality", C.c_uint32)]

    class TEXTURE(C.Structure):
        _fields_ = [("Width", C.c_uint32), ("Height", C.c_uint32), ("MipLevels", C.c_uint32),
                    ("ArraySize", C.c_uint32), ("Format", C.c_uint32), ("SampleDesc", SAMPLE),
                    ("Usage", C.c_uint32), ("BindFlags", C.c_uint32), ("CPUAccessFlags", C.c_uint32),
                    ("MiscFlags", C.c_uint32)]

    class MAPPED(C.Structure):
        _fields_ = [("pData", C.c_void_p), ("RowPitch", C.c_uint32), ("DepthPitch", C.c_uint32)]

    return SimpleNamespace(GUID=GUID, SIZE=SIZE, TEXTURE=TEXTURE, MAPPED=MAPPED)


def _guid(text, cls):
    return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


def _query(obj, iid, T):
    import ctypes as C
    out = C.c_void_p()
    guid = _guid(iid, T.GUID)
    _call(obj, 0, (C.c_void_p, C.POINTER(C.c_void_p)), (C.byref(guid), C.byref(out)))
    if not out:
        raise OSError("NULL QueryInterface result")
    return out


# ---------------------------------------------------------------- window picture: Windows Graphics Capture

IIDS = {
    "IGraphicsCaptureItemInterop": "3628e81b-3cac-4c60-b7f4-23ce0e0c3356",
    "IGraphicsCaptureItem": "79c3f95b-31f7-4ec2-a464-632ef5d30760",
    "IGraphicsCaptureSessionStatics": "2224a540-5974-49aa-b232-0882536f4cb5",
    "IDirect3D11CaptureFramePoolStatics2": "589b103f-6bbc-5df5-a991-02e28b3b66d5",
    "IDirect3DDxgiInterfaceAccess": "a9b3d012-3df2-4ee3-b8d1-8695f457d3c1",
    "IDirect3DDevice": "a37624ab-8d5f-4650-9d3e-9eae3d9bc670",
    "IDXGIDevice": "54ec77fa-1377-44e6-8c32-88fd5f44c84c",
    "ID3D11Texture2D": "6f15aaf2-d208-4e89-9ab4-489535d34f9c",
    "IClosable": "30d5a829-7fa4-4026-83bb-d75bae4ea99e",
}
SLOTS = {"Close": 6, "CreateForWindow": 3, "ItemSize": 7, "IsSupported": 6, "CreateFreeThreaded": 6,
         "TryGetNextFrame": 7, "CreateCaptureSession": 10, "StartCapture": 6, "Surface": 6, "ContentSize": 8,
         "GetInterface": 3, "CreateTexture2D": 5, "GetDesc": 10, "CopyResource": 47, "Map": 14, "Unmap": 15}


class _Scope:
    """Out-pointers registered before calls, released in reverse order (closable ones are Closed first)."""

    def __init__(self, T):
        self.items, self.T = [], T

    def out(self, closable=False):
        import ctypes as C
        pointer = C.c_void_p()
        self.items.append((pointer, closable))
        return pointer

    def own(self, pointer, closable=False):
        self.items.append((pointer, closable))
        return pointer

    def close(self):
        while self.items:
            obj, closable = self.items.pop()
            if not obj:
                continue
            try:
                if closable:
                    closer = None
                    try:
                        closer = _query(obj, IIDS["IClosable"], self.T)
                        _call(closer, SLOTS["Close"])
                    finally:
                        if closer:
                            _call(closer, 2, result="ulong")
            except OSError:
                pass
            finally:
                try:
                    _call(obj, 2, result="ulong")
                except OSError:
                    pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _rows(pointer, pitch, width, height, textureWidth, textureHeight) -> bytes:
    import ctypes as C
    if not pointer or not (0 < width <= textureWidth and 0 < height <= textureHeight):
        raise ValueError("bad frame size")
    if textureWidth * textureHeight > IMAGE_PIXEL_LIMIT or pitch < textureWidth * 4 or pitch * textureHeight > IMAGE_LIMIT * 2:
        raise ValueError("bad frame layout")
    return b"".join(C.string_at(pointer + y * pitch, width * 4) for y in range(height))


class _Wgc:
    """One capture session for one window: multithreaded apartment, free-threaded frame pool."""

    def __init__(self, hwnd):
        self.hwnd, self.started = hwnd, False

    def _factory(self, name, iid):
        import ctypes as C
        string = C.c_void_p()
        out = self.scope.out()
        try:
            self._check(self.combase.WindowsCreateString(name, len(name), C.byref(string)))
            guid = _guid(IIDS[iid], self.T.GUID)
            self._check(self.combase.RoGetActivationFactory(string, C.byref(guid), C.byref(out)))
            if not out:
                raise OSError("NULL activation factory")
            return out
        finally:
            if string:
                self.combase.WindowsDeleteString(string)

    @staticmethod
    def _check(hr):
        if hr < 0:
            raise OSError("WGC HRESULT 0x%08X" % (hr & 0xffffffff))

    def __enter__(self):
        import ctypes as C
        self.T = T = _types()
        self.scope = _Scope(T)
        self.combase = B = C.WinDLL("combase")
        self.d3d = D = C.WinDLL("d3d11")
        void, out = C.c_void_p, C.POINTER(C.c_void_p)
        for function, restype, argtypes in (
                (B.RoInitialize, C.c_int32, [C.c_uint32]), (B.RoUninitialize, None, []),
                (B.WindowsCreateString, C.c_int32, [C.c_wchar_p, C.c_uint32, out]),
                (B.WindowsDeleteString, C.c_int32, [void]),
                (B.RoGetActivationFactory, C.c_int32, [void, C.POINTER(T.GUID), out]),
                (D.D3D11CreateDevice, C.c_int32, [void, C.c_int32, void, C.c_uint32, C.POINTER(C.c_int32), C.c_uint32,
                                                  C.c_uint32, out, C.POINTER(C.c_int32), out]),
                (D.CreateDirect3D11DeviceFromDXGIDevice, C.c_int32, [void, out])):
            function.restype, function.argtypes = restype, argtypes
        try:
            self._check(B.RoInitialize(1))  # multithreaded, S_FALSE included
            self.started = True
            statics = self._factory("Windows.Graphics.Capture.GraphicsCaptureSession", "IGraphicsCaptureSessionStatics")
            available = C.c_ubyte()
            _call(statics, SLOTS["IsSupported"], (C.POINTER(C.c_ubyte),), (C.byref(available),))
            if not available.value:
                raise OSError("WGC unsupported")
            self.device, self.context = self.scope.out(), self.scope.out()
            level = C.c_int32()
            self._check(D.D3D11CreateDevice(None, 1, None, 0x20, None, 0, 7, C.byref(self.device), C.byref(level),
                                            C.byref(self.context)))  # hardware, BGRA support
            dxgi = self.scope.own(_query(self.device, IIDS["IDXGIDevice"], T))
            inspectable = self.scope.out()
            self._check(D.CreateDirect3D11DeviceFromDXGIDevice(dxgi, C.byref(inspectable)))
            rtDevice = self.scope.own(_query(inspectable, IIDS["IDirect3DDevice"], T), True)
            interop = self._factory("Windows.Graphics.Capture.GraphicsCaptureItem", "IGraphicsCaptureItemInterop")
            item = self.scope.out()
            iid = _guid(IIDS["IGraphicsCaptureItem"], T.GUID)
            _call(interop, SLOTS["CreateForWindow"], (void, C.POINTER(T.GUID), out),
                  (self.hwnd, C.byref(iid), C.byref(item)))
            size = T.SIZE()
            _call(item, SLOTS["ItemSize"], (C.POINTER(T.SIZE),), (C.byref(size),))
            if size.width <= 0 or size.height <= 0 or size.width * size.height > IMAGE_PIXEL_LIMIT:
                raise ValueError("window size not supported")
            factory = self._factory("Windows.Graphics.Capture.Direct3D11CaptureFramePool",
                                    "IDirect3D11CaptureFramePoolStatics2")
            self.pool = self.scope.out(True)
            _call(factory, SLOTS["CreateFreeThreaded"], (void, C.c_int32, C.c_int32, T.SIZE, out),
                  (rtDevice, 87, 2, size, C.byref(self.pool)))  # B8G8R8A8, two buffers
            session = self.scope.out(True)
            _call(self.pool, SLOTS["CreateCaptureSession"], (void, out), (item, C.byref(session)))
            _call(session, SLOTS["StartCapture"])
            return self
        except BaseException:
            self.close()
            raise

    def frame(self, timeout):
        import ctypes as C
        T, void, out = self.T, C.c_void_p, C.POINTER(C.c_void_p)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with _Scope(T) as scope:
                frame = scope.out(True)
                _call(self.pool, SLOTS["TryGetNextFrame"], (out,), (C.byref(frame),))
                if not frame:
                    time.sleep(0.01)
                    continue
                size = T.SIZE()
                _call(frame, SLOTS["ContentSize"], (C.POINTER(T.SIZE),), (C.byref(size),))
                surface = scope.out()
                _call(frame, SLOTS["Surface"], (out,), (C.byref(surface),))
                access = scope.own(_query(surface, IIDS["IDirect3DDxgiInterfaceAccess"], T))
                texture = scope.out()
                iid = _guid(IIDS["ID3D11Texture2D"], T.GUID)
                _call(access, SLOTS["GetInterface"], (C.POINTER(T.GUID), out), (C.byref(iid), C.byref(texture)))
                desc = T.TEXTURE()
                _call(texture, SLOTS["GetDesc"], (C.POINTER(T.TEXTURE),), (C.byref(desc),), result="void")
                if (desc.Format != 87 or desc.MipLevels != 1 or desc.ArraySize != 1 or desc.SampleDesc.Count != 1
                        or not 0 < size.width <= desc.Width or not 0 < size.height <= desc.Height
                        or desc.Width * desc.Height > IMAGE_PIXEL_LIMIT):
                    return None
                desc.Usage, desc.BindFlags, desc.CPUAccessFlags, desc.MiscFlags = 3, 0, 0x20000, 0  # staging, CPU read
                staging = scope.out()
                _call(self.device, SLOTS["CreateTexture2D"], (C.POINTER(T.TEXTURE), void, out),
                      (C.byref(desc), None, C.byref(staging)))
                _call(self.context, SLOTS["CopyResource"], (void, void), (staging, texture), result="void")
                mapped = T.MAPPED()
                _call(self.context, SLOTS["Map"], (void, C.c_uint32, C.c_uint32, C.c_uint32, C.POINTER(T.MAPPED)),
                      (staging, 0, 1, 0, C.byref(mapped)))
                try:
                    pixels = _rows(mapped.pData, mapped.RowPitch, size.width, size.height, desc.Width, desc.Height)
                finally:
                    _call(self.context, SLOTS["Unmap"], (void, C.c_uint32), (staging, 0), result="void")
                header = struct.pack("<IiiHHIIiiII", 40, size.width, -size.height, 1, 32, 0, len(pixels), 0, 0, 0, 0)
                return dibToPng(header + pixels)
        return None

    def close(self):
        try:
            self.scope.close()
        finally:
            if self.started:
                self.started = False
                self.combase.RoUninitialize()

    def __exit__(self, *_):
        self.close()


def wgcPng(hwnd: int, timeout: float = WGC_TIMEOUT):
    """(PNG, width, height) of the window's own pixels (also when covered), or None."""
    import ctypes as C
    user = C.WinDLL("user32")
    user.IsWindow.argtypes = user.IsIconic.argtypes = [C.c_void_p]
    if not hwnd or not user.IsWindow(hwnd) or user.IsIconic(hwnd):
        return None
    with _Wgc(hwnd) as session:
        return session.frame(timeout)


def printWindowPng(hwnd: int):
    """PrintWindow fallback (older Windows, WGC refused): (PNG, width, height) or None."""
    import ctypes
    from ctypes import wintypes
    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    handle = ctypes.c_void_p
    user32.GetDC.argtypes, user32.GetDC.restype = [handle], handle
    user32.ReleaseDC.argtypes = [handle, handle]
    user32.IsIconic.argtypes = [handle]
    user32.GetWindowRect.argtypes = [handle, ctypes.POINTER(wintypes.RECT)]
    gdi32.CreateCompatibleDC.argtypes, gdi32.CreateCompatibleDC.restype = [handle], handle
    gdi32.CreateCompatibleBitmap.argtypes, gdi32.CreateCompatibleBitmap.restype = [handle, ctypes.c_int, ctypes.c_int], handle
    gdi32.SelectObject.argtypes, gdi32.SelectObject.restype = [handle, handle], handle
    user32.PrintWindow.argtypes = [handle, handle, wintypes.UINT]
    gdi32.GetDIBits.argtypes = [handle, handle, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p,
                                wintypes.UINT]
    gdi32.DeleteObject.argtypes, gdi32.DeleteDC.argtypes = [handle], [handle]

    class HEADER(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                    ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                    ("image", wintypes.DWORD), ("xppm", wintypes.LONG), ("yppm", wintypes.LONG),
                    ("used", wintypes.DWORD), ("important", wintypes.DWORD)]

    if not hwnd or user32.IsIconic(hwnd):
        return None
    previous = None
    try:
        user32.SetThreadDpiAwarenessContext.argtypes = [handle]
        user32.SetThreadDpiAwarenessContext.restype = handle
        previous = user32.SetThreadDpiAwarenessContext(handle(-4))  # per-monitor v2, this thread only
    except AttributeError:
        pass
    screen = memory = bitmap = None
    try:
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0 or width * height > IMAGE_PIXEL_LIMIT:
            return None
        screen = user32.GetDC(None)
        memory = gdi32.CreateCompatibleDC(screen)
        bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
        if not (screen and memory and bitmap):
            return None
        old = gdi32.SelectObject(memory, bitmap)
        if not old:
            return None
        copied = user32.PrintWindow(hwnd, memory, 2)  # PW_RENDERFULLCONTENT
        gdi32.SelectObject(memory, old)
        if not copied:
            return None
        header = HEADER(size=40, width=width, height=-height, planes=1, bits=32)
        pixels = ctypes.create_string_buffer(width * height * 4)
        if gdi32.GetDIBits(memory, bitmap, 0, height, pixels, ctypes.byref(header), 0) != height:
            return None
        if not pixels.raw.strip(b"\0"):
            return None  # all black: the window draws itself in a way PrintWindow cannot copy
        return dibToPng(bytes(header) + pixels.raw)
    finally:
        if memory:
            gdi32.DeleteDC(memory)
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if screen:
            user32.ReleaseDC(None, screen)
        if previous:
            user32.SetThreadDpiAwarenessContext(previous)


def isDesktop(hwnd: int) -> bool:
    """The desktop or the taskbar: no useful window picture."""
    if not WINDOWS or not hwnd:
        return False
    import ctypes
    user32 = ctypes.WinDLL("user32")
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, name, 64)
    return name.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd")


def windowImage(hwnd: int) -> dict | None:
    """{png, width, height, method} of a window: WGC first, then PrintWindow. Call from a worker thread."""
    if not WINDOWS or not hwnd:
        return None
    for method, grab in (("WGC", wgcPng), ("PrintWindow", printWindowPng)):
        try:
            made = grab(hwnd)
        except Exception:
            made = None
        if made and pngInfo(made[0]):
            return {"png": made[0], "width": made[1], "height": made[2], "method": method}
    return None


# ---------------------------------------------------------------- browser tab address (UI Automation)

def addressBar(window: int, className: str) -> str | None:
    """Text of the control of className under window (the address bar), via IUIAutomation in this process.
    None while the bar has the keyboard focus (it may hold an unfinished edit) or when two reads differ."""
    import ctypes
    from ctypes import wintypes

    class VARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                    ("v1", ctypes.c_void_p), ("v2", ctypes.c_void_p)]

    T = _types()
    out = ctypes.POINTER(ctypes.c_void_p)
    oleaut32 = ctypes.WinDLL("oleaut32")
    oleaut32.SysAllocString.restype = ctypes.c_void_p
    oleaut32.SysAllocString.argtypes = [ctypes.c_wchar_p]
    oleaut32.VariantClear.argtypes = [ctypes.c_void_p]
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes, ole32.CoInitializeEx.restype = [ctypes.c_void_p, ctypes.c_ulong], ctypes.c_int32
    ole32.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
    ole32.CoCreateInstance.restype = ctypes.c_int32
    started = ole32.CoInitializeEx(None, 0)  # multithreaded
    if started < 0:
        return None
    uia, element = ctypes.c_void_p(), ctypes.c_void_p()

    def read(found, prop):
        value = VARIANT()
        try:
            _call(found, 10, (ctypes.c_int, ctypes.POINTER(VARIANT)), (prop, ctypes.byref(value)))
            if value.vt == 8:  # BSTR
                return ctypes.wstring_at(value.v1) if value.v1 else ""
            if value.vt == 11:  # BOOL
                return bool((value.v1 or 0) & 0xffff)
            return None
        finally:
            oleaut32.VariantClear(ctypes.byref(value))
    try:
        clsid = _guid("ff48dba4-60ef-4201-aa87-54103eef594e", T.GUID)  # CUIAutomation
        iid = _guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee", T.GUID)  # IUIAutomation
        if ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(uia)) < 0:
            return None
        _call(uia, 6, (wintypes.HWND, out), (wintypes.HWND(window), ctypes.byref(element)))  # ElementFromHandle
        condition, found = ctypes.c_void_p(), ctypes.c_void_p()
        wanted = VARIANT(vt=8, v1=oleaut32.SysAllocString(className))
        try:
            _call(uia, 23, (ctypes.c_int, VARIANT, out), (30012, wanted, ctypes.byref(condition)))  # ClassName
            _call(element, 5, (ctypes.c_int, ctypes.c_void_p, out), (4, condition, ctypes.byref(found)))  # descendants
            if not found:
                return None
            first = read(found, 30045)  # ValueValue
            if read(found, 30008) is not False:  # HasKeyboardFocus: the user is typing there
                return None
            second = read(found, 30045)
            return first if isinstance(first, str) and first and first == second else None
        finally:
            oleaut32.VariantClear(ctypes.byref(wanted))
            for obj in (found, condition):
                if obj:
                    _call(obj, 2, result="ulong")
    except OSError:
        return None
    finally:
        for obj in (element, uia):
            if obj:
                _call(obj, 2, result="ulong")
        ole32.CoUninitialize()


def browserUrl(hwnd: int, app: str) -> str | None:
    """The link of the tab in front, for Chromium browsers (Chrome, Edge, Brave, Vivaldi). Worker thread."""
    name = CHROMIUM.get((app or "").lower())
    if not WINDOWS or not hwnd or not name:
        return None
    try:
        import ctypes
        user = ctypes.WinDLL("user32")
        user.IsHungAppWindow.argtypes = [ctypes.c_void_p]
        if user.IsHungAppWindow(hwnd):
            return None
        return tabUrl(addressBar(hwnd, name))
    except Exception:
        return None


# ---------------------------------------------------------------- the popup's own window

def dpiUnaware() -> None:
    """Before Tk makes a window: Windows scales the whole popup (layout in 96-DPI pixels, crisp text)."""
    if not WINDOWS:
        return
    try:
        import ctypes as C
        user = C.WinDLL("user32")
        user.SetThreadDpiAwarenessContext.argtypes = [C.c_void_p]
        user.SetThreadDpiAwarenessContext.restype = C.c_void_p
        if not user.SetThreadDpiAwarenessContext(C.c_void_p(-5)):  # unaware, GDI scaled
            user.SetThreadDpiAwarenessContext(C.c_void_p(-1))
    except (OSError, AttributeError):
        pass


def frameHandle(root) -> int:
    root.update_idletasks()
    return int(root.wm_frame(), 16)


def borderless(root, dark: bool) -> int:
    """No title bar but still a normal, focusable window (Alt+F4 works); Windows 11 rounds the corners."""
    import ctypes as C
    user = C.WinDLL("user32")
    wide = C.sizeof(C.c_void_p) == 8
    get = user.GetWindowLongPtrW if wide else user.GetWindowLongW
    put = user.SetWindowLongPtrW if wide else user.SetWindowLongW
    get.argtypes, get.restype = [C.c_void_p, C.c_int], C.c_ssize_t
    put.argtypes, put.restype = [C.c_void_p, C.c_int, C.c_ssize_t], C.c_ssize_t
    hwnd = frameHandle(root)
    put(hwnd, -16, get(hwnd, -16) & ~(0x00C00000 | 0x00040000))  # no CAPTION, no THICKFRAME
    put(hwnd, -20, (get(hwnd, -20) & ~0x08000000) | 0x80)  # activatable, TOOLWINDOW: no taskbar button
    user.SetWindowPos.argtypes = [C.c_void_p, C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint32]
    user.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x1 | 0x2 | 0x4 | 0x10 | 0x20)  # frame changed
    try:
        dwm = C.WinDLL("dwmapi")
        dwm.DwmSetWindowAttribute.argtypes = [C.c_void_p, C.c_uint32, C.c_void_p, C.c_uint32]
        corner = C.c_int(2)  # round
        dwm.DwmSetWindowAttribute(C.c_void_p(hwnd), 33, C.byref(corner), 4)
        flag = C.c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(C.c_void_p(hwnd), 20, C.byref(flag), 4)
    except (AttributeError, OSError):
        pass
    return hwnd


def place(root, x: int, y: int, width: int | None = None, height: int | None = None) -> None:
    import ctypes as C
    user = C.WinDLL("user32")
    user.SetWindowPos.argtypes = [C.c_void_p, C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint32]
    flags = 0x4 | 0x10 | (0x1 if width is None else 0)
    user.SetWindowPos(frameHandle(root), None, int(x), int(y), width or 0, height or 0, flags)


def dragMove(hwnd: int) -> None:
    """Move the window the way Windows moves a title bar: smooth, no Tk geometry (which adds a stale frame)."""
    import ctypes as C
    user = C.WinDLL("user32")
    user.SendMessageW.argtypes = [C.c_void_p, C.c_uint, C.c_size_t, C.c_ssize_t]
    user.ReleaseCapture()
    user.SendMessageW(C.c_void_p(hwnd), 0x00A1, 2, 0)  # WM_NCLBUTTONDOWN, HTCAPTION: returns when the drag ends


def workArea(hwnd: int, whole: bool = False) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) of the work area of the monitor showing hwnd; whole: with the taskbar."""
    if not WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                    ("flags", wintypes.DWORD)]
    user32 = ctypes.WinDLL("user32")
    user32.MonitorFromWindow.argtypes, user32.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    info = MONITORINFO(size=ctypes.sizeof(MONITORINFO))
    monitor = user32.MonitorFromWindow(hwnd or None, 2)  # nearest
    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        area = info.monitor if whole else info.work
        return area.left, area.top, area.right, area.bottom
    return None


def focus(hwnd: int) -> bool:
    import ctypes
    user32 = ctypes.WinDLL("user32")
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.SetForegroundWindow(hwnd)
    return user32.GetForegroundWindow() == hwnd


def lightTheme() -> bool:
    """Windows apps use the light theme."""
    if not WINDOWS:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return bool(winreg.QueryValueEx(key, "AppsUseLightTheme")[0])
    except (OSError, ValueError):
        return False
