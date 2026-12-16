"""Modular channel-letter assemblies. All units mm. Physical parts, not render effects."""
from advanced import *
from production4 import hollow_relief, voronoi_cut, side_perforate, smooth_custom, split_meshes, clip_sample
from joints import JOINTS, JOINT_DEFAULTS, connect

WALL_MODES=['Прямой','Фаска','Овал','Конус','Линза','Конус наружу','Вогнутый','Двойная фаска','Ступень','S-профиль','Свой профиль']
FACE_MODES=['Плоское','Утопленное','Выступающее','С юбкой','Выпуклое','Гранёное','Перфорированное','Открытое','Два уровня','Voronoi']
BACK_MODES=['Накладной','Вставной','С юбкой','Наружная крышка','С ушками','На ножках','Двойной','Без задника']
LIGHT_MODES=['Без света','Лицевая','Контражурная','Боковая','Двойная','Контурная','Полное свечение','RGB']
MATERIALS=['PETG','PLA','ASA','Акрил','ПВХ','Алюкобонд','Алюминий']
DENSITY={'PETG':1.27,'PLA':1.24,'ASA':1.07,'Акрил':1.18,'ПВХ':1.40,'Алюкобонд':1.35,'Алюминий':2.70}
DEFAULTS=dict(face='Плоское',rear_mode='Накладной',lighting='Лицевая',face_material='PETG',body_material='PETG',rear_material='PETG',recess=4,relief=6,skirt=6,seat=2,standoff=15,custom='0:0;50:3;100:0',pattern='Овал',pattern_w=8,pattern_h=18,pattern_pitch=25,relief_shell=1,side_holes='Нет',side_diameter=8,side_pitch=25,voronoi_web=2,curve='Плавный')
DEFAULTS.update(JOINT_DEFAULTS)
PATTERNS=['Овал','Круг','Ромб','Шестиугольник']

def buf(p,d):
    return clean(p.buffer(d,quad_segs=8)) if abs(d)>1e-8 else p

def require(g,label):
    if g.is_empty or g.area<1e-7: raise ValueError(label+' — слишком узкий контур. Уменьшите размер профиля/зазор.')
    return g

def ring(p,inner):
    return require(clean(p.difference(inner)),'Посадочное кольцо')

def solid(g,z0,z1,label='Деталь'):
    if z1-z0<=1e-6: raise ValueError(label+': нулевая толщина')
    return extrude(require(g,label),z0,z1)

def join(*arrays):
    # Boolean union only when parts actually intersect (collars with plates).
    import trimesh
    meshes=[check_mesh(a) for a in arrays]
    m=trimesh.boolean.union(meshes,engine='manifold')
    if m is None or not m.is_watertight or not m.is_winding_consistent: raise ValueError('Не удалось объединить крышку и юбку.')
    return np.asarray(m.triangles,dtype=np.float64)

def pattern_holes(g,opt,margin=3):
    a,b,c,d=g.bounds; w,h,pitch=(float(opt[k]) for k in ('pattern_w','pattern_h','pattern_pitch'))
    if min(w,h)<1 or pitch<max(w,h)+2: raise ValueError('Шаг перфорации должен быть минимум на 2 мм больше отверстия.')
    safe=buf(g,-margin); shapes=[]
    for y in np.arange(b+pitch/2,d,pitch):
        for x in np.arange(a+pitch/2,c,pitch):
            mode=opt['pattern']
            if mode=='Ромб': q=Polygon([(0,-1),(1,0),(0,1),(-1,0)])
            elif mode=='Шестиугольник': q=Polygon([(math.cos(t),math.sin(t)) for t in np.linspace(0,2*math.pi,6,endpoint=False)])
            else: q=Point(0,0).buffer(1,quad_segs=16)
            q=affinity.translate(affinity.scale(q,w/2,(w if mode=='Круг' else h)/2,origin=(0,0)),x,y)
            if safe.covers(q): shapes.append(q)
    return (clean(g.difference(unary_union(shapes))) if shapes else g),len(shapes)

