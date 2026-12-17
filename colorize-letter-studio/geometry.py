"""Geometry engine. All output dimensions are millimetres."""
import math, re, struct, xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import Polygon, Point, GeometryCollection
from shapely.ops import unary_union
from fontTools.pens.basePen import BasePen
from fontTools.svgLib.path import parse_path
from fontTools.misc.transform import Transform


def polygons(g):
    if g.is_empty: return []
    if g.geom_type == 'Polygon': return [g]
    if hasattr(g,'geoms'): return [p for x in g.geoms for p in polygons(x)]
    return []

def clean(g):
    return unary_union(polygons(shapely.make_valid(g)))

class FlattenPen(BasePen):
    def __init__(self): super().__init__(None); self.rings=[]; self.current=[]
    def _moveTo(self,p):
        self._endPath(); self.current=[p]
    def _lineTo(self,p): self.current.append(p)
    def _curveToOne(self,a,b,c):
        p=np.array(self.current[-1]); a,b,c=map(np.array,(a,b,c))
        for t in np.linspace(0,1,self.steps(p,a,b,c)+1)[1:]: self.current.append(tuple((1-t)**3*p+3*(1-t)**2*t*a+3*(1-t)*t*t*b+t**3*c))
    def _qCurveToOne(self,a,b):
        p=np.array(self.current[-1]); a,b=map(np.array,(a,b))
        for t in np.linspace(0,1,self.steps(p,a,b)+1)[1:]: self.current.append(tuple((1-t)**2*p+2*(1-t)*t*a+t*t*b))
    @staticmethod
    def steps(*pts):
        # Resolution by turning angle, not fixed excessive subdivisions of tiny curves.
        vectors=[b-a for a,b in zip(pts,pts[1:])]
        dirs=[v/np.linalg.norm(v) for v in vectors if np.linalg.norm(v)>1e-10]
        turn=sum(math.acos(float(np.clip(np.dot(a,b),-1,1))) for a,b in zip(dirs,dirs[1:]))
        return max(6,min(128,int(math.ceil(turn/math.radians(1.5)))+4))
    def _closePath(self):
        if len(self.current)>=3: self.rings.append(self.current)
        self.current=[]
    def _endPath(self): self.current=[]

def contours(rings):
    g=GeometryCollection()
    for r in rings:
        if len(r)>=3: g=g.symmetric_difference(clean(Polygon(r)))
    return clean(g)

NUM=r'[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?'
def nums(s): return [float(x) for x in re.findall(NUM,s or '')]
def transform(s):
    out=Transform()
    for name, raw in re.findall(r'([a-zA-Z]+)\s*\(([^)]*)\)',s or ''):
        a=nums(raw)
        if name=='matrix' and len(a)==6: t=Transform(*a)
        elif name=='translate': t=Transform().translate(a[0],a[1] if len(a)>1 else 0)
        elif name=='scale': t=Transform().scale(a[0],a[1] if len(a)>1 else a[0])
        elif name=='rotate':
            t=Transform();
            if len(a)==3: t=t.translate(a[1],a[2])
            t=t.rotate(math.radians(a[0]))
            if len(a)==3: t=t.translate(-a[1],-a[2])
        elif name=='skewX': t=Transform().skew(math.radians(a[0]),0)
        elif name=='skewY': t=Transform().skew(0,math.radians(a[0]))
        else: raise ValueError('Неподдерживаемая трансформация SVG: '+name)
        out=out.transform(t)
    return out

def svg_geometry(path):
    root=ET.parse(path).getroot(); shapes=[]
    def walk(e, parent):
        tag=e.tag.split('}')[-1]; t=parent.transform(transform(e.get('transform')))
        if tag in ('defs','clipPath','mask','metadata','title','desc','symbol'): return
        if e.get('display')=='none' or e.get('visibility')=='hidden': return
        if tag in ('use','text','image'): raise ValueError('В SVG есть текст, use или изображение. В CorelDRAW переведите всё в кривые.')
        rings=[]
        def f(k,default=0):
            a=nums(e.get(k)); return a[0] if a else default
        if tag=='path':
            pen=FlattenPen(); parse_path(e.get('d',''),pen); rings=pen.rings
        elif tag=='polygon':
            n=nums(e.get('points')); rings=[list(zip(n[::2],n[1::2]))]
        elif tag=='rect':
            x,y,w,h=f('x'),f('y'),f('width'),f('height'); rings=[[(x,y),(x+w,y),(x+w,y+h),(x,y+h)]]
        elif tag in ('circle','ellipse'):
            x,y=f('cx'),f('cy'); rx=f('r') if tag=='circle' else f('rx'); ry=rx if tag=='circle' else f('ry'); rings=[[(x+rx*math.cos(a),y+ry*math.sin(a)) for a in np.linspace(0,2*math.pi,360,endpoint=False)]]
        if rings:
            shapes.append(contours([[t.transformPoint(p) for p in r] for r in rings]))
        for child in e: walk(child,t)
    walk(root,Transform())
    if not shapes: raise ValueError('Не найдено замкнутых контуров SVG.')
    return affinity.scale(clean(unary_union(shapes)), yfact=-1, origin=(0,0))

