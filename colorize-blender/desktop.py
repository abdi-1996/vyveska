"""Independent Colorize window; Blender never opens a GUI in this edition."""
import os,sys,json,tempfile,subprocess,shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import numpy as np
from PIL import Image,ImageTk
ROOT=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
SOURCE=Path(__file__).resolve().parent.parent/'colorize-letter-studio'
if SOURCE.exists():sys.path.insert(0,str(SOURCE))
from app import Studio,BASE,DEFAULTS,check_mesh,assembly,svg_geometry,export_files,smooth_data
from test_structures import smoke

HOME=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'ColorizeBlender'
ENGINE=HOME/'engine'/'blender-5.2.4-windows-x64'/'blender.exe'
CONFIG=HOME/'desktop.json'
def find_engine():
    try:
        p=Path(json.loads(CONFIG.read_text(encoding='utf-8'))['blender'])
        if p.is_file():return p
    except Exception:pass
    if ENGINE.is_file():return ENGINE
    found=shutil.which('blender')
    return Path(found) if found else None
def background_render(exe,folder,parts,req):
    np.savez(folder/'model.npz',**parts)
    (folder/'render.json').write_text(json.dumps(req,ensure_ascii=False),encoding='utf-8')
    env=os.environ.copy()
    for k in list(env):
        if k in ('PYTHONHOME','PYTHONPATH','TCL_LIBRARY','TK_LIBRARY','_MEIPASS2') or k.startswith('_PYI_'):env.pop(k,None)
    if os.name=='nt':
        import ctypes
        # Child must not load PyInstaller's DLLs; restore parent's search path afterwards.
        dll=ctypes.windll.kernel32
        dll.SetDllDirectoryW(None)
    try:
        with open(folder/'blender.log','wb') as log:
            proc=subprocess.Popen([str(exe),'--background','--factory-startup','--python-exit-code','1','--python',str(ROOT/'render_engine.py'),'--',str(folder)],stdout=log,stderr=log,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    finally:
        if os.name=='nt' and getattr(sys,'frozen',False):dll.SetDllDirectoryW(str(ROOT))
    try:code=proc.wait(timeout=900)
    except subprocess.TimeoutExpired:
        proc.kill();proc.wait();raise RuntimeError('Превышено время рендера.')
    if code or not (folder/'render-ok.txt').exists() or not (folder/'preview.png').exists():
        tail=(folder/'blender.log').read_text(encoding='utf-8',errors='replace')[-3500:]
        raise RuntimeError('Blender: '+tail)
    return folder

class Desktop(Studio):
    def __init__(self):
        self.render_job=None;self.render_pool=ThreadPoolExecutor(max_workers=1)
        self.engine=find_engine();self.last_render=None
        super().__init__()
        self.title('Colorize Studio 2.0 | Независимый интерфейс')
        # Native Colorize toolbar, not a Blender window.
        top=self.winfo_children()[0]
        for w in top.winfo_children():
            if isinstance(w,tk.Label) and 'LETTER STUDIO' in w.cget('text'):w.configure(text='  STUDIO / 2.0')
        ttk.Button(top,text='Blender Render',style='Accent.TButton',command=self.render_blender).pack(side='right',padx=5)
        ttk.Button(top,text='Движок',command=self.select_engine).pack(side='right',padx=5)
        self.bind('<Control-r>',lambda e:self.render_blender())
    def select_engine(self):
        p=filedialog.askopenfilename(title='Укажите установленный blender.exe',filetypes=[('Blender','blender.exe'),('EXE','*.exe')])
        if p:
            path=Path(p)
            if path.name.lower()!='blender.exe':messagebox.showerror('Движок','Выберите именно blender.exe');return False
            HOME.mkdir(parents=True,exist_ok=True);CONFIG.write_text(json.dumps({'blender':str(path)},ensure_ascii=False),encoding='utf-8');self.engine=path
            self.status.set('Blender подключён: '+str(path));return True
        return False
    def render_blender(self):
        if self.render_job is not None:return
        if not self.result or self.job is not None or self.snapshot()!=self.build_key:
            messagebox.showinfo('Рендер','Сначала примените текущие размеры.');return
        if not self.engine or not self.engine.is_file():
            self.engine=find_engine()
            if not self.engine and not self.select_engine():return
        def rgb(k):
            s=self.vars[k].get().lstrip('#');return [int(s[i:i+2],16)/255 for i in (0,2,4)]
        req=dict(light=self.light.get(),night=self.vars['night'].get()=='Ночь',lighting=self.vars['lighting'].get(),power=self.num('power'),smooth=self.num('smooth'),tint=rgb('tint'),halo=rgb('halo'),leds=list(self.leds),samples=24,resolution=900,gpu=True)
        from presentation import temperature_rgb
        if self.vars['light_color'].get()=='Температура':req['tint']=list(temperature_rgb(self.num('kelvin')))
        HOME.mkdir(parents=True,exist_ok=True);folder=Path(tempfile.mkdtemp(prefix='render-',dir=HOME))
        self.status.set('Blender: фоновый рендер… Можно продолжать работу.')
        self.render_job=self.render_pool.submit(background_render,self.engine,folder,self.result[0].copy(),req)
        self.after(100,self.poll_render)
    def poll_render(self):
        if not self.render_job.done():self.after(100,self.poll_render);return
        job=self.render_job;self.render_job=None
        try:
            self.last_render=job.result();self.status.set('Рендер Blender готов');self.show_render(self.last_render)
        except Exception as e:self.status.set('Ошибка рендера Blender');messagebox.showerror('Blender Render',str(e))
    def show_render(self,folder):
        w=tk.Toplevel(self);w.title('Colorize | Рендер Blender');w.geometry('900x850')
        bar=ttk.Frame(w);bar.pack(fill='x',padx=8,pady=8)
        def save(name,ext):
            p=filedialog.asksaveasfilename(defaultextension=ext,filetypes=[(ext, '*'+ext)])
            if p:shutil.copy2(folder/name,p)
        ttk.Button(bar,text='Сохранить PNG',command=lambda:save('preview.png','.png')).pack(side='left',padx=5)
        ttk.Button(bar,text='Сохранить сцену .blend',command=lambda:save('assembly.blend','.blend')).pack(side='left',padx=5)
        img=Image.open(folder/'preview.png');img.thumbnail((840,745));photo=ImageTk.PhotoImage(img)
        label=tk.Label(w,image=photo,bg='#151b22');label.image=photo;label.pack(fill='both',expand=True)
    def close(self):
        if self.render_job is not None and not self.render_job.done():
            messagebox.showinfo('Рендер','Закройте программу после завершения текущего рендера.');return
        self.render_pool.shutdown(wait=False,cancel_futures=True)
        super().close()

def self_test(folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    smoke()
    result=assembly(svg_geometry(str(BASE/'A_Wave.svg')),mode='Прямой')
    for a in result[0].values():
        check_mesh(a);data=smooth_data(a,65);assert np.isfinite(data).all()
    export_files(folder,result,[],None,DEFAULTS,'Прямой',strict=True)
    np.savez(folder/'model.npz',**result[0])
    (folder/'render.json').write_text(json.dumps(dict(samples=4,resolution=256,gpu=False,light=True,lighting='Лицевая')),encoding='utf-8')
    assert (folder/'assembly.glb').read_bytes()[:4]==b'glTF'
    (folder/'desktop-ok.txt').write_text('OK: production geometry and export',encoding='utf-8')
if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--self-test':self_test(sys.argv[2])
    else:Desktop().mainloop()
