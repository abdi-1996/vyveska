"""Representative geometry tests, not a fabrication certification."""
from structure import *

def smoke():
    # Wide rounded ring with a hole exercises the internal and external walls.
    p=Point(0,0).buffer(100,quad_segs=16).difference(Point(0,0).buffer(48,quad_segs=16))
    cases=[('face '+f,dict(face=f)) for f in FACE_MODES]
    cases += [('back '+b,dict(rear_mode=b)) for b in BACK_MODES]
    cases += [('wall '+m,dict(mode=m,radius=2)) for m in WALL_MODES]
    cases += [('combined recessed',dict(face='Утопленное',rear_mode='Вставной',mode='Конус'))]
    cases += [('side perforation',dict(side_holes='Да',side_diameter=6,side_pitch=35))]
    for name,kw in cases:
        result=assembly(p,height=200,rounding=0,**kw)
        assert '01_body' in result[0],name
        for k,a in result[0].items():
            assert len(a)>0 and np.isfinite(a).all() and check_mesh(a).volume>0,(name,k)
        if kw.get('face')=='Открытое': assert '02_front' not in result[0]
        if kw.get('rear_mode')=='Без задника': assert '03_back' not in result[0]
        import sys
        if sys.stdout is not None: print('OK',ascii(name),flush=True)

    parts=assembly(p,height=200,rounding=0,mode='Овал',face='Выпуклое',radius=2)[0]
    segments=split_meshes(parts,110)
    assert len(segments)>len(parts)
    for a in segments.values(): assert check_mesh(a).volume>0
    for a in clip_sample().values(): assert check_mesh(a).volume>0

if __name__=='__main__': smoke()