def raised_face(cap,z,relief,kind):
    # Solid relief; final plateau remains, no vanishing apex or invalid cap.
    if relief<=0: raise ValueError('Высота рельефа должна быть больше нуля.')
    # Limit inset to a fraction of each component's local available width.
    chunks=[]
    for p in polygons(cap):
        inset=relief
        while inset>0.05:
            q=buf(p,-inset)
            if not q.is_empty and len(polygons(q))==1 and len(q.interiors)==len(p.interiors): break
            inset*=.65
        if inset<=.05: raise ValueError('Контур слишком тонкий для рельефа.')
        levels=[(0,0),(relief,-inset)] if kind=='Гранёное' else [(relief*math.sin(t),-inset*(1-math.cos(t))) for t in np.linspace(0,math.pi/2,13)]
        sections=[(z+dz,buf(p,off)) for dz,off in levels]
        # Lower base is a horizontal cap; upper surfaces follow true inset contours.
        faces=[surface(p,z,False)]
        for (z0,p0),(z1,p1) in zip(sections,sections[1:]): faces.append(transition(p0,p1,z0,z1))
        z1,p1=sections[-1]; faces.append(surface(p1,z1,True)); chunks.append(np.concatenate(faces))
    a=np.concatenate(chunks); check_mesh(a); return a

def mount_points(p,r=5):
    safe=buf(p,-r-1)
    if safe.is_empty: raise ValueError('Недостаточно места для монтажных ножек.')
    points=[]
    for poly in polygons(safe):
        a,b,c,d=poly.bounds
        for y in (b+(d-b)*.22,b+(d-b)*.78):
            for x in (a+(c-a)*.22,a+(c-a)*.78):
                q=nearest_points(poly,Point(x,y))[0]
                if all(q.distance(o)>r*3 for o in points): points.append(q)
        if not any(poly.covers(q) for q in points): points.append(poly.representative_point())
    return points

