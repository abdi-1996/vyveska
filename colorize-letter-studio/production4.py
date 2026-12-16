"""V4 production features; all mesh units mm."""
from advanced import *
from shapely.geometry import MultiPoint

def offset(g,d):
    return clean(g.buffer(d,quad_segs=8)) if abs(d)>1e-8 else g

def hollow_relief(cap,z,relief,thickness,kind,lip_outer=None,lip_inner=None,lip_depth=0):
    if thickness<=0 or relief<=0: raise ValueError('Проверьте толщину и рельеф.')
    chunks=[]
    for p in polygons(cap):
        inset=relief
        while inset>.05:
            q=offset(p,-inset-thickness)
            if q.geom_type=='Polygon' and not q.is_empty and len(q.interiors)==len(p.interiors): break
            inset*=.65
        if inset<=.05: raise ValueError('Слишком узкий контур для полого лица.')
        # Open rear, closed printable surface. XY offset and vertical top thickness.
        ts=np.linspace(0,1,13) if kind=='Выпуклое' else [0,1]
        dz=lambda t: relief*math.sin(t*math.pi/2) if kind=='Выпуклое' else relief*t
        off=lambda t: -inset*(1-math.cos(t*math.pi/2)) if kind=='Выпуклое' else -inset*t
        outer=[(z+thickness+dz(t),offset(p,off(t))) for t in ts]
        step=min(thickness*.4,relief*.15) if lip_outer is not None else 0
        inner=[(z+step+(1-step/relief)*dz(t),offset(p,off(t)-thickness)) for t in ts]
        if any(q.geom_type!='Polygon' or q.is_empty or len(q.interiors)!=len(p.interiors) for _,q in outer+inner): raise ValueError('Рельеф меняет топологию; уменьшите высоту или толщину.')
        # Outer vertical rim runs from z to z+thickness. Inner starts at z.
        if lip_outer is None:
            faces=[surface(clean(p.difference(inner[0][1])),z,False)]
        else:
            lo=clean(lip_outer.intersection(p)); li=clean(lip_inner.intersection(p))
            if lo.is_empty or li.is_empty or li.difference(lo).area>1e-7 or lo.difference(p).area>1e-7 or li.difference(inner[0][1]).area>1e-7:
                raise ValueError('Посадочный пояс не помещается в полое лицо.')
            # Build continuous oriented shell directly, without coincident boolean seams.
            faces=[surface(clean(p.difference(lo)),z,False),
                   transition(lo,lo,z-lip_depth,z),
                   surface(clean(lo.difference(li)),z-lip_depth,False),
                   transition(li,li,z-lip_depth,z+step,True),
                   surface(clean(inner[0][1].difference(li)),z+step,True)]
        faces.append(transition(p,p,z,z+thickness))
        for (za,a),(zb,b) in zip(outer,outer[1:]): faces.append(transition(a,b,za,zb))
        for (za,a),(zb,b) in zip(inner,inner[1:]): faces.append(transition(a,b,za,zb,True))
        faces.extend([surface(outer[-1][1],outer[-1][0],True),surface(inner[-1][1],inner[-1][0],False)])
        chunks.append(np.concatenate(faces))
    a=np.concatenate(chunks); m=check_mesh(a)
    if m.volume<=0: raise ValueError('Ошибка ориентации оболочки.')
    return a

def voronoi_cut(g,pitch,web):
    if pitch<5 or web<.8 or web>=pitch/2: raise ValueError('Voronoi: шаг от 5 мм, перемычка от 0,8 мм и меньше половины шага.')
    a,b,c,d=g.bounds
    if (c-a)*(d-b)/pitch**2>2500: raise ValueError('Слишком много ячеек, увеличьте шаг.')
    rng=np.random.default_rng(42); seeds=[]
    for y in np.arange(b-pitch,d+pitch,pitch):
        for x in np.arange(a-pitch,c+pitch,pitch):
            seeds.append((x+rng.uniform(-.35,.35)*pitch,y+rng.uniform(-.35,.35)*pitch))
    region=offset(g,-max(3.,web)); holes=[]
    for cell in shapely.voronoi_polygons(MultiPoint(seeds)).geoms:
        q=clean(offset(cell,-web/2).intersection(region))
        holes.extend(p for p in polygons(q) if p.area>4)
    if not holes: raise ValueError('Нет места для ячеек Voronoi.')
    return clean(g.difference(unary_union(holes))),len(holes)

