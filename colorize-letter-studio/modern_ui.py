"""Compact modern desktop controls with accurate numeric entry + drag sliders."""
import tkinter as tk
from tkinter import ttk
import math

BG='#10141c'; PANEL='#181f2a'; CARD='#202a37'; BORDER='#303d4d'; FG='#e6edf6'; MUTED='#9aaec0'; ACCENT='#32c5d5'
RANGES={
 'smooth':(0,85,1),'joint_depth':(1,30,.5),'joint_wall':(.6,5,.1),'joint_clearance':(.1,1,.05),'screw_pitch':(20,250,5),'height':(20,1000,1),'wall':(.6,6,.1),'depth':(10,250,1),'front':(.6,12,.1),'back':(.6,12,.1),'gap':(0,.9,.05),'rounding':(0,12,.1),
 'radius':(0,20,.1),'relief':(1,40,.5),'relief_shell':(.6,5,.1),'recess':(1,25,.5),'seat':(.6,8,.1),'skirt':(1,30,.5),'standoff':(1,80,1),
 'pattern_w':(1,30,.5),'pattern_h':(1,40,.5),'pattern_pitch':(5,80,1),'side_diameter':(2,25,.5),'side_pitch':(5,100,1),'voronoi_web':(.8,8,.1),
 'pitch':(8,100,1),'margin':(0,25,.5),'ledw':(.1,3,.05),'ledprice':(0,1000,10),'price':(0,15000,100),'bed':(30,500,5),
 'overlayheight':(10,500,1),'overlaydepth':(5,100,1),'overlayx':(-300,500,1),'overlayy':(-300,500,1),'kelvin':(2200,10000,100),'power':(0,3,.05)
}
def theme(style):
    style.theme_use('clam')
    style.configure('.',font=('Segoe UI',10),background=PANEL,foreground=FG,bordercolor=BORDER,lightcolor=PANEL,darkcolor=PANEL,troughcolor=BG)
    style.configure('TFrame',background=PANEL)
    style.configure('TLabel',background=PANEL,foreground=FG)
    style.configure('TButton',background=CARD,foreground=FG,borderwidth=0,relief='flat',padding=(10,7),focuscolor=CARD)
    style.map('TButton',background=[('active','#33475a'),('pressed','#294052')],foreground=[('disabled',MUTED)])
    style.configure('Accent.TButton',background='#087f92',foreground='#ffffff',font=('Segoe UI',10,'bold'),padding=(10,8))
    style.map('Accent.TButton',background=[('active','#1097a7'),('pressed','#066875')])
    for name in ('TEntry','TCombobox'):
        style.configure(name,fieldbackground=CARD,background=CARD,foreground=FG,insertcolor=FG,arrowcolor=ACCENT,bordercolor=BORDER,lightcolor=CARD,darkcolor=CARD,padding=5,borderwidth=1)
    style.map('TCombobox',fieldbackground=[('readonly',CARD)],foreground=[('readonly',FG)],selectbackground=[('readonly',CARD)],selectforeground=[('readonly',FG)])
    style.configure('TNotebook',background=BG,borderwidth=0,tabmargins=(0,0,0,8))
    style.configure('TNotebook.Tab',background=CARD,foreground=MUTED,padding=(8,10),borderwidth=0,font=('Segoe UI',10,'bold'))
    style.map('TNotebook.Tab',background=[('selected','#12606e'),('active','#33475a')],foreground=[('selected','#ffffff')])
    style.configure('TCheckbutton',background=PANEL,foreground=FG,indicatorcolor=CARD,indicatormargin=5,padding=2)
    style.map('TCheckbutton',indicatorcolor=[('selected',ACCENT)],background=[('active',PANEL)])
    style.configure('Vertical.TScrollbar',background='#334659',troughcolor=PANEL,borderwidth=0,arrowcolor=MUTED)
    style.map('Vertical.TScrollbar',background=[('active',ACCENT)])