def assembly(g, height=300,wall=1,depth=60,front=3,back=2.4,gap=.3,rounding=1,oval=False,mode='Прямой',radius=2,**options):
    opt=DEFAULTS|options; fm,bm=opt['face'],opt['rear_mode']
    if fm not in FACE_MODES or bm not in BACK_MODES or mode not in WALL_MODES: raise ValueError('Неизвестная конструкция.')
    recess,relief,skirt,seat,stand=(float(opt[k]) for k in ('recess','relief','skirt','seat','standoff'))
    if not all(math.isfinite(x) for x in (height,wall,depth,front,back,gap,rounding,radius,recess,relief,skirt,seat,stand)): raise ValueError('Параметры должны быть конечными числами.')
    if not (0<=gap<wall and min(recess,relief,skirt,seat,stand)>0): raise ValueError('Проверьте зазор и размеры конструктивных элементов.')
    # Nominal depth includes flat cover; protruding relief, feet and external skirts can exceed it.
    body_end=depth if fm in ('Утопленное','Открытое') else depth-front
    length=body_end-back
    if length<=max(front,back)+2: raise ValueError('Слишком маленькая глубина корпуса.')
    custom=opt['custom']
    if mode=='Свой профиль' and opt['curve']=='Плавный': custom=smooth_custom(custom)
    base,p,_,_,_=profiled(g,height=height,wall=wall,depth=body_end+front,front=front,back=back,gap=gap,rounding=rounding,oval=False,mode=mode,radius=radius,custom=custom)
    parts={'01_body':base['01_body']}
    levels=profile_offsets(mode,radius,length,custom)
    ts=np.array([x[0] for x in levels]); ds=np.array([x[1] for x in levels])
    def offset(z): return float(np.interp(z-back,ts,ds))
    def range_offset(a,b,largest=False):
        v=[offset(a),offset(b)]+[float(o) for t,o in levels if a<=t+back<=b]
        return max(v) if largest else min(v)
    top=buf(p,offset(body_end)); bottom=buf(p,offset(back))
    cap=require(buf(top,-gap),'Лицевой контур')
    rear=require(buf(bottom,-gap),'Задний контур')
    holes=0
    fit_gap=float(opt['joint_clearance'])
    if fm=='Утопленное':
        z1=body_end-recess; z0=z1-front
        if z0-seat<=back: raise ValueError('Утопленное лицо не помещается в корпус.')
        aperture=buf(p,range_offset(z0-seat,body_end)-wall)
        cap=require(buf(aperture,-fit_gap),'Вставное лицо')
        seat_outer=buf(p,range_offset(z0-seat,z0)-wall)
        seat_inner=buf(cap,-seat)
        parts['04_face_seat']=solid(ring(seat_outer,seat_inner),z0-seat,z0)
        parts['02_front']=solid(cap,z0,z1)
    elif fm=='С юбкой':
        z0=body_end
        if skirt>=length: raise ValueError('Юбка глубже корпуса.')
        inner=buf(p,range_offset(z0-skirt,z0,True)+fit_gap)
        cap=buf(inner,wall)
        parts['02_front']=join(solid(cap,z0,z0+front),solid(ring(cap,inner),z0-skirt,z0+min(front*.4,.5)))
    elif fm in ('Выпуклое','Гранёное'):
        t=float(opt['relief_shell'])
        if opt['face_joint']=='Посадочный пояс':
            from joints import aperture, off
            fd=float(opt['joint_depth']); jw=float(opt['joint_wall']); jc=float(opt['joint_clearance'])
            if not (1<=fd<length/2 and .6<=jw<=5 and .1<=jc<=1): raise ValueError('Проверьте размеры пояса.')
            lo=aperture(p,wall,offset,levels,back,body_end-fd,body_end,jc)
            # Keep outer tongue inside cover rim; inner opening inside shell opening.
            lo=require(clean(lo.intersection(off(cap,-.05))),'Пояс лица')
            li=require(clean(off(lo,-jw).intersection(off(cap,-t-.05))),'Полость пояса')
            parts['02_front']=hollow_relief(cap,body_end,relief,t,fm,lo,li,fd)
        else: parts['02_front']=hollow_relief(cap,body_end,relief,t,fm)
    elif fm=='Два уровня':
        parts['02_front']=solid(cap,body_end,body_end+front)
        q=require(buf(cap,-seat),'Второй уровень')
        parts['05_layer_front']=solid(q,body_end+front,body_end+front+relief)
    elif fm=='Voronoi':
        cap,holes=voronoi_cut(cap,float(opt['pattern_pitch']),float(opt['voronoi_web']))
        parts['02_front']=solid(cap,body_end,body_end+front)
    elif fm=='Перфорированное':
        cap,holes=pattern_holes(cap,opt)
        if holes==0: raise ValueError('Нет места для отверстий в лице. Уменьшите их размер/шаг.')
        parts['02_front']=solid(cap,body_end,body_end+front)
    elif fm=='Выступающее':
        cap=buf(top,seat)
        parts['02_front']=solid(cap,body_end,body_end+front+relief)
    elif fm=='Открытое':
        cap=GeometryCollection()
    else:
        parts['02_front']=solid(cap,body_end,body_end+front)
    if bm=='Вставной':
        z0=back+recess; z1=z0+back
        if z1+seat>=body_end: raise ValueError('Вставной задник не помещается в корпус.')
        aperture=buf(p,range_offset(back,z1+seat)-wall)
        rear=require(buf(aperture,-gap),'Вставной задник')
        seat_outer=buf(p,range_offset(z1,z1+seat)-wall)
        parts['06_back_seat']=solid(ring(seat_outer,buf(rear,-seat)),z1,z1+seat)
    elif bm=='Наружная крышка':
        if skirt>=length: raise ValueError('Юбка задника глубже корпуса.')
        collar_inner=buf(p,range_offset(back,back+skirt,True)+fit_gap)
        rear=buf(collar_inner,wall)
    elif bm=='С юбкой':
        if skirt>=length: raise ValueError('Юбка задника глубже корпуса.')
        collar_outer=require(buf(p,range_offset(back,back+skirt)-wall-fit_gap),'Внутренняя юбка')
        collar_inner=require(buf(collar_outer,-wall),'Внутренняя юбка')
    elif bm=='С ушками':
        tabs=[]; cuts=[]
        for poly in polygons(bottom):
            coords=np.asarray(poly.exterior.coords)
            for k in (np.argmin(coords[:,0]),np.argmax(coords[:,0])):
                x,y=coords[k]; sign=-1 if k==np.argmin(coords[:,0]) else 1
                q=Point(x+sign*3,y); tabs.append(q.buffer(9,quad_segs=16)); cuts.append(Point(x+sign*6,y).buffer(2.2,quad_segs=16))
        rear=clean(unary_union([rear,*tabs]).difference(unary_union(cuts)))
    elif bm=='На ножках' or bm=='Двойной':
        points=mount_points(rear)
        cuts=unary_union([q.buffer(2.1,quad_segs=16) for q in points])
        rear=clean(rear.difference(cuts))
        for i,q in enumerate(points,1):
            washer=ring(q.buffer(5,quad_segs=16),q.buffer(2.1,quad_segs=16))
            parts[f'07_spacer_{i:02}']=solid(washer,-stand,0)
        if bm=='Двойной':
            parts['08_second_back']=solid(rear,-stand-back,-stand)
    if bm!='Без задника':
        if oval:
            rear,n=pattern_holes(rear,opt); holes+=n
        if bm=='Вставной': parts['03_back']=solid(rear,z0,z1)
        elif bm=='Наружная крышка':
            parts['03_back']=join(solid(rear,0,back),solid(ring(rear,collar_inner),back-min(back*.4,.5),back+skirt))
        elif bm=='С юбкой':
            parts['03_back']=join(solid(rear,0,back),solid(ring(collar_outer,collar_inner),back-min(back*.4,.5),back+skirt))
        else: parts['03_back']=solid(rear,0,back)
    else: rear=GeometryCollection()
    cap,rear=connect(parts,p,cap,rear,wall,offset,levels,back,body_end,fm,bm,front,back,opt)
    if opt['side_holes']=='Да':
        if mode!='Прямой': raise ValueError('Боковая перфорация пока для прямого борта.')
        parts['01_body'],n=side_perforate(parts['01_body'],p,wall,back,body_end,float(opt['side_pitch']),float(opt['side_diameter']))
        holes+=n
    # Validate every exported component, independent of preview.
    for a in parts.values(): check_mesh(a)
    return parts,p,cap,rear,holes

