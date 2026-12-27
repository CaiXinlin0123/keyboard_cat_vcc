"""Windows pet duty roster, clock and handover. All callbacks run on Tk's thread."""
import math
import random
import time
import tkinter as tk
from tkinter import font, simpledialog

from shift_preview import make_preview
from shift_roster import open_roster


INTERVALS = (5, 15, 25, 30, 60, 120)
SWAP_AT = 1.65
DURATION = 4.1
GOODBYES = ('下班啦，喵～', '我去眯一会儿', '下一只，接爪！', '先去吃口小鱼干～')
HELLOS = ('到我陪你啦！', '接爪成功！', '今天也一起加油～', '喵，我来啦！')


def valid_list(values, allowed):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(k for k in values if isinstance(k, str) and k in allowed))


class ShiftController:
    def __init__(self, root, colors, on_start, editing):
        self.root, self.colors = root, colors
        self.on_start, self.editing = on_start, editing
        self.dialog = self.paused_at = self.started = None
        self.choosing_interval = False
        self.target = None
        self._shuffle_key = self._badge_key = None
        self.goodbye = self.hello = ''
        available = [key for key, _, _ in colors.members()]
        s = self.settings
        s['roster'] = valid_list(s.get('roster', available), available)
        s['bag'] = valid_list(s.get('bag'), s['roster'])
        s['auto'] = s.get('auto') is True and len(s['roster']) >= 2
        s['talk'] = s.get('talk') is not False
        s['badge'] = s.get('badge') is True
        s['order'] = 'random' if s.get('order') == 'random' else 'sequential'
        if type(s.get('minutes')) is not int or not 1 <= s['minutes'] <= 1440:
            s['minutes'] = 30
        self.reset_clock()
        self.options = {key: cls(root, value=s[key]) for key, cls in (
            ('auto', tk.BooleanVar), ('talk', tk.BooleanVar), ('badge', tk.BooleanVar),
            ('order', tk.StringVar), ('minutes', tk.IntVar))}

    @property
    def settings(self):
        return self.colors.shift_settings

    @property
    def active(self):
        return self.started is not None

    def reset_clock(self, now=None):
        if self.paused_at is not None:
            now = self.paused_at
        if now is None:
            now = time.perf_counter()
        self.deadline = now + 60 * self.settings['minutes']

    def pause(self, paused, now):
        if paused and self.paused_at is None:
            self.paused_at = now
        elif not paused and self.paused_at is not None:
            elapsed = now - self.paused_at
            self.deadline += elapsed
            if self.active:
                self.started += elapsed
            self.paused_at = None

    def age(self, now):
        return (now if self.paused_at is None else self.paused_at) - self.started

    def configure(self, **changes):
        old = self.settings.copy()
        if 'roster' in changes or 'order' in changes:
            changes['bag'] = []
            changes['round_started'] = False
        self.settings.update(changes)
        saved = self.colors.save()
        if not saved:
            self.settings.clear()
            self.settings.update(old)
        elif changes.keys() - {'talk', 'badge'}:
            if 'bag' in changes:
                self._shuffle_key = None
            self.reset_clock()
        self.refresh()
        return saved

    def set_roster(self, keys):
        keys = valid_list(keys, [k for k, _, _ in self.colors.members()])
        return len(keys) >= 2 and self.configure(roster=keys)

    def next_member(self):
        s = self.settings
        keys = s['roster']
        if len(keys) < 2:
            return None, []
        current = self.colors.current_member()
        if s['order'] == 'sequential':
            pos = keys.index(current) + 1 if current in keys else 0
            return keys[pos % len(keys)], []
        # Never put the same cat on both sides of a round boundary. On the
        # first shuffle, count the cat already at work as the first turn.
        bag = [k for k in s['bag'] if k in keys and k != current]
        if not bag:
            # A preview reserves the new round without consuming a turn. Only
            # a successful switch commits the rest of the bag to the profile.
            started = s.get('round_started') is True
            key = (current, tuple(keys), started)
            if self._shuffle_key != key:
                bag = [k for k in keys if k != current or started]
                random.shuffle(bag)
                if bag[0] == current:
                    bag[0], bag[-1] = bag[-1], bag[0]
                self._shuffle_key, self._shuffle = key, bag
            bag = self._shuffle
        return bag[0], bag[1:]

    def _names(self):
        names = {key: ' '.join(name.strip().splitlines())[:20].replace('\t', ' ') or '小猫'
                 for key, name, _ in self.colors.members()}
        current = names.get(self.colors.current_member(), '自定义小猫')
        key = self.target if self.target is not None else self.next_member()[0]
        following = names.get(key, '待安排')
        return current, following

    def _clock(self, now):
        if len(self.settings['roster']) < 2:
            return '请先选两只小猫'
        if self.active:
            return '交接中'
        if not self.settings['auto']:
            return '手动换班'
        paused = self.paused_at is not None
        left = max(0, math.ceil(self.deadline - (self.paused_at if paused else now)))
        if not left and not paused:
            return '等待空闲后换班'
        hours, seconds = divmod(left, 3600)
        minutes, seconds = divmod(seconds, 60)
        digits = (f'{hours}:' if hours else '') + f'{minutes:02}:{seconds:02}'
        return ('已暂停 ' if paused else '剩余 ') + digits

    def _fit_line(self, template, names, size, width, zoom):
        # Match PetCanvas's pixel rounding, including fractional zoom levels.
        face = font.Font(root=self.root, family='Microsoft YaHei UI', size=-round(size * zoom),
                         weight='bold')
        for limit in range(max(map(len, names)), 0, -1):
            line = template.format(*(n if len(n) <= limit else n[:limit] + '…' for n in names))
            measured = face.measure(line) / zoom
            if measured <= width:
                break
        return line, measured

    def draw_badge(self, canvas, now):
        if self.active or not self.settings['badge']:
            return
        # Poll for external coat edits once a second. Menu actions invalidate
        # this immediately. Redrawing a frame only needs the cached text.
        clock = self._clock(now)
        key = (canvas.zoom, int(now), clock)
        if key != self._badge_key:
            self._badge_line, width = self._fit_line(
                '值班 {}  →  下一班 {}  ·  ' + clock, self._names(), 13, 354, canvas.zoom)
            self._badge_half_width = width / 2 + 13
            self._badge_key = key
        x1, x2 = 200 - self._badge_half_width, 200 + self._badge_half_width
        canvas.create_polygon(x1+12, 5, x2-12, 5, x2, 5, x2, 18, x2, 31, x2-12, 31,
                              x1+12, 31, x1, 31, x1, 18, x1, 5, smooth=True,
                              fill='#fff4df', outline='#b67751', width=1.3, tags='shift_badge')
        canvas.create_text(200, 18, text=self._badge_line, font=('Microsoft YaHei UI', -13, 'bold'),
                           fill='#4a3930', tags='shift_badge')

    def busy(self):
        return self.choosing_interval or (self.dialog is not None and self.dialog.winfo_exists()) or self.editing()

    def start(self, now):
        if self.active or self.paused_at is not None or self.busy():
            return False
        if len(self.settings['roster']) < 2:
            return False
        self.target, self.remaining = self.next_member()
        current, following = self._names()
        zoom = self.colors.size_percent / 100
        self.goodbye = self._fit_line('{}：' + random.choice(GOODBYES), [current], 14, 308, zoom)[0]
        self.hello = self._fit_line('{}：' + random.choice(HELLOS), [following], 14, 308, zoom)[0]
        self._badge_key = None
        self.started = now
        self.on_start(now)
        return True

    def tick(self, now, blocked):
        if self.paused_at is not None:
            return
        if not self.active:
            if self.settings['auto'] and now >= self.deadline and not blocked:
                self.start(now)
            return
        age = self.age(now)
        if self.target is not None and age >= SWAP_AT:
            # Commit appearance and remaining turns together while fully hidden.
            target, self.target = self.target, None
            old_bag = self.settings['bag']
            old_round = self.settings.get('round_started', False)
            self.settings['bag'] = self.remaining
            self.settings['round_started'] = self.settings['order'] == 'random'
            if self.colors.switch_member(target):
                self._shuffle_key = None
            else:
                self.settings['bag'] = old_bag
                self.settings['round_started'] = old_round
                self.hello = ''
        if age >= DURATION:
            self.started = None
            self.reset_clock(now)

    def manual(self):
        if len(self.settings['roster']) < 2:
            self.open_room()
        else:
            self.start(time.perf_counter())

    def open_room(self):
        if self.active:
            return
        if self.dialog is not None and self.dialog.winfo_exists():
            self.dialog.lift()
            return
        self.dialog = open_roster(self.root, self.colors, self.settings['roster'][:],
                                  self.set_roster, lambda key, size: make_preview(self.colors, key, size))

    def custom_interval(self):
        self.choosing_interval = True
        try:
            value = simpledialog.askinteger('换班间隔', '每隔多少分钟换一次班？（1～1440 分钟）',
                                            initialvalue=self.settings['minutes'],
                                            minvalue=1, maxvalue=1440, parent=self.root)
            if value is not None:
                self.configure(minutes=value)
        finally:
            self.choosing_interval = False

    def attach(self, parent):
        menu = self.menu = tk.Menu(parent, tearoff=False, postcommand=self.refresh)
        parent.add_cascade(label='猫猫换班', menu=menu)
        menu.add_command(label='立即换班', command=self.manual)
        menu.add_command(label='值班名单…', command=self.open_room)
        menu.add_separator()
        menu.add_checkbutton(label='自动换班', variable=self.options['auto'],
                             command=lambda: self.configure(auto=self.options['auto'].get()))
        intervals = self.intervals = tk.Menu(menu, tearoff=False)
        for minutes in INTERVALS:
            intervals.add_radiobutton(label=f'{minutes} 分钟', variable=self.options['minutes'],
                                      value=minutes, command=lambda m=minutes: self.configure(minutes=m))
        intervals.add_command(label='自定义…', command=self.custom_interval)
        menu.add_cascade(label='换班间隔', menu=intervals)
        order = tk.Menu(menu, tearoff=False)
        for value, label in [('sequential', '按名单顺序'), ('random', '随机不重复')]:
            order.add_radiobutton(label=label, variable=self.options['order'], value=value,
                                  command=lambda v=value: self.configure(order=v))
        menu.add_cascade(label='换班顺序', menu=order)
        menu.add_checkbutton(label='显示交接对白', variable=self.options['talk'],
                             command=lambda: self.configure(talk=self.options['talk'].get()))
        menu.add_checkbutton(label='显示值班牌', variable=self.options['badge'],
                             command=lambda: self.configure(badge=self.options['badge'].get()))
        menu.add_separator()
        for _ in range(3):
            menu.add_command(state='disabled')
        self.refresh()

    def refresh(self):
        self._badge_key = None
        s = self.settings
        for name, option in self.options.items():
            option.set(s[name])
        enough = len(s['roster']) >= 2
        reason = ('请先继续动作' if self.paused_at is not None else
                  '请先关闭设置窗口' if self.busy() else '')
        label = '立即换班' if enough else '先选两只小猫…'
        self.menu.entryconfigure(0, label=f'{label}（{reason}）' if reason else label,
                                 state='disabled' if reason else 'normal')
        self.menu.entryconfigure(1, label=f"值班名单…（{len(s['roster'])} 只）")
        self.menu.entryconfigure(3, state='normal' if enough else 'disabled')
        self.menu.entryconfigure(4, label=f"换班间隔（{s['minutes']} 分钟）")
        current, following = self._names()
        self.menu.entryconfigure(9, label=f'当前值班　{current}')
        self.menu.entryconfigure(10, label=f'下一班　{following}')
        self.menu.entryconfigure(11, label=self._clock(time.perf_counter()))