def text_geometry(text, font=None):
    from matplotlib.textpath import TextPath
    from matplotlib.font_manager import FontProperties
    prop=FontProperties(fname=font) if font else FontProperties(family='DejaVu Sans',weight='bold')
    p=TextPath((0,0),text,size=100,prop=prop)
    from matplotlib.path import Path as MPath
    pen=FlattenPen()
    for vertices,code in p.iter_segments(curves=True,simplify=False):
        v=np.asarray(vertices).reshape(-1,2)
        if code==MPath.MOVETO: pen.moveTo(tuple(v[0]))
        elif code==MPath.LINETO: pen.lineTo(tuple(v[0]))
        elif code==MPath.CURVE3: pen.qCurveTo(*map(tuple,v))
        elif code==MPath.CURVE4: pen.curveTo(*map(tuple,v))
        elif code==MPath.CLOSEPOLY: pen.closePath()
    return contours(pen.rings)

def normalized(g,height,rounding=0):
    g=clean(g)
    if g.is_empty: raise ValueError('Пустой контур.')
    a,b,c,d=g.bounds
    if d<=b: raise ValueError('Нулевая высота контура.')
    g=affinity.scale(affinity.translate(g,-a,-b),height/(d-b),height/(d-b),origin=(0,0))
    if rounding>0:
        g=clean(g.buffer(-rounding,quad_segs=24).buffer(rounding,quad_segs=24).buffer(rounding,quad_segs=24).buffer(-rounding,quad_segs=24))
        if g.is_empty: raise ValueError('Слишком большой радиус скругления.')
        a,b,c,d=g.bounds; g=affinity.scale(affinity.translate(g,-a,-b),height/(d-b),height/(d-b),origin=(0,0))
    return g

def extrude(g,z0,z1):
    """Constrained triangulation + side faces; oriented watertight mesh."""
    faces=[]
    for pp in polygons(g):
        p=shapely.orient_polygons(pp,exterior_cw=False)
        for tri in shapely.constrained_delaunay_triangles(p).geoms:
            xy=list(tri.exterior.coords)[:3]
            cross=(xy[1][0]-xy[0][0])*(xy[2][1]-xy[0][1])-(xy[1][1]-xy[0][1])*(xy[2][0]-xy[0][0])
            if cross<0: xy.reverse()
            faces.append([(x,y,z1) for x,y in xy]); faces.append([(x,y,z0) for x,y in reversed(xy)])
        for ring in [p.exterior,*p.interiors]:
            for (x,y),(u,v) in zip(ring.coords,list(ring.coords)[1:]):
                a=(x,y,z0); b=(u,v,z0); c=(u,v,z1); d=(x,y,z1)
                faces.extend([(a,b,c),(a,c,d)])
    return np.asarray(faces,dtype=np.float64).reshape(-1,3,3)

def design(g,height=300,wall=1,depth=50,front=3,back=2.4,gap=.3,rounding=1.0,oval=False):
    if min(height,wall,depth,front,back)<=0 or gap<0 or rounding<0: raise ValueError('Проверьте размеры.')
    if gap>=wall: raise ValueError('Отступ крышки должен быть меньше толщины стенки, иначе нет опоры.')
    if depth<=front+back: raise ValueError('Глубина слишком мала.')
    p=normalized(g,height,rounding)
    inner=clean(p.buffer(-wall,quad_segs=24));
    if inner.is_empty: raise ValueError('Слишком толстая стенка для данного контура.')
    for component in polygons(p):
        if component.intersection(inner).is_empty: raise ValueError('В контуре есть слишком узкая отдельная деталь.')
    shell=clean(p.difference(inner))
    cap=clean(p.buffer(-gap,quad_segs=24)) if gap else p
    if cap.is_empty: raise ValueError('Зазор слишком большой.')
    rear=cap; holes=[]
    if oval:
        x0,y0,x1,y1=rear.bounds; safe=rear.buffer(-3)
        for y in np.arange(y0+12,y1,25):
            for x in np.arange(x0+12,x1,25):
                e=affinity.scale(Point(x,y).buffer(1,quad_segs=24),4,9,origin=(x,y))
                if safe.covers(e): holes.append(e)
        if holes: rear=clean(rear.difference(unary_union(holes)))
    # Caps are glued onto the ends, not press fit. Gap is a small perimeter inset.
    parts={ '01_body':extrude(shell,back,depth-front), '02_front':extrude(cap,depth-front,depth), '03_back':extrude(rear,0,back) }
    return parts, p,cap,rear,len(holes)

def stl(path,triangles):
    # Print each component with lowest Z at zero.
    a=triangles.copy(); a[:,:,2]-=a[:,:,2].min()
    n=np.cross(a[:,1]-a[:,0],a[:,2]-a[:,0]); lengths=np.linalg.norm(n,axis=1); n/=np.maximum(lengths[:,None],1e-20)
    # Binary STL: vectorized records, no Python loop per triangle.
    records=np.zeros(len(a),dtype=np.dtype([('normal','<f4',(3,)),('verts','<f4',(3,3)),('attr','<u2')],align=False))
    records['normal']=n; records['verts']=a
    with open(path,'wb') as f:
        f.write(b'Colorize Letter Studio - mm'.ljust(80,b' ')); f.write(struct.pack('<I',len(a)))
        f.write(records.tobytes())


def volume(a): return abs(np.einsum('ij,ij->i',a[:,0],np.cross(a[:,1],a[:,2])).sum()/6)

def svg_export(path,g):
    a,b,c,d=g.bounds; commands=[]
    for p in polygons(g):
        for r in [p.exterior,*p.interiors]:
            commands.append('M '+' L '.join(f'{x-a:.4f},{d-y:.4f}' for x,y in list(r.coords)[:-1])+' Z')
    Path(path).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{c-a:.4f}mm" height="{d-b:.4f}mm" viewBox="0 0 {c-a:.4f} {d-b:.4f}"><path fill="black" fill-rule="evenodd" d="{" ".join(commands)}"/></svg>',encoding='utf-8')
