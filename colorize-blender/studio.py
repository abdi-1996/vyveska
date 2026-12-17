"""Colorize workspace for native Blender viewport. Geometry worker is separate."""
import bpy, numpy as np, math, os, sys, json, time, tempfile, subprocess, shutil
from pathlib import Path
from mathutils import Quaternion, Vector
from bpy.props import FloatProperty, StringProperty, BoolProperty, EnumProperty, PointerProperty
ROOT=Path(__file__).resolve().parent
HOME=Path(os.environ.get('COLORIZE_HOME',str(Path.home()/'ColorizeBlender')))
EXE=os.environ.get('COLORIZE_EXE','')
MODES={
'mode':['Прямой','Фаска','Овал','Конус','Линза','Конус наружу','Вогнутый','Двойная фаска','Ступень','S-профиль','Свой профиль'],
'face':['Плоское','Утопленное','Выступающее','С юбкой','Выпуклое','Гранёное','Перфорированное','Открытое','Два уровня','Voronoi'],
'rear_mode':['Накладной','Вставной','С юбкой','Наружная крышка','С ушками','На ножках','Двойной','Без задника'],
'face_joint':['Посадочный пояс','Торцевой клей','Винты M3'],
'rear_joint':['Посадочный пояс','Торцевой клей','Винты M3'],
'lighting':['Без света','Лицевая','Контражурная','Боковая','Двойная','Контурная','Полное свечение','RGB'],
'pattern':['Овал','Круг','Ромб','Шестиугольник'],
'curve':['Плавный','Ломаный'],
'side_holes':['Нет','Да'],
'face_material':['PETG','PLA','ASA','Акрил','ПВХ','Алюкобонд','Алюминий'],
'body_material':['PETG','PLA','ASA','Акрил','ПВХ','Алюкобонд','Алюминий'],
'rear_material':['PETG','PLA','ASA','Акрил','ПВХ','Алюкобонд','Алюминий']}
DIMS={'height':(300,20,2000),'width':(0,0,2000),'wall':(1,.6,12),'depth':(60,10,500),'front':(3,.6,30),'back':(2.4,.6,30),'gap':(.3,0,.9),'rounding':(1,0,15),'radius':(2,0,30)}
NUMS={'recess':(4,1,50),'relief':(6,1,40),'skirt':(6,1,30),'seat':(2,.6,12),'standoff':(15,1,80),'pattern_w':(8,1,30),'pattern_h':(18,1,40),'pattern_pitch':(25,5,100),'relief_shell':(1,.6,8),'side_diameter':(8,2,25),'side_pitch':(25,5,100),'voronoi_web':(2,.8,8),'joint_depth':(5,1,30),'joint_wall':(1,.6,5),'joint_clearance':(.3,.1,1),'screw_pitch':(70,20,250),'pitch':(35,8,100),'margin':(5,0,25),'bed':(400,30,500)}
LABELS={'height':'Высота','width':'Ширина (0 = авто)','wall':'Стенка','depth':'Глубина','front':'Лицо','back':'Задник','gap':'Отступ крышки','rounding':'Скругление контура','radius':'Радиус профиля','mode':'Борт','face':'Лицевая панель','rear_mode':'Задняя панель','recess':'Утопление','relief':'Рельеф','skirt':'Юбка','seat':'Полка','standoff':'От стены','pattern':'Форма отверстий','pattern_w':'Ширина отверстия','pattern_h':'Высота отверстия','pattern_pitch':'Шаг отверстий','relief_shell':'Толщина оболочки','side_diameter':'Диаметр отверстий','side_pitch':'Шаг боковых','voronoi_web':'Перемычки','joint_depth':'Глубина посадки','joint_wall':'Толщина пояса','joint_clearance':'Зазор на сторону','screw_pitch':'Шаг M3','pitch':'Шаг LED','margin':'Отступ LED','bed':'Размер сегмента','face_joint':'Крепление лица','rear_joint':'Крепление задника','lighting':'Тип света','curve':'Интерполяция','side_holes':'Боковые отверстия','face_material':'Материал лица','body_material':'Материал борта','rear_material':'Материал задника'}
STATE={'job':None,'folder':None,'result':None,'pending':None,'deadline':0,'status':'Готов','meta':None,'key':None,'loading':False}
def val(p,k):return MODES[k][int(getattr(p,k)[1:])]
def redraw():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type=='VIEW_3D':a.tag_redraw()
def settings():return bpy.context.scene.colorize
def request(p):
    req={k:getattr(p,k) for k in DIMS}
    req.update(text=p.text,svg=bpy.path.abspath(p.svg) if p.svg else '',font=bpy.path.abspath(p.font) if p.font else '',mode=val(p,'mode'),oval=p.oval,split=p.split,bed=p.bed,pitch=p.pitch,margin=p.margin)
    req['options']={k:val(p,k) for k in MODES if k!='mode'}
    req['options'].update({k:getattr(p,k) for k in NUMS if k not in ('pitch','margin','bed')},custom=p.custom)
    if req['mode']!='Прямой':req['options']['side_holes']='Нет'
    if req['options']['face'] in ('Утопленное','С юбкой','Открытое'):req['options']['face_joint']='Посадочный пояс'
    if req['options']['rear_mode'] in ('Вставной','С юбкой','Наружная крышка','Без задника'):req['options']['rear_joint']='Посадочный пояс'
    return req
