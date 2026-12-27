"""Wake the health panel in this copy of the pet, within this Windows session."""
import ctypes as C
from ctypes import wintypes as W
import hashlib
import os
from tkinter import TclError


def _function(name, result, *args):
    fn = getattr(_kernel, name)
    fn.restype, fn.argtypes = result, args
    return fn


_kernel = C.WinDLL('kernel32', use_last_error=True)
_create = _function('CreateEventW', W.HANDLE, C.c_void_p, W.BOOL, W.BOOL, W.LPCWSTR)
_open = _function('OpenEventW', W.HANDLE, W.DWORD, W.BOOL, W.LPCWSTR)
_signal = _function('SetEvent', W.BOOL, W.HANDLE)
_reset = _function('ResetEvent', W.BOOL, W.HANDLE)
_wait = _function('WaitForSingleObject', W.DWORD, W.HANDLE, W.DWORD)
_close = _function('CloseHandle', W.BOOL, W.HANDLE)
_MODIFY = 0x0002
_EXISTS = 183


def _name(test_build):
    path = os.path.normcase(os.path.abspath(__file__))
    key = hashlib.sha256(os.fsencode(path)).hexdigest()
    return 'Local\\VCC.Health.' + ('Test.' if test_build else 'Pet.') + key


def listen(root, test_build, show):
    """Poll one auto-reset event from Tk. No arguments cross the process boundary."""
    name = _name(test_build)
    wake = _create(None, False, False, name)
    timer = None

    def cleanup():
        nonlocal wake
        if wake:
            _close(wake)
            wake = None
            if timer is not None:
                try:
                    root.after_cancel(timer)
                except TclError:
                    pass  # The Tk root may have already closed.

    def poll():
        nonlocal timer
        timer = None
        if not wake:
            return
        try:
            if _wait(wake, 0) == 0:
                # No acknowledgement event means the launcher already gave up.
                done = _open(_MODIFY, False, name + '.Shown')
                if done:
                    try:
                        if show() is not False:
                            _signal(done)
                    finally:
                        _close(done)
        finally:
            if wake:
                timer = root.after(400, poll)

    if wake:
        timer = root.after(400, poll)
    return cleanup


def request(test_build):
    """Called by the standalone launcher, never by the running pet's UI thread."""
    name = _name(test_build)
    wake = _open(_MODIFY, False, name)
    if not wake:
        return False
    try:
        # Simultaneous launchers share the same acknowledgement until all exit.
        C.set_last_error(0)
        done = _create(None, True, False, name + '.Shown')
        if not done:
            return False
        try:
            first = C.get_last_error() != _EXISTS
            if first and not _signal(wake):
                return False
            if _wait(done, 1800) == 0:
                return True
            if first:
                _reset(wake)  # Never open a second panel when a stalled pet recovers.
            return False
        finally:
            _close(done)
    finally:
        _close(wake)
