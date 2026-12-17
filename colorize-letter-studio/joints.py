"""Linked mating features; dimensions are mm; print fit coupons before use."""
from advanced import *

JOINTS=['Посадочный пояс','Торцевой клей','Винты M3']
JOINT_DEFAULTS=dict(face_joint='Посадочный пояс',rear_joint='Посадочный пояс',joint_depth=5,joint_wall=1,joint_clearance=.3,screw_pitch=70)

def off(p,d):
    return clean(p.buffer(d,quad_segs=12)) if abs(d)>1e-8 else p

def valid(g,label):
    if g.is_empty or g.area<1e-7: raise ValueError(label+': недостаточно места, уменьшите ширину/зазор.')
    return g

def ring(a,b): return valid(clean(a.difference(b)),'Посадочный пояс')

def union(*tri):
    import trimesh
    m=trimesh.boolean.union([check_mesh(a) for a in tri],engine='manifold')
    if m is None or not m.is_watertight or not m.is_winding_consistent or m.volume<=0:
        raise ValueError('Не удалось создать единое соединение.')
    return np.asarray(m.triangles,dtype=np.float64)

def subtract(a,cut):
    import trimesh
    m=trimesh.boolean.difference([check_mesh(a),check_mesh(cut)],engine='manifold')
    if m is None or not m.is_watertight or not m.is_winding_consistent or m.volume<=0: raise ValueError('Не удалось вырезать отверстия.')
    return np.asarray(m.triangles,dtype=np.float64)

def intervals(a,b,levels,base):
    return sorted(set([float(a),float(b)]+[float(t+base) for t,o in levels if a+1e-8<t+base<b-1e-8]))

def aperture(p,wall,offset,levels,base,a,b,clearance=0):
    return valid(off(p,min(offset(z) for z in intervals(a,b,levels,base))-wall-clearance),'Внутренний контур')

def integrated_seat(body,p,wall,offset,levels,base,a,b,inside):
    # Seat is lofted to the middle of the actual body wall, so union has overlap.
    sections=[(z,off(p,offset(z)-wall*.5)) for z in intervals(a,b,levels,base)]
    if any(inside.difference(q).area>1e-6 for z,q in sections): raise ValueError('Посадочная полка выходит за борт.')
    faces=[surface(ring(sections[0][1],inside),a,False)]
    for (z0,q0),(z1,q1) in zip(sections,sections[1:]):
        faces.extend([transition(q0,q1,z0,z1),transition(inside,inside,z0,z1,True)])
    faces.append(surface(ring(sections[-1][1],inside),b,True))
    return union(body,np.concatenate(faces))

def mating_lip(cover,p,cap,wall,offset,levels,base,end,depth,thick,clearance,front=True,cover_thickness=1):
    # All callers here supply a flat extruded plate. Build the stepped mesh
    # directly using shared boundaries, avoiding coplanar Boolean seams.
    a,b=(end-depth,end) if front else (end,end+depth)
    outer=aperture(p,wall,offset,levels,base,a,b,clearance)
    inner=valid(off(outer,-thick),'Пояс крышки')
    if len(polygons(outer))!=len(polygons(inner)): raise ValueError('Пояс не помещается в узкие части контура.')
    tongue=valid(clean(ring(outer,inner).intersection(off(cap,-.05))),'Пояс крышки')
    shoulder=valid(clean(cap.difference(tongue)),'Торец крышки')
    z0=float(cover[:,:,2].min()); z1=float(cover[:,:,2].max())
    if front:
        if abs(z0-end)>1e-6: raise ValueError('Несовместимая высота передней крышки.')
        faces=[surface(tongue,a,False),transition(tongue,tongue,a,end),
               surface(shoulder,end,False),transition(cap,cap,end,z1),surface(cap,z1,True)]
    else:
        if abs(z1-end)>1e-6: raise ValueError('Несовместимая высота задней крышки.')
        faces=[surface(cap,z0,False),transition(cap,cap,z0,end),surface(shoulder,end,True),
               transition(tongue,tongue,end,b),surface(tongue,b,True)]
    result=np.concatenate(faces)
    if check_mesh(result).volume<=0: raise ValueError('Ошибка объёма посадочного пояса.')
    return result