def changed(self,context):
    if STATE['loading']:return
    STATE['pending']=request(self) if self.auto else None;STATE['deadline']=time.monotonic()+.45
    STATE['status']='Изменения ожидают расчёта' if self.auto else 'Нажмите «Построить»'
    redraw()
def collection(name):
    c=bpy.data.collections.get(name)
    if c is None:
        c=bpy.data.collections.new(name);bpy.context.scene.collection.children.link(c)
    return c
def shade(p=None,context=None):
    p=p or settings()
    for o in collection('COLORIZE | Детали').objects:
        if o.type!='MESH':continue
        mesh=o.data;mesh.polygons.foreach_set('use_smooth',np.full(len(mesh.polygons),p.smooth>0,dtype=np.bool_))
        if p.smooth>0:
            if hasattr(mesh,'set_sharp_from_angle'):mesh.set_sharp_from_angle(angle=math.radians(p.smooth))
        mesh.update()
    redraw()
def material(name,color,emit=0):
    m=bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color=(*color,1);m.use_nodes=True
    n=m.node_tree.nodes.get('Principled BSDF')
    if n:
        n.inputs['Base Color'].default_value=(*color,1)
        n.inputs['Roughness'].default_value=.34
        if 'Emission Color' in n.inputs:n.inputs['Emission Color'].default_value=(*color,1)
        if 'Emission Strength' in n.inputs:n.inputs['Emission Strength'].default_value=emit
    return m
def presentation_update(p=None,context=None):
    p=p or settings(); light=val(p,'lighting')
    for o in collection('COLORIZE | Детали').objects:
        k=o.get('colorize_part','')
        front=k.endswith('front'); body=k.endswith('body')
        glow=p.power if p.light and ((front and light in ('Лицевая','Двойная','Полное свечение','RGB')) or (body and light in ('Боковая','Полное свечение','Контурная')) or (k.endswith('back') and light in ('Контражурная','Двойная'))) else 0
        color=(.88,.85,.70) if front else (.14,.18,.23) if body else (.46,.52,.59)
        if glow:color=tuple(p.tint)
        m=material('Colorize '+('face' if front else 'body' if body else 'rear'),color,glow)
        if len(o.data.materials):o.data.materials[0]=m
        else:o.data.materials.append(m)
        o.location.z=(30 if front else -30 if k.endswith('back') else 0) if p.explode else 0
    for o in collection('COLORIZE | LED preview').objects:
        o.hide_viewport=not p.show_leds
    redraw()
def mesh_object(name,verts,faces,c):
    m=bpy.data.meshes.new(name)
    m.vertices.add(len(verts));m.vertices.foreach_set('co',np.ascontiguousarray(verts,dtype=np.float32).ravel())
    m.loops.add(faces.size);m.loops.foreach_set('vertex_index',np.ascontiguousarray(faces,dtype=np.int32).ravel())
    m.polygons.add(len(faces));m.polygons.foreach_set('loop_start',np.arange(0,faces.size,3,dtype=np.int32))
    m.update(calc_edges=True)
    obj=bpy.data.objects.new(name,m);c.objects.link(obj);return obj
def clear(c):
    for o in list(c.objects):
        m=o.data if o.type=='MESH' else None;bpy.data.objects.remove(o,do_unlink=True)
        if m is not None and m.users==0:bpy.data.meshes.remove(m)
