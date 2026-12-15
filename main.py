import sys, os, subprocess, shutil, platform, socket, ctypes, csv
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import QThread, Signal, QUrl
from PySide6.QtWidgets import QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QPlainTextEdit,QProgressBar,QMessageBox,QFileDialog,QInputDialog
from PySide6.QtGui import QDesktopServices
ROOT=Path(os.environ.get('ProgramData',str(Path.home())))/'GPIT-Studio'
BASE=Path(getattr(sys,'_MEIPASS',Path(__file__).parent))
AGENTS={'Horus':['horus'],'Absolute RPCNET':['rpcnet','absolute'],'ActivTrack':['activtrack','svctcom'],'HP Proactive Insight':['hpvsc','proactive']}
class Worker(QThread):
    output=Signal(str); progress=Signal(int); finished_job=Signal(bool)
    def __init__(self,tasks): super().__init__(); self.tasks=tasks
    def log(self,s): self.output.emit(str(s))
    def cmd(self,args,stdin=None):
        self.log('> '+' '.join(args))
        p=subprocess.run(args,input=stdin,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=1800)
        self.log(p.stdout); self.log(f'Código de salida: {p.returncode}'); return p.returncode,p.stdout
    def ps(self,s): return self.cmd(['powershell.exe','-NoProfile','-NonInteractive','-Command',s])
    def run(self):
        ok=True
        for i,task in enumerate(self.tasks):
            self.log('\n━━ '+task+' ━━')
            try: ok=bool(getattr(self,task)()) and ok
            except Exception as e: self.log('ERROR: '+str(e)); ok=False
            self.progress.emit(round(100*(i+1)/len(self.tasks)))
        self.finished_job.emit(ok)
    def diagnostico(self):
        d=shutil.disk_usage(os.environ.get('SystemDrive','C:')+'\\')
        self.log(f'Equipo: {socket.gethostname()}\nWindows: {platform.platform()}\nDisco libre: {d.free/2**30:.1f} GB / {d.total/2**30:.1f} GB\nWinget: {shutil.which("winget") or "No detectado"}')
        return self.ps('Get-CimInstance Win32_ComputerSystem | Select Manufacturer,Model,TotalPhysicalMemory | Format-List; Get-CimInstance Win32_BIOS | Select SerialNumber,SMBIOSBIOSVersion | Format-List')[0]==0
    def agentes(self):
        a,p=self.cmd(['tasklist','/fo','csv']); b,s=self.cmd(['sc.exe','query','state=','all'])
        if a or b:return False
        for name,patterns in AGENTS.items():
            proc=any(x in p.lower() for x in patterns); svc=any(x in s.lower() for x in patterns)
            self.log(f'{name}: '+('Proceso detectado' if proc else 'Servicio detectado; revisar estado' if svc else 'No detectado; requiere revisión'))
        return True
    def gpo(self): return self.cmd(['gpupdate','/force'],'N\n')[0]==0
    def verificar_gpo(self):
        a,p=self.cmd(['gpresult','/r','/scope','computer']); b,q=self.cmd(['gpresult','/r','/scope','user'])
        for name in ['GPO_CP_Cert_Autoenrollment','GPO_CP_802.1x_Adapter_Prueba']:
            self.log(name+': '+('Coincidencia en reporte' if name.lower() in (p+q).lower() else 'No encontrada'))
        return a==b==0
    def actualizaciones(self): return self.cmd(['winget','upgrade','--accept-source-agreements','--disable-interactivity'])[0]==0
    def actualizar(self): return self.cmd(['winget','upgrade','--all','--silent','--accept-package-agreements','--accept-source-agreements','--disable-interactivity'])[0]==0
    def aplicaciones(self):
        results=[self.cmd(['winget','install','--id',x,'--exact','--source','winget','--silent','--accept-package-agreements','--accept-source-agreements','--disable-interactivity'])[0] for x in ['Microsoft.Teams','Zoom.Zoom']]
        return all(x==0 for x in results)
    def auditoria(self):
        import winreg
        allowed=[x.strip().casefold() for x in (ROOT/'programas_permitidos.txt').read_text(encoding='utf-8').splitlines() if x.strip() and not x.lstrip().startswith('#')]
        apps=set()
        for hive in [winreg.HKEY_LOCAL_MACHINE,winreg.HKEY_CURRENT_USER]:
            for view in [winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY]:
                try:
                    with winreg.OpenKey(hive,r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',0,winreg.KEY_READ|view) as key:
                        for i in range(winreg.QueryInfoKey(key)[0]):
                            try:
                                with winreg.OpenKey(key,winreg.EnumKey(key,i)) as sub: apps.add(str(winreg.QueryValueEx(sub,'DisplayName')[0]))
                            except OSError: continue
                except OSError: continue
        if not apps: raise RuntimeError('No se pudo obtener inventario')
        path=ROOT/('auditoria_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.csv'); count=0
        with path.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f); w.writerow(['Programa','Estado'])
            for name in sorted(apps,key=str.casefold):
                match=any(x in name.casefold() for x in allowed); count+=not match; state='Coincidencia' if match else 'Revisar'; w.writerow([name,state]); self.log(f'{state}: {name}')
        self.log(f'Total: {len(apps)} | Revisar: {count}\nCSV: {path}'); return True
