"""A local, on-demand check of the running cat, with a window-only fallback."""
from collections import deque
import ctypes
import os
from pathlib import Path
import sys
import time
import tkinter as tk

from cat_updates import VERSION
from health_storage import inspect_profile, repair_profile

ACTIVE_FPS = {'eco': 20, 'balanced': 40, 'smooth': 60}
MODES = {'eco': '节能', 'balanced': '均衡', 'smooth': '流畅'}
KEYS = ('字母', '数字', '方向键', '空格', '退格', '回车')
POINTER = ('鼠标移动', '鼠标点击')
SPECIAL = {37: '方向键', 38: '方向键', 39: '方向键', 40: '方向键',
           32: '空格', 8: '退格', 13: '回车'}
CREAM, PAPER, INK, MUTED = '#fff8ee', '#fffefd', '#4f352b', '#796255'
EDGE, ORANGE, GREEN, WARN = '#ebdbcc', '#b64a25', '#206b55', '#a54521'


def profile_paths(test_build):
    folder = Path(os.environ['LOCALAPPDATA']) / 'BlackCatPet'
    normal = folder / 'colors.json'
    if not test_build:
        return normal, normal
    target = folder / 'windows-test-health.json'
    sources = [target] + [folder / ('windows-test-%s.json' % variant)
                          for variant in ('performance', 'adoption', 'shifts', 'eyes')]
    return target, next((path for path in sources if path.is_file()), normal)


def group(code):
    if 65 <= code <= 90:
        return '字母'
    if 48 <= code <= 57 or 96 <= code <= 105:
        return '数字'
    return SPECIAL.get(code)


def system_label():
    v = sys.getwindowsversion()
    version = ('11' if v.build >= 22000 else '10') if v.major == 10 else '%d.%d' % (v.major, v.minor)
    return 'Windows %s · %d' % (version, v.build)


class Sample:
    """Keep only category flags and recent render times, never individual keystrokes."""
    def __init__(self):
        self.received = set()
        self.rendered = set()
        self.pen = False
        self.started = time.perf_counter()
        self.last_frame = self.started
        self.frames = deque(maxlen=180)
        self.mode = None
        self.failed = False
        self.active = False

    def inputs(self, fresh, moved, clicked, pen):
        for code in fresh:
            name = group(code)
            if name:
                self.received.add(name)
        if moved:
            self.received.add('鼠标移动')
        if clicked:
            self.received.add('鼠标点击')
        self.pen |= pen

    def keycaps(self, down):
        for code in down:
            name = group(code)
            if name in self.received:
                self.rendered.add(name)

    def frame(self, now, active, mode):
        if not active or self.mode != mode or now - self.last_frame > 1:
            self.frames.clear()
        self.last_frame, self.mode, self.active = now, mode, active
        if active:
            self.frames.append(now)
            while self.frames and now - self.frames[0] > 2.5:
                self.frames.popleft()

    def speed(self, now, mode, paused):
        if paused:
            return '动作已暂停', MUTED
        if now - self.last_frame > 1:
            return '未见动画刷新', WARN
        if self.mode != mode:
            return '正在测量', MUTED
        if not self.active:
            return '空闲降帧', MUTED
        elapsed = self.frames[-1] - self.frames[0]
        if elapsed < 1.0:
            return '正在测量', MUTED
        fps = (len(self.frames)-1) / elapsed
        slow = fps < ACTIVE_FPS[mode] * .72
        return ('%.0f 帧/秒' % fps + (' · 偏低' if slow else ''), WARN if slow else GREEN)


