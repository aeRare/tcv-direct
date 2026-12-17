"""Single-window Qt Widgets client. All writes go to the system service."""
import sys
from textwrap import fill
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from .client import BusClient
from .core import Request
from .linux import LinuxHost
from .wifi_qr import matrix
from .theme import apply_medianoche
from . import profiles
from .services import parse_custom_text
from .radio import parse_phy, recommend

class HelpHint(W.QLabel):
    def __init__(self,text,hint):
        super().__init__('ⓘ'); self.hint=hint
        self.setAccessibleName('Ayuda: '+text); self.setAccessibleDescription(hint)
        self.setFocusPolicy(C.Qt.FocusPolicy.TabFocus)
        self.setStyleSheet('color: #b3c8ff; padding: 0 3px')

    def reveal(self):
        W.QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()),fill(self.hint,54),self,self.rect(),12000)

    def enterEvent(self,event):
        super().enterEvent(event); self.reveal()

    def leaveEvent(self,event):
        W.QToolTip.hideText(); super().leaveEvent(event)

    def focusInEvent(self,event):
        super().focusInEvent(event); self.reveal()

    def focusOutEvent(self,event):
        W.QToolTip.hideText(); super().focusOutEvent(event)

class Job(C.QThread):
    result=C.Signal(object,object)
    def __init__(self, fn, parent): super().__init__(parent); self.fn=fn
    def run(self):
        try: self.result.emit(self.fn(),None)
        except Exception as exc: self.result.emit(None,str(exc))