def material_mass(parts,opt):
    total=0.; by={}
    for k,a in parts.items():
        m=opt.get('face_material','PETG') if k.endswith('front') else opt.get('rear_material','PETG') if k.endswith('back') else opt.get('body_material','PETG')
        gram=volume(a)*DENSITY.get(m,1.27)/1000
        by[m]=by.get(m,0)+gram; total+=gram
    return total,by

PRESETS={
 'Классическая':('Плоское','Прямой','Накладной','Лицевая'),
 'Без рамки / юбка':('С юбкой','Прямой','С юбкой','Лицевая'),
 'Утопленное лицо':('Утопленное','Прямой','Вставной','Лицевая'),
 'Контражур':('Плоское','Прямой','На ножках','Контражурная'),
 'Двойной свет':('Выступающее','Прямой','Двойной','Двойная'),
 'Овал':('Выпуклое','Овал','Накладной','Лицевая'),
 'Кристалл':('Гранёное','Фаска','Накладной','Без света'),
 'Перфорация':('Перфорированное','Прямой','Накладной','Лицевая'),
 'Открытый неон':('Открытое','Прямой','Накладной','Контурная'),
 'Voronoi':('Voronoi','Прямой','Накладной','Лицевая'),
 'Двухуровневая':('Два уровня','Линза','Накладной','Лицевая'),
}
