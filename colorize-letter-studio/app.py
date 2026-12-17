import sys, os, json, traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from viewport import Viewport, smooth_data
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import time
from structure import *
from presentation import presentation, temperature_rgb
from tkinter import colorchooser
from modern_ui import theme, scroll_panel, SliderField
BASE=Path(__file__).resolve().parent
BG='#10141c'; PANEL='#181f2a'; FG='#e6edf6'; ACCENT='#32c5d5'
def export_files(p,result,leds,overlay,opt,profile,split=False,bed=400,strict=False):
    """Shared desktop / packaged smoke test exporter. Preserve STL if optional GLB fails."""
    p=Path(p); p.mkdir(parents=True,exist_ok=True)
    parts,outline,cap,rear,_=result
    for a in parts.values(): check_mesh(a)
    for k,a in parts.items(): stl(p/(k+'.stl'),a)
    led_svg(p/'06_led_layout.svg',outline,leds)
    if overlay:
        if not overlay[2].is_empty: svg_export(p/'layer_front.svg',overlay[2])
        if not overlay[3].is_empty: svg_export(p/'layer_back.svg',overlay[3])
    if not cap.is_empty: svg_export(p/'04_front_outline.svg',cap)
    if not rear.is_empty: svg_export(p/'05_back_outline.svg',rear)
    if split:
        folder=p/'segments'; folder.mkdir(exist_ok=True)
        segments=split_meshes(parts,bed)
        for k,a in segments.items(): check_mesh(a); stl(folder/(k+'.stl'),a)
        stl(folder/'splice_plate_40x16.stl',splice_plate())
        (folder/'README.txt').write_text('Segments named X_Y_part. Glue butt joints; check seam locations and mounting.',encoding='utf-8')
    total,by=material_mass(parts,opt)
    (p/'construction.json').write_text(json.dumps(dict(options=opt,profile=profile,mass_g=by,led_count=len(leds),notes='SVG outlines only for flat sheet cutting. Check fit and printability before production.'),ensure_ascii=False,indent=2),encoding='utf-8')
    try:
        import trimesh
        scene=trimesh.Scene()
        for k,a in parts.items():
            m=check_mesh(a); m.visual.face_colors=[245,223,158,255] if k.endswith('front') else [65,85,99,255]
            m.apply_scale(.001); scene.add_geometry(m,node_name=k,geom_name=k)
        glb=scene.export(file_type='glb')
        if not isinstance(glb,bytes) or glb[:4]!=b'glTF': raise ValueError('Invalid GLB output')
        (p/'assembly.glb').write_bytes(glb)
    except Exception as e:
        if strict: raise
        return str(e)
    return None

GEOM_NUM=('height','wall','depth','front','back','gap','rounding','radius')
@lru_cache(maxsize=1)
def cached_geometry(key):
    source,font,overlay,text,mode,oval,nums,opts=key
    v=dict(nums); opt=dict(opts)
    g=svg_geometry(source) if source else text_geometry(text,font)
    result=assembly(g,**{k:v[k] for k in GEOM_NUM},oval=oval,mode=mode,**opt)
    parts=result[0]; extra=None
    if overlay:
        extra=profiled(svg_geometry(overlay),height=v['overlayheight'],wall=v['wall'],depth=v['overlaydepth'],front=v['front'],back=v['back'],gap=v['gap'],rounding=v['rounding'])
        for name,a in extra[0].items(): parts['layer_'+name]=a+np.array([v['overlayx'],v['overlayy'],v['depth']])
    return result,extra

@lru_cache(maxsize=2)
def cached_normals(key,angle):
    result,_=cached_geometry(key)
    return {k:smooth_data(a,angle) for k,a in result[0].items()}

@lru_cache(maxsize=1)
def cached_presentation(key,pitch,margin,lighting,standoff):
    result,_=cached_geometry(key)
    parts,p,cap,rear,_=result; wall=dict(key[6])['wall']
    led_area=clean(p.intersection(rear)) if not rear.is_empty else GeometryCollection()
    leds=led_layout(led_area,wall,pitch,margin) if not led_area.is_empty and lighting!='Без света' else []
    return leds,presentation(parts,p,leds,standoff)

def geometry_key(key):
    source,font,overlay,text,mode,oval,nums,opts=key
    v=dict(nums); opt=dict(opts)
    # Render-only parameters cannot invalidate the production geometry.
    for k in ('lighting','face_material','body_material','rear_material'): opt.pop(k,None)
    if opt['rear_mode'] not in ('На ножках','Двойной'): opt.pop('standoff',None)
    if mode=='Прямой':v['radius']=0
    if mode!='Свой профиль':
        opt.pop('custom',None); opt.pop('curve',None)
    if opt['face'] not in ('Выпуклое','Гранёное','Выступающее','Два уровня'):opt.pop('relief',None)
    if opt['face'] not in ('Выпуклое','Гранёное'):opt.pop('relief_shell',None)
    if opt['face']!='Утопленное' and opt['rear_mode']!='Вставной':opt.pop('recess',None)
    if opt['face'] not in ('Утопленное','Выступающее','Два уровня') and opt['rear_mode']!='Вставной':opt.pop('seat',None)
    if opt['face']!='С юбкой' and opt['rear_mode'] not in ('С юбкой','Наружная крышка'):opt.pop('skirt',None)
    if opt['face']!='Перфорированное' and not oval:
        for k in ('pattern','pattern_w','pattern_h'):opt.pop(k,None)
        if opt['face']!='Voronoi':opt.pop('pattern_pitch',None)
    if opt['face']!='Voronoi':opt.pop('voronoi_web',None)
    if opt['side_holes']!='Да':
        opt.pop('side_pitch',None);opt.pop('side_diameter',None)
    if 'Винты M3' not in (opt['face_joint'],opt['rear_joint']):opt.pop('screw_pitch',None)
    keys=list(GEOM_NUM)+(['overlayheight','overlaydepth','overlayx','overlayy'] if overlay else [])
    return (source,font,overlay,text if not source else '',mode,oval,tuple((k,v[k]) for k in keys),tuple(sorted(opt.items())))

