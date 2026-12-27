import ctypes
from ctypes import wintypes
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tkinter as tk
from tkinter import messagebox, ttk


MAX_DRAWINGS = 20
MAX_PALETTES = 3
PERFORMANCE_MODES = {'节能': 'eco', '均衡': 'balanced', '流畅': 'smooth'}
KEY_BASE = '#fafbf7'
KEY_ACCENTS = ('#a9cdec','#edaaaa','#c3dfa5','#f3c28b','#a7ded9')
ACCENT_NAMES = ('蓝色','红色','绿色','橙色','青色')
KEY_GROUPS = ('Tab、Enter、Ctrl','Esc、Backspace','Caps、Alt','Shift','空格')

PRESETS = {
    '眼睛': {'黄色': '#edc95b', '绿色': '#d2e85a', '蓝色': '#80bbef'},
    '瞳孔': {'黑色': '#090909', '白色': '#ffffff'},
    '身体': {'黑色': '#151515', '白色': '#f3f1eb', '橘色': '#e39650', '三花猫': 'calico',
           '奶牛猫牛多': 'tuxedo', '奶牛猫奶多': 'tuxedo_white',
           '橘白猫': 'ginger_white', '狸花猫': 'tabby'},
    '鼠标': {'蓝色': '#a9cdec', '粉色': '#edaaaa', '绿色': '#c3dfa5',
           '橙色': '#f3c28b', '青色': '#a7ded9', '白色': '#fafbf7'},
}


def is_rgb(value):
    return isinstance(value, str) and re.fullmatch(r'#[0-9a-f]{6}', value) is not None


def palette_slots(part,mode):
    if part=='鼠标':
        return ('鼠标',)
    base=(KEY_BASE,) if part=='键盘' else ()
    return base+(('single',) if mode=='single' else KEY_ACCENTS)


class ChooseColor(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('owner', wintypes.HWND),
                ('instance', wintypes.HWND), ('rgb', wintypes.DWORD),
                ('custom', ctypes.POINTER(wintypes.DWORD)), ('flags', wintypes.DWORD),
                ('data', wintypes.LPARAM), ('hook', ctypes.c_void_p), ('template', wintypes.LPCWSTR)]


def pick_rgb(root, initial, history):
    def colorref(hex_color):
        return int.from_bytes(bytes.fromhex(hex_color[1:]), 'little')
    slots = (wintypes.DWORD * 16)(*[colorref(c) for c in history + ['#ffffff']*(16-len(history))])
    dlg = ChooseColor()
    dlg.size = ctypes.sizeof(dlg)
    dlg.owner = root.winfo_id()
    dlg.rgb = colorref(initial)
    dlg.custom = slots
    dlg.flags = 3  # Start with the current RGB and open the full colour spectrum.
    if ctypes.windll.comdlg32.ChooseColorW(ctypes.byref(dlg)):
        return '#' + dlg.rgb.to_bytes(3, 'little').hex()


