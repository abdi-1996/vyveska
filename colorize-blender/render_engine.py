"""Headless Blender backend. Called only with --background."""
import bpy,sys,json,math
import numpy as np
from pathlib import Path
from mathutils import Vector

def make_mesh(name,tri):
    vertices,idx=np.unique(np.round(tri.reshape(-1,3),6),axis=0,return_inverse=True)
    faces=idx.reshape(-1,3)
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata((vertices*.001).tolist(),[],faces.tolist())
    mesh.update()
    obj=bpy.data.objects.new(name,mesh);bpy.context.collection.objects.link(obj)
    return obj

def material(name,color,emission=0,rough=.35):
    m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
    n=m.node_tree.nodes.get('Principled BSDF')
    n.inputs['Base Color'].default_value=(*color,1)
    n.inputs['Roughness'].default_value=rough
    n.inputs['Emission Color'].default_value=(*color,1)
    n.inputs['Emission Strength'].default_value=emission
    return m

def aim(obj,target):
    obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()

def area(name,location,target,energy,size,color=(1,1,1)):
    light=bpy.data.lights.new(name,'AREA');light.energy=energy;light.shape='DISK';light.size=size;light.color=color
    o=bpy.data.objects.new(name,light);bpy.context.collection.objects.link(o);o.location=location;aim(o,target)

def run(folder):
    folder=Path(folder)
    req=json.loads((folder/'render.json').read_text(encoding='utf-8'))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.unit_settings.system='METRIC';scene.unit_settings.length_unit='MILLIMETERS';scene.unit_settings.scale_length=1
    tint=tuple(req.get('tint',[1,.8,.5]));night=bool(req.get('night'));power=float(req.get('power',1));lit=bool(req.get('light'))
    lighting=req.get('lighting','Лицевая')
    points=[]
    with np.load(folder/'model.npz',allow_pickle=False) as parts:
        for name in parts.files:
            tri=parts[name].astype(np.float64)
            o=make_mesh(name,tri);points.append(tri.reshape(-1,3)*.001)
            front=name.endswith('front');body=name.endswith('body')
            color=(.86,.84,.72) if front else (.12,.16,.20) if body else (.4,.45,.5)
            emit=0
            if lit and ((front and lighting in ('Лицевая','Двойная','Полное свечение','RGB')) or (body and lighting in ('Боковая','Контурная','Полное свечение'))):
                color=tint;emit=power*2.5
            o.data.materials.append(material(name,color,emit))
            angle=float(req.get('smooth',65))
            if angle>0:
                for poly in o.data.polygons:poly.use_smooth=True
                if hasattr(o.data,'set_sharp_from_angle'):o.data.set_sharp_from_angle(angle=math.radians(angle))
    xyz=np.concatenate(points)
    lo=xyz.min(0);hi=xyz.max(0);center=Vector((lo+hi)/2)
    span=max(float(np.linalg.norm(hi-lo)),.05)
    # Wall lies behind the rear part; letters are in the XY plane facing +Z.
    bpy.ops.mesh.primitive_plane_add(size=span*5,location=(center.x,center.y,lo[2]-.02))
    wall=bpy.context.object;wall.name='Preview wall (not for printing)'
    wall.data.materials.append(material('Wall',(.16,.17,.19) if night else (.53,.55,.57),rough=.85))
    if lit and lighting in ('Контражурная','Двойная','Полное свечение'):
        halo=tuple(req.get('halo',[.25,.55,1]))
        for x,y in req.get('leds',[])[:120]:
            l=bpy.data.lights.new('Halo preview','POINT');l.energy=max(.03,span*span*.15)*power;l.color=halo;l.shadow_soft_size=.01
            o=bpy.data.objects.new('Halo preview',l);bpy.context.collection.objects.link(o);o.location=(x*.001,y*.001,lo[2]-.009)
    scene.world=bpy.data.worlds.new('Studio')
    scene.world.use_nodes=True
    scene.world.node_tree.nodes['Background'].inputs['Color'].default_value=(.2,.23,.30,1)
    scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value=.12 if night else .55
    energy=span*span*650*(.15 if night else 1)
    area('Key',center+Vector((-.5,.8,1.4))*span,center,energy,span)
    area('Fill',center+Vector((.9,.2,.6))*span,center,energy*.45,span*.8,(.7,.82,1))
    camera=bpy.data.cameras.new('Colorize camera');cam=bpy.data.objects.new('Colorize camera',camera);bpy.context.collection.objects.link(cam)
    cam.location=center+Vector((.55,-.24,1.8))*span;aim(cam,center)
    camera.type='ORTHO';camera.ortho_scale=span*1.18;scene.camera=cam
    scene.render.engine='CYCLES'
    scene.cycles.samples=int(req.get('samples',24));scene.cycles.use_denoising=True
    # CPU is the reliable fallback; CUDA/OptiX selection may fail on some systems.
    if req.get('gpu',True):
        try:
            prefs=bpy.context.preferences.addons['cycles'].preferences
            for backend in ('OPTIX','CUDA'):
                try:
                    prefs.compute_device_type=backend;prefs.get_devices()
                    gpu=[d for d in prefs.devices if d.type==backend]
                    if gpu:
                        for d in prefs.devices:d.use=d in gpu
                        scene.cycles.device='GPU';break
                except Exception:continue
        except Exception:pass
    scene.render.resolution_x=int(req.get('resolution',900));scene.render.resolution_y=int(req.get('resolution',900));scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG';scene.render.filepath=str(folder/'preview.png')
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'assembly.blend'))
    try:bpy.ops.render.render(write_still=True)
    except Exception:
        if scene.cycles.device!='GPU':raise
        scene.cycles.device='CPU';bpy.ops.render.render(write_still=True)
    (folder/'render-ok.txt').write_text('OK: headless Blender render',encoding='utf-8')
if __name__=='__main__':
    run(sys.argv[sys.argv.index('--')+1])