class Studio(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Colorize Letter Studio 4.2.2 Performance | Конструктор вывесок'); self.geometry('1500x900'); self.minsize(1040,650); self.configure(bg=BG)
        self.source=None; self.overlay=None; self.font=None; self.source_name='Текст'; self.result=None; self.job=None
        self.pool=ThreadPoolExecutor(max_workers=1); self.build_key=None; self.pending_build=None; self.export_pending=False; self.wire=tk.BooleanVar(value=False); self.driver='OpenGL'; self.protocol('WM_DELETE_WINDOW',self.close)
        theme(ttk.Style(self))
        self.option_add('*TCombobox*Listbox.background','#202a37'); self.option_add('*TCombobox*Listbox.foreground',FG); self.option_add('*TCombobox*Listbox.selectBackground','#12606e'); self.option_add('*TCombobox*Listbox.selectForeground','#ffffff')
        self.rebuild_timer=None; self.fields={}; self.combos={}; self.joint_select={}; self.export_job=None; self.export_pool=ThreadPoolExecutor(max_workers=1)
        self.vars={k:tk.StringVar(value=v) for k,v in dict(text='A',height='300',wall='1',depth='60',front='3',back='2.4',gap='0.3',rounding='1',mode='Прямой',radius='2',pitch='35',margin='5',bed='400',price='5500',ledprice='150',ledw='0.72',overlayheight='100',overlaydepth='18',overlayx='90',overlayy='70',smooth='65').items()}; self.vars.update({k:tk.StringVar(value=str(v)) for k,v in DEFAULTS.items()}); self.vars.update({k:tk.StringVar(value=v) for k,v in dict(render_mode='CAD',night='День',kelvin='4000',power='1.0',tint='#fff1d5',halo='#44aaff',light_color='Температура').items()}); self.led_visible=tk.BooleanVar(value=False); self.preset=tk.StringVar(value='Классическая'); self.oval=tk.BooleanVar(value=False); self.split=tk.BooleanVar(value=False); self.light=tk.BooleanVar(value=False); self.overlay_label=tk.StringVar(value='Нет дополнительного контура'); self.exploded=tk.BooleanVar(value=False); self.view=tk.StringVar(value='Сборка'); self.status=tk.StringVar(value='Готов к работе'); self.info=tk.StringVar(value=''); self.source_label=tk.StringVar(value='Источник: текст')
        header=tk.Frame(self,bg=BG); header.pack(fill='x',padx=18,pady=12); tk.Label(header,text='COLORIZE',font=('Segoe UI',23,'bold'),fg=ACCENT,bg=BG).pack(side='left'); tk.Label(header,text='  LETTER STUDIO  /  4.2.2 Performance',font=('Segoe UI',15),fg=FG,bg=BG).pack(side='left'); ttk.Button(header,text='Экспорт STL + SVG',style='Accent.TButton',command=self.export).pack(side='right'); ttk.Button(header,text='Открыть SVG',command=self.open_svg).pack(side='right',padx=8)
        main=tk.Frame(self,bg=BG); main.pack(fill='both',expand=True,padx=14,pady=(0,8)); left=tk.Frame(main,bg=PANEL,width=365); left.pack(side='left',fill='y',padx=(0,10)); left.pack_propagate(False); notebook=ttk.Notebook(left); notebook.pack(fill='both',expand=True); left=ttk.Frame(notebook); adv=ttk.Frame(notebook); notebook.add(left,text='Размеры'); notebook.add(adv,text='LED'); structure=ttk.Frame(notebook); notebook.add(structure,text='Форма'); joints_tab=ttk.Frame(notebook); notebook.add(joints_tab,text='Сборка'); render_tab=ttk.Frame(notebook); notebook.add(render_tab,text='Render'); right=tk.Frame(main,bg=BG); right.pack(side='left',fill='both',expand=True)
        left=scroll_panel(left); adv=scroll_panel(adv); render_tab=scroll_panel(render_tab); joint_panel=scroll_panel(joints_tab)
        def heading(s): tk.Label(left,text=s,bg=PANEL,fg=ACCENT,font=('Segoe UI',11,'bold'),anchor='w').pack(fill='x',padx=13,pady=(12,5))
        heading('01 / КОНТУР'); tk.Label(left,textvariable=self.source_label,bg=PANEL,fg=FG,wraplength=270,justify='left').pack(anchor='w',padx=13); ttk.Entry(left,textvariable=self.vars['text']).pack(fill='x',padx=13,pady=5); r=ttk.Frame(left); r.pack(fill='x',padx=13); ttk.Button(r,text='Из текста',command=self.use_text).pack(side='left',expand=True,fill='x'); ttk.Button(r,text='Шрифт TTF',command=self.pick_font).pack(side='left',expand=True,fill='x',padx=(5,0)); ttk.Button(left,text='Пример A Wave',command=self.demo).pack(fill='x',padx=13,pady=5)
        heading('02 / РАЗМЕРЫ, ММ')
        for k,title in [('height','Высота'),('wall','Стенка'),('depth','Глубина общая'),('front','Лицевая панель'),('back','Задняя крышка'),('gap','Отступ крышек от края'),('rounding','Скругление контура')]:
            self.fields[k]=SliderField(left,k,title,self.vars[k],self.schedule_build)
        ttk.Checkbutton(left,text='Перфорация задника',variable=self.oval,command=self.build).pack(anchor='w',padx=13,pady=5)
        ttk.Button(left,text='Построить 3D-модель',style='Accent.TButton',command=self.build).pack(fill='x',padx=13,pady=8)
        heading('03 / ПРОЕКТ'); r=ttk.Frame(left); r.pack(fill='x',padx=13); ttk.Button(r,text='Сохранить',command=self.save_project).pack(side='left',expand=True,fill='x'); ttk.Button(r,text='Загрузить',command=self.load_project).pack(side='left',expand=True,fill='x',padx=(5,0)); tk.Label(left,text='PETG · сопло 0,8 мм\nСтенка 1 мм = одна линия 1 мм',bg=PANEL,fg='#a5bac9',justify='left',font=('Segoe UI',9)).pack(anchor='w',padx=13,pady=8)
        def field(parent,k,title):
            callback=self.render if k in ('ledw','ledprice','price','bed') else self.schedule_build
            self.fields[k]=SliderField(parent,k,title,self.vars[k],callback)
        panel=scroll_panel(structure)
        def heading3(title): ttk.Label(panel,text=title,foreground=ACCENT,font=('Segoe UI',10,'bold')).pack(anchor='w',padx=10,pady=(10,4))
        def combo(title,key,choices):
            ttk.Label(panel,text=title).pack(anchor='w',padx=10,pady=(3,0)); cb=ttk.Combobox(panel,textvariable=self.vars[key],values=choices,state='readonly'); cb.pack(fill='x',padx=10,pady=2); self.combos[key]=cb; cb.bind('<<ComboboxSelected>>',lambda e:self.build())
        heading3('БИБЛИОТЕКА КОНСТРУКЦИЙ')
        cb=ttk.Combobox(panel,textvariable=self.preset,values=list(PRESETS),state='readonly'); cb.pack(fill='x',padx=10); cb.bind('<<ComboboxSelected>>',lambda e:self.apply_preset())
        heading3('ЛИЦО И БОРТ')
        combo('Лицевая поверхность','face',FACE_MODES); combo('Поперечный профиль борта','mode',WALL_MODES); field(panel,'radius','Радиус / смещение, мм'); field(panel,'relief','Высота рельефа, мм'); field(panel,'relief_shell','Толщина полого лица, мм'); field(panel,'recess','Утопление, мм'); field(panel,'seat','Ширина полки, мм'); field(panel,'skirt','Высота юбки, мм')
        combo('Интерполяция профиля','curve',['Плавный','Ломаный']); ttk.Button(panel,text='Редактор профиля',command=self.edit_profile).pack(fill='x',padx=10,pady=4)
        ttk.Button(panel,text='График профиля',command=self.show_profile).pack(fill='x',padx=10,pady=4)
        heading3('ЗАДНИК И ПОДСВЕТКА')
        combo('Задник','rear_mode',BACK_MODES); field(panel,'standoff','Отступ от стены, мм'); combo('Тип подсветки (превью)','lighting',LIGHT_MODES)
        heading3('ПЕРФОРАЦИЯ')
        combo('Форма отверстия','pattern',PATTERNS)
        for k,t in [('pattern_w','Ширина, мм'),('pattern_h','Высота, мм'),('pattern_pitch','Шаг, мм')]: field(panel,k,t)
        ttk.Checkbutton(panel,text='Перфорация задника',variable=self.oval,command=self.build).pack(anchor='w',padx=10)
        combo('Отверстия на прямом борту','side_holes',['Нет','Да'])
        field(panel,'side_diameter','Диаметр боковых, мм'); field(panel,'side_pitch','Шаг боковых, мм'); field(panel,'voronoi_web','Перемычки Voronoi, мм')
        heading3('МАТЕРИАЛЫ')
        for k,t in [('face_material','Лицо'),('body_material','Борт'),('rear_material','Задник')]: combo(t,k,MATERIALS)
        ttk.Button(panel,text='Построить конструкцию',style='Accent.TButton',command=self.build).pack(fill='x',padx=10,pady=10)
        ttk.Button(panel,text='Проверка печати',command=self.print_check).pack(fill='x',padx=10,pady=6)
        ttk.Label(joint_panel,text='СВЯЗАННЫЕ СОЕДИНЕНИЯ',foreground=ACCENT,font=('Segoe UI',11,'bold')).pack(anchor='w',padx=12,pady=(12,6))
        for key,title in [('face_joint','Крепление лица'),('rear_joint','Крепление задника')]:
            ttk.Label(joint_panel,text=title).pack(anchor='w',padx=12,pady=(8,2))
            jcb=ttk.Combobox(joint_panel,textvariable=self.vars[key],values=JOINTS,state='readonly'); jcb.pack(fill='x',padx=12); self.joint_select[key]=jcb; jcb.bind('<<ComboboxSelected>>',lambda e:self.build())
        for k,t in [('joint_depth','Глубина пояса, мм'),('joint_wall','Стенка пояса, мм'),('joint_clearance','Посадочный зазор на сторону, мм'),('screw_pitch','Шаг винтов M3, мм')]: field(joint_panel,k,t)
        ttk.Label(joint_panel,text='Пояс — часть крышки, входит внутрь борта. Вставные крышки и юбки используют свой посадочный узел. Полки объединены с корпусом. Винты M3 — для плоских крышек; не для юбок и декоративных отверстий.',wraplength=300).pack(anchor='w',padx=12,pady=8)
        ttk.Button(joint_panel,text='Показать разнесённую сборку',command=self.explode_preview).pack(fill='x',padx=12,pady=4)
        ttk.Button(joint_panel,text='Разрез соединения (схема)',command=self.joint_diagram).pack(fill='x',padx=12,pady=4)
        ttk.Button(joint_panel,text='Построить соединения',style='Accent.TButton',command=self.build).pack(fill='x',padx=12,pady=8)
        notebook.select(0)
        ttk.Label(adv,text='LED / СЕБЕСТОИМОСТЬ').pack(anchor='w',padx=10,pady=(8,4))
        for k,t in [('pitch','Шаг LED, мм'),('margin','Отступ центра LED, мм'),('ledw','Вт / модуль'),('ledprice','₸ / модуль'),('price','₸ / кг пластика')]: field(adv,k,t)
        ttk.Button(adv,text='Схема LED',command=self.show_led).pack(fill='x',padx=10,pady=4)
        ttk.Label(adv,text='ДЕЛЕНИЕ И ВТОРОЙ СЛОЙ').pack(anchor='w',padx=10,pady=(8,4)); ttk.Checkbutton(adv,text='Делить все детали при экспорте',variable=self.split).pack(anchor='w',padx=10); field(adv,'bed','Размер сегмента, мм'); ttk.Label(adv,textvariable=self.overlay_label,wraplength=265).pack(anchor='w',padx=10); rr=ttk.Frame(adv); rr.pack(fill='x',padx=10); ttk.Button(rr,text='SVG слой',command=self.pick_overlay).pack(side='left',expand=True,fill='x'); ttk.Button(rr,text='Убрать',command=self.clear_overlay).pack(side='left',expand=True,fill='x')
        for k,t in [('overlayheight','Высота слоя, мм'),('overlaydepth','Глубина слоя, мм'),('overlayx','Смещение X, мм'),('overlayy','Смещение Y, мм')]: field(adv,k,t)
        ttk.Button(adv,text='Применить настройки',style='Accent.TButton',command=self.build).pack(fill='x',padx=10,pady=6)
        ttk.Label(render_tab,text='ВИЗУАЛИЗАЦИЯ / СВЕТ',foreground=ACCENT,font=('Segoe UI',11,'bold')).pack(anchor='w',padx=12,pady=12)
        def render_choice(title,key,choices):
            ttk.Label(render_tab,text=title).pack(anchor='w',padx=12); b=ttk.Combobox(render_tab,textvariable=self.vars[key],values=choices,state='readonly'); b.pack(fill='x',padx=12,pady=(3,9)); b.bind('<<ComboboxSelected>>',lambda e:self.render())
        self.fields['smooth']=SliderField(render_tab,'smooth','Smooth · угол сглаживания, °',self.vars['smooth'],self.schedule_build)
        render_choice('Режим','render_mode',['CAD','Render']); render_choice('Окружение','night',['День','Ночь']); render_choice('Цвет света','light_color',['Температура','RGB'])
        for k,title in [('kelvin','Температура, K (2200–10000)'),('power','Яркость (0–3)')]:
            SliderField(render_tab,k,title,self.vars[k],self.render,live=True)
        ttk.Button(render_tab,text='Цвет лицевого света',command=lambda:self.choose_color('tint')).pack(fill='x',padx=12,pady=4)
        ttk.Button(render_tab,text='Цвет контражура',command=lambda:self.choose_color('halo')).pack(fill='x',padx=12,pady=4)
        ttk.Checkbutton(render_tab,text='Включить подсветку',variable=self.light,command=self.render).pack(anchor='w',padx=12,pady=5)
        ttk.Checkbutton(render_tab,text='Показать модули LED',variable=self.led_visible,command=self.render).pack(anchor='w',padx=12,pady=5)
        ttk.Button(render_tab,text='Применить / показать Render',style='Accent.TButton',command=self.activate_render).pack(fill='x',padx=12,pady=8)
        ttk.Button(render_tab,text='Сохранить изображение PNG',command=self.save_render).pack(fill='x',padx=12,pady=4)
        ttk.Label(render_tab,text='Ореол на стене и локальные источники LED — приближённая визуализация, не расчёт освещённости.',wraplength=290).pack(anchor='w',padx=12,pady=12)
        ttk.Button(adv,text='Экспорт образца защёлки',command=self.export_clip).pack(fill='x',padx=10,pady=4)
        bar=ttk.Frame(right); bar.pack(fill='x',pady=(0,6)); self.xray=tk.BooleanVar(value=False); ttk.Checkbutton(bar,text='X-Ray',variable=self.xray,command=self.render).pack(side='left',padx=4); ttk.Checkbutton(bar,text='Сетка',variable=self.wire,command=self.render).pack(side='left',padx=6); ttk.Checkbutton(bar,text='Свет',variable=self.light,command=self.render).pack(side='left',padx=6); ttk.Checkbutton(bar,text='Разнести детали',variable=self.exploded,command=self.render).pack(side='left',padx=8); cb=ttk.Combobox(bar,textvariable=self.view,values=['Сборка','Корпус','Лицевая панель','Задняя крышка','Второй слой','Монтаж / полки'],state='readonly',width=20); cb.pack(side='left',padx=5); cb.bind('<<ComboboxSelected>>',lambda e:self.render()); ttk.Button(bar,text='Спереди',command=lambda:self.viewport.orient(0,0)).pack(side='right'); ttk.Button(bar,text='Изометрия',command=lambda:self.viewport.orient(-24,18)).pack(side='right',padx=5)
        secondbar=ttk.Frame(right); secondbar.pack(fill='x',pady=(0,4))
        ttk.Button(secondbar,text='CAD',command=lambda:self.set_view_mode(False)).pack(side='left',padx=3)
        ttk.Button(secondbar,text='Render',style='Accent.TButton',command=lambda:self.set_view_mode(True)).pack(side='left',padx=3)
        ttk.Label(secondbar,text='  ЛКМ — вращение  •  ПКМ — панорама  •  Колесо — масштаб',foreground='#9aaec0').pack(side='left',padx=5)
        self.viewport=Viewport(right,on_ready=self.gpu_ready); self.viewport.pack(fill='both',expand=True)
        ttk.Button(bar,text='Вписать',command=self.viewport.fit).pack(side='right',padx=4)
        tk.Label(right,textvariable=self.info,bg=PANEL,fg=FG,anchor='w',font=('Segoe UI',11),padx=12,pady=10).pack(fill='x'); tk.Label(self,textvariable=self.status,bg=BG,fg='#a5bac9',anchor='w',padx=18,pady=5).pack(fill='x'); self.demo()
    def explode_preview(self):
        self.exploded.set(not self.exploded.get()); self.view.set('Сборка'); self.render()
    def joint_diagram(self):
        from matplotlib.patches import Rectangle
        fig,ax,cv=self.chart_window('Посадочные соединения — схема, не чертёж модели')
        wall=self.num('wall'); depth=self.num('joint_depth'); gap=self.num('joint_clearance'); thick=self.num('joint_wall')
        for idx,(key,caption) in enumerate([('face_joint','Лицо'),('rear_joint','Задник')]):
            x=idx*24; y=0; j=self.vars[key].get()
            ax.add_patch(Rectangle((x,0),wall,depth+5,facecolor='#637d91',edgecolor=FG))
            ax.add_patch(Rectangle((x,depth+5),12,1.5,facecolor='#e7d3a6',edgecolor=FG))
            if j=='Посадочный пояс':
                ax.add_patch(Rectangle((x+wall+gap,5),thick,depth+.2,facecolor='#e7d3a6',edgecolor=FG))
                ax.add_patch(Rectangle((x+wall,depth+5),gap+thick,.6,facecolor='#e7d3a6',edgecolor='none'))
                ax.annotate(f'{gap:g} мм',xy=(x+wall+gap/2,7),xytext=(x+6,3),color=FG,arrowprops=dict(arrowstyle='->',color=FG))
            elif j=='Винты M3':
                ax.add_patch(Rectangle((x+wall,depth+1),8,4,facecolor='#637d91',edgecolor=FG))
                ax.plot([x+wall+4,x+wall+4],[depth+1,depth+8],color='#32c5d5',lw=2)
            ax.text(x,depth+10,caption+' / '+j,color=FG,fontsize=9)
        ax.set_xlim(-2,42); ax.set_ylim(-2,depth+14); ax.set_aspect('equal'); ax.axis('off'); cv.draw()
    def set_view_mode(self,render):
        self.vars['render_mode'].set('Render' if render else 'CAD')
        if render:self.light.set(True)
        self.render()
    def schedule_build(self):
        self.status.set('Параметры изменены · обновление…')
        if self.rebuild_timer is not None:self.after_cancel(self.rebuild_timer)
        self.rebuild_timer=self.after(180,self.scheduled_build)
    def scheduled_build(self):
        self.rebuild_timer=None; self.build()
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
        self.pool.shutdown(wait=False,cancel_futures=True); self.export_pool.shutdown(wait=False,cancel_futures=True); self.destroy()
    def gpu_ready(self,driver):
        self.driver=driver
        if self.result: self.render()
        else: self.status.set('OpenGL: '+driver)
    def print_check(self):
        if self.job is not None:
            messagebox.showinfo('Проверка','Сначала дождитесь окончания текущего построения.'); return
        if not self.result: return
        w=tk.Toplevel(self); w.title('Проверка геометрии и габаритов'); w.geometry('760x510')
        out=tk.Text(w,bg=BG,fg=FG,font=('Consolas',11),wrap='word'); out.pack(fill='both',expand=True,padx=10,pady=10)
        out.insert('end','ПРОВЕРКА STL / ПЕЧАТНОГО СТОЛА 420 × 420 × 500 мм\n\n')
        try:
            stale=self.snapshot()!=self.build_key
        except Exception: stale=True
        if stale: out.insert('end','ВНИМАНИЕ: параметры изменены, показана последняя построенная модель.\n\n')
        for name,a in self.result[0].items():
            d=np.ptp(a.reshape(-1,3),axis=0); valid=True
            try: check_mesh(a)
            except Exception: valid=False
            fits=d[0]<=420 and d[1]<=420 and d[2]<=500
            out.insert('end',f'{name:20s} {d[0]:7.1f} × {d[1]:7.1f} × {d[2]:7.1f} мм   '+('OK' if valid else 'ОШИБКА STL')+('' if fits else '  НЕ ПОМЕЩАЕТСЯ')+'\n')
        out.insert('end','\nПосадочный пояс не самофиксирующийся: нужен клей или выбранные винты.\nПроверка не заменяет слайсер: зазоры, свесы, поддержки,\nмежслойная прочность и посадка деталей требуют тестовой печати.\nПри стенке 1 мм используйте одну линию 1 мм для прямого профиля;\nнаклонные стенки имеют меньшую нормальную толщину.\nРельеф лица — полая оболочка; проверьте минимальную толщину на скосах.')
        out.config(state='disabled')
    def apply_preset(self):
        for k,v in zip(('face','mode','rear_mode','lighting'),PRESETS[self.preset.get()]): self.vars[k].set(v)
        self.build()
    def edit_profile(self):
        w=tk.Toplevel(self); w.title('Свой профиль: контрольные точки'); w.geometry('520x520')
        ttk.Label(w,text='Глубина в % : смещение в мм. Двойной щелчок добавляет точку,\nперетаскивание меняет смещение, правая кнопка удаляет точку.',wraplength=490).pack(pady=8)
        c=tk.Canvas(w,bg='#10151d',height=330,width=490); c.pack(fill='both',expand=True,padx=10)
        try: pts=[list(map(float,q.split(':'))) for q in self.vars['custom'].get().split(';')]
        except Exception: pts=[[0,0],[50,3],[100,0]]
        selected=[None]
        def xy(t,o): return 32+t/100*(max(100,c.winfo_width())-64),c.winfo_height()/2-o/40*(max(100,c.winfo_height())-44)
        def inv(x,y): return max(0,min(100,(x-32)/max(1,c.winfo_width()-64)*100)),max(-20,min(20,(c.winfo_height()/2-y)/max(1,c.winfo_height()-44)*40))
        def redraw():
            c.delete('all')
            for o in (-20,-10,0,10,20):
                x,y=xy(0,o); c.create_line(x,y,xy(100,o)[0],y,fill='#334253'); c.create_text(15,y,text=str(o),fill=FG)
            coords=[n for t,o in pts for n in xy(t,o)]
            if len(coords)>=4: c.create_line(*coords,fill=ACCENT,width=3)
            for i,(t,o) in enumerate(pts):
                x,y=xy(t,o); c.create_oval(x-6,y-6,x+6,y+6,fill='#e6d6a8' if i==selected[0] else ACCENT,outline='')
        def closest(e): return min(range(len(pts)),key=lambda i:(xy(*pts[i])[0]-e.x)**2+(xy(*pts[i])[1]-e.y)**2)
        def click(e): selected[0]=closest(e); redraw()
        def drag(e):
            i=selected[0]
            if i is None or i==0:return
            t,o=inv(e.x,e.y); t=100 if i==len(pts)-1 else max(pts[i-1][0]+.1,min(pts[i+1][0]-.1,t)); pts[i]=[t,o]; redraw()
        def add(e):
            t,o=inv(e.x,e.y)
            if .1<t<99.9 and all(abs(t-a)>.1 for a,b in pts): pts.append([t,o]); pts.sort(); selected[0]=None; redraw()
        def remove(e):
            i=closest(e)
            if 0<i<len(pts)-1: pts.pop(i); selected[0]=None; redraw()
        def save():
            self.vars['custom'].set(';'.join(f'{t:.3f}:{o:.3f}' for t,o in pts)); self.vars['mode'].set('Свой профиль'); w.destroy(); self.build()
        c.bind('<Configure>',lambda e:redraw()); c.bind('<Button-1>',click); c.bind('<B1-Motion>',drag); c.bind('<Double-Button-1>',add); c.bind('<Button-3>',remove)
        ttk.Button(w,text='Применить профиль',style='Accent.TButton',command=save).pack(fill='x',padx=10,pady=10)
    def choose_color(self,key):
        _,c=colorchooser.askcolor(color=self.vars[key].get(),parent=self)
        if c:
            self.vars[key].set(c)
            if key=='tint': self.vars['light_color'].set('RGB')
            self.render()
    def activate_render(self):
        self.vars['render_mode'].set('Render'); self.light.set(True); self.render()
    def save_render(self):
        path=filedialog.asksaveasfilename(defaultextension='.png',filetypes=[('PNG','*.png')])
        if path:
            try:
                if not self.viewport.screenshot(path): raise ValueError('OpenGL ещё не готов.')
                self.status.set('PNG: '+path)
            except Exception as e: messagebox.showerror('Render',str(e))
    def export_clip(self):
        path=filedialog.askdirectory(title='Папка для тестовой защёлки')
        if path:
            try:
                for k,a in clip_sample(self.num('gap'),self.num('wall')).items(): check_mesh(a); stl(Path(path)/(k+'.stl'),a)
                messagebox.showinfo('Образец','Две пробные детали. Не автоматическая фиксация на корпусе; проверьте посадку и прочность.')
            except Exception as e: messagebox.showerror('Образец',str(e))
    def update_controls(self):
        opt={k:self.vars[k].get() for k in DEFAULTS}; f=opt['face']; b=opt['rear_mode']; mode=self.vars['mode'].get()
        self.combos['curve'].configure(state='readonly' if mode=='Свой профиль' else 'disabled')
        self.combos['side_holes'].configure(state='readonly' if mode=='Прямой' else 'disabled')
        if mode!='Прямой' and opt['side_holes']=='Да': self.vars['side_holes'].set('Нет'); opt['side_holes']='Нет'
        self.combos['pattern'].configure(state='readonly' if f=='Перфорированное' or self.oval.get() else 'disabled')
        native_face=f in ('Утопленное','С юбкой','Открытое')
        native_back=b in ('Вставной','С юбкой','Наружная крышка','Без задника')
        for key,native in [('face_joint',native_face),('rear_joint',native_back)]:
            if native and self.vars[key].get()=='Винты M3':self.vars[key].set('Посадочный пояс')
            self.joint_select[key].configure(state='disabled' if native else 'readonly')
        fj=self.vars['face_joint'].get(); rj=self.vars['rear_joint'].get()
        lip=(not native_face and fj=='Посадочный пояс') or (not native_back and rj=='Посадочный пояс')
        screw=(not native_face and fj=='Винты M3') or (not native_back and rj=='Винты M3')
        active={
          'radius':mode not in ('Прямой','Свой профиль'), 'relief':f in ('Выпуклое','Гранёное','Выступающее','Два уровня'),
          'relief_shell':f in ('Выпуклое','Гранёное'), 'recess':f=='Утопленное' or b=='Вставной',
          'seat':f in ('Утопленное','Выступающее','Два уровня') or b=='Вставной','skirt':f=='С юбкой' or b in ('С юбкой','Наружная крышка'),
          'pattern_w':f=='Перфорированное' or self.oval.get(),'pattern_h':f=='Перфорированное' or self.oval.get(),
          'pattern_pitch':f in ('Перфорированное','Voronoi') or self.oval.get(),'voronoi_web':f=='Voronoi',
          'side_diameter':mode=='Прямой' and opt['side_holes']=='Да','side_pitch':mode=='Прямой' and opt['side_holes']=='Да',
          'joint_depth':lip or screw,'joint_wall':lip,'joint_clearance':lip or f in ('Утопленное','С юбкой') or b in ('Вставной','С юбкой','Наружная крышка'),
          'screw_pitch':screw,'overlayheight':bool(self.overlay),'overlaydepth':bool(self.overlay),'overlayx':bool(self.overlay),'overlayy':bool(self.overlay)}
        for k,on in active.items():
            if k in self.fields:self.fields[k].set_enabled(on)
    def snapshot(self):
        numeric=['height','wall','depth','front','back','gap','rounding','radius','pitch','margin','overlayheight','overlaydepth','overlayx','overlayy','smooth']
        return (self.source,self.font,self.overlay,self.vars['text'].get(),self.vars['mode'].get(),self.oval.get(),tuple((k,self.num(k)) for k in numeric),tuple((k,self.num(k) if isinstance(DEFAULTS[k],(int,float)) else self.vars[k].get()) for k in DEFAULTS))
    @staticmethod
    def calculate(key):
        t=time.perf_counter(); v=dict(key[6]); opt=dict(key[7]); gkey=geometry_key(key)
        result,extra=cached_geometry(gkey)
        data=cached_normals(gkey,v['smooth']).copy()
        leds,scene=cached_presentation(gkey,v['pitch'],v['margin'],opt['lighting'],float(opt['standoff']))
        data.update(scene[3])
        mass,_=material_mass(result[0],opt)
        return result,leds,extra,data,mass,scene,time.perf_counter()-t
    def build(self):
        self.update_controls()
        try: key=self.snapshot()
        except Exception as e:
            self.export_pending=False; messagebox.showerror('Размеры',str(e)); return
        if self.rebuild_timer is not None:self.after_cancel(self.rebuild_timer); self.rebuild_timer=None
        if self.job is not None:
            self.pending_build=key
            self.status.set('Расчёт… последнее изменение в очереди')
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
        if self.rebuild_timer is not None:
            self.after_cancel(self.rebuild_timer); self.rebuild_timer=None
        try: latest=self.snapshot()
        except Exception:
            self.export_pending=False; self.status.set('Некорректные параметры · показана прежняя модель'); return
        if latest!=key:
            self.start_build(latest); return
        try:
            self.result,self.leds,self.overlay_result,data,self.mass,scene,elapsed=job.result()
            self.viewport.set_presentation(scene)
            old=self.build_key; self.build_key=key
            reset=old is None or old[:5]!=key[:5] or dict(old[6]).get('height')!=dict(key[6]).get('height')
            self.viewport.set_parts(data,reset=reset); self.render()
            self.status.set(f'Применено · {elapsed:.2f} с | OpenGL: '+self.driver)
        except Exception as e:
            self.export_pending=False; self.status.set('Ошибка построения; прежняя модель сохранена'); messagebox.showerror('Ошибка',str(e)); return
        if self.export_pending: self.export_pending=False; self.export_current()
    def render(self):
        self.viewport.options(self.view.get(),self.exploded.get(),self.light.get(),self.wire.get(),self.vars['lighting'].get(),self.xray.get())
        try:
            def rgb(k):
                v=self.vars[k].get().lstrip('#'); return tuple(int(v[i:i+2],16)/255 for i in (0,2,4))
            tint=temperature_rgb(self.num('kelvin')) if self.vars['light_color'].get()=='Температура' else rgb('tint')
            self.viewport.render_options(self.vars['render_mode'].get()=='Render',self.vars['night'].get()=='Ночь',self.led_visible.get(),tint,rgb('halo'),max(0,min(3,self.num('power'))),{m:self.vars[m+'_material'].get() for m in ('face','body','rear')})
        except (ValueError,TypeError): pass
        if not self.result:return
        p=self.result[1]; x0,y0,x1,y1=p.bounds; mass=self.mass
        warn=' | ! превышен стол 420 × 420' if max(x1-x0,y1-y0)>420 else ''
        try:
            cost=mass*self.num('price')/1000+len(self.leds)*self.num('ledprice')
            self.info.set(f'{x1-x0:.1f} × {y1-y0:.1f} мм | ~{mass:.0f} г | LED: {len(self.leds)} / {len(self.leds)*self.num("ledw"):.1f} Вт | ~{cost:.0f} ₸ (по цене PETG)'+warn)
        except ValueError: self.info.set(f'{x1-x0:.1f} × {y1-y0:.1f} мм | ~{mass:.0f} г'+warn)
    def pick_overlay(self):
        p=filedialog.askopenfilename(filetypes=[('Вектор SVG','*.svg')]);
        if p: self.overlay=p; self.overlay_label.set(Path(p).name); self.build()
    def clear_overlay(self): self.overlay=None; self.overlay_label.set('Нет дополнительного контура'); self.build()
    def chart_window(self,title):
        w=tk.Toplevel(self); w.title(title); w.geometry('650x620'); fig=Figure(figsize=(6,5),dpi=100,facecolor=BG); ax=fig.add_subplot(111); ax.set_facecolor(BG); ax.tick_params(colors=FG); cv=FigureCanvasTkAgg(fig,master=w); cv.get_tk_widget().pack(fill='both',expand=True); return fig,ax,cv
    def show_profile(self):
        try:
            levels=profile_offsets(self.vars['mode'].get(),self.num('radius'),self.num('depth')-self.num('front')-self.num('back'),smooth_custom(self.vars['custom'].get()) if self.vars['curve'].get()=='Плавный' and self.vars['mode'].get()=='Свой профиль' else self.vars['custom'].get()); fig,ax,cv=self.chart_window('Поперечный профиль: наружная / внутренняя стенки'); z=np.array([v[0] for v in levels]); o=np.array([v[1] for v in levels]); ax.plot(o,z,color=ACCENT,label='Наружная'); ax.plot(o-self.num('wall'),z,color='#ffdf91',label='Внутренняя'); ax.fill_betweenx(z,o-self.num('wall'),o,alpha=.25,color=ACCENT); ax.set_xlabel('Смещение контура, мм',color=FG); ax.set_ylabel('Глубина, мм',color=FG); ax.set_aspect('equal'); ax.grid(alpha=.2); ax.legend(); cv.draw()
        except Exception as e: messagebox.showerror('Профиль',str(e))
    def show_led(self):
        if not self.result: return
        fig,ax,cv=self.chart_window('Схема LED — центры модулей, не фотометрия'); p=self.result[1]
        for poly in polygons(p):
            for r in [poly.exterior,*poly.interiors]: x,y=r.xy; ax.plot(x,y,color=FG,lw=1)
        if self.leds: x,y=zip(*self.leds); ax.scatter(x,y,c=ACCENT,s=30)
        ax.set_aspect('equal'); ax.set_title(f'{len(self.leds)} модулей · {len(self.leds)*self.num("ledw"):.1f} Вт',color=FG); cv.draw()
    def export(self):
        if self.export_job is not None:
            self.status.set('Экспорт уже выполняется'); return
        self.export_pending=True
        self.build()
    def export_current(self):
        if not self.result or self.export_job is not None:return
        p=filedialog.askdirectory(title='Папка для экспортируемых деталей')
        if not p:return
        try:
            # Copy references to immutable build results; all Tk reads happen here.
            if self.snapshot()!=self.build_key:
                self.export_pending=True; self.build(); return
            args=(p,self.result,self.leds,self.overlay_result,dict(self.build_key[7]),self.build_key[4],self.split.get(),self.num('bed') if self.split.get() else 400)
            self.status.set('Экспорт в фоновом потоке…')
            self.export_job=self.export_pool.submit(export_files,*args); self.after(50,lambda:self.poll_export(p))
        except Exception as e: messagebox.showerror('Ошибка экспорта',str(e))
    def poll_export(self,p):
        if not self.export_job.done():
            self.after(50,lambda:self.poll_export(p)); return
        job=self.export_job; self.export_job=None
        try:
            warning=job.result(); self.status.set('Экспорт завершён: '+p)
            if warning:messagebox.showwarning('STL и SVG сохранены','Ошибка дополнительного GLB: '+warning)
            else:messagebox.showinfo('Экспорт','Готово: STL, SVG и GLB. Проверьте посадку деталей.')
        except Exception as e:messagebox.showerror('Ошибка экспорта',str(e))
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
        result=assembly(svg_geometry(str(BASE/'A_Wave.svg')),mode='Овал',radius=2)
        for part in result[0].values():
            check_mesh(part)
            data=smooth_data(part)
            assert data.shape==(len(part)*3,6) and np.isfinite(data).all()
            assert np.allclose(np.linalg.norm(data[:,3:],axis=1),1,atol=1e-5)
        from test_structures import smoke
        smoke()
        scene=presentation(result[0],result[1],[(50.,50.)],15.)
        assert len(scene[2])==2 and 'preview_led_board' in scene[3] and scene[2][0].shape[2]==4
        # Exercise the actual export path inside the standalone EXE.
        import tempfile, trimesh, scipy
        from scipy.spatial import cKDTree
        assert cKDTree([[0.,0.,0.]]).query([0.,0.,0.])[0]==0
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)
            export_files(out,result,[(50.,50.)],None,DEFAULTS,'Овал',strict=True)
            for k in result[0]:
                m=trimesh.load(str(out/(k+'.stl')),force='mesh')
                assert m.is_watertight and m.volume>0,k
            assert (out/'assembly.glb').read_bytes()[:4]==b'glTF'
            assert (out/'04_front_outline.svg').stat().st_size>0
            assert (out/'05_back_outline.svg').stat().st_size>0
            assert (out/'06_led_layout.svg').stat().st_size>0
        # Verify that visual-only edits reuse exactly the production mesh and that active dimensions rebuild.
        nums=dict(height=300.,wall=1.,depth=60.,front=3.,back=2.4,gap=.3,rounding=1.,radius=2.,pitch=35.,margin=5.,overlayheight=100.,overlaydepth=18.,overlayx=90.,overlayy=70.,smooth=65.)
        key=(str(BASE/'A_Wave.svg'),None,None,'A','Прямой',False,tuple(nums.items()),tuple(DEFAULTS.items()))
        x=Studio.calculate(key); initial=cached_geometry.cache_info().misses
        nums['smooth']=20.; k2=key[:6]+(tuple(nums.items()),key[7]); y=Studio.calculate(k2)
        assert x[0] is y[0] and cached_geometry.cache_info().misses==initial
        assert x[2] is y[2] and x[5] is y[5]
        opt=dict(DEFAULTS); opt['face_material']='Акрил'; z=Studio.calculate(k2[:7]+(tuple(opt.items()),))
        assert z[0] is x[0] and cached_geometry.cache_info().misses==initial
        nums['depth']=65.; k3=key[:6]+(tuple(nums.items()),key[7]); q=Studio.calculate(k3)
        assert q[0] is not x[0] and cached_geometry.cache_info().misses>initial
        assert np.ptp(q[0][0]['01_body'][:,:,2])>np.ptp(x[0][0]['01_body'][:,:,2])
        Path(sys.argv[2]).write_text('OK: packaged geometry, SciPy, STL SVG GLB export, cache and dimension tests',encoding='utf-8')
    elif len(sys.argv)==3 and sys.argv[1]=='--viewport-test':
        import time
        from OpenGL import GL as gl
        root=tk.Tk(); root.geometry('640x480'); errors=[]
        root.report_callback_exception=lambda *args:errors.append(str(args[1]))
        vp=Viewport(root); vp.pack(fill='both',expand=True)
        parts=profiled(svg_geometry(str(BASE/'A_Wave.svg')))[0]
        outline=profiled(svg_geometry(str(BASE/'A_Wave.svg')))[1]
        scene=presentation(parts,outline,[(50.,50.)],15.)
        vp.set_presentation(scene); vp.render_options(True,True,True,(1,.8,.5),(.1,.6,1),1.,{})
        vp.options('Сборка',False,True,False,'Двойная',False)
        vp.set_parts({k:smooth_data(a) for k,a in parts.items()}|scene[3])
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