def load_result(folder,fit=False):
    meta=json.loads((folder/'construction.json').read_text(encoding='utf-8'))
    stage=bpy.data.collections.new('COLORIZE | staging');bpy.context.scene.collection.children.link(stage)
    try:
        with np.load(folder/'meshes.npz',allow_pickle=False) as data:
            for k in meta['parts']:
                o=mesh_object(k,data[k+'__v'],data[k+'__f'],stage);o['colorize_part']=k
        target=collection('COLORIZE | Детали');clear(target)
        for o in list(stage.objects):target.objects.link(o);stage.objects.unlink(o)
    finally:
        clear(stage);bpy.data.collections.remove(stage)
    ledcol=collection('COLORIZE | LED preview');clear(ledcol)
    z=3.;leds=meta['leds'][:1000]
    if leds:
        v=[];f=[]
        for x,y in leds:
            j=len(v);v.extend([(x+dx,y+dy,z+dz) for dx,dy,dz in [(-6,-3,0),(6,-3,0),(6,3,0),(-6,3,0),(-6,-3,1.4),(6,-3,1.4),(6,3,1.4),(-6,3,1.4)]])
            f.extend([[j+a,j+b,j+c] for a,b,c in [(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,1,5),(0,5,4),(1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,0,4),(3,4,7)]])
        obj=mesh_object('LED modules (preview)',np.asarray(v),np.asarray(f),ledcol);obj.data.materials.append(material('Colorize LED',(.12,.52,.21),.1))
    shade();presentation_update()
    old=STATE['result'];STATE['result']=folder;STATE['meta']=meta
    if old and old!=folder:shutil.rmtree(old,ignore_errors=True)
    STATE['status']='Готово: %.1f × %.1f × %.1f мм · %.0f г'%(tuple(meta['size'])+(meta['mass'],))
    if fit:fit_view()
    redraw()
def fit_view():
    objs=list(collection('COLORIZE | Детали').objects)
    if not objs:return
    coords=[o.matrix_world@Vector(v) for o in objs for v in o.bound_box]
    lo=Vector(tuple(min(v[i] for v in coords) for i in range(3)));hi=Vector(tuple(max(v[i] for v in coords) for i in range(3)))
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type=='VIEW_3D':
                r=a.spaces.active.region_3d;r.view_location=(lo+hi)/2;r.view_distance=max(100,(hi-lo).length*1.6)
