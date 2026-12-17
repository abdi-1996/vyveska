"""External production geometry worker. All coordinates are mm."""
import os,sys,json,traceback
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
ENGINE=ROOT.parent/'colorize-letter-studio'
if ENGINE.exists():sys.path.insert(0,str(ENGINE))
from structure import *
from geometry import svg_geometry,text_geometry,stl,svg_export
from advanced import led_layout,led_svg

def build(request,folder):
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    opt=DEFAULTS|request.get('options',{})
    if request.get('svg'): g=svg_geometry(request['svg'])
    else: g=text_geometry(request.get('text','A'),request.get('font') or None)
    dims={k:float(request[k]) for k in ('height','wall','depth','front','back','gap','rounding','radius')}
    if request.get('width',0)>0:
        x0,y0,x1,y1=g.bounds
        if x1<=x0 or y1<=y0:raise ValueError('Нулевой размер контура.')
        g=affinity.scale(g,float(request['width'])/dims['height']*(y1-y0)/(x1-x0),1,origin=(0,0))
    parts,p,cap,rear,holes=assembly(g,**dims,mode=request.get('mode','Прямой'),oval=request.get('oval',False),**opt)
    for name,a in parts.items():check_mesh(a);stl(folder/(name+'.stl'),a)
    if not cap.is_empty:svg_export(folder/'04_front_outline.svg',cap)
    if not rear.is_empty:svg_export(folder/'05_back_outline.svg',rear)
    area=clean(p.intersection(rear)) if not rear.is_empty else GeometryCollection()
    leds=led_layout(area,dims['wall'],float(request.get('pitch',35)),float(request.get('margin',5))) if not area.is_empty and opt['lighting']!='Без света' else []
    led_svg(folder/'06_led_layout.svg',p,leds)
    mass,_=material_mass(parts,opt)
    x0,y0,x1,y1=p.bounds
    meta=dict(parts=list(parts),size=[x1-x0,y1-y0,max(float(a[:,:,2].max()) for a in parts.values())-min(float(a[:,:,2].min()) for a in parts.values())],mass=mass,leds=leds,holes=holes,request=request)
    if request.get('split'):
        seg=folder/'segments';seg.mkdir(exist_ok=True)
        for name,a in split_meshes(parts,float(request.get('bed',400))).items():
            check_mesh(a);stl(seg/(name+'.stl'),a)
    arrays={}
    for k,a in parts.items():
        verts,idx=np.unique(np.round(a.reshape(-1,3),7),axis=0,return_inverse=True)
        arrays[k+'__v']=verts.astype(np.float32)
        arrays[k+'__f']=idx.reshape(-1,3).astype(np.int32)
    np.savez(folder/'meshes.npz',**arrays)
    (folder/'construction.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    return meta

def run(req,out):
    try:
        build(json.loads(Path(req).read_text(encoding='utf-8')),out)
        Path(out,'done.json').write_text('{"ok":true}',encoding='utf-8')
    except Exception as e:
        Path(out).mkdir(parents=True,exist_ok=True)
        Path(out,'done.json').write_text(json.dumps({'ok':False,'error':str(e),'trace':traceback.format_exc()},ensure_ascii=False),encoding='utf-8')
        return 1
    return 0

def self_test(folder):
    req=dict(text='A',height=300,wall=1,depth=60,front=3,back=2.4,gap=.3,rounding=1,radius=2,mode='Прямой')
    m=build(req,folder)
    assert set(('01_body','02_front','03_back')).issubset(m['parts'])
    with np.load(Path(folder)/'meshes.npz') as data:
        for k in m['parts']:
            v=data[k+'__v']; f=data[k+'__f']; assert len(v)>0 and len(f)>0
            assert f.min()>=0 and f.max()<len(v)
    assert Path(folder,'01_body.stl').stat().st_size>84
    assert abs(m['size'][1]-300)<.01
    Path(folder,'test-ok.txt').write_text('OK: worker geometry and STL SVG',encoding='utf-8')