class HealthCheck:
    """Use the pet's ordinary inputs and completed draws. No extra input listener."""
    def __init__(self, root, test_build, target, source, closed, devices=None, state=None, restart=None):
        self.root, self.closed = root, closed
        self.target, self.source = target, source
        self.devices, self.state, self.restart = devices, state, restart
        self.basic = devices is None
        self.version = ('体检测试版 · 基于 v' if test_build else 'v') + VERSION
        self.system = system_label()
        self.timer = None
        self.message = ''
        self.repair_result = ''
        self.window = tk.Toplevel(root, bg=CREAM)
        self.window.withdraw()
        self.window.title('小猫体检' + (' · 独立检查' if self.basic else ''))
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.window.bind('<Escape>', self.close)
        self.window.attributes('-topmost', True)
        self.window.resizable(False, False)
        self.build()
        self.reset()
        self.window.update_idletasks()
        w, h = self.window.winfo_reqwidth(), self.window.winfo_reqheight()
        x = max(0, (self.window.winfo_screenwidth()-w)//2)
        y = max(0, (self.window.winfo_screenheight()-h-50)//2)
        self.window.geometry('+%d+%d' % (x,y))
        self.window.deiconify()
        self.focus()
        self.refresh()

    def focus(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_set()

    def close(self, event=None):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.window.destroy()
        self.closed()

    def reset(self):
        self.message = self.repair_result = ''
        self.message_until = 0
        self.sample = Sample()
        if self.devices:
            self.devices.take_pen_activity()
        self.read, self.write, self.fixes = inspect_profile(self.target, self.source)
        self.window.focus_set()
        self.update()

    def repair(self):
        if self.basic:
            return
        ok = self.restart()
        result = repair_profile(self.target, self.source)
        self.reset()
        ready = ok and self.devices.keyboard_ready and self.devices.mouse_ready and self.devices.pen_ready
        text = '已重启动画和输入检测' if ready else '已重启动画，部分输入仍需复测'
        self.repair_result = text + '。' + result + '。'
        self.notify(self.repair_result + ' 请再试一次按键。', 8)

    def notify(self, text, seconds=3):
        self.message = text
        self.message_until = time.perf_counter() + seconds
        self.update()

    def results(self):
        now = time.perf_counter()
        s = self.sample
        keyboard = bool(s.received.intersection(KEYS))
        mouse = bool(s.received.intersection(POINTER))
        def channel(seen, registered):
            if seen:
                return '收到输入', GREEN
            if not registered:
                return '使用备用检测', WARN
            return '等待操作', MUTED
        d = self.devices
        if self.basic:
            speed = ('请在小猫内检查', MUTED)
            pen = ('请在小猫内检查', MUTED)
            mode = '独立检查'
            advice = '没有连上运行中的小猫。这里仅测试本窗口输入和存档，无法判断后台同步。'
        else:
            mode, paused = self.state()
            speed = s.speed(now, mode, paused)
            pen = ('收到笔信号', GREEN) if s.pen else (
                ('未收到独立笔信号', MUTED) if d.pen_ready else ('笔检测未就绪', WARN))
            if paused:
                advice = '小猫的动作已暂停。请右键选择「暂停 / 继续动作」，再试试按键。'
            elif s.failed or speed[0] == '未见动画刷新':
                advice = '这次检查中动画刷新遇到异常。请点「一键修复」后再试。'
            elif not (d.keyboard_ready and d.mouse_ready and d.pen_ready):
                advice = '部分设备检测未就绪。可以先试试按键和鼠标，若没有响应，请点「一键修复」。'
            elif speed[1] == WARN:
                advice = '动作帧率偏低。可以缩小小猫，或在「自定义 → 性能模式」里调低目标帧率。'
            elif s.received.intersection(KEYS) - s.rendered:
                advice = '已收到按键，正在等键帽按下。如果一直是橙色，请试试「一键修复」。'
            elif len(s.received) == len(KEYS + POINTER):
                advice = '八项都通过啦！如果只在某个应用里不同步，请重新检查，再切到那个应用试试。'
            else:
                advice = '可以切到记事本测试。部分数位笔会模拟鼠标，未收到独立笔信号也可能正常。'
        read_ok = self.read in ('正常', '沿用旧版', '首次未保存')
        if not read_ok:
            advice = ('检测到异常设置。「一键修复」会先备份，再调整异常项。' if self.fixes and not self.basic
                      else '存档需要检查，请先保留原文件。体检不会重置花色或删除画作。')
        if self.write != '正常':
            advice = '存档暂时无法安全写入，请检查可用空间和存档文件夹的写入权限。'
        rows = [
            ('键盘', *channel(keyboard, self.basic or d.keyboard_ready)),
            ('鼠标', *channel(mouse, self.basic or d.mouse_ready)),
            ('数位笔', *pen),
            ('动画', *speed),
            ('存档读取', self.read, GREEN if read_ok else WARN),
            ('设置保存', '可写入' if self.write == '正常' else self.write,
             GREEN if self.write == '正常' else WARN)]
        badges = {}
        for name in KEYS + POINTER:
            if name not in s.received:
                badges[name] = ('待测试', MUTED)
            elif self.basic or name in POINTER:
                badges[name] = ('已收到', GREEN)
            elif name in s.rendered:
                badges[name] = ('键帽已动', GREEN)
            else:
                badges[name] = ('已收到', WARN)
        badge = '独立基础检查' if self.basic else '%s · 目标 %d 帧/秒' % (MODES[mode],ACTIVE_FPS[mode])
        return rows, badges, badge, advice

    def report(self):
        # All human-readable phrases below are fixed. Do not include exceptions,
        # paths, profile values, device identifiers, titles, coordinates or keys.
        rows, badges, mode, advice = self.results()
        parts = ['小猫 VCC · 体检报告', self.system, self.version, mode]
        parts.extend('%s  %s' % (key, text) for key, text, _ in rows)
        if self.devices:
            d = self.devices
            parts.append('原始输入注册  ' + ' / '.join(
                key + ('就绪' if flag else '未就绪') for key, flag in (
                    ('键盘', d.keyboard_ready),('鼠标',d.mouse_ready),('数位笔',d.pen_ready))))
            if self.sample.failed:
                parts.append('检查期间出现过动画刷新错误')
        parts.extend('%s  %s' % (key, value[0]) for key,value in badges.items())
        if self.repair_result:
            parts.append(self.repair_result)
        return '\n'.join(parts + [advice])

    def copy(self):
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(self.report())
        except tk.TclError:
            self.notify('剪贴板暂时不可用，请稍后再试。')
        else:
            self.notify('体检报告已复制。你可以粘贴给作者，也可以先在记事本里查看。')

    def refresh(self):
        self.update()
        self.timer = self.window.after(220, self.refresh)

    def update(self):
        rows, badges, mode, advice = self.results()
        if time.perf_counter() < self.message_until:
            advice = self.message
        def set_text(item, value, ink=INK):
            if self.text.get(item) != (value, ink):
                self.canvas.itemconfigure(item, text=value, fill=ink)
                self.text[item] = (value, ink)
        set_text(self.mode_text, mode, ORANGE)
        set_text(self.tip, advice, MUTED)
        for key, value, ink in rows:
            set_text(self.values[key], value, ink)
        for key, (value, ink) in badges.items():
            label, tile = self.tiles[key]
            if self.text.get(label) != (value, ink):
                self.canvas.itemconfigure(tile, fill={GREEN:'#e0f3e9', WARN:'#ffead9', MUTED:'#f5f2ee'}[ink])
                set_text(label, value, ink)

    def build(self):
        from shift_roster import rounded
        win = self.window
        scale = min(win.winfo_fpixels('1i') / 96, (win.winfo_screenwidth()-45)/568,
                    (win.winfo_screenheight()-110)/544)
        def px(n):
            return max(1, round(n*scale))

        def font(size, bold=False):
            return ('Microsoft YaHei UI', -px(size), 'bold' if bold else 'normal')

        c = self.canvas = tk.Canvas(win, width=px(568), height=px(544), bg=CREAM,
                                    bd=0, highlightthickness=0)
        c.pack()
        self.values, self.text, self.tiles = {}, {}, {}

        def box(x, y, w, h, fill=PAPER, edge=EDGE):
            return rounded(c, px(x), px(y), px(w), px(h), px(13), fill=fill, outline=edge)
        def label(x, y, text='', size=14, ink=INK, bold=False, anchor='w', **kw):
            return c.create_text(px(x), px(y), anchor=anchor, text=text, font=font(size,bold),
                                 fill=ink, **kw)

        # The same little calico that peeks out of the Windows shortcut.
        try:
            from PIL import Image, ImageTk
            with Image.open(Path(__file__).with_name('calico-box.ico')) as icon:
                self.icon = ImageTk.PhotoImage(icon.resize((px(55),px(55)),Image.Resampling.LANCZOS),master=win)
            c.create_image(px(48),px(41),image=self.icon)
            win.iconphoto(False,self.icon)
        except (ImportError, OSError, tk.TclError, AttributeError):
            for x,y,w,h in [(28,33,8,10),(37,25,9,12),(49,25,9,12),(59,33,8,10),(37,40,21,16)]:
                c.create_oval(px(x),px(y),px(x+w),px(y+h),fill=ORANGE,outline='')
        label(86,29,'小猫体检',22,bold=True)
        label(86,55,self.system + '    ' + self.version,12,MUTED)
        self.mode_text = label(542,30,size=13,bold=True,anchor='e')
        box(18,82,532,116)
        c.create_line(px(284),px(96),px(284),px(184),fill=EDGE)
        for i, key in enumerate(('键盘','鼠标','数位笔','动画','存档读取','设置保存')):
            x, y = 36+(i//3)*264, 106+(i%3)*34
            label(x,y,key,14,MUTED)
            self.values[key] = label(x+228,y,size=14,bold=True,anchor='e')

        box(18,210,532,190)
        label(36,234,'动动小爪子',16,bold=True)
        label(532,234,'请在本窗口内测试' if self.basic else '试试下方按键，再移动和点击鼠标',
              13,MUTED,anchor='e')
        for i, name in enumerate(KEYS + POINTER):
            x, y = 34+(i%4)*127, 255+(i//4)*67
            tile = box(x,y,119,59,'#f5f2ee','')
            label(x+59,y+18,name,14,bold=True,anchor='center')
            self.tiles[name] = (label(x+59,y+41,size=13,anchor='center'),tile)
        self.tip = label(26,432,size=13,width=px(516))
        def button(x, width, name, callback, primary=False):
            btn = tk.Button(win, text=name, font=font(14,True), cursor='hand2', relief='flat',
                            fg='white' if primary else INK, bg=ORANGE if primary else '#f2e3d2',
                            activeforeground='white' if primary else INK,
                            activebackground='#953b1d' if primary else '#ecd6be',
                            bd=0, command=callback)
            c.create_window(px(x), px(464), width=px(width),height=px(40),anchor='nw',window=btn)
            return btn
        button(18,154,'重新检查',self.reset)
        if not self.basic:
            button(182,154,'一键修复',self.repair)
        button(346,204,'复制诊断报告',self.copy,True)
        label(284,523,'报告只列检测结果，不含输入内容和个人路径。不会自动上传。',12,MUTED,anchor='center')
        if self.basic:
            # Test only events delivered to this window. Never start a second
            # pet or a second background input monitor in fallback mode.
            win.bind('<KeyPress>',lambda e:self.sample.inputs((e.keycode,),False,False,False))
            win.bind('<Motion>',lambda e:self.sample.inputs((),True,False,False))
            c.bind('<ButtonPress>',lambda e:self.sample.inputs((),False,True,False))


def standalone(test_build):
    from health_launch import request
    if request(test_build):
        return
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except OSError:
        pass
    root = tk.Tk()
    root.withdraw()
    HealthCheck(root, test_build, *profile_paths(test_build), root.destroy)
    root.mainloop()


if __name__ == '__main__':
    standalone('--test-build' in sys.argv)


