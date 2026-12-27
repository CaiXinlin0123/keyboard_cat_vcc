"""Select a shift roster without changing the active cat or its settings."""
import tkinter as tk
from tkinter import font, ttk

CREAM = '#fff8ee'
INK = '#4f352b'
MUTED = '#795f51'
ACCENT = '#b64a25'
EDGE = '#ead8c7'


def rounded(canvas, x, y, w, h, radius, **style):
    r = radius
    return canvas.create_polygon(
        x+r,y, x+w-r,y, x+w,y, x+w,y+r, x+w,y+h-r, x+w,y+h,
        x+w-r,y+h, x+r,y+h, x,y+h, x,y+h-r, x,y+r, x,y,
        smooth=True, splinesteps=12, **style)


def open_roster(root, colors, selected, save, make_preview):
    """Return a non-blocking local modal. Only commit an explicit save."""
    members = colors.members()
    keys = [key for key, _, _ in members]
    chosen = list(dict.fromkeys(key for key in selected if key in keys))
    current = colors.current_member()
    window = tk.Toplevel(root, bg=CREAM)
    window.withdraw()
    window.title('猫咪值班室')
    window.attributes('-topmost', True)
    window.resizable(False, False)
    screen_w, screen_h = window.winfo_screenwidth(), window.winfo_screenheight()
    scale = min(window.winfo_fpixels('1i') / 96, (screen_w-60)/610, (screen_h-96)/370)

    def px(n):
        return max(1, round(n*scale))

    def face(size, style='normal'):
        return ('Microsoft YaHei UI', -px(size), style)

    def button(parent, text, callback, primary=False):
        return tk.Button(parent, text=text, font=face(14, 'bold' if primary else 'normal'),
                         bg=ACCENT if primary else '#f5e7d7', fg='white' if primary else INK,
                         activebackground='#953b1d' if primary else '#efdbc5',
                         activeforeground='white' if primary else INK, disabledforeground='#edd1c4',
                         relief='flat', bd=0, cursor='hand2', padx=px(15), pady=px(6),
                         command=callback)

    def select_all():
        chosen.extend(key for key in keys if key not in chosen)
        refresh()

    def clear():
        chosen.clear()
        refresh()

    def commit():
        if len(chosen) >= 2 and save(chosen.copy()):
            window.destroy()

    header = tk.Frame(window, bg=CREAM)
    header.pack(fill='x', padx=px(17), pady=(px(16),px(10)))
    paw = tk.Canvas(header, bg=CREAM, width=px(34), height=px(32), highlightthickness=0)
    paw.pack(side='left', padx=(0,px(7)))
    for x,y,w,h in [(2,10,7,9),(9,3,7,10),(18,3,7,10),(25,10,7,9),(8,15,18,14)]:
        paw.create_oval(px(x),px(y),px(x+w),px(y+h), fill='#dc7144', outline='')
    tk.Label(header, text='今天谁陪你打字？', font=face(20,'bold'), fg=INK,
             bg=CREAM).pack(side='left')
    button(header,'清空',clear).pack(side='right')
    button(header,'全选',select_all).pack(side='right',padx=px(8))
    tk.Label(window, text='点击小猫加入或退出，数字表示点选顺序。', font=face(13),
             bg=CREAM, fg=MUTED).pack(anchor='w',padx=px(17),pady=(0,px(6)))

    gallery = tk.Frame(window, bg=CREAM)
    gallery.pack(padx=(px(16),px(8)),fill='both',expand=True)
    columns = 4
    w, h, gap = px(132), px(162), px(10)
    width = columns*(w+gap)-gap
    view = tk.Canvas(gallery, bg=CREAM, bd=0, highlightthickness=0, width=width, height=1)
    view.pack(side='left', fill='both', expand=True)
    scroll = ttk.Scrollbar(gallery, orient='vertical', command=view.yview)
    view.configure(yscrollcommand=scroll.set, yscrollincrement=1)
    tk.Frame(window,height=1,bg=EDGE).pack(fill='x', pady=(px(12),0))
    footer = tk.Frame(window, bg=CREAM)
    footer.pack(fill='x',padx=px(17),pady=px(14))
    status = tk.Label(footer,bg=CREAM,font=face(14,'bold'))
    status.pack(side='left')
    confirm = button(footer,'保存名单',commit,True)
    confirm.pack(side='right')
    button(footer,'取消',window.destroy).pack(side='right',padx=px(9))

    cards = {}
    name_font = font.Font(window, font=face(14,'bold'))

    def refresh():
        order = {key: i for i,key in enumerate(chosen,1)}
        for key, card in cards.items():
            active = key in order
            card.itemconfigure('tile',fill='#ffecd8' if active else '#fffefd',
                               outline='#e48650' if active else EDGE)
            card.itemconfigure('badge',fill=ACCENT if active else 'white',
                               outline=ACCENT if active else '#ceb9a9')
            card.itemconfigure('number',text=order.get(key,''))
        enough = len(chosen)>=2
        status.configure(text=f'已选 {len(chosen)} 只' + ('' if enough else '  ·  请至少选 2 只'),
                         fg=INK if enough else ACCENT)
        confirm.configure(state='normal' if enough else 'disabled',bg=ACCENT if enough else '#ad8c7b')

    def toggle(key):
        if key in chosen:
            chosen.remove(key)
        else:
            chosen.append(key)
        refresh()

    def reveal(card, top):
        card.itemconfigure('tile',width=px(3))
        offset = view.canvasy(0)
        if top < offset or top+h > offset+view.winfo_height():
            target = top if top < offset else top+h-view.winfo_height()
            view.yview_moveto(target/total_height)

    def add_card(key, name, x, y):
        card = cards[key] = tk.Canvas(view, width=w, height=h, highlightthickness=0,
                                      bg=CREAM, bd=0, takefocus=True, cursor='hand2')
        view.create_window(x,y,window=card,anchor='nw')
        p = px(2)
        rounded(card, p,p,w-2*p,h-2*p,px(14),width=px(1.5),tags='tile')
        card.create_oval(px(10),px(10),px(32),px(32),tags='badge',width=px(1.5))
        card.create_text(px(21),px(21),fill='white',font=face(12,'bold'),tags='number')
        if key == current:
            rounded(card,w-px(65),px(10),px(54),px(21),px(10),fill='#cfebdc',outline='')
            card.create_text(w-px(38),px(20),text='值班中',font=face(12,'bold'),fill='#216550')
        card.create_oval(px(35),px(121),w-px(35),px(129),fill='#eddbc8',outline='')
        card.create_image(w//2,px(81),tags='preview')
        short = ' '.join(name.split())[:32] or '未命名'
        if name_font.measure(short)>w-px(15):
            while short and name_font.measure(short+'…')>w-px(15):
                short=short[:-1]
            short+='…'
        card.create_text(w//2,h-px(19),text=short,fill=INK,font=face(14,'bold'))
        card.bind('<Button-1>',lambda e:toggle(key))
        card.bind('<space>',lambda e:toggle(key))
        card.bind('<FocusIn>',lambda e:reveal(card,y))
        card.bind('<FocusOut>',lambda e:card.itemconfigure('tile',width=px(1.5)))
        card.bind('<Enter>',lambda e:card.itemconfigure('tile',width=px(3)))
        card.bind('<Leave>',lambda e:card.itemconfigure('tile',width=px(1.5)))

    y = 0
    for custom, title in [(False,'内置花色'),(True,'我的小猫')]:
        group = [(key,name) for key,name,art in members if (art is not None)==custom]
        if not group:
            continue
        view.create_text(px(3),y+px(14),text=title,anchor='w',fill=MUTED,font=face(13,'bold'))
        y += px(30)
        for i,(key,name) in enumerate(group):
            add_card(key,name,(i%columns)*(w+gap),y+(i//columns)*(h+gap))
        y += ((len(group)+columns-1)//columns)*(h+gap)
    total_height = max(1,y-gap)
    window.update_idletasks()
    height = min(total_height,px(560),screen_h-window.winfo_reqheight()-px(90))
    view.configure(scrollregion=(0,0,width,total_height),height=max(px(100),height))
    if total_height>height:
        scroll.pack(side='right',fill='y',padx=(px(6),0))

    def on_wheel(event):
        view.yview_scroll((-1 if event.delta>0 else 1)*max(1,abs(event.delta)//120)*px(60),'units')
        return 'break'

    # Draw one portrait per turn so a full gallery won't block the animated cat.
    pending = None
    queue = iter(cards.items())
    def load_next():
        nonlocal pending
        pending = None
        key,card = next(queue,(None,None))
        if card is None:
            return
        try:
            card.photo = make_preview(key, (px(86), px(104)))
            card.itemconfigure('preview',image=card.photo)
        except (OSError,ValueError,tk.TclError):
            card.create_text(w//2,px(79),text='暂无预览',font=face(12),fill=MUTED)
        pending = window.after(8,load_next)

    def cleanup(event):
        if event.widget is window and pending is not None:
            window.after_cancel(pending)

    refresh()
    window.bind('<Escape>',lambda e:window.destroy())
    window.bind('<Destroy>',cleanup)
    window.bind('<MouseWheel>',on_wheel)
    window.update_idletasks()
    window.geometry(f'+{max(0,(screen_w-window.winfo_reqwidth())//2)}+'
                    f'{max(0,(screen_h-window.winfo_reqheight()-px(64))//2)}')
    window.deiconify()
    window.grab_set()
    window.focus_set()
    pending = window.after(1,load_next)
    return window
