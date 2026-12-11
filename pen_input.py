"""Read pen reports in the background without capturing the pen from other apps."""
import ctypes as C
import struct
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
COLLECTIONS = ((DIGITIZER, 2), (DIGITIZER, 1), (1, 2))

class PenInput:
    def __init__(self):
        self.down = set()
        self.positions = {}
        self.descriptors = {}
        self.dx = self.dy = 0
        self.moved = self.tapped = False
        self.proc = callback(self._message)
        self.window = create_window(0, 'STATIC', None, 0, 0, 0, 0, 0, -3, None, None, None)
        if self.window:
            devices = (Device * len(COLLECTIONS))(*(Device(p,u,0x2100,self.window) for p,u in COLLECTIONS))
            if not subclass(self.window,self.proc,1,0) or not register(devices,len(devices),C.sizeof(Device)):
                self.close()

    def close(self):
        if self.window:
            destroy_window(self.window)
            self.window = None

    def _message(self, hwnd, msg, wp, lp, ident, ref):
        if msg == 0xff:  # WM_INPUT
            self._read(lp)
        elif msg == 0xfe and wp == 2:  # GIDC_REMOVAL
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

    def _contact(self, device, down):
        if down:
            self.tapped |= device not in self.down
            self.down.add(device)
        else:
            self.down.discard(device)

    def _move(self, device, x, y):
        old = self.positions.get(device)
        self.positions[device] = (x,y)
        if old and old != (x,y):
            self.moved = True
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
                self._contact(device,TIP in active)
        if not tip_reports:
            pressure = value(DIGITIZER,0x30)
            if pressure is not None:
                self._contact(device,pressure>0)
        if x is not None and y is not None:
            self._move(device,x,y)

    def sample(self):
        result = self.moved,self.dx,self.dy,bool(self.down),self.tapped
        self.dx = self.dy = 0
        self.moved = self.tapped = False
        return result