def side_perforate(body,p,wall,z0,z1,pitch,diameter):
    import trimesh
    if diameter<2 or pitch<diameter+3 or z1-z0<diameter+6: raise ValueError('Боковые отверстия: шаг больше диаметра на 3 мм, оставьте запас по высоте.')
    cutters=[]; inner=offset(p,-wall); z=(z0+z1)/2
    for poly in polygons(p):
        # Only external outline. Skip narrow or sharply curved sections.
        line=LineString(poly.exterior.coords)
        for d in np.arange(pitch/2,line.length-pitch/2,pitch):
            q=line.interpolate(d); a=line.interpolate(max(0,d-diameter*.6)); b=line.interpolate(min(line.length,d+diameter*.6))
            v=np.array([b.x-a.x,b.y-a.y]); norm=np.linalg.norm(v)
            if norm<diameter*.9: continue
            v/=norm; n=np.array([-v[1],v[0]])
            xy=np.array([q.x,q.y])
            if p.covers(Point(*(xy+n*(wall+1)))): n=-n
            if not inner.covers(Point(*(xy-n*(wall+1)))): continue
            if p.covers(Point(*(xy+n*(wall+1)))): continue
            # Cylinder crosses wall only; avoid cutting opposite side.
            endpoints=np.array([[*(xy-n*(wall+1.5)),z],[*(xy+n*1.5),z]])
            cutters.append(trimesh.creation.cylinder(radius=diameter/2,segment=endpoints,sections=32))
            if len(cutters)>300: raise ValueError('Слишком много боковых отверстий.')
    if not cutters: raise ValueError('На внешнем борту нет подходящих мест для отверстий.')
    m=trimesh.boolean.difference([check_mesh(body),*cutters],engine='manifold')
    if m is None or not m.is_watertight or m.volume<=0: raise ValueError('Ошибка боковой перфорации.')
    return np.asarray(m.triangles),len(cutters)

def split_meshes(parts,bed):
    import trimesh
    if not 30<=bed<=1000: raise ValueError('Размер сегмента 30–1000 мм.')
    out={}
    for name,a in parts.items():
        mesh=check_mesh(a); lo,hi=mesh.bounds; nx,ny=np.maximum(1,np.ceil((hi[:2]-lo[:2])/bed)).astype(int)
        if nx*ny>100: raise ValueError('Слишком много сегментов.')
        if nx==ny==1: out[name+'_01_01']=a; continue
        total=0.
        for i in range(nx):
            for j in range(ny):
                x,y=lo[:2]+bed*np.array([i,j])
                tile=trimesh.creation.box(extents=[bed,bed,hi[2]-lo[2]+4],transform=trimesh.transformations.translation_matrix([x+bed/2,y+bed/2,(lo[2]+hi[2])/2]))
                cut=trimesh.boolean.intersection([mesh,tile],engine='manifold')
                if cut is None or len(cut.faces)==0: continue
                if not cut.is_watertight or not cut.is_winding_consistent or cut.volume<=0: raise ValueError('Некорректный сегмент '+name)
                total+=cut.volume; out[f'{name}_{i+1:02}_{j+1:02}']=np.asarray(cut.triangles)
        if abs(total-mesh.volume)>max(.1,mesh.volume*.002): raise ValueError('Потеря объёма при делении '+name)
    return out

def clip_sample(clearance=.3,wall=1):
    # Standalone reusable spring clip / receiver coupon, not auto-fitted to letters.
    # Extruded 2D hook and socket gauge. PETG/ASA test before mounting.
    if not .15<=clearance<=.8 or not .8<=wall<=3: raise ValueError('Зазор 0,15–0,8 мм, стенка 0,8–3 мм.')
    hook=Polygon([(0,0),(16,0),(16,wall),(3,wall),(3,6),(5,6),(5,8),(0,8)])
    receiver=box(0,0,9,10).difference(box(0,wall+clearance,6+clearance,8+clearance))
    return {'clip_test_hook':extrude(hook,0,12),'clip_test_receiver':extrude(clean(receiver),0,12)}

def smooth_custom(custom):
    # Cubic Bezier interpolation with horizontal tangents at control points.
    rows=[tuple(map(float,item.split(':'))) for item in custom.split(';') if item.strip()]
    if len(rows)<2 or rows[0]!=(0,0) or rows[-1][0]!=100 or any(b[0]<=a[0] for a,b in zip(rows,rows[1:])): raise ValueError('Некорректные точки профиля.')
    out=[rows[0]]
    for (x,y),(u,v) in zip(rows,rows[1:]):
        for t in np.linspace(0,1,9)[1:]:
            s=t*t*(3-2*t); out.append((x+(u-x)*t,y+(v-y)*s))
    return ';'.join(f'{t:.8f}:{o:.8f}' for t,o in out)
