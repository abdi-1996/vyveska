"""V2 parametric shell profiles, lighting layout and production helpers. Units: mm."""
from geometry import *
from shapely.geometry import box, LineString
from shapely.ops import nearest_points

def surface(g,z,up=True):
    faces=[]
    for p in polygons(g):
        for tri in shapely.constrained_delaunay_triangles(p).geoms:
            a=np.array(list(tri.exterior.coords)[:3]); cross=np.linalg.det(np.array([a[1]-a[0],a[2]-a[0]]))
            if (cross>0)!=up: a=a[::-1]
            faces.append(np.column_stack((a,np.full(3,z))))
    return np.asarray(faces).reshape(-1,3,3)

def transition(g0,g1,z0,z1,inner=False):
    if g0.equals(g1):
        a=extrude(g0,z0,z1); a=a[np.ptp(a[:,:,2],axis=1)>0]; return a[:,::-1] if inner else a
    expanding=g1.area>g0.area
    small,big=(g0,g1) if expanding else (g1,g0)
    if small.difference(big).area>1e-6: raise ValueError('Профиль не образует вложенные контуры.')
    band=clean(big.difference(small)); a=surface(band,0,up=(not expanding)^inner)
    if not len(a): return a
    coords=a[:,:,:2].reshape(-1,2); pt=shapely.points(coords)
    d0=shapely.distance(pt,g0.boundary); d1=shapely.distance(pt,g1.boundary)
    a[:,:,2]=np.where(d0<d1,z0,z1).reshape(-1,3)
    return a

def profile_offsets(mode,r,length,custom=''):
    if mode=='Свой профиль':
        try: rows=[tuple(float(v.strip().replace(',','.')) for v in item.split(':')) for item in custom.split(';') if item.strip()]
        except Exception: raise ValueError('Свой профиль: 0:0;50:3;100:0 (процент глубины:смещение мм)')
        if len(rows)<2 or any(len(row)!=2 for row in rows) or rows[0]!=(0,0) or rows[-1][0]!=100 or any(not math.isfinite(v) for row in rows for v in row) or any(b[0]<=a[0] for a,b in zip(rows,rows[1:])) or any(abs(o)>20 for t,o in rows): raise ValueError('Профиль должен начинаться 0:0, заканчиваться 100:смещение, точки по возрастанию, смещение до 20 мм.')
        return [(length*t/100,o) for t,o in rows]
    if mode=='Прямой' or r<=0: return [(0,0),(length,0)]
    r=min(r,length*.45)
    if mode=='Конус': return [(0,0),(length,-r)]
    if mode=='Фаска': return [(0,0),(length-r,0),(length,-r)]
    if mode=='Овал':
        # Rounded front edge (quarter circle), discretized into eight slopes.
        return [(0,0)]+[(length-r+r*math.sin(t),-r*(1-math.cos(t))) for t in np.linspace(0,math.pi/2,25)]
    if mode=='Линза':
        return [(length*t,r*math.sin(math.pi*t)) for t in np.linspace(0,1,33)]
    if mode=='Конус наружу': return [(0,0),(length,r)]
    if mode=='Вогнутый': return [(length*t,-r*math.sin(math.pi*t)) for t in np.linspace(0,1,33)]
    if mode=='Двойная фаска': return [(0,-r),(r,0),(length-r,0),(length,-r)]
    if mode=='Ступень': return [(0,0),(length*.48,0),(length*.52,-r),(length,-r)]
    if mode=='S-профиль': return [(length*t,r*math.sin(2*math.pi*t)) for t in np.linspace(0,1,49)]
    raise ValueError('Неизвестный профиль')

