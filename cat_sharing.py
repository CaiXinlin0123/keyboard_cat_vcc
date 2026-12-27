"""Windows UI for renaming a pet and exchanging one pet at a time."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from cat_certificate import make_certificate
from cat_colors import MAX_DRAWINGS, PRESETS
from cat_file import clean_name, read_cat, write_cat
from coat_painter import encode_texture
from shift_preview import portrait, preset_base, preset_paint
from shift_roster import CREAM, INK, MUTED, ACCENT, EDGE

_PRESETS = {value: label for label, value in PRESETS['身体'].items()}
_RENDER = ThreadPoolExecutor(max_workers=1, thread_name_prefix='certificate')


def cat_data(colors, key):
    """Copy only the selected pet's appearance. Never copy IDs or the full profile."""
    for member, name, drawing in colors.members():
        if member == key:
            break
    else:
        raise ValueError('找不到这只小猫，请重新选择。')
    left, right, pupil, short = colors.member_look(key)
    record = drawing or {}
    preset = key if drawing is None else record.get('preset')
    return dict(name=name, left=left, right=right, pupil=pupil, short=short,
                base=preset_base(preset) if preset else record['base'], preset=preset,
                png=None if preset else record['png'],
                underpaint=None if preset else record.get('underpaint'),
                tail_version=2 if preset else record.get('tail_version', 1))


def adoption_record(data, name):
    """A preset gets a paintable pattern as well as its original moving coat."""
    record = dict(name=clean_name(name), base=data['base'], tail_version=2)
    if data['preset']:
        key = record['preset'] = data['preset']
        record['base'] = preset_base(key)
        record['png'] = encode_texture(preset_paint(key, data['short']))
    else:
        record['png'] = data['png']
        if data['underpaint']:
            record['underpaint'] = data['underpaint']
    return record


