"""GPU viewport: native OpenGL depth buffer, cached vertex buffers and CAD orbit."""
import ctypes
import tkinter as tk
import numpy as np
from OpenGL import GL as gl
from pyopengltk import OpenGLFrame

def smooth_data(tri,angle=40):
    """Batched crease normals; deduplicate identical coplanar faces per vertex."""
    tri=np.asarray(tri,dtype=np.float64)
    n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    n/=np.maximum(np.linalg.norm(n,axis=1)[:,None],1e-15)
    pts=tri.reshape(-1,3); normals=np.repeat(n,3,axis=0)
    if angle<=0 or not len(pts): return np.ascontiguousarray(np.column_stack((pts,normals)),dtype=np.float32)
    _,ids=np.unique(np.round(pts,5),axis=0,return_inverse=True)
    ids=ids.reshape(-1)
    unique,reverse=np.unique(np.column_stack((ids,np.round(normals,7))),axis=0,return_inverse=True)
    reverse=reverse.reshape(-1)
    vertices=unique[:,0].astype(np.int64); ns=unique[:,1:]
    _,starts,counts=np.unique(vertices,return_index=True,return_counts=True)
    result=ns.copy(); cutoff=float(np.cos(np.radians(min(89,max(0,angle)))))
    for degree in np.unique(counts):
        if degree<2:continue
        group=starts[counts==degree]
        # Limit temporary arrays for high-valence vertices.
        batch=max(1,min(4096,1000000//(int(degree)**2)))
        for first in range(0,len(group),batch):
            idx=group[first:first+batch,None]+np.arange(degree)[None,:]
            a=ns[idx]
            dots=np.matmul(a,np.swapaxes(a,1,2))
            sums=np.matmul((dots>=cutoff).astype(np.float64),a)
            result[idx]=sums/np.maximum(np.linalg.norm(sums,axis=2,keepdims=True),1e-15)
    result=result[reverse]
    return np.ascontiguousarray(np.column_stack((pts,result)),dtype=np.float32)

class Viewport(OpenGLFrame):
    def __init__(self,parent,on_ready=None,**kw):
        self.on_ready=on_ready; self.gpu={}; self.pending=None; self.parts={}
        self.yaw=-24.; self.pitch=18.; self.zoom=1.; self.pan=np.zeros(2)
        self.center=np.zeros(3); self.span=300.; self.selection='Сборка'
        self.wire=False; self.light=False; self.exploded=False; self.lighting='Лицевая'; self.xray=False
        self.presentation=None; self.texture_pending=False; self.textures=[]; self.render_mode=False; self.night=False; self.led_visible=False; self.tint=(1.,.83,.57); self.halo_tint=(.12,.66,1.); self.power=1.; self.materials={}; self._drag=None; self._requested=False; self._ready=False; self.driver=''; self.shader=0; self.shader_uniforms={}; self.fbo=0; self.fbo_color=0; self.fbo_depth=0; self.fbo_size=(0,0); self.msaa_failed=False
        super().__init__(parent,**kw)
        self.animate=0
        self.bind('<ButtonPress-1>',lambda e:self.start(e,'orbit'))
        self.bind('<ButtonPress-2>',lambda e:self.start(e,'pan'))
        self.bind('<ButtonPress-3>',lambda e:self.start(e,'pan'))
        for b in (1,2,3):
            self.bind(f'<B{b}-Motion>',self.move)
            self.bind(f'<ButtonRelease-{b}>',lambda e:setattr(self,'_drag',None))
        self.bind('<MouseWheel>',self.wheel)
        self.bind('<Button-4>',lambda e:self.scale(.88))
        self.bind('<Button-5>',lambda e:self.scale(1.14))
        self.bind('<Double-Button-1>',lambda e:self.fit())
    def initgl(self):
        if not self._ready:
            gl.glEnable(gl.GL_DEPTH_TEST)
            gl.glDepthFunc(gl.GL_LEQUAL)
            gl.glEnable(gl.GL_NORMALIZE)
            gl.glShadeModel(gl.GL_SMOOTH)
            gl.glEnable(gl.GL_COLOR_MATERIAL)
            gl.glColorMaterial(gl.GL_FRONT_AND_BACK,gl.GL_AMBIENT_AND_DIFFUSE)
            gl.glLightModeli(gl.GL_LIGHT_MODEL_TWO_SIDE,gl.GL_TRUE)
            gl.glLightModelfv(gl.GL_LIGHT_MODEL_AMBIENT,(.26,.26,.29,1))
            gl.glClearColor(.062,.078,.105,1)
            gl.glEnable(gl.GL_LIGHTING)
            for light,diffuse in ((gl.GL_LIGHT0,(.87,.86,.82,1)),(gl.GL_LIGHT1,(.35,.43,.57,1))):
                gl.glEnable(light)
                gl.glLightfv(light,gl.GL_DIFFUSE,diffuse)
                gl.glLightfv(light,gl.GL_SPECULAR,(.25,.25,.25,1))
            if gl.glGetIntegerv(gl.GL_DEPTH_BITS)<16:
                raise RuntimeError('OpenGL: недостаточный буфер глубины')
            try:
                if gl.glGetIntegerv(gl.GL_SAMPLES)>0: gl.glEnable(gl.GL_MULTISAMPLE)
            except Exception: pass
            renderer=gl.glGetString(gl.GL_RENDERER)
            self.driver=renderer.decode(errors='replace') if renderer else 'OpenGL'
            self.init_shader()
            self._ready=True
            if self.on_ready: self.after_idle(lambda:self.on_ready(self.driver))
        self.request()
    def init_shader(self):
        # Compatibility GLSL, normal interpolation and per-pixel studio lighting.
        try:
            from OpenGL.GL.shaders import compileShader, compileProgram
            v="""#version 120
varying vec3 N;
varying vec3 P;
void main(){
    N=gl_NormalMatrix*gl_Normal;
    P=vec3(gl_ModelViewMatrix*gl_Vertex);
    gl_Position=ftransform();
}"""
            f="""#version 120
varying vec3 N;
varying vec3 P;
uniform vec3 base;
uniform float gloss;
uniform float shiny;
uniform vec3 emit;
void main(){
    vec3 n=normalize(N);
    if(!gl_FrontFacing)n=-n;
    vec3 l1=normalize(vec3(-.45,.7,1.0));
    vec3 l2=normalize(vec3(.85,-.3,.55));
    vec3 l3=normalize(vec3(-.3,-.6,-.7));
    vec3 v=vec3(0.,0.,1.);
    float diffuse=.30+.50*max(dot(n,l1),0.)+.24*max(dot(n,l2),0.)+.12*max(dot(n,l3),0.);
    float spec=gloss*(.28*pow(max(dot(n,normalize(l1+v)),0.),shiny)+.12*pow(max(dot(n,normalize(l2+v)),0.),shiny));
    vec3 c=base*diffuse+spec+emit;
    gl_FragColor=vec4(clamp(c,0.,1.),1.);
}"""
            self.shader=compileProgram(compileShader(v,gl.GL_VERTEX_SHADER),compileShader(f,gl.GL_FRAGMENT_SHADER))
            self.shader_uniforms={n:gl.glGetUniformLocation(self.shader,n) for n in ('base','gloss','shiny','emit')}
        except Exception:
            self.shader=0
    def draw_studio(self,item,color,spec,shine,emission):
        if not self.shader or self.render_mode:
            self.draw_mesh(item); return
        gl.glUseProgram(self.shader)
        try:
            u=self.shader_uniforms
            gl.glUniform3f(u['base'],*color); gl.glUniform1f(u['gloss'],spec); gl.glUniform1f(u['shiny'],shine); gl.glUniform3f(u['emit'],*emission[:3])
            self.draw_mesh(item)
        finally: gl.glUseProgram(0)
    def request(self):
        if not self._requested:
            self._requested=True; self.after(12,self.draw_once)
    def draw_once(self):
        self._requested=False
        if self._ready and self.winfo_ismapped():
            self.tkMakeCurrent(); self.redraw(); self.tkSwapBuffers()
    def set_parts(self,parts,reset=True):
        self.pending=parts
        if reset and parts:
            lo=np.min([a[:,:3].min(0) for a in parts.values()],axis=0)
            hi=np.max([a[:,:3].max(0) for a in parts.values()],axis=0)
            self.center=(lo+hi)/2; self.span=max(float(np.linalg.norm(hi-lo)),1)
            self.fit()
        self.request()
    def fit(self):
        self.zoom=1.; self.pan[:]=0.; self.request()
    def orient(self,yaw,pitch):
        self.yaw=yaw; self.pitch=pitch; self.fit()
    def start(self,e,mode):
        self._drag=(e.x,e.y,mode)
    def move(self,e):
        if not self._drag:return
        x,y,mode=self._drag; dx=e.x-x; dy=e.y-y; self._drag=(e.x,e.y,mode)
        if mode=='orbit':
            self.yaw+=dx*.42; self.pitch=float(np.clip(self.pitch+dy*.42,-89,89))
        else:
            scale=self.span*self.zoom/max(1,min(self.winfo_width(),self.winfo_height()))
            self.pan+=np.array([dx,-dy])*scale
        self.request()
    def wheel(self,e): self.scale(.88**(e.delta/120))
    def scale(self,f): self.zoom=float(np.clip(self.zoom*f,.025,30)); self.request()
    def options(self,selection,exploded,light,wire,lighting='Лицевая',xray=False):
        self.selection=selection; self.exploded=exploded; self.light=light; self.wire=wire; self.lighting=lighting; self.xray=xray; self.request()
    def set_presentation(self,scene):
        if self.presentation is scene:return
        self.presentation=scene; self.texture_pending=True; self.request()
    def render_options(self,mode,night,leds,tint,halo,power,materials):
        self.render_mode=mode; self.night=night; self.led_visible=leds
        self.tint=tint; self.halo_tint=halo; self.power=power; self.materials=materials; self.request()
    def upload_textures(self):
        if not self.texture_pending:return
        self.texture_pending=False
        if self.textures: gl.glDeleteTextures(self.textures)
        self.textures=[]
        if not self.presentation:return
        for a in self.presentation[2]:
            t=int(gl.glGenTextures(1)); self.textures.append(t)
            gl.glBindTexture(gl.GL_TEXTURE_2D,t)
            gl.glTexParameteri(gl.GL_TEXTURE_2D,gl.GL_TEXTURE_MIN_FILTER,gl.GL_LINEAR)
            gl.glTexParameteri(gl.GL_TEXTURE_2D,gl.GL_TEXTURE_MAG_FILTER,gl.GL_LINEAR)
            gl.glTexImage2D(gl.GL_TEXTURE_2D,0,gl.GL_RGBA,a.shape[1],a.shape[0],0,gl.GL_RGBA,gl.GL_UNSIGNED_BYTE,a)
        gl.glBindTexture(gl.GL_TEXTURE_2D,0)
    def wall_quad(self,bounds,z):
        a,b,c,d=bounds
        gl.glBegin(gl.GL_QUADS)
        for u,v,x,y in ((0,0,a,b),(1,0,c,b),(1,1,c,d),(0,1,a,d)):
            gl.glTexCoord2f(u,v); gl.glVertex3f(x,y,z)
        gl.glEnd()
    def draw_wall(self):
        if not self.presentation or not self.render_mode or self.exploded or self.xray or self.selection!='Сборка': return
        # Draw wall only when looking from the front; rear inspection remains possible.
        if np.cos(np.radians(self.yaw))*np.cos(np.radians(self.pitch))<0:return
        bounds,z,_,_,_=self.presentation
        gl.glDisable(gl.GL_LIGHTING); gl.glDisable(gl.GL_TEXTURE_2D)
        gl.glColor3f(*((.075,.085,.105) if self.night else (.53,.55,.57)))
        self.wall_quad(bounds,z-.3)
        gl.glEnable(gl.GL_BLEND); gl.glEnable(gl.GL_TEXTURE_2D); gl.glDepthMask(gl.GL_FALSE)
        if len(self.textures)==2:
            gl.glBindTexture(gl.GL_TEXTURE_2D,self.textures[1]); gl.glBlendFunc(gl.GL_SRC_ALPHA,gl.GL_ONE_MINUS_SRC_ALPHA)
            gl.glColor4f(0,0,0,.65); self.wall_quad(bounds,z-.2)
            if self.light and self.lighting in ('Контражурная','Двойная','Полное свечение'):
                gl.glBindTexture(gl.GL_TEXTURE_2D,self.textures[0]); gl.glBlendFunc(gl.GL_SRC_ALPHA,gl.GL_ONE)
                gl.glColor4f(*self.halo_tint,min(1.,self.power*(1. if self.night else .45))); self.wall_quad(bounds,z-.1)
        gl.glDepthMask(gl.GL_TRUE); gl.glDisable(gl.GL_BLEND); gl.glDisable(gl.GL_TEXTURE_2D); gl.glBindTexture(gl.GL_TEXTURE_2D,0); gl.glEnable(gl.GL_LIGHTING)
    def screenshot(self,path):
        from PIL import Image
        if not self._ready:return False
        self.tkMakeCurrent(); self.redraw()
        w,h=self.winfo_width(),self.winfo_height()
        gl.glReadBuffer(gl.GL_BACK); gl.glPixelStorei(gl.GL_PACK_ALIGNMENT,1)
        raw=gl.glReadPixels(0,0,w,h,gl.GL_RGB,gl.GL_UNSIGNED_BYTE)
        Image.frombytes('RGB',(w,h),raw).transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(path)
        self.tkSwapBuffers(); return True
    def upload(self):
        if self.pending is None:return
        old=self.gpu; self.gpu={}; self.parts=self.pending; self.pending=None
        for name,a in self.parts.items():
            previous=old.pop(name,None)
            if previous is not None and previous[2] is a:
                self.gpu[name]=previous; continue
            if previous is not None and previous[0]: gl.glDeleteBuffers(1,[previous[0]])
            vbo=0
            try:
                if gl.glGenBuffers:
                    vbo=int(gl.glGenBuffers(1)); gl.glBindBuffer(gl.GL_ARRAY_BUFFER,vbo)
                    gl.glBufferData(gl.GL_ARRAY_BUFFER,a.nbytes,a,gl.GL_STATIC_DRAW)
                    gl.glBindBuffer(gl.GL_ARRAY_BUFFER,0)
            except Exception:
                if vbo:
                    try: gl.glDeleteBuffers(1,[vbo]); gl.glBindBuffer(gl.GL_ARRAY_BUFFER,0)
                    except Exception: pass
                vbo=0
            self.gpu[name]=(vbo,len(a),a)
        for vbo,count,data in old.values():
            if vbo:gl.glDeleteBuffers(1,[vbo])
    def draw_mesh(self,item):
        vbo,count,a=item
        if vbo:
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER,vbo)
            gl.glVertexPointer(3,gl.GL_FLOAT,24,ctypes.c_void_p(0))
            gl.glNormalPointer(gl.GL_FLOAT,24,ctypes.c_void_p(12))
        else:
            # Compatibility path for Windows generic OpenGL / remote desktop.
            gl.glVertexPointer(3,gl.GL_FLOAT,0,np.ascontiguousarray(a[:,:3]))
            gl.glNormalPointer(gl.GL_FLOAT,0,np.ascontiguousarray(a[:,3:]))
        gl.glDrawArrays(gl.GL_TRIANGLES,0,count)
        if vbo:gl.glBindBuffer(gl.GL_ARRAY_BUFFER,0)
    def setup_msaa(self,w,h):
        # Use a 4x multisampled offscreen framebuffer when supported.
        if self.msaa_failed: return False
        if self.fbo and self.fbo_size==(w,h):
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER,self.fbo); return True
        try:
            if not gl.glRenderbufferStorageMultisample or not gl.glBlitFramebuffer:
                self.msaa_failed=True; return False
            if self.fbo: gl.glDeleteFramebuffers(1,[self.fbo])
            if self.fbo_color: gl.glDeleteRenderbuffers(1,[self.fbo_color])
            if self.fbo_depth: gl.glDeleteRenderbuffers(1,[self.fbo_depth])
            self.fbo=self.fbo_color=self.fbo_depth=0
            samples=min(4,int(gl.glGetIntegerv(gl.GL_MAX_SAMPLES)))
            if samples<2: self.msaa_failed=True; return False
            self.fbo=int(gl.glGenFramebuffers(1)); gl.glBindFramebuffer(gl.GL_FRAMEBUFFER,self.fbo)
            self.fbo_color=int(gl.glGenRenderbuffers(1)); gl.glBindRenderbuffer(gl.GL_RENDERBUFFER,self.fbo_color)
            gl.glRenderbufferStorageMultisample(gl.GL_RENDERBUFFER,samples,gl.GL_RGBA8,w,h)
            gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER,gl.GL_COLOR_ATTACHMENT0,gl.GL_RENDERBUFFER,self.fbo_color)
            self.fbo_depth=int(gl.glGenRenderbuffers(1)); gl.glBindRenderbuffer(gl.GL_RENDERBUFFER,self.fbo_depth)
            gl.glRenderbufferStorageMultisample(gl.GL_RENDERBUFFER,samples,gl.GL_DEPTH_COMPONENT24,w,h)
            gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER,gl.GL_DEPTH_ATTACHMENT,gl.GL_RENDERBUFFER,self.fbo_depth)
            if gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER)!=gl.GL_FRAMEBUFFER_COMPLETE: raise RuntimeError('MSAA framebuffer')
            gl.glEnable(gl.GL_MULTISAMPLE); self.fbo_size=(w,h); return True
        except Exception:
            self.msaa_failed=True
            try:
                gl.glBindFramebuffer(gl.GL_FRAMEBUFFER,0)
                if self.fbo: gl.glDeleteFramebuffers(1,[self.fbo])
                if self.fbo_color: gl.glDeleteRenderbuffers(1,[self.fbo_color])
                if self.fbo_depth: gl.glDeleteRenderbuffers(1,[self.fbo_depth])
            except Exception: pass
            self.fbo=self.fbo_color=self.fbo_depth=0
            return False
    def redraw(self):
        if not self._ready:return
        self.upload(); self.upload_textures()
        w=max(1,self.winfo_width()); h=max(1,self.winfo_height())
        msaa=self.setup_msaa(w,h)
        gl.glViewport(0,0,w,h)
        gl.glClearColor(*((.025,.03,.045,1) if self.render_mode and self.night else (.062,.078,.105,1)))
        gl.glClear(gl.GL_COLOR_BUFFER_BIT|gl.GL_DEPTH_BUFFER_BIT)
        s=self.span*self.zoom*.57; aspect=w/h
        sx=s*max(1,aspect); sy=s*max(1,1/aspect)
        gl.glMatrixMode(gl.GL_PROJECTION); gl.glLoadIdentity()
        gl.glOrtho(-sx,sx,-sy,sy,-self.span*4,self.span*4)
        gl.glMatrixMode(gl.GL_MODELVIEW); gl.glLoadIdentity()
        gl.glLightfv(gl.GL_LIGHT0,gl.GL_POSITION,(-.55,.8,1.,0))
        gl.glLightfv(gl.GL_LIGHT1,gl.GL_POSITION,(.85,-.2,.35,0))
        gl.glTranslatef(float(self.pan[0]),float(self.pan[1]),0)
        gl.glRotatef(self.pitch,1,0,0); gl.glRotatef(self.yaw,0,1,0)
        gl.glTranslatef(*(-self.center))
        self.draw_wall()
        # Optional local preview lights, positioned at actual module coordinates.
        maxlights=min(8,int(gl.glGetIntegerv(gl.GL_MAX_LIGHTS)))
        pts=self.presentation[4] if self.presentation else []
        show_internal=self.led_visible or self.xray or self.exploded or '02_front' not in self.gpu
        chosen=pts[::max(1,int(np.ceil(len(pts)/max(1,maxlights-2))))][:max(0,maxlights-2)]
        for i in range(2,maxlights):
            l=gl.GL_LIGHT0+i
            if self.render_mode and self.light and show_internal and i-2<len(chosen):
                x,y,z=chosen[i-2]; gl.glEnable(l); gl.glLightfv(l,gl.GL_POSITION,(x,y,z,1))
                gl.glLightfv(l,gl.GL_DIFFUSE,tuple(min(1,v*self.power*.7) for v in self.tint)+(1,))
                gl.glLightf(l,gl.GL_CONSTANT_ATTENUATION,1.); gl.glLightf(l,gl.GL_QUADRATIC_ATTENUATION,.0015)
            else: gl.glDisable(l)
        gl.glEnableClientState(gl.GL_VERTEX_ARRAY); gl.glEnableClientState(gl.GL_NORMAL_ARRAY)
        selected={'Корпус':'01_body','Лицевая панель':'02_front','Задняя крышка':'03_back'}.get(self.selection)
        for name,item in self.gpu.items():
            preview=name.startswith('preview_led_')
            if preview and (not show_internal or self.selection!='Сборка'):continue
            if selected and name!=selected:continue
            if self.selection=='Второй слой' and not (name.startswith('layer_') or name=='05_layer_front'):continue
            if self.selection=='Монтаж / полки' and not (name=='01_body' or any(k in name for k in ('seat','spacer','second_back'))):continue
            if self.xray and self.selection=='Сборка' and (name.endswith('front') or name=='01_body'):continue
            gl.glPushMatrix()
            if self.exploded and not selected:
                gl.glTranslatef(0,0,({'body':0,'front':30,'back':-30,'seat':0}.get(name.split('_')[-1],-35)))
            front=name.endswith('front'); body=name.endswith('body'); lens=name=='preview_led_lens'
            color=(.95,.88,.72) if front else (.22,.27,.32) if body else (.52,.60,.66)
            if preview: color=(.95,.85,.55) if lens else (.18,.42,.25)
            mat=self.materials.get('face' if front else 'body' if body else 'rear','PETG')
            spec,shine={'Акрил':(.55,80),'Алюминий':(.72,100),'Алюкобонд':(.48,65),'ПВХ':(.12,12),'PETG':(.25,35),'PLA':(.12,18),'ASA':(.18,24)}.get(mat,(.2,30))
            if mat=='Алюминий' and not preview: color=(.66,.69,.73)
            gl.glColor4f(*color,1); gl.glMaterialfv(gl.GL_FRONT_AND_BACK,gl.GL_SPECULAR,(spec,spec,spec,1)); gl.glMaterialf(gl.GL_FRONT_AND_BACK,gl.GL_SHININESS,shine)
            emission=(0,0,0,1)
            if self.light:
                if front and self.lighting in ('Лицевая','Двойная','Полное свечение'): emission=(.75,.56,.28,1)
                elif front and self.lighting=='RGB': emission=(.46,.10,.72,1)
                elif body and self.lighting in ('Боковая','Полное свечение'): emission=(.15,.60,.75,1)
                elif name.endswith('back') and self.lighting in ('Контражурная','Двойная'): emission=(.04,.44,.64,1)
                elif body and self.lighting=='Контурная': emission=(.08,.36,.44,1)
            if self.light:
                if lens or (front and self.lighting in ('Лицевая','Двойная','Полное свечение','RGB')):
                    emission=tuple(min(1,v*self.power) for v in self.tint)+(1,)
                elif body and self.lighting in ('Боковая','Полное свечение','Контурная'):
                    emission=tuple(min(1,v*self.power*.8) for v in self.tint)+(1,)
                elif name.endswith('back') and self.lighting in ('Контражурная','Двойная'):
                    emission=(0,0,0,1)
            gl.glMaterialfv(gl.GL_FRONT_AND_BACK,gl.GL_EMISSION,emission)
            self.draw_studio(item,color,spec,shine,emission)
            if self.wire:
                gl.glDisable(gl.GL_LIGHTING); gl.glColor3f(.15,.75,.85)
                gl.glEnable(gl.GL_POLYGON_OFFSET_LINE); gl.glPolygonOffset(-1,-1)
                gl.glPolygonMode(gl.GL_FRONT_AND_BACK,gl.GL_LINE); self.draw_mesh(item)
                gl.glPolygonMode(gl.GL_FRONT_AND_BACK,gl.GL_FILL); gl.glDisable(gl.GL_POLYGON_OFFSET_LINE); gl.glEnable(gl.GL_LIGHTING)
            gl.glPopMatrix()
        gl.glDisableClientState(gl.GL_NORMAL_ARRAY); gl.glDisableClientState(gl.GL_VERTEX_ARRAY)
        if msaa:
            gl.glBindFramebuffer(gl.GL_READ_FRAMEBUFFER,self.fbo)
            gl.glBindFramebuffer(gl.GL_DRAW_FRAMEBUFFER,0)
            gl.glBlitFramebuffer(0,0,w,h,0,0,w,h,gl.GL_COLOR_BUFFER_BIT,gl.GL_NEAREST)
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER,0)
        gl.glFlush()