class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('GPIT Maintenance Studio'); self.resize(1120,760); self.worker=None; self.buttons=[]
        ROOT.mkdir(parents=True,exist_ok=True); self.logpath=ROOT/('sesion_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.log'); dest=ROOT/'programas_permitidos.txt'
        if not dest.exists(): shutil.copyfile(BASE/'programas_permitidos.txt',dest)
        root=QWidget(); self.setCentralWidget(root); layout=QHBoxLayout(root); nav=QVBoxLayout(); layout.addLayout(nav,1); main=QVBoxLayout(); layout.addLayout(main,3)
        title=QLabel('GPIT\nMAINTENANCE STUDIO'); title.setObjectName('brand'); nav.addWidget(title)
        for label,task in [('Diagnóstico del equipo','diagnostico'),('Agentes corporativos','agentes'),('Consultar actualizaciones','actualizaciones'),('Actualizar aplicaciones','actualizar'),('Instalar Teams y Zoom','aplicaciones'),('Actualizar GPO','gpo'),('Verificar GPO','verificar_gpo'),('Auditoría de software','auditoria')]: self.button(nav,label,lambda checked=False,t=task:self.start([t]))
        self.button(nav,'HP Image Assistant ↗',lambda:QDesktopServices.openUrl(QUrl('https://ftp.ext.hp.com/pub/caps-softpaq/cmit/HPIA.html'))); self.button(nav,'Editar lista permitida',self.edit); self.button(nav,'Abrir carpeta de informes',lambda:os.startfile(str(ROOT))); nav.addStretch()
        h=QLabel('Centro de operaciones'); h.setObjectName('heading'); main.addWidget(h); self.admin=bool(ctypes.windll.shell32.IsUserAnAdmin())
        main.addWidget(QLabel(f'{socket.gethostname()}  •  '+('Administrador' if self.admin else 'Usuario estándar'))); self.status=QLabel('Listo para iniciar'); main.addWidget(self.status)
        self.button(main,'Ejecutar diagnóstico integral',lambda:self.start(['diagnostico','agentes','actualizaciones','verificar_gpo','auditoria'])); self.button(main,'Mantenimiento completo (con cambios)',lambda:self.start(['diagnostico','agentes','actualizar','gpo','verificar_gpo','auditoria'])); self.progress=QProgressBar(); main.addWidget(self.progress); self.console=QPlainTextEdit(); self.console.setReadOnly(True); main.addWidget(self.console,1); self.button(main,'Exportar registro de sesión',self.export)
    def button(self,layout,label,fn):
        b=QPushButton(label); b.clicked.connect(fn); layout.addWidget(b); self.buttons.append(b)
    def log(self,s):
        self.console.appendPlainText(s)
        with self.logpath.open('a',encoding='utf-8') as f:f.write(f'[{datetime.now():%H:%M:%S}] {s}\n')
    def start(self,tasks):
        if any(t in tasks for t in ['actualizar','aplicaciones','gpo']):
            if not self.admin: QMessageBox.warning(self,'Permisos','Abre la aplicación como administrador.'); return
            if QMessageBox.question(self,'Confirmar','Se modificarán aplicaciones o políticas. ¿Continuar en este equipo autorizado?')!=QMessageBox.StandardButton.Yes:return
        for b in self.buttons:b.setEnabled(False)
        self.progress.setValue(0); self.status.setText('En ejecución…'); self.worker=Worker(tasks); self.worker.output.connect(self.log); self.worker.progress.connect(self.progress.setValue); self.worker.finished_job.connect(self.done); self.worker.start()
    def done(self,ok):
        self.status.setText('Tareas finalizadas; revisa hallazgos' if ok else 'Finalizado con errores; revisa el registro'); self.log(self.status.text())
        for b in self.buttons:b.setEnabled(True)
    def edit(self):
        p=ROOT/'programas_permitidos.txt'; value,ok=QInputDialog.getMultiLineText(self,'Lista permitida','Un patrón literal por línea. Las coincidencias requieren revisión.',p.read_text(encoding='utf-8'))
        if ok:p.write_text(value,encoding='utf-8')
    def export(self):
        p,_=QFileDialog.getSaveFileName(self,'Exportar','mantenimiento.log','Registro (*.log)')
        if p:Path(p).write_text(self.console.toPlainText(),encoding='utf-8')
    def closeEvent(self,e):
        if self.worker and self.worker.isRunning(): QMessageBox.information(self,'En ejecución','Espera a que termine la tarea.'); e.ignore()
        else:e.accept()
if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyle('Fusion'); app.setStyleSheet('''QWidget{background:#101827;color:#e2e8f0;font-family:Segoe UI;font-size:14px} QLabel#brand{font-size:21px;font-weight:bold;color:#60a5fa;padding:15px} QLabel#heading{font-size:30px;font-weight:bold;padding:12px} QPushButton{background:#203149;border:1px solid #33465e;border-radius:8px;padding:11px;text-align:left} QPushButton:hover{background:#29496d} QPushButton:disabled{color:#64748b} QPlainTextEdit{background:#0b1220;border:1px solid #334155;border-radius:9px;padding:12px;font-family:Consolas} QProgressBar{border:1px solid #334155;border-radius:6px;text-align:center} QProgressBar::chunk{background:#2563eb;border-radius:5px}'''); w=Window(); w.show(); sys.exit(app.exec())
