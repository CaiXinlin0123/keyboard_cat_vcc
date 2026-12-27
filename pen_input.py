"""Transient pen and key states for the pet. Never suppress other apps' input."""
import ctypes as C
import struct
import time
from ctypes import wintypes as W

user = C.WinDLL('user32', use_last_error=True)
hid = C.WinDLL('hid')
controls = C.WinDLL('comctl32')
ptr = C.c_void_p
uint = C.c_uint
ushort = C.c_ushort
size_t = C.c_size_t
ssize = C.c_ssize_t
callback = C.WINFUNCTYPE(ssize, ptr, uint, size_t, ssize, size_t, size_t)

def api(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args
    return fn

class Device(C.Structure):
    _fields_ = [('page', ushort), ('usage', ushort), ('flags', W.DWORD), ('target', ptr)]

class Header(C.Structure):
    _fields_ = [('kind', uint), ('size', uint), ('device', ptr), ('param', size_t)]

create_window = api(user, 'CreateWindowExW', ptr, uint, W.LPCWSTR, W.LPCWSTR, uint,
                    C.c_int, C.c_int, C.c_int, C.c_int, ptr, ptr, ptr, ptr)
destroy_window = api(user, 'DestroyWindow', W.BOOL, ptr)
register = api(user, 'RegisterRawInputDevices', W.BOOL, C.POINTER(Device), uint, uint)
read_raw = api(user, 'GetRawInputData', uint, ptr, uint, ptr, C.POINTER(uint), uint)
device_info = api(user, 'GetRawInputDeviceInfoW', uint, ptr, uint, ptr, C.POINTER(uint))
subclass = api(controls, 'SetWindowSubclass', W.BOOL, ptr, callback, size_t, size_t)
default_proc = api(controls, 'DefSubclassProc', ssize, ptr, uint, size_t, ssize)
get_value = api(hid, 'HidP_GetUsageValue', C.c_long, C.c_int, ushort, ushort, ushort,
                C.POINTER(W.ULONG), ptr, ptr, W.ULONG)
get_buttons = api(hid, 'HidP_GetUsages', C.c_long, C.c_int, ushort, ushort,
                  C.POINTER(ushort), C.POINTER(W.ULONG), ptr, ptr, W.ULONG)
button_caps = api(hid, 'HidP_GetSpecificButtonCaps', C.c_long, C.c_int, ushort, ushort,
                  ushort, ptr, C.POINTER(ushort), ptr)
SUCCESS = 0x110000
HEADER_SIZE = C.sizeof(Header)
DIGITIZER = 0x0d
IN_RANGE, TIP = 0x32, 0x42
# Pen, external digitizer, and drivers that expose an absolute pointing mouse.
MOUSE = (1, 2)
COLLECTIONS = ((DIGITIZER, 2), (DIGITIZER, 1), MOUSE)
KEYBOARD = (1, 6)


class KeyFrames:
    """Merge held keys and taps between two animation frames on Tk's thread."""
    def __init__(self, codes):
        self.watched = frozenset(codes).union(range(96, 106))
        self.down = {}
        self.held = set()
        self.polled = set()
        self.taps = set()
        self.released = set()

    def event(self, device, code, up):
        # Raw Input may distinguish the two Shift, Ctrl and Alt keys.
        if 160 <= code <= 165:
            code = 16 + (code-160)//2
        if code not in self.watched:
            return
        token = (device, code)
        if up:
            self.down.pop(token, None)
            self.released.add(code)
        else:
            # Ignore auto-repeat and a make already seen by polling. A break
            # followed by another make within one frame is a genuine new tap.
            if token not in self.down and (code not in self.held or code in self.released):
                self.taps.add(code)
            self.down[token] = time.perf_counter()

    def remove_device(self, device):
        self.down = {k:v for k,v in self.down.items() if k[0] != device}

    @staticmethod
    def caps(codes):
        # The miniature keyboard has a single row for both sets of digits.
        return {code-48 if 96 <= code <= 105 else code for code in codes}

    def sample(self, polled, now):
        # Let a polling release clear a missing break. Raw-only presses
        # expire as well if a device vanishes without notifying Windows.
        lifted = self.polled - polled - self.taps
        self.polled = polled.copy()
        self.down = {k:v for k,v in self.down.items()
                     if k[1] not in lifted and (k[1] in polled or now-v < 1.25)}
        held = polled | {code for _,code in self.down}
        fresh = (held-self.held) | self.taps
        self.held = held
        self.taps.clear()
        self.released.clear()
        return self.caps(held | fresh), self.caps(fresh)

    def reset(self):
        self.held.clear()
        self.taps.clear()
        self.released.clear()


class PenInput:
    def __init__(self, key_codes=()):
        self._codes = tuple(key_codes)
        self._registered = set()
        self.proc = callback(self._message)
        self.window = None
        self.restart()

    @property
    def keyboard_ready(self):
        return KEYBOARD in self._registered

    @property
    def mouse_ready(self):
        return MOUSE in self._registered

    @property
    def pen_ready(self):
        return any(page == DIGITIZER for page, _ in self._registered)

    def take_pen_activity(self):
        """Report only actual HID pen movement/contact, not mouse emulation."""
        seen = self._pen_activity
        self._pen_activity = False
        return seen

    def restart(self):
        """Recreate the message window on its owner thread. Polling works independently."""
        self.close()
        self.keys = KeyFrames(self._codes)
        self.down = set()
        self.positions = {}
        self.descriptors = {}
        self.dx = self.dy = 0
        self.moved = self.tapped = self._pen_activity = False
        if self.window:  # Failed destruction: keep the original callback and try again later.
            return False
        self.window = create_window(0, 'STATIC', None, 0, 0, 0, 0, 0, -3, None, None, None)
        if not self.window:
            return False
        if not subclass(self.window,self.proc,1,0):
            self.close()
            return False
        # Register separately so a missing collection cannot disable the
        # others. INPUTSINK | DEVNOTIFY, without NOLEGACY or capture.
        collections = (*COLLECTIONS, KEYBOARD) if self._codes else COLLECTIONS
        for page, usage in collections:
            device = Device(page,usage,0x2100,self.window)
            if register(C.byref(device),1,C.sizeof(Device)):
                self._registered.add((page,usage))
        return True

    def close(self):
        for page, usage in self._registered:
            device = Device(page,usage,1,None)  # RIDEV_REMOVE
            register(C.byref(device),1,C.sizeof(Device))
        self._registered.clear()
        if self.window and destroy_window(self.window):
            self.window = None

    def _message(self, hwnd, msg, wp, lp, ident, ref):
        if msg == 0xff:  # WM_INPUT
            self._read(lp)
        elif msg == 0xfe and wp == 2:  # GIDC_REMOVAL
            self.keys.remove_device(lp)
            self.down.discard(lp)
            self.positions.pop(lp,None)
            self.descriptors.pop(lp,None)
        return default_proc(hwnd,msg,wp,lp)

    def _read(self, handle):
        size = uint()
        if read_raw(handle,0x10000003,None,C.byref(size),HEADER_SIZE) != 0 or size.value < HEADER_SIZE+8:
            return
        buf = C.create_string_buffer(size.value)
        if read_raw(handle,0x10000003,buf,C.byref(size),HEADER_SIZE) != len(buf):
            return
        header = Header.from_buffer(buf)
        device = header.device
        if header.kind == 0 and len(buf) >= HEADER_SIZE+24:
            flags, buttons = struct.unpack_from('<H2xH',buf,HEADER_SIZE)
            if flags & 1:  # Absolute mouse coordinates are normalized to 0..65535.
                x,y = struct.unpack_from('<ii',buf,HEADER_SIZE+12)
                self._move(device,x/32,y/32)
            if buttons & 1:
                self._contact(device,True)
            if buttons & 2:
                self._contact(device,False)
        elif header.kind == 1 and len(buf) >= HEADER_SIZE+16:  # RAWKEYBOARD
            scan,flags,code = struct.unpack_from('<HH2xH',buf,HEADER_SIZE)
            if scan != 0xff:
                self.keys.event(device,code,bool(flags & 1))
        elif header.kind == 2:
            length,count = struct.unpack_from('<II',buf,HEADER_SIZE)
            start = HEADER_SIZE+8
            if length and count and length*count <= len(buf)-start:
                if device not in self.descriptors:
                    self.descriptors[device] = self._descriptor(device)
                desc = self.descriptors[device]
                if desc:
                    for i in range(count):
                        pos = start+i*length
                        self._pen(device,desc,buf[pos:pos+length])

    @staticmethod
    def _descriptor(device):
        size = uint()
        if device_info(device,0x20000005,None,C.byref(size)) != 0 or not size.value:
            return None
        data = C.create_string_buffer(size.value)
        if device_info(device,0x20000005,data,C.byref(size)) != len(data):
            return None
        # A stylus may use different report IDs for its tip, coordinates and pad buttons.
        # HIDP_BUTTON_CAPS occupies 72 bytes; its ReportID follows a 2-byte UsagePage.
        def report_ids(usage):
            caps = C.create_string_buffer(72*16)
            count = ushort(16)
            if button_caps(0,DIGITIZER,0,usage,caps,C.byref(count),data)==SUCCESS:
                return {caps.raw[72*i+2] for i in range(count.value)}
            return set()
        return data, report_ids(IN_RANGE), report_ids(TIP)

    def _contact(self, device, down, pen=False):
        if down:
            if device not in self.down:
                self.tapped = True
                if pen:
                    self._pen_activity = True
            self.down.add(device)
        else:
            self.down.discard(device)

    def _move(self, device, x, y, pen=False):
        old = self.positions.get(device)
        self.positions[device] = (x,y)
        if old and old != (x,y):
            self.moved = True
            if pen:
                self._pen_activity = True
            self.dx += max(-96,min(96,x-old[0]))
            self.dy += max(-96,min(96,y-old[1]))

    def _pen(self, device, descriptor, report):
        data, range_reports, tip_reports = descriptor
        def value(page, usage):
            number = W.ULONG()
            if get_value(0,page,0,usage,C.byref(number),data,report,len(report)) == SUCCESS:
                return number.value
            return None
        x,y = value(1,0x30),value(1,0x31)
        usages = (ushort*64)()
        count = W.ULONG(len(usages))
        if get_buttons(0,DIGITIZER,0,usages,C.byref(count),data,report,len(report)) == SUCCESS:
            active = usages[:count.value]
            if report[0] in range_reports and IN_RANGE not in active:
                self._contact(device,False)
                self.positions.pop(device,None)
                return
            if report[0] in tip_reports:
                self._contact(device,TIP in active,pen=True)
        if not tip_reports:
            pressure = value(DIGITIZER,0x30)
            if pressure is not None:
                self._contact(device,pressure>0,pen=True)
        if x is not None and y is not None:
            self._move(device,x,y,pen=True)

    def sample(self):
        result = self.moved,self.dx,self.dy,bool(self.down),self.tapped
        self.dx = self.dy = 0
        self.moved = self.tapped = False
        return result