def timer():
    try:
        job=STATE['job']
        if job and job.poll() is not None:
            folder=STATE['folder'];STATE['job']=None
            try:
                done=json.loads((folder/'done.json').read_text(encoding='utf-8'))
                if not done['ok']:raise RuntimeError(done.get('error','Ошибка расчёта'))
                if STATE['pending'] is not None and STATE['pending']!=STATE['key']:
                    shutil.rmtree(folder,ignore_errors=True)
                else:
                    load_result(folder,STATE['result'] is None)
                    if STATE['pending']==STATE['key']:STATE['pending']=None
            except Exception as e:
                STATE['status']='Ошибка: '+str(e);shutil.rmtree(folder,ignore_errors=True)
        if not STATE['job'] and STATE['pending'] is not None and time.monotonic()>=STATE['deadline']:
            req=STATE['pending'];STATE['pending']=None
            HOME.mkdir(parents=True,exist_ok=True);folder=Path(tempfile.mkdtemp(prefix='build-',dir=HOME))
            src=folder/'request.json';src.write_text(json.dumps(req,ensure_ascii=False),encoding='utf-8')
            if not EXE:raise RuntimeError('Запустите ColorizeStudio.exe')
            with open(folder/'worker.log','wb') as log:
                job=subprocess.Popen([EXE,'--worker',str(src),str(folder)],stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            STATE.update(job=job,folder=folder,key=req,status='Расчёт конструкции…')
        redraw()
    except Exception as e:STATE['status']='Ошибка: '+str(e);redraw()
    return .15
class CZSettings(bpy.types.PropertyGroup):
    text:StringProperty(name='Текст',default='A',update=changed)
    svg:StringProperty(name='SVG',subtype='FILE_PATH',update=changed)
    font:StringProperty(name='Шрифт TTF',subtype='FILE_PATH',update=changed)
    custom:StringProperty(name='Профиль %:мм',default='0:0;50:3;100:0',update=changed)
    auto:BoolProperty(name='Авторасчёт',default=True,update=changed)
    oval:BoolProperty(name='Перфорация задника',update=changed)
    split:BoolProperty(name='Делить при экспорте',update=changed)
    smooth:FloatProperty(name='Smooth, °',default=65,min=0,max=85,update=shade)
    explode:BoolProperty(name='Разнести детали',update=presentation_update)
    show_leds:BoolProperty(name='Модули LED',update=presentation_update)
    light:BoolProperty(name='Светящийся материал',update=presentation_update)
    power:FloatProperty(name='Яркость',default=1,min=0,max=10,update=presentation_update)
    tint:bpy.props.FloatVectorProperty(name='Цвет света',size=3,subtype='COLOR',default=(1,.85,.55),min=0,max=1,update=presentation_update)
for k,(d,lo,hi) in (DIMS|NUMS).items():
    CZSettings.__annotations__[k]=FloatProperty(name=LABELS.get(k,k)+' (мм)',default=d,min=lo,max=hi,precision=2,update=changed)
for k,items in MODES.items():
    CZSettings.__annotations__[k]=EnumProperty(name=LABELS.get(k,k),items=[('v'+str(i),v,v) for i,v in enumerate(items)],default='v1' if k=='lighting' else 'v0',update=changed)
class CZBuild(bpy.types.Operator):
    bl_idname='colorize.build';bl_label='Построить / применить'
    def execute(self,context):
        STATE['pending']=request(context.scene.colorize);STATE['deadline']=0;return {'FINISHED'}
class CZFit(bpy.types.Operator):
    bl_idname='colorize.fit';bl_label='Вписать модель'
    def execute(self,context):fit_view();return {'FINISHED'}
class CZMode(bpy.types.Operator):
    bl_idname='colorize.view_mode';bl_label='Режим просмотра'
    mode:StringProperty()
    def execute(self,context):
        for a in context.screen.areas:
            if a.type=='VIEW_3D':a.spaces.active.shading.type=self.mode
        return {'FINISHED'}
class CZExport(bpy.types.Operator):
    bl_idname='colorize.export';bl_label='Экспорт STL + SVG'
    directory:StringProperty(subtype='DIR_PATH')
    def invoke(self,context,event):
        if STATE['job'] or STATE['pending'] is not None or not STATE['result'] or request(context.scene.colorize)!=STATE['meta']['request']:
            self.report({'WARNING'},'Сначала примените текущие параметры.');return {'CANCELLED'}
        context.window_manager.fileselect_add(self);return {'RUNNING_MODAL'}
    def execute(self,context):
        try:
            src=STATE['result']
            if not src or STATE['job'] or STATE['pending'] is not None or request(context.scene.colorize)!=STATE['key']:raise RuntimeError('Сначала примените параметры.')
            out=Path(self.directory);out.mkdir(parents=True,exist_ok=True)
            for f in src.iterdir():
                if f.suffix in ('.stl','.svg') or f.name=='construction.json':shutil.copy2(f,out/f.name)
                elif f.name=='segments' and f.is_dir():shutil.copytree(f,out/f.name,dirs_exist_ok=True)
            self.report({'INFO'},'STL/SVG сохранены в мм.');return {'FINISHED'}
        except Exception as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
class CZText(bpy.types.Operator):
    bl_idname='colorize.use_text';bl_label='Использовать текст вместо SVG'
    def execute(self,context):context.scene.colorize.svg='';return {'FINISHED'}
class CZDemo(bpy.types.Operator):
    bl_idname='colorize.demo';bl_label='Пример A Wave'
    def execute(self,context):
        context.scene.colorize.svg=str(ROOT/'A_Wave.svg');return {'FINISHED'}
class CZMain(bpy.types.Panel):
    bl_label='COLORIZE STUDIO 1.0';bl_idname='CZ_PT_main';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Colorize'
    def draw(self,context):
        l=self.layout;p=context.scene.colorize
        l.label(text=STATE['status'][:75],icon='INFO')
        if len(STATE['status'])>75:l.label(text=STATE['status'][75:150])
        l.prop(p,'svg');l.prop(p,'text');l.prop(p,'font');l.operator('colorize.use_text');l.operator('colorize.demo')
        for k in ('height','width','depth','wall','front','back','gap','rounding'):l.prop(p,k,slider=True)
        l.prop(p,'auto');l.operator('colorize.build',icon='MOD_BUILD');l.operator('colorize.fit')
        l.operator('colorize.export',icon='EXPORT')
        if STATE['meta'] and max(STATE['meta']['size'][:2])>420:l.label(text='Габариты больше стола 420 мм',icon='ERROR')
class CZShape(bpy.types.Panel):
    bl_label='Конструкция';bl_idname='CZ_PT_shape';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Colorize';bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        l=self.layout;p=context.scene.colorize
        f,b,m=val(p,'face'),val(p,'rear_mode'),val(p,'mode')
        for k in ('mode','face','rear_mode'):l.prop(p,k)
        if m!='Прямой':l.prop(p,'radius',slider=True)
        if m=='Свой профиль':l.prop(p,'custom');l.prop(p,'curve')
        if f in ('Выпуклое','Гранёное','Выступающее','Два уровня'):l.prop(p,'relief',slider=True)
        if f in ('Выпуклое','Гранёное'):l.prop(p,'relief_shell',slider=True)
        if f=='Утопленное' or b=='Вставной':l.prop(p,'recess',slider=True)
        if f in ('Утопленное','Выступающее','Два уровня') or b=='Вставной':l.prop(p,'seat',slider=True)
        if f=='С юбкой' or b in ('С юбкой','Наружная крышка'):l.prop(p,'skirt',slider=True)
        if b in ('На ножках','Двойной'):l.prop(p,'standoff',slider=True)
        for k in ('face_joint','rear_joint','joint_depth','joint_wall','joint_clearance','screw_pitch'):l.prop(p,k,slider=k in NUMS)
        l.prop(p,'oval')
        if p.oval or f=='Перфорированное':
            for k in ('pattern','pattern_w','pattern_h','pattern_pitch'):l.prop(p,k,slider=k in NUMS)
        if f=='Voronoi':l.prop(p,'voronoi_web',slider=True);l.prop(p,'pattern_pitch',slider=True)
        if m=='Прямой':
            l.prop(p,'side_holes')
            if val(p,'side_holes')=='Да':l.prop(p,'side_diameter');l.prop(p,'side_pitch')
        for k in ('face_material','body_material','rear_material'):l.prop(p,k)
class CZView(bpy.types.Panel):
    bl_label='Вид / LED / печать';bl_idname='CZ_PT_view';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Colorize'
    def draw(self,context):
        l=self.layout;p=context.scene.colorize
        row=l.row();row.operator('colorize.view_mode',text='CAD').mode='SOLID';row.operator('colorize.view_mode',text='Материалы').mode='MATERIAL'
        for k in ('smooth','explode','show_leds','lighting','light','tint','power','pitch','margin','split','bed'):l.prop(p,k,slider=k in NUMS or k in ('smooth','power'))
        l.label(text='LED — визуальный макет; STL без LED.')
CLASSES=(CZSettings,CZBuild,CZFit,CZMode,CZExport,CZText,CZDemo,CZMain,CZShape,CZView)
def setup():
    for cls in CLASSES:bpy.utils.register_class(cls)
    bpy.types.Scene.colorize=PointerProperty(type=CZSettings)
    s=bpy.context.scene;s.unit_settings.system='METRIC';s.unit_settings.scale_length=.001;s.unit_settings.length_unit='MILLIMETERS'
    bpy.context.preferences.view.show_splash=False
    for o in list(s.objects):bpy.data.objects.remove(o,do_unlink=True)
    for w in bpy.context.window_manager.windows:
        w.workspace.name='Colorize Studio'
        for a in w.screen.areas:
            if a.type=='VIEW_3D':
                sp=a.spaces.active;sp.show_region_ui=True;sp.show_region_toolbar=False;sp.clip_start=.05;sp.clip_end=100000
                sp.shading.type='SOLID';sp.shading.color_type='MATERIAL';sp.overlay.show_floor=False
                sp.region_3d.view_rotation=Quaternion((.96,.15,.18,.10)).normalized()
                sp.region_3d.view_perspective='ORTHO'
    if bpy.app.background:return
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type=='VIEW_3D':
                for region in a.regions:
                    if region.type=='UI' and hasattr(region,'active_panel_category'):
                        try:region.active_panel_category='Colorize'
                        except Exception:pass
    p=s.colorize
    STATE['loading']=True;p.svg=str(ROOT/'A_Wave.svg');STATE['loading']=False
    STATE['pending']=request(p);STATE['deadline']=0
    bpy.app.timers.register(timer,first_interval=.2,persistent=False)
setup()
if '--self-test' in sys.argv:
    folder=Path(sys.argv[sys.argv.index('--self-test')+1]);load_result(folder)
    assert len(collection('COLORIZE | Детали').objects)>=3
    for o in collection('COLORIZE | Детали').objects:
        assert len(o.data.polygons)>0 and all(p.loop_total==3 for p in o.data.polygons)
    assert abs(bpy.context.scene.unit_settings.scale_length-.001)<1e-7
    (folder/'blender-ok.txt').write_text('OK: native Blender meshes + units',encoding='utf-8')