def profiled(g,height=300,wall=1,depth=60,front=3,back=2.4,gap=.3,rounding=1,oval=False,mode='Прямой',radius=3,custom=''):
    parts,p,cap,rear,holes=design(g,height,wall,depth,front,back,gap,rounding,oval)
    if mode=='Прямой' or (radius<=0 and mode!='Свой профиль'): return parts,p,cap,rear,holes
    if radius>20: raise ValueError('Радиус профиля не более 20 мм в этой версии.')
    levels=profile_offsets(mode,radius,depth-front-back,custom); sections=[]
    for z,offset in levels:
        offset=round(offset,8)
        outer=clean(p.buffer(offset,quad_segs=16)) if abs(offset)>1e-8 else p
        inner=clean(p.buffer(offset-wall,quad_segs=16))
        if outer.is_empty or inner.is_empty or len(polygons(outer))!=len(polygons(p)) or len(polygons(inner))!=len(polygons(p)):
            raise ValueError('Слишком большой радиус: исчезает часть буквы. Уменьшите радиус.')
        sections.append((back+z,outer,inner))
    z,o,i=sections[0]; faces=[surface(clean(o.difference(i)),z,False)]
    for (z0,o0,i0),(z1,o1,i1) in zip(sections,sections[1:]):
        faces.extend([transition(o0,o1,z0,z1),transition(i0,i1,z0,z1,True)])
    z,o,i=sections[-1]; faces.append(surface(clean(o.difference(i)),z,True)); cap=clean(o.buffer(-gap,quad_segs=16))
    parts['01_body']=np.concatenate(faces); parts['02_front']=extrude(cap,depth-front,depth)
    check_mesh(parts['01_body'])
    return parts,p,cap,rear,holes

def check_mesh(a):
    import trimesh
    m=trimesh.Trimesh(vertices=a.reshape(-1,3),faces=np.arange(a.size//3).reshape(-1,3),process=True)
    if not m.is_watertight or not m.is_winding_consistent: raise ValueError('Сетка профиля не замкнута. Уменьшите радиус или используйте прямой профиль.')
    return m

def led_layout(p,wall,pitch=35,margin=4):
    if pitch<8 or margin<0: raise ValueError('Шаг LED должен быть не менее 8 мм.')
    safe=clean(p.buffer(-wall-margin)); x0,y0,x1,y1=p.bounds; pts=[]
    for y in np.arange(y0+pitch/2,y1,pitch):
        for x in np.arange(x0+pitch/2,x1,pitch):
            if safe.covers(Point(x,y)): pts.append((float(x),float(y)))
    for poly in polygons(safe):
        if not any(poly.covers(Point(*q)) for q in pts):
            q=poly.representative_point(); pts.append((q.x,q.y))
    return pts

def led_svg(path,p,pts):
    a,b,c,d=p.bounds; commands=[]
    for poly in polygons(p):
        for r in [poly.exterior,*poly.interiors]: commands.append('M '+' L '.join(f'{x-a:.3f},{d-y:.3f}' for x,y in list(r.coords)[:-1])+' Z')
    marks=''.join(f'<circle cx="{x-a:.3f}" cy="{d-y:.3f}" r="2.5" fill="#17a2b8"/>' for x,y in pts)
    Path(path).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{c-a}mm" height="{d-b}mm" viewBox="0 0 {c-a} {d-b}"><path fill="none" stroke="black" stroke-width="0.5" d="{" ".join(commands)}"/>{marks}</svg>',encoding='utf-8')

def split_straight(p,cap,rear,wall,depth,front,back,bed=400):
    if not 30<=bed<=1000: raise ValueError('Размер сегмента 30–1000 мм.')
    shell=clean(p.difference(p.buffer(-wall,quad_segs=12))); x0,y0,x1,y1=p.bounds; out={}; nx=math.ceil((x1-x0)/bed); ny=math.ceil((y1-y0)/bed)
    for ix in range(nx):
        for iy in range(ny):
            tile=box(x0+ix*bed,y0+iy*bed,x0+(ix+1)*bed,y0+(iy+1)*bed)
            for name,g,z0,z1 in [('body',shell,back,depth-front),('front',cap,depth-front,depth),('back',rear,0,back)]:
                s=clean(g.intersection(tile));
                if not s.is_empty and s.area>1e-6: out[f'{ix+1:02}_{iy+1:02}_{name}']=extrude(s,z0,z1)
    return out

def splice_plate(length=40,width=16,thick=2):
    # Flat splice plate, glue to inside of rear cover over a seam.
    return extrude(box(0,0,length,width).buffer(2,quad_segs=16).buffer(-2,quad_segs=16),0,thick)
