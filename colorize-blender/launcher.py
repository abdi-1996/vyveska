"""Colorize Studio launcher. Downloads official portable Blender on consent."""
import os,sys,subprocess,threading,zipfile,hashlib,urllib.request,shutil,tempfile
from pathlib import Path
ROOT=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent
ASSETS=Path(getattr(sys,'_MEIPASS',ROOT))
VERSION='5.2.4'
FILE='blender-'+VERSION+'-windows-x64.zip'
BASE='https://download.blender.org/release/Blender5.2/'
HOME=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'ColorizeBlender'
ENGINE=HOME/'engine'/FILE[:-4]/'blender.exe'
def main():
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog
    root=tk.Tk();root.title('Colorize Studio | Blender Engine');root.geometry('560x245');root.resizable(False,False)
    root.configure(bg='#141a23')
    style=ttk.Style(root);style.theme_use('clam')
    tk.Label(root,text='COLORIZE STUDIO',font=('Segoe UI',22,'bold'),fg='#41c6d4',bg='#141a23').pack(pady=(20,6))
    status=tk.StringVar(value='Проверка движка Blender…')
    tk.Label(root,textvariable=status,wraplength=510,fg='#e5eaf0',bg='#141a23',font=('Segoe UI',10)).pack(pady=8)
    bar=ttk.Progressbar(root,maximum=100,length=480);bar.pack(pady=8)
    buttons=ttk.Frame(root);buttons.pack(pady=8)
    busy=False
    def launch(exe):
        HOME.mkdir(parents=True,exist_ok=True)
        env=os.environ.copy();env['COLORIZE_EXE']=str(Path(sys.executable).resolve());env['COLORIZE_HOME']=str(HOME)
        env['BLENDER_USER_CONFIG']=str(HOME/'config')
        env['BLENDER_USER_SCRIPTS']=str(HOME/'scripts')
        # Do not pass PyInstaller's private runtime into Blender.
        for k in list(env):
            if k in ('PYTHONHOME','PYTHONPATH','TCL_LIBRARY','TK_LIBRARY','_MEIPASS2') or k.startswith('_PYI_'):env.pop(k,None)
        env['PYINSTALLER_RESET_ENVIRONMENT']='1'
        import ctypes
        if os.name=='nt':ctypes.windll.kernel32.SetDllDirectoryW(None)
        with open(HOME/'blender.log','ab') as log:
            subprocess.Popen([str(exe),'--factory-startup','--python',str(ASSETS/'studio.py')],env=env,cwd=str(HOME),stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        root.destroy()
    def report(msg,pct=0):
        root.after(0,lambda:(status.set(msg),bar.configure(value=pct)))
    def download():
        nonlocal busy
        if busy:return
        if not messagebox.askyesno('Установка движка','Скачать официальный portable Blender 5.2.4 (около 406 МБ)? Потребуется интернет и несколько ГБ свободного места.'):return
        busy=True
        def task():
            try:
                HOME.mkdir(parents=True,exist_ok=True)
                target=HOME/'engine';target.mkdir(exist_ok=True)
                archive=HOME/(FILE+'.part')
                with urllib.request.urlopen(BASE+'blender-'+VERSION+'.sha256',timeout=30) as response:
                    checks=response.read().decode('utf-8')
                expected=next((line.split()[0] for line in checks.splitlines() if line.split() and line.split()[-1].lstrip('*')==FILE),None)
                if not expected or len(expected)!=64:raise RuntimeError('Не удалось получить официальную контрольную сумму.')
                sha=hashlib.sha256()
                with urllib.request.urlopen(BASE+FILE,timeout=60) as response,archive.open('wb') as out:
                    total=int(response.headers.get('Content-Length','0'));done=0
                    while True:
                        chunk=response.read(1024*1024)
                        if not chunk:break
                        out.write(chunk);sha.update(chunk);done+=len(chunk)
                        report(f'Загрузка Blender: {done/1e6:.0f} МБ',done*90/max(total,done))
                if sha.hexdigest().lower()!=expected.lower():raise RuntimeError('Контрольная сумма архива не совпадает.')
                report('Распаковка движка…',92)
                with tempfile.TemporaryDirectory(dir=target) as tmp:
                    with zipfile.ZipFile(archive) as z:
                        base=Path(tmp).resolve()
                        for member in z.infolist():
                            if not (base/member.filename).resolve().is_relative_to(base):raise RuntimeError('Небезопасный архив.')
                        z.extractall(base)
                    found=list(Path(tmp).rglob('blender.exe'))
                    if not found:raise RuntimeError('blender.exe не найден в архиве.')
                    dest=ENGINE.parent
                    if dest.exists():shutil.rmtree(dest)
                    shutil.move(str(found[0].parent),str(dest))
                archive.unlink(missing_ok=True)
                root.after(0,lambda:launch(ENGINE))
            except Exception as e:
                msg=str(e);root.after(0,lambda:(status.set('Ошибка установки: '+msg),messagebox.showerror('Colorize',msg)))
                nonlocal_busy_reset()
        def nonlocal_busy_reset():
            nonlocal busy
            busy=False
        threading.Thread(target=task,daemon=True).start()
    def choose():
        if busy:return
        exe=filedialog.askopenfilename(title='Укажите Blender 4.5 или 5.2',filetypes=[('Blender','blender.exe'),('EXE','*.exe')])
        if exe:
            try:launch(Path(exe))
            except Exception as e:messagebox.showerror('Colorize',str(e))
    ttk.Button(buttons,text='Установить движок',command=download).pack(side='left',padx=6)
    ttk.Button(buttons,text='Выбрать blender.exe',command=choose).pack(side='left',padx=6)
    if ENGINE.exists():root.after(100,lambda:launch(ENGINE))
    else:status.set('Движок не установлен. Установите portable Blender или выберите готовый blender.exe.')
    root.mainloop()
if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--worker':
        from worker import run
        sys.exit(run(sys.argv[2],sys.argv[3]))
    elif len(sys.argv)==3 and sys.argv[1]=='--self-test':
        from worker import self_test
        self_test(sys.argv[2])
    else:main()