class Window(W.QMainWindow):
    initial_height=540
    details_height=96

    def __init__(self, host=None, client=None):
        super().__init__()
        self.host,self.client=host or LinuxHost(),client or BusClient()
        self.current={}; self.job=None; self.status_job=None; self.generation=0
        self.active_key=''; self.active_ssid=''
        self.tray=None; self.exiting=False
        self.saved_profiles={}
        self.custom=()
        self.setWindowTitle('TCV Direct'); self.resize(645,self.initial_height)
        wrapper=W.QWidget(); self.setCentralWidget(wrapper)
        layout=W.QVBoxLayout(wrapper); layout.setContentsMargins(10,8,10,6); layout.setSpacing(5)
        profile_row=W.QHBoxLayout(); self.profile=W.QComboBox()
        profile_row.addWidget(self.help_label('Perfil', self.profile, 'Usa un perfil si repites la misma configuración. Usa Configuración manual para ajustar los valores sin cargar un perfil. Elegirlo no inicia el enlace y no recupera la contraseña.'))
        profile_row.addWidget(self.profile,1)
        self.save_profile=W.QPushButton('Guardar como perfil…'); profile_row.addWidget(self.save_profile)
        layout.addLayout(profile_row)
        self.profile.activated.connect(lambda _: self.select_profile(self.profile.currentData()))
        self.save_profile.clicked.connect(self.save_current_profile)
        self.network=W.QGroupBox('Conexión'); form=W.QFormLayout(self.network); form.setVerticalSpacing(4)
        self.interface=W.QComboBox(); self.ssid=W.QLineEdit('TCV-Direct'); self.password=W.QLineEdit(); self.password.setEchoMode(W.QLineEdit.EchoMode.Password)
        self.band=W.QComboBox(); self.width=W.QComboBox(); self.channel=W.QComboBox(); self.channel.setEditable(True)
        self.port=W.QComboBox(); self.port.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon); self.port.setMinimumContentsLength(16)
        self.port.activated.connect(self.service_selected); self.dhcp=W.QCheckBox('Asignar IP automáticamente'); self.dhcp.setChecked(True)
        password_row=W.QWidget(); password_layout=W.QHBoxLayout(password_row); password_layout.setContentsMargins(0,0,0,0)
        self.reveal=W.QPushButton('Mostrar'); self.reveal.setCheckable(True); self.reveal.setAccessibleName('Mostrar contraseña Wi-Fi')
        self.reveal.toggled.connect(self.set_password_visibility)
        password_layout.addWidget(self.password,1); password_layout.addWidget(self.reveal)
        self.settings=(self.interface,self.ssid,self.band,self.width,self.channel,self.port,self.dhcp)
        service_row=W.QWidget(); service_layout=W.QHBoxLayout(service_row); service_layout.setContentsMargins(0,0,0,0)
        service_layout.addWidget(self.port,1); self.edit_service=W.QPushButton('Editar…'); service_layout.addWidget(self.edit_service)
        self.edit_service.clicked.connect(self.edit_ports)
        self.port.currentIndexChanged.connect(lambda _: self.edit_service.setVisible(self.port.currentData()=='custom'))
        self.edit_service.hide()
        radio_row=W.QWidget(); radio_layout=W.QHBoxLayout(radio_row); radio_layout.setContentsMargins(0,0,0,0)
        radio_layout.addWidget(self.band,1)
        radio_layout.addWidget(self.help_label('Ancho (MHz)',self.width,'El ancho determina cuánto espectro usa la red. Prueba 80 MHz si hay poca interferencia y necesitas más capacidad. Si el enlace fluctúa o hay muchas redes cercanas, prueba 40 o 20 MHz. Cambia una cosa a la vez y compara la estabilidad.'))
        radio_layout.addWidget(self.width,1)
        self.band.setAccessibleName('Banda en GHz'); self.width.setAccessibleName('Ancho en MHz')
        fields=(
            ('Adaptador',self.interface,self.interface,'Elige qué radio Wi‑Fi emitirá la red. Usa una marcada Libre y que no necesites para acceder a Internet. Si tienes varias, prueba la que dé mejor señal donde usarás el cliente.'),
            ('Nombre Wi‑Fi',self.ssid,self.ssid,'Es el nombre que buscarás en el dispositivo que se conecta. Usa uno fácil de reconocer y distinto al de tus otras redes. Cambiarlo no mejora la velocidad.'),
            ('Contraseña',self.password,password_row,'Protege el acceso a la red. Usa una clave larga y distinta de la de tu red habitual; el QR te evita escribirla en el cliente. La clave no se guarda en el perfil.'),
            ('Banda (GHz)',self.band,radio_row,'Empieza por 5 GHz si estás cerca y quieres más capacidad. Considera 2,4 GHz si la señal cae con distancia u obstáculos o si tu cliente no admite 5 GHz. Compara la estabilidad donde vayas a usarlo.'),
            ('Canal',self.channel,self.channel,'El canal fija en qué parte de la banda transmite la red. Empieza por el recomendado en el lugar de uso. Si hay cortes, prueba otro bloque con menor solapamiento y compara; el escaneo no mide tráfico real.'),
            ('Servicio',self.port,service_row,'Elige la aplicación que recibirá conexiones en este PC. Si hay varias instancias del mismo servicio, distingue la tuya por su puerto base. Usa Personalizado solo si conoces los puertos TCP/UDP que necesita tu aplicación.'),
        )
        for label,field,widget,hint in fields: form.addRow(self.help_label(label,field,hint),widget)
        dhcp_hint='Déjalo activado si quieres que el cliente reciba su dirección automáticamente. Desactívalo solo si prefieres configurarla a mano con los valores que muestra el enlace. Esta opción no comparte Internet.'
        self.dhcp.setToolTip(dhcp_hint)
        dhcp_row=W.QHBoxLayout(); dhcp_row.addWidget(self.dhcp); dhcp_row.addWidget(self.help_button('Asignar IP automáticamente',dhcp_hint)); dhcp_row.addStretch()
        dhcp_widget=W.QWidget(); dhcp_row.setContentsMargins(0,0,0,0); dhcp_widget.setLayout(dhcp_row)
        form.addRow('',dhcp_widget)
        body=W.QHBoxLayout(); body.addWidget(self.network,3)
        self.join=W.QGroupBox('Conecta la tablet'); join=W.QVBoxLayout(self.join)
        self.join_hint=W.QLabel('Activa el enlace para mostrar el QR y cómo conectar el cliente.'); self.join_hint.setWordWrap(True); join.addWidget(self.join_hint)
        self.endpoint=W.QLabel(); self.endpoint.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse); join.addWidget(self.endpoint)
        self.qr=W.QPushButton('Mostrar QR'); join.addWidget(self.qr)
        self.qr_image=W.QLabel(); self.qr_image.setAlignment(C.Qt.AlignmentFlag.AlignCenter); self.qr_image.hide(); join.addWidget(self.qr_image)
        self.qr_warning=W.QLabel('El QR contiene la contraseña. Muéstralo solo a quien quieras conectar.'); self.qr_warning.setWordWrap(True); self.qr_warning.hide(); join.addWidget(self.qr_warning); join.addStretch()
        body.addWidget(self.join,2); layout.addLayout(body)
        tools=W.QHBoxLayout(); self.scan=W.QPushButton('Buscar canales'); self.action=W.QPushButton('Activar'); self.action.setDefault(True); self.action.setObjectName('primary')
        self.recommend_button=W.QPushButton('Seleccionar recomendados')
        tools.addWidget(self.scan); tools.addWidget(self.recommend_button); tools.addStretch(); tools.addWidget(self.action); layout.addLayout(tools)
        self.summary=W.QLabel('Buscando adaptadores…'); self.summary.setObjectName('scanSummary'); self.summary.setWordWrap(True); self.summary.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse); layout.addWidget(self.summary)
        self.error=W.QLabel(); self.error.setObjectName('errorMessage'); self.error.setTextFormat(C.Qt.TextFormat.PlainText); self.error.setWordWrap(True); self.error.hide(); layout.addWidget(self.error)
        scan_hint='Bloque: canales que ocupa el ancho elegido. Primarios: canales que puedes seleccionar dentro del bloque. Índice: solapamiento relativo estimado; más bajo es mejor. No mide el uso real del aire.'
        self.details=W.QPlainTextEdit(); self.details.setReadOnly(True); self.details.setFixedHeight(self.details_height)
        self.details.setPlainText('Aún no hay resultados. Pulsa Buscar canales.'); self.details.setToolTip(scan_hint)
        layout.addWidget(self.help_label('Detalles del escaneo',self.details,scan_hint)); layout.addWidget(self.details); layout.addStretch()
        self.qr.setToolTip('Muestra u oculta el QR de la red Wi‑Fi activa. El QR contiene la contraseña.')
        self.scan.setToolTip('Busca canales en la radio libre y actualiza los servicios detectados.')
        self.recommend_button.setToolTip('Escanea la radio y aplica una banda, un ancho y un canal compatibles. No activa el enlace ni guarda el perfil.')
        self.save_profile.setToolTip('Guarda los ajustes actuales con un nombre, sin la contraseña Wi‑Fi.')
        self.statusBar().showMessage('Consultando estado…')
        self.scan.clicked.connect(lambda: self.inventory(True)); self.action.clicked.connect(self.toggle); self.qr.clicked.connect(self.show_qr)
        self.recommend_button.clicked.connect(lambda: self.inventory(True,apply_recommendation=True))
        self.interface.currentIndexChanged.connect(lambda _: self.capabilities()); self.band.currentIndexChanged.connect(lambda _: self.widths()); self.width.currentIndexChanged.connect(lambda _: self.channels())
        self.setup_tray()
        try: self.refresh_profiles(profiles.load())
        except (ValueError,OSError) as exc: self.summary.setText(str(exc))
        self.timer=C.QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(3500)
        self.update_buttons(); C.QTimer.singleShot(0,self.inventory)

    def help_label(self,text,field,hint):
        widget=W.QWidget(); row=W.QHBoxLayout(widget); row.setContentsMargins(0,0,0,0); row.setSpacing(3)
        label=W.QLabel(text); label.setBuddy(field); label.setToolTip(hint); field.setToolTip(hint)
        row.addWidget(label); row.addWidget(self.help_button(text,hint)); row.addStretch()
        return widget

    def help_button(self,text,hint):
        return HelpHint(text,hint)

    def fit_content(self, preferred=None):
        self.centralWidget().layout().activate(); self.layout().activate()
        target=max(self.initial_height,self.minimumSizeHint().height(),preferred or 0)
        if self.height()!=target: self.resize(self.size().width(),target)


    def run(self, fn, callback):
        if self.job: return
        self.clear_error()
        self.generation+=1
        job=Job(fn,self); self.job=job; self.update_buttons()
        job.result.connect(lambda result,error: self.finished(callback,result,error))
        job.finished.connect(job.deleteLater); job.start()

    def finished(self,callback,result,error):
        self.job=None
        if error:
            self.statusBar().showMessage(error)
            self.show_error(error)
        else: callback(result)
        self.update_buttons()

    def update_buttons(self):
        active=bool(self.current.get('active'))
        for field in self.settings: field.setEnabled(not self.job and not active)
        self.edit_service.setEnabled(not self.job and not active)
        self.password.setReadOnly(bool(self.job) or active)
        self.reveal.setEnabled(not self.job and (not active or bool(self.active_key)))
        self.scan.setEnabled(not self.job and not active)
        self.recommend_button.setEnabled(self.scan.isEnabled())
        self.profile.setEnabled(not self.job and not active)
        self.save_profile.setEnabled(not self.job and not active)
        self.action.setText('Detener' if active or 'ssid' in self.current else 'Activar')
        self.action.setEnabled(not self.job); self.qr.setEnabled(not self.job and active and bool(self.active_key))
        if self.tray:
            self.tray_start.setEnabled(not self.job and not active and 'ssid' not in self.current)
            self.tray_stop.setEnabled(not self.job and (active or 'ssid' in self.current))
            self.tray_profiles.setEnabled(not self.job and not active)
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
            self.endpoint.clear(); self.join_hint.setText('Activa el enlace para mostrar el QR y cómo conectar el cliente.')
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
        self.endpoint.setText(f"Artemis: {s['artemis']}" if s.get('artemis') else
                              ('Abre Steam Link en la tablet.' if s.get('service')=='steam' else f"Host local: {s.get('gateway','10.77.77.1')}"))
        self.join_hint.setText(('Escanea el QR Wi‑Fi. La IP se asigna automáticamente.' if s.get('dhcp') else
                                f"IP estática de la tablet: {s.get('client_ip','')}.") if self.active_key else
                               'Enlace activo. El QR solo está disponible en la ventana que lo activó.')
        self.summary.setText(f"{s.get('ssid','')} · canal {s.get('channel')} · {s.get('width_mhz')} MHz")

    def inventory(self, scan=False, *, apply_recommendation=False):
        old=self.interface.currentData(); band=self.band.currentText(); width=self.width.currentText(); port=self.port.currentData()
        def fetch():
            devices=self.host.adapters(); listeners=self.host.streaming_hosts()
            iface=old if any(row[0]==old and row[2] for row in devices) else next((row[0] for row in devices if row[2] and row[3]),None)
            selected=None; rows=None
            if apply_recommendation:
                if not iface: raise ValueError('Selecciona un adaptador Wi‑Fi libre para buscar recomendaciones')
                phy=self.host.phy(iface); radio=self.host.radio_options(iface,phy=phy)
                b,w,rows=recommend(parse_phy(phy),self.host.scan_neighbors(iface),radio[0]); selected=(b,w)
            else:
                radio=self.host.radio_options(iface) if iface else ({},0,0)
            if scan and iface and not apply_recommendation:
                opts=radio[0]; b=band if band in opts and opts[band] else next((k for k in ('5','2.4') if opts.get(k)),'')
                if b:
                    w=int(width) if width.isdecimal() and int(width) in opts[b] else opts[b][-1]
                    rows=self.host.survey(iface,b,w)[1]
            return devices,listeners,iface,radio,rows,self.host.has_steam(),selected
        def loaded(data):
            devices,listeners,iface,radio,rows,steam,selected=data
            self.interface.blockSignals(True); self.interface.clear()
            for dev,product,ap,idle in devices:
                self.interface.addItem(f'{product} ({dev}) · '+('Libre' if ap and idle else 'En uso' if ap else 'Sin AP'),dev)
            self.interface.setCurrentIndex(self.interface.findData(iface)); self.interface.blockSignals(False)
            self.port.clear()
            for item in listeners: self.port.addItem(f'{item.program.title()} · {item.port}',item.port)
            if steam: self.port.addItem('Steam Remote Play / Steam Link · UDP 27031, 27036 · TCP 27036, 27037','steam')
            self.port.addItem('Personalizado…','custom')
            i=self.port.findData(port)
            if i>=0: self.port.setCurrentIndex(i)
            elif port is not None or len(listeners)+int(steam)!=1: self.port.setCurrentIndex(-1)
            self.set_radio(radio)
            if selected:
                b,w=selected; self.band.setCurrentText(b); self.width.setCurrentText(str(w))
            if rows is not None: self.show_scan(rows)
            if selected:
                channel=rows[0].channel; self.channel.setEditText(str(channel))
                self.refresh_profiles(self.saved_profiles)
                self.summary.setText(f'Aplicado: {b} GHz · {w} MHz · canal {channel}. Estimación por señales cercanas; no mide ocupación ni velocidad.')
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

    def request_from_form(self):
        choice=self.port.currentData()
        if choice is None: raise ValueError('Selecciona un servicio')

        service='sunshine' if isinstance(choice,int) else choice
        req=Request(self.interface.currentData() or '',self.ssid.text(),self.band.currentText(),int(self.channel.currentText()),int(self.width.currentText()),choice if service=='sunshine' else 0,self.dhcp.isChecked(),service,self.custom if service=='custom' else ()); req.validate()
        return req

    def show_error(self, message):
        self.error.setText('Error: '+message); self.error.show()

    def clear_error(self):
        self.error.clear(); self.error.hide()

    def service_selected(self,_index):
        if self.port.currentData()=='custom': self.edit_ports()

    def edit_ports(self):
        sheet=W.QDialog(self); sheet.setWindowTitle('Puertos personalizados'); layout=W.QVBoxLayout(sheet)
        hint=W.QLabel('Escribe o pega los puertos. Sepáralos por líneas, comas o punto y coma. Para quitar uno, bórralo del texto.'); hint.setWordWrap(True); layout.addWidget(hint)
        editor=W.QPlainTextEdit('\n'.join(self.custom)); editor.setAccessibleName('Puertos TCP y UDP')
        editor.setPlaceholderText('TCP/48984\nTCP/48989\nUDP 48998'); editor.setTabChangesFocus(True); layout.addWidget(editor)
        sheet.resize(390,235)
        message=W.QLabel(); message.setObjectName('errorMessage'); message.setWordWrap(True); layout.addWidget(message)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Save|W.QDialogButtonBox.StandardButton.Cancel); layout.addWidget(buttons)
        def save():
            try: self.custom=parse_custom_text(editor.toPlainText())
            except ValueError as exc: message.setText('Error: '+str(exc)); editor.setFocus(); return
            self.clear_error(); sheet.accept()
        buttons.accepted.connect(save); buttons.rejected.connect(sheet.reject); sheet.exec(); sheet.deleteLater()

    def toggle(self):
        self.clear_error()
        if self.current.get('active') or 'ssid' in self.current:
            self.statusBar().showMessage('Deteniendo…'); self.run(self.client.stop,self.stopped); return
        try:
            req=self.request_from_form()
        except (ValueError,TypeError) as exc:
            if not self.isVisible(): self.open_window()
            self.show_error(str(exc)); return
        secret=self.password.text()
        if not secret:
            self.open_window(); self.password.setFocus(); self.show_error('Ingresa la contraseña Wi‑Fi y pulsa Activar.'); return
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
        except (ValueError,RuntimeError,KeyError) as exc: self.show_error(str(exc)); return
        scale=max(3,156//len(rows)); image=G.QImage(scale*len(rows),scale*len(rows),G.QImage.Format.Format_RGB32); image.fill(C.Qt.GlobalColor.white)
        painter=G.QPainter(image)
        for y,row in enumerate(rows):
            for x,cell in enumerate(row):
                if cell: painter.fillRect(x*scale,y*scale,scale,scale,C.Qt.GlobalColor.black)
        painter.end(); self.qr_image.setPixmap(G.QPixmap.fromImage(image)); self.qr_image.setMinimumHeight(image.height()); self.qr_image.show()
        self.qr_warning.show(); self.qr.setText('Ocultar QR')
        self.fit_content(self.height())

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
        self.tray_start=menu.addAction('Activar enlace',self.toggle)
        self.tray_stop=menu.addAction('Desactivar enlace',self.toggle)
        self.tray_status=menu.addAction('Mostrar estado',self.show_from_tray)
        self.tray_profiles=menu.addMenu('Seleccionar perfil'); self.tray_profiles.menuAction().setVisible(False)
        menu.addSeparator()
        self.tray_open=menu.addAction('Abrir TCV Direct',self.open_window)
        menu.addSeparator()
        self.tray_exit=menu.addAction('Salir de TCV Direct',self.exit_from_tray)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()

    def tray_activated(self,reason):
        if reason in (W.QSystemTrayIcon.ActivationReason.Trigger,W.QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_window()

    def open_window(self):
        was_hidden=not self.isVisible() or self.isMinimized()
        self.showNormal()
        if was_hidden: self.place_near_tray()
        self.raise_(); self.activateWindow()

    def place_near_tray(self):
        app=W.QApplication.instance()
        if app.platformName().startswith('wayland'): return
        anchor=self.tray.geometry() if self.tray else C.QRect()
        screen=app.screenAt(anchor.center()) if anchor.isValid() else None
        screen=screen or self.screen() or app.primaryScreen()
        if not screen: return
        area=screen.availableGeometry(); size=self.frameGeometry().size(); margin=10
        x=anchor.right()-size.width()+1 if anchor.isValid() else area.right()-size.width()-margin+1
        y=anchor.top()-size.height()-margin if anchor.isValid() and anchor.center().y()>area.center().y() else area.bottom()-size.height()-margin+1
        self.move(max(area.left(),min(x,area.right()-size.width()+1)),max(area.top(),min(y,area.bottom()-size.height()+1)))

    def show_from_tray(self):
        self.open_window(); self.poll()

    def refresh_profiles(self, data, selected=None):
        self.saved_profiles=data
        self.profile.clear(); self.profile.addItem('Configuración manual',None)
        if self.tray:
            self.tray_profiles.clear(); self.tray_profiles.menuAction().setVisible(bool(data))
        for label in sorted(data,key=str.casefold):
            self.profile.addItem(label,label)
            if self.tray:
                action=self.tray_profiles.addAction(label)
                action.setCheckable(True); action.setChecked(label==selected)
                action.triggered.connect(lambda _checked,name=label: self.select_profile(name))
        self.profile.setCurrentIndex(max(0,self.profile.findData(selected)))

    def select_profile(self,label):
        if not label:
            self.refresh_profiles(self.saved_profiles); return
        try:
            settings=dict(self.saved_profiles[label]); settings.setdefault('band','5'); settings.setdefault('width',20 if settings['band']=='2.4' else 80)
            settings.setdefault('name','TCV-Direct'); settings.setdefault('dhcp',False)
            req=Request(**settings); req.validate()
            index=self.interface.findData(req.interface)
            if index<0: raise ValueError(f'Adaptador no disponible: {req.interface}')
        except (ValueError,TypeError,KeyError) as exc:
            self.refresh_profiles(self.saved_profiles); self.open_window(); self.summary.setText(f'No se pudo cargar el perfil: {exc}'); return
        def apply(radio):
            if req.width not in radio[0].get(req.band,()):
                self.refresh_profiles(self.saved_profiles); self.open_window(); self.summary.setText('La radio no anuncia el ancho guardado.'); return
            self.interface.blockSignals(True); self.interface.setCurrentIndex(index); self.interface.blockSignals(False)
            self.set_radio(radio); self.band.setCurrentText(req.band); self.width.setCurrentText(str(req.width)); self.channel.setEditText(str(req.channel))
            choice=req.port if req.service=='sunshine' else req.service
            port_index=self.port.findData(choice)
            self.port.setCurrentIndex(port_index)
            self.custom=tuple(req.ports) if req.service=='custom' else self.custom
            self.ssid.setText(req.name); self.dhcp.setChecked(req.dhcp)
            self.reveal.setChecked(False); self.password.clear(); self.refresh_profiles(self.saved_profiles,label)
            self.summary.setText(f'Perfil seleccionado: {label}. No se ha activado el enlace.')
            if port_index<0: self.show_error('El servicio guardado no se detectó. Actualiza el escaneo o elige otro servicio.')
        self.run(lambda:self.host.radio_options(req.interface),apply)

    def save_current_profile(self):
        try: req=self.request_from_form()
        except (ValueError,TypeError) as exc: self.show_error(str(exc)); return
        label,ok=W.QInputDialog.getText(self,'Guardar perfil','Nombre del perfil:',text=self.profile.currentData() or '')
        if not ok: return
        label=label.strip()
        if label in self.saved_profiles and W.QMessageBox.question(self,'Guardar perfil','¿Reemplazar el perfil existente?') != W.QMessageBox.StandardButton.Yes:
            return
        try: self.refresh_profiles(profiles.put(label,req),label)
        except (ValueError,OSError) as exc: self.show_error(str(exc)); return
        self.summary.setText(f'Perfil guardado: {label}. La contraseña no se guardó.')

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
    app=W.QApplication(sys.argv); app.setDesktopFileName('org.tcv.Direct1')
    apply_medianoche(app); window=Window(); window.open_window(); return app.exec()

if __name__=='__main__': raise SystemExit(main())