def screw_joint(body,cover,p,cap,wall,offset,levels,base,end,depth,pitch,front=False):
    # Internal continuous flange, local M3 pilot holes and matching cover holes.
    # Designed for a flat plate; holes enter axially from the exposed side.
    a,b=(end-depth,end) if front else (end,end+depth)
    opening=aperture(p,wall,offset,levels,base,a,b)
    inside=valid(off(opening,-8),'Полка M3')
    if len(polygons(inside))!=len(polygons(opening)): raise ValueError('Недостаточная ширина для винтовой полки M3.')
    center=off(opening,-4)
    safe=off(cap,-2.6)
    pts=[]
    if pitch<20: raise ValueError('Шаг винтов от 20 мм.')
    for poly in polygons(center):
        line=LineString(poly.exterior.coords)
        count=max(2,int(math.ceil(line.length/pitch)))
        for i in range(count):
            q=line.interpolate((i+.5)*line.length/count)
            if safe.covers(q) and all(q.distance(t)>12 for t in pts): pts.append(q)
    if len(pts)<2: raise ValueError('Нет места для двух отверстий M3.')
    body=integrated_seat(body,p,wall,offset,levels,base,a,b,inside)
    pilot=unary_union([q.buffer(1.35,quad_segs=12) for q in pts])
    holes=unary_union([q.buffer(1.7,quad_segs=12) for q in pts])
    body=subtract(body,extrude(pilot,a-.5,b+.5))
    z0=float(cover[:,:,2].min()); z1=float(cover[:,:,2].max())
    cover=subtract(cover,extrude(holes,z0-.5,z1+.5))
    return body,cover,clean(cap.difference(holes)),len(pts)

def connect(parts,p,cap,rear,wall,offset,levels,base,end,face,rear_mode,front,back,opt):
    fd,th,clear,pitch=(float(opt[k]) for k in ('joint_depth','joint_wall','joint_clearance','screw_pitch'))
    if not all(math.isfinite(v) for v in (fd,th,clear,pitch)) or not (1<=fd<=30 and .6<=th<=5 and .1<=clear<=1 and 20<=pitch<=250):
        raise ValueError('Соединение: глубина 1–30, стенка 0,6–5, зазор 0,1–1, шаг винтов 20–250 мм.')
    fj,rj=opt['face_joint'],opt['rear_joint']
    if fj not in JOINTS or rj not in JOINTS: raise ValueError('Неизвестное соединение.')
    if (fj!='Торцевой клей' or rj!='Торцевой клей') and fd*2>=end-base: raise ValueError('Посадочные пояса перекрываются; уменьшите глубину.')
    # Existing inserted covers already have seats. Weld the seat to the body, not a separate STL.
    # Their placement follows the actual opening rather than an independent outline.
    for name,plate in [('04_face_seat','02_front'),('06_back_seat','03_back')]:
        if name not in parts:continue
        old=parts.pop(name); a,b=float(old[:,:,2].min()),float(old[:,:,2].max())
        shape=cap if plate=='02_front' else rear
        inner=valid(off(shape,-float(opt['seat'])),'Полка вставной крышки')
        parts['01_body']=integrated_seat(parts['01_body'],p,wall,offset,levels,base,a,b,inner)
    for key,shape,kind,j,endpoint,thickness,isfront in [
        ('02_front',cap,face,fj,end,front,True),('03_back',rear,rear_mode,rj,base,back,False)]:
        if key not in parts:continue
        native=kind in (('Утопленное','С юбкой') if isfront else ('Вставной','С юбкой','Наружная крышка'))
        if native:
            if j=='Винты M3': raise ValueError('Для винтов M3 выберите плоское лицо или накладной задник; вставные крышки и юбки имеют свой узел.')
            continue
        if j=='Посадочный пояс':
            if isfront and kind in ('Выпуклое','Гранёное'): continue # already integrated by hollow_relief
            t=float(opt['relief_shell']) if isfront and kind in ('Выпуклое','Гранёное') else thickness
            parts[key]=mating_lip(parts[key],p,shape,wall,offset,levels,base,endpoint,fd,th,clear,isfront,t)
        elif j=='Винты M3':
            if kind not in (('Плоское','Выступающее','Два уровня') if isfront else ('Накладной','С ушками','На ножках','Двойной')):
                raise ValueError('Винты M3 требуют плоскую крышку без декоративных отверстий.')
            parts['01_body'],parts[key],shape,_=screw_joint(parts['01_body'],parts[key],p,shape,wall,offset,levels,base,endpoint,max(4,fd),pitch,isfront)
            if isfront:cap=shape
            else:rear=shape
    return cap,rear