def scroll_panel(parent):
    canvas=tk.Canvas(parent,bg=PANEL,highlightthickness=0,borderwidth=0)
    sb=ttk.Scrollbar(parent,orient='vertical',command=canvas.yview)
    sb.pack(side='right',fill='y'); canvas.pack(side='left',fill='both',expand=True)
    canvas.configure(yscrollcommand=sb.set)
    frame=ttk.Frame(canvas); win=canvas.create_window(0,0,window=frame,anchor='nw')
    frame.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>',lambda e:canvas.itemconfigure(win,width=e.width))
    # Bind wheel only while cursor is inside this tab, not over the 3D viewport.
    def wheel(e):
        if not canvas.winfo_ismapped(): return
        x,y=canvas.winfo_pointerxy()
        if canvas.winfo_rootx()<=x<canvas.winfo_rootx()+canvas.winfo_width() and canvas.winfo_rooty()<=y<canvas.winfo_rooty()+canvas.winfo_height():
            canvas.yview_scroll(-int(e.delta/120)*3,'units'); return 'break'
    canvas.winfo_toplevel().bind('<MouseWheel>',wheel,add='+')
    return frame

class SliderField(ttk.Frame):
    def __init__(self,parent,key,title,var,changed,live=False):
        super().__init__(parent); self.var=var; self.changed=changed; self.live=live
        self.lo,self.hi,self.step=RANGES.get(key,(0,100,1)); self.dragging=False
        self.pack(fill='x',padx=12,pady=(4,5))
        row=ttk.Frame(self); row.pack(fill='x')
        ttk.Label(row,text=title).pack(side='left')
        entry=ttk.Entry(row,textvariable=var,width=8,justify='right'); entry.pack(side='right')
        self.entry=entry; self.label=row.winfo_children()[0]; self.last_value=var.get(); self.enabled=True
        def commit(e):
            if self.enabled and self.last_value!=var.get(): self.last_value=var.get(); changed()
        entry.bind('<Return>',commit); entry.bind('<FocusOut>',commit)
        self.c=tk.Canvas(self,height=19,bg=PANEL,highlightthickness=0,borderwidth=0,cursor='hand2')
        self.c.pack(fill='x',pady=(1,0)); self.c.bind('<Configure>',lambda e:self.paint())
        self.c.bind('<ButtonPress-1>',self.start); self.c.bind('<B1-Motion>',self.move); self.c.bind('<ButtonRelease-1>',self.end)
        self.trace=var.trace_add('write',lambda *a:self.paint())
        self.bind('<Destroy>',self.destroy_trace,add='+')
    def set_enabled(self,on):
        if self.enabled==bool(on):return
        self.enabled=bool(on); self.entry.configure(state='normal' if on else 'disabled'); self.label.configure(foreground=FG if on else MUTED); self.paint()
    def destroy_trace(self,event):
        if event.widget is self:
            try:self.var.trace_remove('write',self.trace)
            except tk.TclError:pass
    def paint(self):
        try:
            v=float(self.var.get().replace(',','.'))
            if not math.isfinite(v): return
            w=max(20,self.c.winfo_width()); x=8+(w-16)*max(0,min(1,(v-self.lo)/(self.hi-self.lo)))
            self.c.delete('all'); self.c.create_line(8,9,w-8,9,fill=BORDER,width=4,capstyle='round')
            self.c.create_line(8,9,x,9,fill=ACCENT if self.enabled else BORDER,width=4,capstyle='round')
            self.c.create_oval(x-5,4,x+5,14,fill=FG if self.enabled else MUTED,outline=ACCENT if self.enabled else BORDER,width=1)
        except (ValueError,tk.TclError):pass
    def start(self,e):
        if not self.enabled:return
        self.dragging=True; self.move(e)
    def move(self,e):
        if not self.enabled or not self.dragging:return
        x=max(0,min(1,(e.x-8)/max(1,self.c.winfo_width()-16)))
        val=self.lo+round(x*(self.hi-self.lo)/self.step)*self.step
        val=max(self.lo,min(self.hi,val)); self.var.set(f'{val:.3f}'.rstrip('0').rstrip('.'))
        self.last_value=self.var.get()
        if self.live:self.changed()
    def end(self,e):
        if not self.dragging:return
        self.move(e); self.dragging=False
        if not self.live:self.changed()
