import sys, os, json, traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from viewport import Viewport, smooth_data
from concurrent.futures import ThreadPoolExecutor
from advanced import *
BASE=Path(__file__).resolve().parent
BG='#10151d'; PANEL='#1b2531'; FG='#edf3f9'; ACCENT='#27c5d9'
class Studio(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Colorize Letter Studio 2.1 GPU | Конструктор вывесок'); self.geometry('1400x850'); self.minsize(900,650); self.configure(bg=BG)
        self.source=None; self.overlay=None; self.font=None; self.source_name='Текст'; self.result=None; self.job=None
        self.pool=ThreadPoolExecutor(max_workers=1); self.build_key=None; self.pending_build=None; self.export_pending=False; self.wire=tk.BooleanVar(value=False); self.driver='OpenGL'; self.protocol('WM_DELETE_WINDOW',self.close)
        style=ttk.Style(self); style.theme_use('clam'); style.configure('.',background=PANEL,foreground=FG,fieldbackground='#273544',bordercolor='#334253',font=('Segoe UI',10)); style.configure('TButton',padding=7); style.map('TButton',background=[('active','#375265')]); style.configure('Accent.TButton',background='#087f92',foreground='white',font=('Segoe UI',10,'bold')); style.configure('TCheckbutton',background=PANEL); style.configure('TEntry',insertcolor=FG); style.map('TCombobox',fieldbackground=[('readonly','#273544')],foreground=[('readonly',FG)])
        self.vars={k:tk.StringVar(value=v) for k,v in dict(text='A',height='300',wall='1',depth='60',front='3',back='2.4',gap='0.3',rounding='1',mode='Прямой',radius='2',pitch='35',margin='5',bed='400',price='5500',ledprice='150',ledw='0.72',overlayheight='100',overlaydepth='18',overlayx='90',overlayy='70').items()}; self.oval=tk.BooleanVar(value=False); self.split=tk.BooleanVar(value=False); self.light=tk.BooleanVar(value=False); self.overlay_label=tk.StringVar(value='Нет дополнительного контура'); self.exploded=tk.BooleanVar(value=False); self.view=tk.StringVar(value='Сборка'); self.status=tk.StringVar(value='Готов к работе'); self.info=tk.StringVar(value=''); self.source_label=tk.StringVar(value='Источник: текст')
        header=tk.Frame(self,bg=BG); header.pack(fill='x',padx=18,pady=12); tk.Label(header,text='COLORIZE',font=('Segoe UI',23,'bold'),fg=ACCENT,bg=BG).pack(side='left'); tk.Label(header,text='  LETTER STUDIO  /  2.1 GPU',font=('Segoe UI',15),fg=FG,bg=BG).pack(side='left'); ttk.Button(header,text='Экспорт STL + SVG',style='Accent.TButton',command=self.export).pack(side='right'); ttk.Button(header,text='Открыть SVG',command=self.open_svg).pack(side='right',padx=8)
        main=tk.Frame(self,bg=BG); main.pack(fill='both',expand=True,padx=14,pady=(0,8)); left=tk.Frame(main,bg=PANEL,width=300); left.pack(side='left',fill='y',padx=(0,10)); left.pack_propagate(False); notebook=ttk.Notebook(left); notebook.pack(fill='both',expand=True); left=ttk.Frame(notebook); adv=ttk.Frame(notebook); notebook.add(left,text='Корпус'); notebook.add(adv,text='Профиль / LED'); right=tk.Frame(main,bg=BG); right.pack(side='left',fill='both',expand=True)
        def heading(s): tk.Label(left,text=s,bg=PANEL,fg=ACCENT,font=('Segoe UI',11,'bold'),anchor='w').pack(fill='x',padx=13,pady=(12,5))
        heading('01 / КОНТУР'); tk.Label(left,textvariable=self.source_label,bg=PANEL,fg=FG,wraplength=270,justify='left').pack(anchor='w',padx=13); ttk.Entry(left,textvariable=self.vars['text']).pack(fill='x',padx=13,pady=5); r=ttk.Frame(left); r.pack(fill='x',padx=13); ttk.Button(r,text='Из текста',command=self.use_text).pack(side='left',expand=True,fill='x'); ttk.Button(r,text='Шрифт TTF',command=self.pick_font).pack(side='left',expand=True,fill='x',padx=(5,0)); ttk.Button(left,text='Пример A Wave',command=self.demo).pack(fill='x',padx=13,pady=5)
        heading('02 / РАЗМЕРЫ, ММ')
        for k,title in [('height','Высота'),('wall','Стенка'),('depth','Глубина общая'),('front','Лицевая панель'),('back','Задняя крышка'),('gap','Отступ крышек от края'),('rounding','Скругление контура')]:
            r=ttk.Frame(left); r.pack(fill='x',padx=13,pady=2); ttk.Label(r,text=title).pack(side='left'); e=ttk.Entry(r,textvariable=self.vars[k],width=8,justify='right'); e.pack(side='right'); e.bind('<Return>',lambda e:self.build());
        ttk.Checkbutton(left,text='Овалы 8 × 18 мм в заднике',variable=self.oval,command=self.build).pack(anchor='w',padx=13,pady=5)
        ttk.Button(left,text='Построить 3D-модель',style='Accent.TButton',command=self.build).pack(fill='x',padx=13,pady=8)
        heading('03 / ПРОЕКТ'); r=ttk.Frame(left); r.pack(fill='x',padx=13); ttk.Button(r,text='Сохранить',command=self.save_project).pack(side='left',expand=True,fill='x'); ttk.Button(r,text='Загрузить',command=self.load_project).pack(side='left',expand=True,fill='x',padx=(5,0)); tk.Label(left,text='PETG · сопло 0,8 мм\nСтенка 1 мм = одна линия 1 мм',bg=PANEL,fg='#a5bac9',justify='left',font=('Segoe UI',9)).pack(anchor='w',padx=13,pady=8)
        def field(parent,k,title):
            r=ttk.Frame(parent); r.pack(fill='x',padx=10,pady=2); ttk.Label(r,text=title).pack(side='left'); e=ttk.Entry(r,textvariable=self.vars[k],width=8,justify='right'); e.pack(side='right'); e.bind('<Return>',lambda e:self.build())
        ttk.Label(adv,text='ПОПЕРЕЧНЫЙ ПРОФИЛЬ').pack(anchor='w',padx=10,pady=(9,4)); cb=ttk.Combobox(adv,textvariable=self.vars['mode'],values=['Прямой','Фаска','Овал','Конус','Линза'],state='readonly'); cb.pack(fill='x',padx=10); cb.bind('<<ComboboxSelected>>',lambda e:self.build()); field(adv,'radius','Радиус / смещение, мм'); ttk.Button(adv,text='График профиля',command=self.show_profile).pack(fill='x',padx=10,pady=4)
        ttk.Label(adv,text='LED / СЕБЕСТОИМОСТЬ').pack(anchor='w',padx=10,pady=(8,4))
        for k,t in [('pitch','Шаг LED, мм'),('margin','Отступ центра LED, мм'),('ledw','Вт / модуль'),('ledprice','₸ / модуль'),('price','₸ / кг пластика')]: field(adv,k,t)
        ttk.Button(adv,text='Схема LED',command=self.show_led).pack(fill='x',padx=10,pady=4)
        ttk.Label(adv,text='ДЕЛЕНИЕ И ВТОРОЙ СЛОЙ').pack(anchor='w',padx=10,pady=(8,4)); ttk.Checkbutton(adv,text='Делить при экспорте (прямой)',variable=self.split).pack(anchor='w',padx=10); field(adv,'bed','Размер сегмента, мм'); ttk.Label(adv,textvariable=self.overlay_label,wraplength=265).pack(anchor='w',padx=10); rr=ttk.Frame(adv); rr.pack(fill='x',padx=10); ttk.Button(rr,text='SVG слой',command=self.pick_overlay).pack(side='left',expand=True,fill='x'); ttk.Button(rr,text='Убрать',command=self.clear_overlay).pack(side='left',expand=True,fill='x')
        for k,t in [('overlayheight','Высота слоя, мм'),('overlaydepth','Глубина слоя, мм'),('overlayx','Смещение X, мм'),('overlayy','Смещение Y, мм')]: field(adv,k,t)
        ttk.Button(adv,text='Применить настройки',style='Accent.TButton',command=self.build).pack(fill='x',padx=10,pady=6)
        bar=ttk.Frame(right); bar.pack(fill='x',pady=(0,6)); ttk.Checkbutton(bar,text='Сетка',variable=self.wire,command=self.render).pack(side='left',padx=6); ttk.Checkbutton(bar,text='Свет',variable=self.light,command=self.render).pack(side='left',padx=6); ttk.Checkbutton(bar,text='Разнести детали',variable=self.exploded,command=self.render).pack(side='left',padx=8); cb=ttk.Combobox(bar,textvariable=self.view,values=['Сборка','Корпус','Лицевая панель','Задняя крышка','Второй слой'],state='readonly',width=20); cb.pack(side='left',padx=5); cb.bind('<<ComboboxSelected>>',lambda e:self.render()); ttk.Button(bar,text='Спереди',command=lambda:self.viewport.orient(0,0)).pack(side='right'); ttk.Button(bar,text='Изометрия',command=lambda:self.viewport.orient(-24,18)).pack(side='right',padx=5)
        self.viewport=Viewport(right,on_ready=self.gpu_ready); self.viewport.pack(fill='both',expand=True)
        ttk.Button(bar,text='Вписать',command=self.viewport.fit).pack(side='right',padx=4)
        tk.Label(right,textvariable=self.info,bg=PANEL,fg=FG,anchor='w',font=('Segoe UI',11),padx=12,pady=10).pack(fill='x'); tk.Label(self,textvariable=self.status,bg=BG,fg='#a5bac9',anchor='w',padx=18,pady=5).pack(fill='x'); self.demo()
    def num(self,k): return float(self.vars[k].get().replace(',','.'))
    def use_text(self): self.source=None; self.source_label.set('Источник: текст'); self.build()
    def pick_font(self):
        p=filedialog.askopenfilename(filetypes=[('Шрифт','*.ttf *.otf'),('Все файлы','*.*')]);
        if p: self.font=p; self.use_text()
    def open_svg(self):
        p=filedialog.askopenfilename(filetypes=[('Вектор SVG','*.svg')]);
        if p: self.source=p; self.source_label.set('SVG: '+Path(p).name); self.build()
    def demo(self): self.source=str(BASE/'A_Wave.svg'); self.source_label.set('Пример: A Wave'); self.build()
    def close(self):
        self.pool.shutdown(wait=False,cancel_futures=True); self.destroy()
    def gpu_ready(self,driver):
        self.driver=driver
        if self.result: self.render()
        else: self.status.set('OpenGL: '+driver)
    def snapshot(self):
        numeric=['height','wall','depth','front','back','gap','rounding','radius','pitch','margin','overlayheight','overlaydepth','overlayx','overlayy']
        return (self.source,self.font,self.overlay,self.vars['text'].get(),self.vars['mode'].get(),self.oval.get(),tuple((k,self.num(k)) for k in numeric))
    @staticmethod
    def calculate(key):
        source,font,overlay,text,mode,oval,values=key; v=dict(values)
        g=svg_geometry(source) if source else text_geometry(text,font)
        result=profiled(g,**{k:v[k] for k in ['height','wall','depth','front','back','gap','rounding','radius']},oval=oval,mode=mode)
        parts,p,cap,rear,holes=result
        leds=led_layout(clean(p.intersection(rear)),v['wall'],v['pitch'],v['margin']); extra=None
        if overlay:
            extra=profiled(svg_geometry(overlay),height=v['overlayheight'],wall=v['wall'],depth=v['overlaydepth'],front=v['front'],back=v['back'],gap=v['gap'],rounding=v['rounding'])
            for name,a in extra[0].items(): parts['layer_'+name]=a+np.array([v['overlayx'],v['overlayy'],v['depth']])
        data={k:smooth_data(a) for k,a in parts.items()}
        mass=sum(volume(a) for a in parts.values())*1.27/1000
        return result,leds,extra,data,mass
    def build(self):
        try: key=self.snapshot()
        except Exception as e:
            self.export_pending=False; messagebox.showerror('Размеры',str(e)); return
        if self.job is not None:
            self.pending_build=key
            return
        if key==self.build_key and self.result is not None:
            self.render()
            if self.export_pending: self.export_pending=False; self.export_current()
            return
        self.status.set('Построение модели в фоновом потоке…'); self.start_build(key)
    def start_build(self,key):
        self.job=self.pool.submit(self.calculate,key); self.after(35,lambda:self.poll_build(key))
    def poll_build(self,key):
        if not self.job.done():
            self.after(35,lambda:self.poll_build(key)); return
        job=self.job; self.job=None
        pending=self.pending_build; self.pending_build=None
        if pending is not None and pending!=key:
            self.start_build(pending); return
        try:
            self.result,self.leds,self.overlay_result,data,self.mass=job.result()
            self.build_key=key; self.viewport.set_parts(data); self.render()
            self.status.set('OpenGL: '+self.driver+' | ЛКМ: вращение · ПКМ/СКМ: сдвиг · колесо: масштаб')
        except Exception as e:
            self.export_pending=False; self.status.set('Ошибка построения; прежняя модель сохранена'); messagebox.showerror('Ошибка',str(e)); return
        if self.export_pending: self.export_pending=False; self.export_current()
    def render(self):
        self.viewport.options(self.view.get(),self.exploded.get(),self.light.get(),self.wire.get())
        if not self.result:return
        p=self.result[1]; x0,y0,x1,y1=p.bounds; mass=self.mass
        warn=' | ! превышен стол 420 × 420' if max(x1-x0,y1-y0)>420 else ''
        try:
            cost=mass*self.num('price')/1000+len(self.leds)*self.num('ledprice')
            self.info.set(f'{x1-x0:.1f} × {y1-y0:.1f} мм | ~{mass:.0f} г PETG | LED: {len(self.leds)} / {len(self.leds)*self.num("ledw"):.1f} Вт | ~{cost:.0f} ₸'+warn)
        except ValueError: self.info.set(f'{x1-x0:.1f} × {y1-y0:.1f} мм | ~{mass:.0f} г PETG'+warn)
    def pick_overlay(self):
        p=filedialog.askopenfilename(filetypes=[('Вектор SVG','*.svg')]);
        if p: self.overlay=p; self.overlay_label.set(Path(p).name); self.build()
    def clear_overlay(self): self.overlay=None; self.overlay_label.set('Нет дополнительного контура'); self.build()
    def chart_window(self,title):
        w=tk.Toplevel(self); w.title(title); w.geometry('650x620'); fig=Figure(figsize=(6,5),dpi=100,facecolor=BG); ax=fig.add_subplot(111); ax.set_facecolor(BG); ax.tick_params(colors=FG); cv=FigureCanvasTkAgg(fig,master=w); cv.get_tk_widget().pack(fill='both',expand=True); return fig,ax,cv
    def show_profile(self):
        try:
            levels=profile_offsets(self.vars['mode'].get(),self.num('radius'),self.num('depth')-self.num('front')-self.num('back')); fig,ax,cv=self.chart_window('Поперечный профиль: наружная / внутренняя стенки'); z=np.array([v[0] for v in levels]); o=np.array([v[1] for v in levels]); ax.plot(o,z,color=ACCENT,label='Наружная'); ax.plot(o-self.num('wall'),z,color='#ffdf91',label='Внутренняя'); ax.fill_betweenx(z,o-self.num('wall'),o,alpha=.25,color=ACCENT); ax.set_xlabel('Смещение контура, мм',color=FG); ax.set_ylabel('Глубина, мм',color=FG); ax.set_aspect('equal'); ax.grid(alpha=.2); ax.legend(); cv.draw()
        except Exception as e: messagebox.showerror('Профиль',str(e))
    def show_led(self):
        if not self.result: return
        fig,ax,cv=self.chart_window('Схема LED — центры модулей, не фотометрия'); p=self.result[1]
        for poly in polygons(p):
            for r in [poly.exterior,*poly.interiors]: x,y=r.xy; ax.plot(x,y,color=FG,lw=1)
        if self.leds: x,y=zip(*self.leds); ax.scatter(x,y,c=ACCENT,s=30)
        ax.set_aspect('equal'); ax.set_title(f'{len(self.leds)} модулей · {len(self.leds)*self.num("ledw"):.1f} Вт',color=FG); cv.draw()
    def export(self):
        self.export_pending=True
        self.build()
    def export_current(self):
        if not self.result:return
        p=filedialog.askdirectory(title='Папка для экспортируемых деталей');
        if not p: return
        try:
            parts,outline,cap,rear,_=self.result
            if self.split.get() and self.vars['mode'].get()!='Прямой': raise ValueError('Деление работает только для прямого профиля. Отключите деление или выберите прямой профиль.')
            for a in parts.values(): check_mesh(a)
            for k,a in parts.items(): stl(Path(p)/(k+'.stl'),a)
            import trimesh
            scene=trimesh.Scene()
            for k,a in parts.items():
                m=check_mesh(a); m.visual.face_colors=[245,223,158,255] if k.endswith('front') else [65,85,99,255]; m.apply_scale(.001); scene.add_geometry(m,node_name=k,geom_name=k)
            scene.export(str(Path(p)/'assembly.glb'))
            led_svg(Path(p)/'06_led_layout.svg',outline,self.leds)
            if self.overlay_result:
                svg_export(Path(p)/'layer_front.svg',self.overlay_result[2]); svg_export(Path(p)/'layer_back.svg',self.overlay_result[3])
            if self.split.get():
                folder=Path(p)/'segments'; folder.mkdir(exist_ok=True)
                segments=split_straight(outline,cap,rear,**{k:self.num(k) for k in ['wall','depth','front','back','bed']})
                for k,a in segments.items(): check_mesh(a); stl(folder/(k+'.stl'),a)
                stl(folder/'splice_plate_40x16.stl',splice_plate()); (folder/'README.txt').write_text('Segments named X_Y_part. Glue butt joints; use splice plate where it fits. Full models retain global XY coordinates. Extra layer is not segmented.',encoding='utf-8')
            svg_export(Path(p)/'04_front_cut.svg',cap); svg_export(Path(p)/'05_back_cut.svg',rear)
            messagebox.showinfo('Экспорт','Готово: STL деталей, SVG резки и схема LED, GLB сборки.\nПанели приклеиваются к торцам корпуса.'); self.status.set('Экспорт: '+p)
        except Exception as e: messagebox.showerror('Ошибка экспорта',str(e))
    def save_project(self):
        p=filedialog.asksaveasfilename(defaultextension='.clz',filetypes=[('Colorize project','*.clz')]);
        if not p: return
        try:
            payload=dict(values={k:v.get() for k,v in self.vars.items()},oval=self.oval.get(),split=self.split.get(),overlay=Path(self.overlay).read_text(encoding='utf-8-sig') if self.overlay else None,font=self.font,svg=Path(self.source).read_text(encoding='utf-8-sig') if self.source else None)
            Path(p).write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8'); self.status.set('Проект сохранён')
        except Exception as e: messagebox.showerror('Ошибка',str(e))
    def load_project(self):
        p=filedialog.askopenfilename(filetypes=[('Colorize project','*.clz')]);
        if not p: return
        try:
            data=json.loads(Path(p).read_text(encoding='utf-8')); self.font=data.get('font'); self.oval.set(data.get('oval',False)); self.split.set(data.get('split',False)); self.source=None; self.overlay=None; self.overlay_label.set('Нет дополнительного контура')
            for k,v in data['values'].items():
                if k in self.vars: self.vars[k].set(v)
            if data.get('svg'):
                import tempfile
                fd,name=tempfile.mkstemp(suffix='.svg'); os.close(fd); Path(name).write_text(data['svg'],encoding='utf-8'); self.source=name
            if data.get('overlay'):
                import tempfile
                fd,name=tempfile.mkstemp(suffix='.svg'); os.close(fd); Path(name).write_text(data['overlay'],encoding='utf-8'); self.overlay=name; self.overlay_label.set('Слой из проекта')
            self.source_label.set('Проект: '+Path(p).name); self.build()
        except Exception as e: messagebox.showerror('Ошибка проекта',str(e))
if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--self-test':
        # Validate the packaged runtime and bundled sample without opening a GUI.
        result=profiled(svg_geometry(str(BASE/'A_Wave.svg')),mode='Овал',radius=2)
        for part in result[0].values():
            check_mesh(part)
            data=smooth_data(part)
            assert data.shape==(len(part)*3,6) and np.isfinite(data).all()
            assert np.allclose(np.linalg.norm(data[:,3:],axis=1),1,atol=1e-5)
        Path(sys.argv[2]).write_text('OK: packaged geometry and mesh validation',encoding='utf-8')
    elif len(sys.argv)==3 and sys.argv[1]=='--viewport-test':
        import time
        from OpenGL import GL as gl
        root=tk.Tk(); root.geometry('640x480'); errors=[]
        root.report_callback_exception=lambda *args:errors.append(str(args[1]))
        vp=Viewport(root); vp.pack(fill='both',expand=True)
        parts=profiled(svg_geometry(str(BASE/'A_Wave.svg')))[0]
        vp.set_parts({k:smooth_data(a) for k,a in parts.items()})
        deadline=time.monotonic()+10
        while time.monotonic()<deadline and not (vp._ready and vp.gpu):
            root.update(); time.sleep(.02)
        if errors or not vp._ready or not vp.gpu: raise RuntimeError('Viewport init failed: '+str(errors))
        vp.tkMakeCurrent(); vp.redraw()
        assert gl.glGetError()==gl.GL_NO_ERROR
        Path(sys.argv[2]).write_text('OK: '+vp.driver,encoding='utf-8')
        root.destroy()
    else:
        Studio().mainloop()