class CatColors:
    def __init__(self, root, path=None):
        self.root = root
        self.path = path or Path(os.environ['LOCALAPPDATA']) / 'BlackCatPet' / 'colors.json'
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        self.current, self.history, self.variables, self.menus = {}, {}, {}, {}
        drawings = data.get('drawings')
        self.drawings = [item for item in drawings if isinstance(item, dict)
                         and is_rgb(item.get('base')) and isinstance(item.get('png'), str)
                         and isinstance(item.get('name'), str)][:MAX_DRAWINGS] if isinstance(drawings,list) else []
        self.using_drawing = bool(self.drawings and data.get('using_drawing') is True)
        self.open_painter = None
        self.drawing_thumbnail = None
        self.sharing = None
        names = data.get('member_names')
        self.member_names = {key: names[key] for key in PRESETS['身体'].values()
                             if isinstance(names, dict) and isinstance(names.get(key), str)
                             and names[key].isprintable() and 1 <= len(names[key].strip()) <= 20}
        self.menu_thumbnails = []
        self.position_fixed = tk.BooleanVar(root, value=data.get('position_fixed') is True)
        mode = data.get('performance_mode')
        self.performance_mode = mode if mode in PERFORMANCE_MODES.values() else 'balanced'
        self.performance_choice = tk.StringVar(root, value=self.performance_mode)
        size = data.get('size_percent')
        self.size_percent = size if type(size) is int and 50 <= size <= 175 else 100
        transparency = data.get('transparency_percent')
        self.transparency_percent = transparency if type(transparency) is int and 0 <= transparency <= 90 else 0
        brightness = data.get('brightness_percent')
        self.brightness_percent = brightness if type(brightness) is int and 50 <= brightness <= 150 else 100
        floating_style = data.get('floating_style')
        self.floating_style = tk.StringVar(root, value=floating_style if floating_style in
                                           ('bubble','text','black','white','custom','keycap') else 'black')
        custom_ink = data.get('floating_ink')
        self.floating_ink = custom_ink if is_rgb(custom_ink) else '#303030'
        self.keyboard_labels = tk.BooleanVar(root, value=data.get('keyboard_labels') is not False)
        self.body_shadow = tk.BooleanVar(root, value=data.get('body_shadow') is True)
        self.short_tail = tk.BooleanVar(root, value=data.get('short_tail') is True)
        self.sync_themes = tk.BooleanVar(root, value=data.get('sync_themes') is not False)
        stored=data.get('palettes',{})
        self.palettes={}
        self.palette_windows={}
        for part in ('键盘','浮字按键提示'):
            record=stored.get(part) if isinstance(stored,dict) else None
            record=record if isinstance(record,dict) else {}
            palette={key:record.get(key) if is_rgb(record.get(key)) else key
                     for key in (KEY_BASE,)+KEY_ACCENTS}
            palette['single']=record['single'] if is_rgb(record.get('single')) else KEY_ACCENTS[0]
            palette['single_base']=record['single_base'] if is_rgb(record.get('single_base')) else palette[KEY_BASE]
            palette['mode']='single' if record.get('mode')=='single' else 'mixed'
            self.palettes[part]=palette
        stored_groups=data.get('palette_history',{})
        self.palette_history={}
        for part in ('键盘','鼠标','浮字按键提示'):
            for mode in (('single',) if part=='鼠标' else ('single','mixed')):
                group=part+'/'+mode
                items=stored_groups.get(group) if isinstance(stored_groups,dict) else None
                slots=palette_slots(part,mode)
                self.palette_history[group]=[item for item in items if isinstance(item,dict)
                    and isinstance(item.get('name'),str) and item['name'].strip()
                    and isinstance(item.get('colors'),dict) and all(is_rgb(item['colors'].get(k)) for k in slots)
                    ][:MAX_PALETTES] if isinstance(items,list) else []
        saved_themes = data.get('themes', {})
        if not isinstance(saved_themes, dict):
            saved_themes = {}
        old_dark = data.get('dark_mode') is True
        self.themes = {}
        for part in ('键盘','鼠标','浮字按键提示'):
            source = '键盘' if self.sync_themes.get() else part
            self.themes[part] = tk.BooleanVar(root, value=saved_themes.get(source, old_dark) is True)
        self.click_marks = tk.BooleanVar(root, value=data.get('click_marks') is not False)
        for part, presets in PRESETS.items():
            record = data.get(part, {})
            if not isinstance(record, dict):
                record = {}
            value = record.get('color')
            self.current[part] = value if is_rgb(value) or value in presets.values() else next(iter(presets.values()))
            recent = record.get('history', [])
            self.history[part] = list(dict.fromkeys(c for c in recent if is_rgb(c) and c not in presets.values()))[:5] if isinstance(recent,list) else []
            self.variables[part] = tk.StringVar(root, value=self.current[part])
        eyes = data.get('眼睛')
        pair = eyes.get('pair') if isinstance(eyes, dict) else None
        self.eye_pair = None
        if isinstance(pair, list) and len(pair) == 2 and all(map(is_rgb, pair)) and pair[0] != pair[1]:
            self.eye_pair = tuple(pair)
            self.variables['眼睛'].set('split')
        if self.using_drawing:
            self.variables['身体'].set('painted')
        shifts = data.get('shifts')
        self.shift_settings = shifts if isinstance(shifts, dict) else {}
        looks = data.get('member_looks')
        self._looks = {}
        # Seed every existing cat before the first edit in an older profile.
        inherited = self._live_look()
        keys = {key for key, _, _ in self.members()}
        keys.add(self.current['身体'])  # Some early versions allowed any RGB body.
        for key in keys:
            look = looks.get(key) if isinstance(looks, dict) else None
            if (isinstance(look, list) and len(look) == 5 and all(map(is_rgb, look[:4]))
                    and type(look[4]) is bool):
                self._looks[key] = tuple(look)
            else:
                self._looks[key] = inherited
        self._looks[self.current_member()] = inherited

    def members(self):
        members = [(key, self.member_names.get(key, name), None)
                   for name, key in PRESETS['身体'].items()]
        seen = set()
        for record in self.drawings:
            key = record.get('member_id')
            if not isinstance(key, str) or not re.fullmatch(r'draw:[0-9a-f]{24}', key) or key in seen:
                key = record['member_id'] = 'draw:' + os.urandom(12).hex()
            seen.add(key)
            members.append((key, record['name'], record))
        return members

    def rename_member(self, key, name):
        from cat_file import clean_name
        name = clean_name(name)
        for candidate, _, record in self.members():
            if candidate != key:
                continue
            # The ID remains stable for the roster, random order and appearance.
            target, field = (self.member_names, key) if record is None else (record, 'name')
            old = target.get(field)
            if old == name:
                return True
            if record is None and PRESETS['身体'].get(name) == key:
                target.pop(field, None)
            else:
                target[field] = name
            if self.save():
                return True
            if old is None:
                target.pop(field, None)
            else:
                target[field] = old
            return False
        raise ValueError('找不到这只小猫，请重新选择。')

    def adopt(self, record, look, join, replace=None):
        """Keep the incoming cat independent, even if its name or coat matches."""
        full = len(self.drawings) >= MAX_DRAWINGS
        if full and not any(cat is replace for cat in self.drawings):
            raise ValueError('名额已满，请先选择一只要替换的小猫。')
        if not full and replace is not None:
            raise ValueError('名单有变化，请重新打开领养窗口。')
        old_drawings = self.drawings
        old_shifts = self.shift_settings.copy()
        self.drawings = [record] + [cat for cat in old_drawings if cat is not replace]
        self.members()
        key = record['member_id']
        left, right, pupil, short = look
        self._looks[key] = (left, left, right, pupil, short)
        if join:
            roster = self.shift_settings.get('roster', [])
            self.shift_settings.update(roster=roster+[key], bag=[], round_started=False)
        # One atomic profile write stores the appearance, removes any replaced
        # member from the roster, and makes the new cat the active pet.
        if self.switch_member(key):
            return True
        self.drawings = old_drawings
        self._looks.pop(key, None)
        self.shift_settings = old_shifts
        return False

    def current_member(self):
        record = self.active_drawing()
        if record is None:
            return self.current['身体']
        if 'member_id' not in record:
            self.members()
        return record['member_id']

    def _live_look(self):
        # Keep the last solid eye colour alongside split eyes for older builds.
        return (self.current['眼睛'], *self.eye_colors(), self.current['瞳孔'], self.short_tail.get())

    def member_look(self, key):
        look = self._looks.get(key)
        if look is None or key == self.current_member():
            look = self._live_look()
        return look[1:]

    def _apply_look(self, look):
        solid, left, right, pupil, short = look
        self.current['眼睛'] = solid if left != right else left
        self.eye_pair = (left, right) if left != right else None
        self.current['瞳孔'] = pupil
        self.variables['眼睛'].set('split' if self.eye_pair else left)
        self.variables['瞳孔'].set(pupil)
        if self.short_tail.get() != short:
            self.short_tail.set(short)

    def recent_drawings(self):
        return sorted(self.drawings,key=lambda d: d.get('last_used',0)
                      if type(d.get('last_used')) is int else 0,reverse=True)

    def active_drawing(self):
        return self.recent_drawings()[0] if self.using_drawing and self.drawings else None

    def use_drawing(self,record):
        if not any(cat is record for cat in self.drawings):
            return False
        self.members()
        return self.switch_member(record['member_id'])

    def switch_member(self, key):
        for candidate, _, record in self.members():
            if key == candidate:
                break
        else:
            if key != self.current['身体']:
                return False
            record = None  # Preserve a legacy RGB coat when the active drawing is deleted.
        old_body, old_active, old_look = self.current['身体'], self.using_drawing, self._live_look()
        if record is None:
            self.current['身体'] = key
        else:
            latest = self.recent_drawings()[0].get('last_used', 0)
            previous_stamp = record.get('last_used')
            record['last_used'] = (latest if type(latest) is int else 0) + 1
        self.using_drawing = record is not None
        self.variables['身体'].set('painted' if self.using_drawing else key)
        self._apply_look(self._looks.get(key, old_look))
        if self.save():
            return True
        if record is not None:
            if previous_stamp is None:
                record.pop('last_used', None)
            else:
                record['last_used'] = previous_stamp
        self.current['身体'], self.using_drawing = old_body, old_active
        self.variables['身体'].set('painted' if old_active else old_body)
        self._apply_look(old_look)
        return False

    def select(self, part, color):
        if color is None:
            return
        if part == '眼睛':
            return self.select_eyes(color, color)
        if part == '身体':
            return self.switch_member(color)
        old_color, old_history = self.current[part], self.history[part][:]
        recent = self.history[part]
        if color not in PRESETS[part].values():
            recent[:] = ([color] + [c for c in recent if c != color])[:5]
        self.current[part] = color
        self.variables[part].set(color)
        if self.save():
            return True
        self.current[part], self.history[part] = old_color, old_history
        self.variables[part].set(old_color)
        return False

    def eye_colors(self):
        """Irises from screen left to right. Keep the last solid colour for older versions."""
        return self.eye_pair or (self.current['眼睛'],) * 2

    def select_eyes(self, left, right):
        if not (is_rgb(left) and is_rgb(right)):
            return False
        old = self.current['眼睛'], self.eye_pair, self.history['眼睛']
        self.eye_pair = (left, right) if left != right else None
        if self.eye_pair is None:
            self.current['眼睛'] = left
        recent = [left, right] + self.history['眼睛']
        self.history['眼睛'] = list(dict.fromkeys(c for c in recent if c not in PRESETS['眼睛'].values()))[:5]
        saved = self.save()
        if not saved:
            self.current['眼睛'], self.eye_pair, self.history['眼睛'] = old
        self.variables['眼睛'].set('split' if self.eye_pair else self.current['眼睛'])
        return saved

    def watch_eyes(self, window, refresh):
        # A menu radio button writes once before its command, then select() commits.
        # Coalesce both writes so open previews always redraw the final colours.
        pending = None
        def redraw():
            nonlocal pending
            pending = None
            refresh()
        def schedule(*args):
            nonlocal pending
            if pending is None:
                pending = window.after_idle(redraw)
        def cleanup(event):
            if event.widget is window:
                if pending is not None:
                    window.after_cancel(pending)
                for variable, token in traces:
                    variable.trace_remove('write', token)
        traces = [(v, v.trace_add('write', schedule)) for v in (self.variables['眼睛'], self.variables['瞳孔'])]
        window.bind('<Destroy>', cleanup, add='+')

    def save(self):
        data = {k: {'color': v, 'history': self.history[k]} for k,v in self.current.items()}
        if self.eye_pair:
            data['眼睛']['pair'] = self.eye_pair
        data['floating_style'] = self.floating_style.get()
        data['size_percent'] = self.size_percent
        data['performance_mode'] = self.performance_mode
        data['position_fixed'] = self.position_fixed.get()
        data['transparency_percent'] = self.transparency_percent
        data['brightness_percent'] = self.brightness_percent
        data['drawings'] = self.drawings
        data['using_drawing'] = self.using_drawing
        valid = {key for key, _, _ in self.members()}
        looks = {key: look for key, look in self._looks.items() if key in valid or key == self.current['身体']}
        looks[self.current_member()] = self._live_look()
        shifts = self.shift_settings.copy()
        for field in ('roster', 'bag'):
            if isinstance(shifts.get(field), list):
                shifts[field] = [k for k in shifts[field] if isinstance(k, str) and k in valid]
        if shifts.get('auto') and (not isinstance(shifts.get('roster'), list)
                                   or len(set(shifts['roster'])) < 2):
            shifts['auto'] = False
        data['member_looks'] = looks
        data['member_names'] = self.member_names
        data['shifts'] = shifts
        data['floating_ink'] = self.floating_ink
        data['keyboard_labels'] = self.keyboard_labels.get()
        data['body_shadow'] = self.body_shadow.get()
        data['short_tail'] = self.short_tail.get()
        data['sync_themes'] = self.sync_themes.get()
        data['themes'] = {part: theme.get() for part,theme in self.themes.items()}
        data['palettes'] = self.palettes
        data['palette_history'] = self.palette_history
        data['click_marks'] = self.click_marks.get()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            tmp.replace(self.path)
            self._looks = looks
            self.shift_settings.update(shifts)
            return True
        except OSError as exc:
            messagebox.showerror('配色保存失败', str(exc), parent=self.root)
            return False

    def choose_floating_ink(self):
        color = pick_rgb(self.root, self.floating_ink, [])
        if color is not None:
            self.floating_ink = color
            self.floating_style.set('custom')
            self.save()

    def choose_performance(self):
        previous = self.performance_mode
        mode = self.performance_choice.get()
        if mode == previous:
            return
        self.performance_mode = mode
        if not self.save():
            self.performance_mode = previous
            self.performance_choice.set(previous)

    def attach(self, menu, open_size=None, open_transparency=None, open_brightness=None):
        custom = self.custom_menu = tk.Menu(menu, tearoff=False)
        menu.add_cascade(label='自定义', menu=custom)
        for part in PRESETS:
            parent = self.menus['眼睛'] if part == '瞳孔' else custom
            sub = tk.Menu(parent, tearoff=False, postcommand=lambda p=part: self.fill_menu(p))
            self.menus[part] = sub
            if part != '瞳孔':
                custom.add_cascade(label=part, menu=sub)
        for part in PRESETS:
            self.fill_menu(part)
        keyboard = tk.Menu(custom, tearoff=False)
        custom.add_cascade(label='键盘', menu=keyboard)
        keyboard.add_command(label='自定义绘制',command=lambda:self.edit_palette('键盘'))
        keyboard.add_checkbutton(label='显示按键',variable=self.keyboard_labels,command=self.save)
        self.add_theme(keyboard, '键盘')
        floating = tk.Menu(custom, tearoff=False)
        custom.add_cascade(label='浮字按键提示', menu=floating)
        floating.add_command(label='自定义绘制',command=lambda:self.edit_palette('浮字按键提示'))
        if any((open_size, open_transparency, open_brightness)):
            settings = tk.Menu(custom, tearoff=False)
            custom.add_cascade(label='小猫设置', menu=settings)
            for label, action in (('小猫大小…', open_size), ('小猫透明度…', open_transparency),
                                  ('小猫明暗度…', open_brightness)):
                if action is not None:
                    settings.add_command(label=label, command=action)
        performance = tk.Menu(custom, tearoff=False)
        custom.add_cascade(label='性能模式', menu=performance)
        for label, value in PERFORMANCE_MODES.items():
            performance.add_radiobutton(label=label, value=value, variable=self.performance_choice,
                                        command=self.choose_performance)
        return floating

    def palette_color(self,part,slot):
        palette=self.palettes[part]
        key=slot
        if palette['mode']=='single':
            key='single_base' if slot==KEY_BASE else 'single'
        color=palette[key]
        return '#fe00ff' if color=='#ff00ff' else color

    def edit_eyes(self):
        window = self.palette_windows.get('眼睛')
        if window is not None and window.winfo_exists():
            window.lift()
            return
        window = self.palette_windows['眼睛'] = tk.Toplevel(self.root)
        window.title('小猫 · 异瞳设置')
        window.attributes('-topmost', True)
        window.resizable(False, False)
        panel = ttk.Frame(window, padding=12)
        panel.pack()
        ttk.Label(panel, text='按画面左右分别选色，修改会自动保存。').grid(
            row=0, column=0, columnspan=2, pady=(0, 8))
        previews = []
        def choose(side, color=None):
            pair = list(self.eye_colors())
            if color is None:
                color = pick_rgb(window, pair[side], self.history['眼睛'])
            if color is not None:
                pair[side] = color
                self.select_eyes(*pair)
        def refresh():
            for (canvas, button), color in zip(previews, self.eye_colors()):
                canvas.itemconfigure('iris', fill=color)
                canvas.itemconfigure('pupil', fill=self.current['瞳孔'])
                button.configure(text='自定义  ' + color.upper())
            swap.configure(state='normal' if self.eye_pair else 'disabled')
            reset.configure(state='normal' if self.eye_pair else 'disabled')
        for side, title in enumerate(('画面左侧', '画面右侧')):
            group = ttk.LabelFrame(panel, text=title, padding=8)
            group.grid(row=1, column=side, padx=4, sticky='ew')
            canvas = tk.Canvas(group, width=86, height=56, highlightthickness=0)
            canvas.grid(row=0, column=0, columnspan=3, pady=(0, 6))
            canvas.create_oval(14, 5, 72, 51, outline='#171717', width=2, tags='iris')
            canvas.create_oval(35, 11, 51, 45, outline='', tags='pupil')
            for col, (label, color) in enumerate(PRESETS['眼睛'].items()):
                ttk.Button(group, text=label, width=5, command=lambda i=side, c=color: choose(i, c)).grid(
                    row=1, column=col, padx=1)
            button = ttk.Button(group, command=lambda i=side: choose(i))
            button.grid(row=2, column=0, columnspan=3, sticky='ew', pady=(6, 0))
            previews.append((canvas, button))
        actions = ttk.Frame(panel)
        actions.grid(row=2, column=0, columnspan=2, sticky='ew', padx=4, pady=(12, 0))
        swap = ttk.Button(actions, text='左右互换', command=lambda: self.select_eyes(*self.eye_colors()[::-1]))
        swap.pack(side='left')
        reset = ttk.Button(actions, text='恢复同色', command=lambda: self.select('眼睛', self.current['眼睛']))
        reset.pack(side='left', padx=4)
        ttk.Button(actions, text='完成', command=window.destroy).pack(side='right')
        window.bind('<Escape>', lambda event: window.destroy())
        self.watch_eyes(window, refresh)
        refresh()

    def edit_palette(self,part):
        window=self.palette_windows.get(part)
        if window is not None and window.winfo_exists():
            window.lift()
            return
        window=tk.Toplevel(self.root)
        self.palette_windows[part]=window
        window.title(part+' · 自定义绘制')
        window.attributes('-topmost',True)
        window.resizable(False,False)
        panel=ttk.Frame(window,padding=12)
        panel.pack()
        mouse=part=='鼠标'
        palette=self.current if mouse else self.palettes[part]
        mode=tk.StringVar(window,value='single' if mouse else palette['mode'])
        modes=ttk.Frame(panel)
        modes.pack(fill='x')
        rows=ttk.Frame(panel)
        rows.pack(fill='x',pady=(6,0))
        saved=ttk.LabelFrame(panel,text='最近保存的 3 套方案',padding=5)
        saved.pack(fill='x',pady=(8,0))
        history=ttk.Combobox(saved,state='readonly')
        history.pack(fill='x')
        naming=ttk.Frame(saved)
        naming.pack(fill='x',pady=(5,0))
        ttk.Label(naming,text='方案名').pack(side='left')
        name=ttk.Entry(naming,width=14)
        name.pack(side='left',fill='x',expand=True,padx=4)
        def group():
            return part+'/'+mode.get()
        def palette_key(slot):
            return 'single_base' if slot==KEY_BASE and mode.get()=='single' else slot
        def update_list():
            history.configure(values=[item['name'] for item in self.palette_history[group()]])
            history.set('')
        def store():
            title=name.get().strip() or datetime.now().strftime('%m-%d %H:%M:%S')
            snapshot={slot:palette[palette_key(slot)] for slot in palette_slots(part,mode.get())}
            old=self.palette_history[group()]
            others=[item for item in old if item['name']!=title]
            self.palette_history[group()]=[dict(name=title,colors=snapshot)]+others[:MAX_PALETTES-1]
            if not self.save():
                self.palette_history[group()]=old
                return
            update_list()
            history.current(0)
            name.delete(0,'end')
            name.insert(0,title)
        def restore(event):
            index=history.current()
            if index<0:
                return
            item=self.palette_history[group()][index]
            previous={palette_key(slot):palette[palette_key(slot)] for slot in palette_slots(part,mode.get())}
            for slot in palette_slots(part,mode.get()):
                palette[palette_key(slot)]=item['colors'][slot]
            if not self.save():
                palette.update(previous)
                history.set('')
                return
            if mouse:
                self.variables[part].set(palette[part])
                history.current(index)
            name.delete(0,'end')
            name.insert(0,item['name'])
            refresh()
        save_button=ttk.Button(naming,text='保存方案',command=store)
        save_button.pack(side='right')
        history.bind('<<ComboboxSelected>>',restore)
        def reset_mixed():
            slots=palette_slots(part,'mixed')
            previous={slot:palette[slot] for slot in slots}
            palette.update({slot:slot for slot in slots})
            if not self.save():
                palette.update(previous)
                return
            history.set('')
            name.delete(0,'end')
            refresh()
        def choose(key):
            color=pick_rgb(window,palette[key],[])
            if color is not None:
                if mouse:
                    self.select(part,color)
                else:
                    palette[key]=color
                    self.save()
                history.set('')
                refresh()
        def refresh():
            for child in rows.winfo_children():
                child.destroy()
            keyboard=part=='键盘'
            mixed=mode.get()=='mixed'
            is_default=mixed and all(palette[slot].lower()==slot for slot in palette_slots(part,'mixed'))
            save_button.configure(state='disabled' if is_default else 'normal')
            entries=[(palette_key(KEY_BASE),'底色（普通键和键盘外壳）')] if keyboard else []
            if mouse:
                entries.append((part,'鼠标颜色'))
            elif mode.get()=='single':
                entries.append(('single','特殊键颜色' if keyboard else '浮字颜色'))
            else:
                for i,key in enumerate(KEY_ACCENTS):
                    label=ACCENT_NAMES[i]
                    if keyboard:
                        label+=' · '+KEY_GROUPS[i]
                    entries.append((key,label))
            for i,(key,label) in enumerate(entries):
                ttk.Label(rows,text=label).grid(row=i,column=0,sticky='w',padx=(0,10),pady=3)
                swatch=palette[key]
                button=tk.Button(rows,bg=swatch,activebackground=swatch,width=8,text=swatch.upper(),
                                 fg='black' if sum(bytes.fromhex(swatch[1:]))>380 else 'white',
                                 command=lambda k=key:choose(k))
                button.grid(row=i,column=1,sticky='e')
            if mixed:
                ttk.Button(rows,text='默认',command=reset_mixed).grid(row=len(entries),column=1,sticky='e',pady=(5,0))
        def switch():
            palette['mode']=mode.get()
            self.save()
            update_list()
            name.delete(0,'end')
            refresh()
        if not mouse:
            for label,value in [('纯色','single'),('混合','mixed')]:
                ttk.Radiobutton(modes,text=label,variable=mode,value=value,command=switch).pack(side='left',padx=3)
        else:
            def mouse_changed(*args):
                history.set('')
                window.after_idle(lambda:refresh() if window.winfo_exists() else None)
            variable=self.variables[part]
            token=variable.trace_add('write',mouse_changed)
            window.bind('<Destroy>',lambda e:variable.trace_remove('write',token) if e.widget==window else None)
        update_list()
        refresh()

    def apply_theme(self, part):
        if self.sync_themes.get():
            dark = self.themes[part].get()
            for theme in self.themes.values():
                theme.set(dark)
        self.save()

    def add_theme(self, menu, part):
        menu.add_separator()
        for label,value in [('浅色',0),('深色',1)]:
            menu.add_radiobutton(label=label,variable=self.themes[part],value=value,
                                 command=lambda: self.apply_theme(part))
        menu.add_checkbutton(label='键鼠字协同',variable=self.sync_themes,
                             command=lambda: self.apply_theme(part))

    def fill_menu(self, part):
        sub = self.menus[part]
        # Windows asks Tk to prepare all cascades even for a top-level popup.
        # Radio/check marks are live Tk variables, only rebuild changed entries.
        signature = tuple(self.history[part])
        if part == '身体':
            recent = self.recent_drawings()[:2]
            signature = (tuple((id(cat), cat['name'], self.member_look(cat.get('member_id'))) for cat in recent),
                         tuple(self.member_names.items()), self.drawing_thumbnail, self.open_painter,
                         self.sharing)
        if getattr(sub, 'content_signature', None) == signature:
            return
        sub.delete(0, 'end')
        def choice(label, color):
            sub.add_radiobutton(label=label, value=color, variable=self.variables[part],
                                command=lambda: self.select(part,color))
        def choose():
            current = self.current[part]
            self.select(part,pick_rgb(self.root, current if is_rgb(current) else '#f3f1eb', self.history[part]))
        if part == '身体':
            if self.open_painter:
                sub.add_command(label='自定义绘制', command=self.open_painter)
            if self.sharing:
                sub.add_command(label='给小猫起名…', command=self.sharing.rename)
                sub.add_command(label='分享我的小猫…', command=self.sharing.share)
                sub.add_command(label='领养新小猫…', command=self.sharing.adopt)
                sub.add_separator()
        elif part == '鼠标':
            sub.add_command(label='自定义绘制',command=lambda:self.edit_palette(part))
        else:
            sub.add_command(label='自定义绘制',command=choose)
        if part == '眼睛':
            sub.add_command(label='异瞳设置…', command=self.edit_eyes)
        for label,color in PRESETS[part].items():
            if part == '身体' and color in self.member_names:
                label += ' · ' + self.member_names[color]
            choice(label,color)
        sub.add_separator()
        if part == '眼睛':
            sub.add_cascade(label='瞳孔', menu=self.menus['瞳孔'])
            sub.add_separator()
        if part == '身体':
            for label,value in [('无阴影',0),('有阴影',1)]:
                sub.add_radiobutton(label=label, variable=self.body_shadow, value=value, command=self.save)
            sub.add_separator()
            for label,value in [('长尾巴',0),('短尾巴',1)]:
                sub.add_radiobutton(label=label, variable=self.short_tail, value=value, command=self.save)
            sub.add_separator()
            sub.add_command(label='最近使用的自定义小猫',state='disabled')
            self.menu_thumbnails.clear()
            for item in recent:
                image_options={}
                if self.drawing_thumbnail:
                    image=self.drawing_thumbnail(item,(30,36))
                    self.menu_thumbnails.append(image)
                    image_options=dict(image=image,compound='left')
                sub.add_command(label=item['name'],command=lambda cat=item:self.use_drawing(cat),
                                **image_options)
            sub.content_signature = signature
            return
        if part == '鼠标':
            self.add_theme(sub, part)
            sub.add_checkbutton(label='点击拟声线',variable=self.click_marks,command=self.save)
            sub.add_separator()
        sub.add_command(label='最近使用的自定义颜色', state='disabled')
        for color in self.history[part]:
            choice(color.upper(),color)
        sub.content_signature = signature