def safe_filename(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .')
    return '小猫VCC-' + (name or '小猫')


def suggested_name(name, members):
    names = {title for _, title, _ in members}
    result = name
    number = 1
    while result in names:
        number += 1
        suffix = f'（{number}）'
        result = name[:20-len(suffix)] + suffix
    return result


class CatSharing:
    def __init__(self, root, colors, painter, shifts):
        self.root, self.colors, self.painter, self.shifts = root, colors, painter, shifts
        self.choosing_file = False
        self.dialog = None

    def _available(self):
        if self.dialog is not None and self.dialog.winfo_exists():
            self.dialog.lift()
            return False
        if self.painter.window is not None and self.painter.window.winfo_exists():
            messagebox.showinfo('自定义绘制', '请先完成绘制并关闭画板，再管理小猫。', parent=self.painter.window)
            self.painter.window.lift()
            return False
        return not self.shifts.active and not self.choosing_file

    def share(self):
        if self._available():
            self.dialog = PetDialog(self)

    def rename(self):
        if self._available():
            self.dialog = PetDialog(self, focus_name=True)

    def adopt(self):
        if not self._available():
            return
        self.choosing_file = True
        try:
            path = filedialog.askopenfilename(
                title='选择小猫存档或领养证原图', parent=self.root,
                filetypes=[('小猫存档和领养证', ('*.vcccat', '*.png')),
                           ('小猫存档', '*.vcccat'), ('猫咪领养证', '*.png')])
            if path:
                self.dialog = PetDialog(self, incoming=read_cat(path))
        except (OSError, ValueError) as error:
            messagebox.showerror('无法领养这只小猫', str(error), parent=self.root)
        finally:
            self.choosing_file = False


class PetDialog(tk.Toplevel):
    """The preview and the file writer use the same immutable snapshot."""
    def __init__(self, owner, incoming=None, focus_name=False):
        super().__init__(owner.root, bg=CREAM)
        self.withdraw()
        self.owner, self.colors = owner, owner.colors
        self.incoming = incoming
        self.adopting = incoming is not None
        self.title('领养新小猫' if self.adopting else '小猫名字与分享')
        self.attributes('-topmost', True)
        self.resizable(False, False)
        self.card = self.future = self.pending = None
        self.name_trace = None
        self.members = self.colors.members()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.scale = min(self.winfo_fpixels('1i') / 96, (sw-46)/665, (sh-90)/442)
        p = self.px
        self.name = tk.StringVar(self)
        self.stage = tk.Canvas(self, width=p(280), height=p(350), bg='#ffead3',
                               bd=0, highlightthickness=0)
        self.stage.pack(side='left', padx=(p(20),0), pady=p(20))
        self.panel = tk.Frame(self, bg=CREAM, width=p(315))
        self.panel.pack(side='left', padx=p(22), pady=p(18))
        # Keep the two modes aligned irrespective of the selected name or font.
        tk.Frame(self.panel, width=p(315), height=1, bg=CREAM).pack()
        self.label('要把我带回家吗？' if self.adopting else '给小猫一张领养证', 21, True)
        if self.adopting:
            self.label('确认后，小猫会加入收藏，马上到桌面陪你。', 13, color=MUTED, top=6)
        else:
            self.label('选择一只小猫', 13, color=MUTED, top=12)
            self.chooser = ttk.Combobox(self.panel, state='readonly', font=self.face(14), width=16)
            self.chooser.pack(fill='x', pady=(p(4),0))
            self.chooser.bind('<<ComboboxSelected>>', self._select)
        self.label('猫咪名字', 13, color=MUTED, top=12)
        row = tk.Frame(self.panel, bg=CREAM)
        row.pack(fill='x', pady=(p(4),0))
        self.entry = tk.Entry(row, textvariable=self.name, font=self.face(15), fg=INK,
                              width=14, bd=0, highlightthickness=1,
                              highlightbackground=EDGE, highlightcolor=ACCENT)
        self.entry.pack(side='left', expand=True, fill='both', ipady=p(5))
        if self.adopting:
            self.join = tk.BooleanVar(self, value=False)
            tk.Checkbutton(self.panel, text='同时加入换班名单', variable=self.join,
                           bg=CREAM, activebackground=CREAM, fg=INK, selectcolor='white',
                           font=self.face(14)).pack(anchor='w', pady=(p(12),0))
            count = len(self.colors.drawings)
            full = count >= MAX_DRAWINGS
            capacity = (f'已收藏 {count} 只。请先选一只替换，也可以取消。' if full
                        else f'目前已收藏 {count} 只，还能领养 {MAX_DRAWINGS-count} 只。')
            self.label(capacity, 13, color=MUTED, top=8)
            self.action = self.button(self.panel, '选择要替换的小猫…' if full else '带它回家',
                                      self._confirm, primary=True)
            self.action.pack(fill='x', pady=(p(16),0))
            self.button(self.panel, '再想想', self.destroy).pack(fill='x', pady=(p(7),0))
            name = suggested_name(incoming['name'], self.members)
            self.name.set(name)
            self._portrait()
            if name != incoming['name']:
                self.label('已有同名小猫，已帮你加上编号，可以修改。', 12, color=ACCENT, top=6)
        else:
            self.save_name = self.button(row, '保存名字', self._save_name)
            self.save_name.pack(side='right', padx=(p(6),0))
            self.notice = self.label('名字最多 20 个字符。', 12, color=MUTED, top=4)
            tk.Frame(self.panel, bg=EDGE, height=1).pack(fill='x', pady=p(12))
            self.export_card = self.button(self.panel, '导出领养证  ·  PNG', lambda: self._export('.png'), True)
            self.export_card.pack(fill='x')
            self.export_file = self.button(self.panel, '导出小猫存档  ·  .vcccat', lambda: self._export('.vcccat'))
            self.export_file.pack(fill='x', pady=(p(7),0))
            self.label('两种文件都能领养。转发时请选择发送文件，截图或压缩后的图片可能会丢失猫咪数据。',
                       13, color=MUTED, top=9)
            self._choices(self.colors.current_member())
            self._select()
            self.name_trace = self.name.trace_add('write', self._name_changed)
        self.bind('<Escape>', lambda event: self.destroy())
        self.entry.bind('<Return>', lambda event: self._confirm() if self.adopting else self._save_name())
        self.update_idletasks()
        x = max(0, (sw-self.winfo_reqwidth())//2)
        y = max(0, (sh-self.winfo_reqheight()-p(60))//2)
        self.geometry(f'+{x}+{y}')
        self.deiconify()
        self.grab_set()
        if focus_name:
            self.entry.focus_set()
            self.entry.select_range(0, 'end')
        else:
            self.focus_set()

    def px(self, value):
        return max(1, round(value*self.scale))

    def face(self, size, bold=False):
        return ('Microsoft YaHei UI', -self.px(size), 'bold' if bold else 'normal')

    def label(self, text, size, bold=False, color=INK, top=0):
        label = tk.Label(self.panel, text=text, font=self.face(size, bold), bg=CREAM, fg=color,
                         wraplength=self.px(313), justify='left', anchor='w', padx=0, pady=0)
        label.pack(anchor='w', pady=(self.px(top) if top else 0, 0))
        return label

    def button(self, parent, text, command, primary=False):
        return tk.Button(parent, text=text, command=command, font=self.face(14, primary),
                         fg='white' if primary else INK, bg=ACCENT if primary else '#f5e6d7',
                         activebackground='#91391c' if primary else '#ecd7c2',
                         activeforeground='white' if primary else INK, bd=0, relief='flat',
                         cursor='hand2', padx=self.px(11), pady=self.px(6))

    def _portrait(self):
        p = self.px
        art = portrait(self.incoming, (p(210), p(251)))
        self.photo = ImageTk.PhotoImage(art, master=self)
        self.stage.create_oval(p(17), p(36), p(263), p(282), outline='', fill='#fff6e8')
        self.stage.create_oval(p(74), p(267), p(206), p(282), outline='', fill='#edc8a7')
        self.stage.create_image(p(140), p(154), image=self.photo)
        self.stage.create_text(p(140), p(314), text='等你来接我回家', fill=ACCENT, font=self.face(16,True))

    def _choices(self, current):
        self.members = self.colors.members()
        labels = []
        for i, (key, name, record) in enumerate(self.members):
            kind = _PRESETS[key] if record is None else f'收藏 {i-len(_PRESETS)+1:02d}'
            label = kind if name == kind else f'{kind}  ·  {name}'
            labels.append(label if len(label)<=36 else label[:35]+'…')
        self.chooser.configure(values=labels)
        self.chooser.current(next((i for i,r in enumerate(self.members) if r[0]==current), 0))

    def _select(self, event=None):
        self.key, name, _ = self.members[self.chooser.current()]
        self.data = cat_data(self.colors, self.key)
        self.name.set(name)
        self._cancel_preview()
        self.card = None
        self._name_changed()
        self.stage.delete('all')
        self.stage.create_text(self.px(140), self.px(175), text='正在盖爪印…',
                               fill=ACCENT, font=self.face(15,True))
        # Expensive print-resolution rendering never blocks the live animation.
        self.future = _RENDER.submit(make_certificate, self.data)
        self.pending = self.after(35, self._show_card)

    def _show_card(self):
        self.pending = None
        if not self.future.done():
            self.pending = self.after(35, self._show_card)
            return
        self.stage.delete('all')
        try:
            self.card = self.future.result()
            size = (self.px(280), self.px(350))
            self.photo = ImageTk.PhotoImage(self.card.resize(size, Image.Resampling.LANCZOS), master=self)
            self.stage.create_image(0, 0, image=self.photo, anchor='nw')
            self._name_changed()
        except (OSError, ValueError, RuntimeError) as error:
            self.stage.create_text(self.px(140), self.px(175), text='证书预览暂时不可用',
                                   fill=ACCENT, font=self.face(14))
            messagebox.showerror('生成领养证失败', str(error), parent=self)

    def _name_changed(self, *args):
        dirty = self.name.get() != self.data['name']
        try:
            clean_name(self.name.get())
            valid = True
        except ValueError:
            valid = False
        self.save_name.configure(state='normal' if valid and dirty else 'disabled')
        self.export_card.configure(state='normal' if valid and not dirty and self.card else 'disabled')
        self.export_file.configure(state='normal' if valid and not dirty else 'disabled')
        text = ('请输入 1～20 个字符的名字。' if not valid else
                '保存名字后即可导出。' if dirty else '名字最多 20 个字符。')
        self.notice.configure(text=text, fg=ACCENT if dirty or not valid else MUTED)

    def _save_name(self):
        try:
            if self.colors.rename_member(self.key, self.name.get()):
                self._choices(self.key)
                self._select()
                self.owner.shifts.refresh()
        except ValueError as error:
            messagebox.showerror('无法保存名字', str(error), parent=self)

    def _export(self, suffix):
        file_type = '猫咪领养证' if suffix=='.png' else '小猫存档'
        path = filedialog.asksaveasfilename(
            parent=self, title='导出'+file_type, filetypes=[(file_type, '*'+suffix)],
            defaultextension=suffix, initialfile=safe_filename(self.data['name'])+suffix)
        if not path:
            return
        try:
            if Path(path).suffix.lower() != suffix:
                raise ValueError('请把文件保存为 '+suffix+' 格式。')
            write_cat(path, self.data, self.card if suffix=='.png' else None)
            self.notice.configure(text=file_type+'已保存。', fg='#246d55')
        except (OSError, ValueError) as error:
            messagebox.showerror('保存失败', str(error), parent=self)

    def _confirm(self):
        try:
            data = self.incoming
            record = adoption_record(data, self.name.get())
            replace = None
            if len(self.colors.drawings) >= MAX_DRAWINGS:
                replace = self.owner.painter.choose_replacement(self.colors.drawings, parent=self)
                if replace is None:
                    return
            look = data['left'], data['right'], data['pupil'], data['short']
            if self.colors.adopt(record, look, self.join.get(), replace):
                self.destroy()
                self.owner.shifts.reset_clock()
                self.owner.shifts.refresh()
        except ValueError as error:
            messagebox.showerror('暂时无法领养', str(error), parent=self)

    def _cancel_preview(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        if self.future is not None:
            self.future.cancel()
            self.future = None

    def destroy(self):
        self._cancel_preview()
        if self.name_trace is not None:
            self.name.trace_remove('write', self.name_trace)
            self.name_trace = None
        self.card = self.photo = None
        super().destroy()
        # Tcl objects must be released by the UI thread, not by a later
        # collection of widget reference cycles in the certificate worker.
        self.name = self.join = None
        self.members = self.data = self.incoming = None

