"""Single-window Qt Widgets client. All writes go to the system service."""
import sys
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from .client import BusClient
from .core import Request
from .linux import LinuxHost
from .wifi_qr import matrix
from .theme import apply_medianoche

class Job(C.QThread):
    result=C.Signal(object,object)
    def __init__(self, fn, parent): super().__init__(parent); self.fn=fn
    def run(self):
        try: self.result.emit(self.fn(),None)
        except Exception as exc: self.result.emit(None,str(exc))

class Window(W.QMainWindow):
    def __init__(self, host=None, client=None):
        super().__init__()
        self.host,self.client=host or LinuxHost(),client or BusClient()
        self.current={}; self.job=None; self.status_job=None; self.generation=0
        self.active_key=''; self.active_ssid=''
        self.tray=None; self.exiting=False
        self.setWindowTitle('TCV Direct'); self.resize(680,540)
        wrapper=W.QWidget(); self.setCentralWidget(wrapper)
        layout=W.QVBoxLayout(wrapper); layout.setContentsMargins(24,20,24,18); layout.setSpacing(14)
        heading=W.QLabel('TCV Direct'); font=heading.font(); font.setPointSize(font.pointSize()+9); font.setBold(True); heading.setFont(font)
        layout.addWidget(heading)
        subtitle=W.QLabel('Conecta tu tablet directamente a este PC, sin compartir Internet.'); subtitle.setObjectName('subtitle'); layout.addWidget(subtitle)
        self.network=W.QGroupBox('Conexión'); form=W.QFormLayout(self.network)
        self.interface=W.QComboBox(); self.ssid=W.QLineEdit('TCV-Direct'); self.password=W.QLineEdit(); self.password.setEchoMode(W.QLineEdit.EchoMode.Password)
        self.band=W.QComboBox(); self.width=W.QComboBox(); self.channel=W.QComboBox(); self.channel.setEditable(True)
        self.port=W.QComboBox(); self.port.setEditable(True); self.dhcp=W.QCheckBox('Asignar IP automáticamente'); self.dhcp.setChecked(True)
        password_row=W.QWidget(); password_layout=W.QHBoxLayout(password_row); password_layout.setContentsMargins(0,0,0,0)
        self.reveal=W.QPushButton('Mostrar'); self.reveal.setCheckable(True); self.reveal.setAccessibleName('Mostrar contraseña Wi-Fi')
        self.reveal.toggled.connect(self.set_password_visibility)
        password_layout.addWidget(self.password,1); password_layout.addWidget(self.reveal)
        self.settings=(self.interface,self.ssid,self.band,self.width,self.channel,self.port,self.dhcp)
        for label, widget in [('Adaptador',self.interface),('Nombre Wi‑Fi',self.ssid),('Contraseña',password_row),('Banda (GHz)',self.band),('Ancho (MHz)',self.width),('Canal',self.channel),('Sunshine / Apollo',self.port),('',self.dhcp)]: form.addRow(label,widget)
        body=W.QHBoxLayout(); body.addWidget(self.network,3)
        self.join=W.QGroupBox('Conecta la tablet'); join=W.QVBoxLayout(self.join)
        self.join_hint=W.QLabel('Activa el enlace para mostrar el QR y la dirección de Artemis.'); self.join_hint.setWordWrap(True); join.addWidget(self.join_hint)
        self.endpoint=W.QLabel(); self.endpoint.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse); join.addWidget(self.endpoint)
        self.qr=W.QPushButton('Mostrar QR'); join.addWidget(self.qr)
        self.qr_image=W.QLabel(); self.qr_image.setAlignment(C.Qt.AlignmentFlag.AlignCenter); self.qr_image.hide(); join.addWidget(self.qr_image)
        self.qr_warning=W.QLabel('El QR contiene la contraseña. Muéstralo solo a quien quieras conectar.'); self.qr_warning.setWordWrap(True); self.qr_warning.hide(); join.addWidget(self.qr_warning); join.addStretch()
        body.addWidget(self.join,2); layout.addLayout(body)
        tools=W.QHBoxLayout(); self.scan=W.QPushButton('Buscar canales'); self.action=W.QPushButton('Activar'); self.action.setDefault(True); self.action.setObjectName('primary')
        tools.addWidget(self.scan); tools.addStretch(); tools.addWidget(self.action); layout.addLayout(tools)
        self.summary=W.QLabel('Buscando adaptadores…'); self.summary.setObjectName('scanSummary'); self.summary.setWordWrap(True); self.summary.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse); layout.addWidget(self.summary)
        self.details=W.QPlainTextEdit(); self.details.setReadOnly(True); self.details.setMaximumHeight(92); self.details.hide(); layout.addWidget(self.details)
        self.more=W.QCheckBox('Detalles del escaneo'); self.more.toggled.connect(self.details.setVisible); layout.addWidget(self.more); layout.addStretch()
        self.statusBar().showMessage('Consultando estado…')
        self.scan.clicked.connect(lambda: self.inventory(True)); self.action.clicked.connect(self.toggle); self.qr.clicked.connect(self.show_qr)
        self.interface.currentIndexChanged.connect(lambda _: self.capabilities()); self.band.currentIndexChanged.connect(lambda _: self.widths()); self.width.currentIndexChanged.connect(lambda _: self.channels())
        self.setup_tray()
        self.timer=C.QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(3500)
        self.update_buttons(); C.QTimer.singleShot(0,self.inventory)

    def run(self, fn, callback):
        if self.job: return
        self.generation+=1
        job=Job(fn,self); self.job=job; self.update_buttons()
        job.result.connect(lambda result,error: self.finished(callback,result,error))
        job.finished.connect(job.deleteLater); job.start()

    def finished(self,callback,result,error):
        self.job=None
        if error:
            self.statusBar().showMessage(error)
            self.summary.setText(error)
        else: callback(result)
        self.update_buttons()

    def update_buttons(self):
        active=bool(self.current.get('active'))
        for field in self.settings: field.setEnabled(not self.job and not active)
        self.password.setReadOnly(bool(self.job) or active)
        self.reveal.setEnabled(not self.job and (not active or bool(self.active_key)))
        self.scan.setEnabled(not self.job and not active)
        self.action.setText('Detener' if active or 'ssid' in self.current else 'Activar')
        self.action.setEnabled(not self.job); self.qr.setEnabled(not self.job and active and bool(self.active_key))
        if self.tray:
            self.tray_stop.setEnabled(not self.job and (active or 'ssid' in self.current))
            self.tray_exit.setEnabled(not self.job)
            self.tray.setToolTip('TCV Direct · '+('enlace activo' if active else 'enlace desactivado'))

    def poll(self):
        if self.job or self.status_job:
            return
        generation=self.generation
        job=Job(self.client.status,self); self.status_job=job
        job.result.connect(lambda result,error: self.status_received(generation,result,error))
        job.finished.connect(job.deleteLater); job.start()

    def status_received(self,generation,result,error):
        self.status_job=None
        # Ignore results superseded by a user action, including Start and Stop.
        if generation != self.generation or self.job:
            return
        if error:
            self.statusBar().showMessage(error)
        elif result == self.current and self.statusBar().currentMessage() in (
                'Enlace desactivado', 'Red lista · esperando tablet', 'Tablet conectada al Wi‑Fi',
                'Enlace incompleto · revisa DHCP y reglas', 'Sesión incompleta · pulsa Detener'):
            return
        else:
            self.display_status(result)
            self.update_buttons()

    def display_status(self,s):
        self.current=s
        if not s.get('active'):
            if self.active_key:
                self.reveal.setChecked(False); self.password.clear()
            self.active_key=''; self.active_ssid=''
            self.endpoint.clear(); self.join_hint.setText('Activa el enlace para mostrar el QR y la dirección de Artemis.')
            self.hide_qr()
            self.statusBar().showMessage('Enlace desactivado' if 'ssid' not in s else 'Sesión incompleta · pulsa Detener')
            return
        if self.active_ssid!=s.get('ssid'):
            if self.active_key:
                self.reveal.setChecked(False); self.password.clear()
            self.active_key=''; self.hide_qr()
        ready=s.get('rules_present')==s.get('rules_expected') and (not s.get('dhcp') or s.get('dhcp_running'))
        state=('Tablet conectada al Wi‑Fi' if s.get('stations') else 'Red lista · esperando tablet') if ready else 'Enlace incompleto · revisa DHCP y reglas'
        self.statusBar().showMessage(state)
        self.endpoint.setText(f"Artemis: {s.get('artemis','')}")
        self.join_hint.setText(('Escanea el QR Wi‑Fi. La IP se asigna automáticamente.' if s.get('dhcp') else
                                f"IP estática de la tablet: {s.get('client_ip','')}.") if self.active_key else
                               'Enlace activo. El QR solo está disponible en la ventana que lo activó.')
        self.summary.setText(f"{s.get('ssid','')} · canal {s.get('channel')} · {s.get('width_mhz')} MHz")

    def inventory(self, scan=False):
        old=self.interface.currentData(); band=self.band.currentText(); width=self.width.currentText(); port=self.port.currentText()
        def fetch():
            devices=self.host.adapters(); listeners=self.host.streaming_hosts()
            iface=old if any(row[0]==old and row[2] for row in devices) else next((row[0] for row in devices if row[2] and row[3]),None)
            radio=self.host.radio_options(iface) if iface else ({},0,0)
            rows=None
            if scan and iface:
                opts=radio[0]; b=band if band in opts and opts[band] else next((k for k in ('5','2.4') if opts.get(k)),'')
                if b:
                    w=int(width) if width.isdecimal() and int(width) in opts[b] else opts[b][-1]
                    rows=self.host.survey(iface,b,w)[1]
            return devices,listeners,iface,radio,rows
        def loaded(data):
            devices,listeners,iface,radio,rows=data
            self.interface.blockSignals(True); self.interface.clear()
            for dev,product,ap,idle in devices:
                self.interface.addItem(f'{product} ({dev}) · '+('Libre' if ap and idle else 'En uso' if ap else 'Sin AP'),dev)
            self.interface.setCurrentIndex(self.interface.findData(iface)); self.interface.blockSignals(False)
            selected_port=self.port.currentData() if self.port.currentData() else (int(port) if port.isdecimal() else None)
            self.port.clear()
            for item in listeners: self.port.addItem(f'{item.program.title()} · {item.port}',item.port)
            i=self.port.findData(selected_port)
            if i>=0: self.port.setCurrentIndex(i)
            elif port.isdecimal(): self.port.setEditText(port)
            elif len(listeners)!=1: self.port.setCurrentIndex(-1)
            self.set_radio(radio)
            if rows is not None: self.show_scan(rows)
            if not scan: self.poll()
        self.run(fetch,loaded)

    def capabilities(self):
        dev=self.interface.currentData()
        if dev: self.run(lambda:self.host.radio_options(dev),self.set_radio)

    def set_radio(self, radio):
        self.options,six,usable=radio; old=self.band.currentText(); self.band.blockSignals(True); self.band.clear()
        self.band.addItems([b for b in ('5','2.4') if self.options.get(b)]); self.band.setCurrentText(old); self.band.blockSignals(False)
        self.widths(); self.summary.setText(f'Elige un canal o pulsa Buscar canales. 6 GHz: {six} frecuencias reportadas; aún no activable.')

    def widths(self):
        old=self.width.currentText(); opts=getattr(self,'options',{}).get(self.band.currentText(),()); self.width.blockSignals(True); self.width.clear()
        self.width.addItems([str(w) for w in reversed(opts)]); self.width.setCurrentText(old); self.width.blockSignals(False); self.channels()

    def channels(self):
        old=self.channel.currentText(); self.channel.clear(); self.channel.setEditText(old)

    def show_scan(self,rows):
        old=self.channel.currentText(); self.channel.clear(); self.channel.addItems(list(dict.fromkeys(str(n) for row in rows for n in row.primaries))); self.channel.setEditText(old)
        reason=f'Recomendado: canal {rows[0].channel} · menor solapamiento estimado. No mide ocupación.' if rows and any(r.visible for r in rows) else 'Sin recomendación por señales; elige un canal disponible.'
        self.summary.setText(reason); self.details.setPlainText('\n'.join(f'Bloque {", ".join(map(str,r.block))} · primarios {", ".join(map(str,r.primaries))} · índice {r.score:.3f}' for r in rows))

    def toggle(self):
        if self.current.get('active') or 'ssid' in self.current:
            self.statusBar().showMessage('Deteniendo…'); self.run(self.client.stop,self.stopped); return
        try:
            text=self.port.currentText(); idx=self.port.findText(text); port=self.port.itemData(idx) if idx>=0 else int(text)
            req=Request(self.interface.currentData() or '',self.ssid.text(),self.band.currentText(),int(self.channel.currentText()),int(self.width.currentText()),port,self.dhcp.isChecked()); req.validate()
        except (ValueError,TypeError) as exc: self.summary.setText(f'Revisa adaptador, canal y puerto: {exc}'); return
        secret=self.password.text()
        self.reveal.setChecked(False)
        def started(s): self.active_key=secret; self.active_ssid=s.get('ssid'); self.display_status(s)
        self.statusBar().showMessage('Activando…'); self.run(lambda:self.client.start(req,secret),started)

    def stopped(self,s): self.display_status(s); self.summary.setText('El enlace se detuvo. Puedes volver a activarlo.')

    def set_password_visibility(self, visible):
        self.password.setEchoMode(W.QLineEdit.EchoMode.Normal if visible else W.QLineEdit.EchoMode.Password)
        self.reveal.setText('Ocultar' if visible else 'Mostrar')
        self.reveal.setAccessibleName(('Ocultar' if visible else 'Mostrar')+' contraseña Wi-Fi')

    def hide_qr(self):
        self.qr_image.clear(); self.qr_image.hide(); self.qr_warning.hide(); self.qr.setText('Mostrar QR')

    def show_qr(self):
        if self.qr_image.isVisible():
            self.hide_qr(); return
        try: rows=matrix(self.current['ssid'],self.active_key)
        except (ValueError,RuntimeError,KeyError) as exc: self.summary.setText(str(exc)); return
        scale=max(4,220//len(rows)); image=G.QImage(scale*len(rows),scale*len(rows),G.QImage.Format.Format_RGB32); image.fill(C.Qt.GlobalColor.white)
        painter=G.QPainter(image)
        for y,row in enumerate(rows):
            for x,cell in enumerate(row):
                if cell: painter.fillRect(x*scale,y*scale,scale,scale,C.Qt.GlobalColor.black)
        painter.end(); self.qr_image.setPixmap(G.QPixmap.fromImage(image)); self.qr_image.show()
        self.qr_warning.show(); self.qr.setText('Ocultar QR')

    def tray_available(self):
        return W.QSystemTrayIcon.isSystemTrayAvailable()

    def setup_tray(self):
        if not self.tray_available():
            return
        icon=G.QIcon.fromTheme('org.tcv.Direct1',G.QIcon('/usr/share/icons/hicolor/scalable/apps/org.tcv.Direct1.svg'))
        if icon.isNull():
            icon=self.style().standardIcon(W.QStyle.StandardPixmap.SP_ComputerIcon)
        self.setWindowIcon(icon)
        self.tray=W.QSystemTrayIcon(icon,self)
        menu=W.QMenu(self)
        self.tray_open=menu.addAction('Abrir TCV Direct',self.open_window)
        self.tray_stop=menu.addAction('Detener enlace',self.toggle)
        menu.addSeparator()
        self.tray_exit=menu.addAction('Salir de TCV Direct',self.exit_from_tray)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()

    def tray_activated(self,reason):
        if reason in (W.QSystemTrayIcon.ActivationReason.Trigger,W.QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_window()

    def open_window(self):
        self.showNormal(); self.raise_(); self.activateWindow()

    def hide_to_tray(self):
        self.reveal.setChecked(False); self.hide_qr(); self.hide()

    def changeEvent(self,event):
        super().changeEvent(event)
        if (event.type()==C.QEvent.Type.WindowStateChange and self.isMinimized()
                and self.tray and self.tray_available()):
            C.QTimer.singleShot(0,self.hide_if_minimized)

    def hide_if_minimized(self):
        if self.isMinimized() and self.tray and self.tray_available():
            self.hide_to_tray()

    def exit_from_tray(self):
        if self.job:
            return
        if self.current.get('active') or 'ssid' in self.current:
            self.open_window()
            if W.QMessageBox.question(self,'Salir de TCV Direct','¿Detener el enlace y salir?') != W.QMessageBox.StandardButton.Yes:
                return
            def stopped_and_exit(result):
                self.stopped(result); self.complete_exit()
            self.run(self.client.stop,stopped_and_exit)
        else:
            self.complete_exit()

    def complete_exit(self):
        self.exiting=True; self.timer.stop()
        if self.tray: self.tray.hide()
        self.hide_to_tray(); self.password.clear(); self.active_key=''
        self.finish_when_idle()

    def finish_when_idle(self):
        if any(job.isRunning() for job in self.findChildren(Job)):
            C.QTimer.singleShot(25,self.finish_when_idle); return
        self.close()
        W.QApplication.instance().quit()

    def closeEvent(self,event):
        if not self.exiting and self.tray and self.tray_available():
            event.ignore(); self.hide_to_tray(); return
        if any(job.isRunning() for job in self.findChildren(Job)):
            event.ignore(); return
        if self.current.get('active') and W.QMessageBox.question(self,'Enlace activo','Cerrar no detiene el hotspot. ¿Cerrar de todos modos?') != W.QMessageBox.StandardButton.Yes:
            event.ignore(); return
        event.accept()

def main():
    import os
    if os.geteuid()==0: raise SystemExit('La ventana debe abrirse como usuario normal.')
    app=W.QApplication(sys.argv); apply_medianoche(app); window=Window(); window.show(); return app.exec()

if __name__=='__main__': raise SystemExit(main())
