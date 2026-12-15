"""Native desktop frontend; no elevated GUI and no subprocess CLI parsing."""
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

from .core import Engine, Request
from .linux import LinuxHost
from .wifi_qr import matrix


class DesktopActions:
    def __init__(self, host, engine):
        self.host, self.engine = host, engine

    def scan(self, iface, band, width):
        return self.host.survey(iface, band, width)

    def start(self, iface, name, band, channel, width, port, secret, dhcp=False):
        return self.engine.start(Request(iface, name, band, channel, width, port, dhcp), secret)

    def status(self):
        return self.engine.status()

    def stop(self):
        self.engine.stop()
        return self.status()


def main():
    if os.geteuid() == 0:
        raise SystemExit('Abre TCV Direct como usuario normal, sin sudo.')
    import tkinter as tk
    from tkinter import messagebox, ttk

    host = LinuxHost()
    state = Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))/'tcv-direct/session.json'
    actions = DesktopActions(host, Engine(host, state))
    window = tk.Tk()
    window.title('TCV Direct')
    window.geometry('840x700')
    window.minsize(650,600)
    style = ttk.Style(window)
    style.configure('Title.TLabel',font=('TkDefaultFont',19,'bold'))
    style.configure('Action.TButton',padding=(12,7))
    header = ttk.Frame(window,padding=(20,14,20,4))
    header.pack(fill='x')
    ttk.Label(header,text='TCV Direct',style='Title.TLabel').pack(anchor='w')
    ttk.Label(header,text='Enlace directo para Sunshine y Apollo · sin compartir Internet').pack(anchor='w')
    panel = ttk.Frame(window, padding=(20,8,20,14))
    panel.pack(fill='both', expand=True)
    panel.columnconfigure(1, weight=1)
    panel.rowconfigure(8, weight=1)
    variables = [tk.StringVar(value=v) for v in ('','TCV-Direct','5','80','36','')]
    iface, name, band, width, channel, port = variables
    fields = {}
    adapters, servers, capabilities = {}, {}, {}
    for row, (label, variable) in enumerate(zip(('Adaptador Wi-Fi','Nombre de red','Banda (GHz)','Ancho (MHz)','Canal primario','Sunshine / Apollo'), variables)):
        ttk.Label(panel,text=label).grid(row=row,column=0,sticky='w',padx=(0,12),pady=3)
        field = (ttk.Combobox(panel,textvariable=variable,state='normal' if row in (4,5) else 'readonly')
                 if row != 1 else ttk.Entry(panel,textvariable=variable))
        fields[row] = field
        field.grid(row=row,column=1,sticky='ew',pady=3)
    secret = tk.StringVar()
    show_secret = tk.BooleanVar()
    automatic = tk.BooleanVar(value=True)
    ttk.Checkbutton(panel,text='Asignar IP automáticamente (DHCP)',variable=automatic).grid(row=11,column=1,sticky='w',pady=(3,0))
    ttk.Label(panel,text='Contraseña Wi-Fi (temporal)').grid(row=9,column=0,sticky='w',pady=8)
    entry = ttk.Entry(panel,textvariable=secret,show='*')
    entry.grid(row=9,column=1,sticky='ew',pady=8)
    ttk.Checkbutton(panel,text='Mostrar',variable=show_secret,
                    command=lambda: entry.configure(show='' if show_secret.get() else '*')).grid(row=10,column=1,sticky='w')
    bar = ttk.Frame(panel)
    bar.grid(row=6,column=0,columnspan=2,sticky='w',pady=8)
    label = tk.StringVar(value='')
    ttk.Label(panel,textvariable=label).grid(row=7,column=0,columnspan=2,sticky='w')
    view = tk.Text(panel,height=12,wrap='word',state='disabled')
    view.grid(row=8,column=0,columnspan=2,sticky='nsew')
    buttons = []
    pending = Queue()
    busy = False
    active_wifi = None
    qr_window = None

    def show(text):
        view.configure(state='normal')
        view.delete('1.0','end')
        view.insert('1.0',text)
        view.configure(state='disabled')

    def show_status(s):
        if not s.get('active') and 'ssid' not in s:
            show('No hay una sesión TCV Direct activa.')
            return
        rules = f"\nReglas de streaming: {s['rules_present']}/{s['rules_expected']}" if 'rules_present' in s else '\nPulsa Estado para verificar las reglas de streaming.'
        address_note = ('IP en la tablet: automática (DHCP).\n' if s.get('dhcp') else
                        f"IP estática de la tablet: {s['client_ip']}. Si exige puerta de enlace: 10.77.77.254.\n")
        if s.get('dhcp') and s.get('dhcp_running') is False:
            address_note = 'DHCP no está activo; detén la sesión y revisa el error.\n'
        show(f"AP activo: {'sí' if s['active'] and s['ap'] else 'no'}\n"
             f"Red: {s['ssid']} · {s['interface']} · canal {s['channel']} · {s['width_mhz']} MHz\n"
             f"Zona: {s['zone']} · ruta a la tablet: {s['client_route']} · estaciones: {s['stations']}"
             f"{rules}\n\nArtemis: {s['artemis']}\n{address_note}"
             "Reglas temporales: 30 minutos. Usa Detener al terminar.")

    def selected_iface():
        adapter = adapters.get(iface.get())
        if not adapter or not adapter[1]:
            raise ValueError('Elige un adaptador con modo AP')
        return adapter[0]

    def update_widths(_=None):
        widths = tuple(str(n) for n in capabilities.get(band.get(), ()))
        fields[3].configure(values=widths)
        fields[4].configure(values=())
        if width.get() not in widths:
            width.set(widths[-1] if widths else '')

    def show_radio(result):
        choices, six, usable = result
        capabilities.clear()
        capabilities.update(choices)
        bands = tuple(b for b in ('5','2.4') if choices.get(b))
        fields[2].configure(values=bands)
        if band.get() not in bands:
            band.set(bands[0] if bands else '')
        update_widths()
        show('Bandas y anchos candidatos:\n' + '\n'.join(f"{b} GHz: {', '.join(map(str,choices[b]))} MHz" for b in bands)
             + f'\n6 GHz: {six} frecuencias reportadas, {usable} sin filtro de canal; no activable en esta alfa.'
             + '\nDFS, 160 y 320 MHz: no implementados. El ancho efectivo se confirma al activar.')

    def select_radio(_=None):
        try:
            device = selected_iface()
        except ValueError as exc:
            show(str(exc))
            return
        work('Leyendo capacidades…',host.radio_options,show_radio,device)

    def show_inventory(result):
        devices, listeners = result
        adapters.clear(); servers.clear()
        for dev, product, ap, idle in devices:
            note = 'Sin modo AP' if not ap else ('Libre' if idle else 'No disponible para activar')
            adapters[f'{product} ({dev}) — {note}'] = (dev,ap,idle)
        servers.update({f'{s.program.title()} · puerto {s.port} · PID {s.pid}':s.port for s in listeners})
        fields[0].configure(values=tuple(adapters))
        fields[5].configure(values=tuple(servers))
        if iface.get() not in adapters:
            iface.set(next((label for label, (_,ap,idle) in adapters.items() if ap and idle),''))
        if not port.get() and len(servers)==1:
            port.set(next(iter(servers)))
        if iface.get():
            select_radio()
        else:
            show('Selecciona un adaptador con modo AP. Si no aparecen instancias, escribe el puerto base manualmente.')

    def inventory():
        return host.adapters(),host.streaming_hosts()

    def poll():
        nonlocal busy
        try:
            callback, result, error = pending.get_nowait()
        except Empty:
            window.after(80,poll)
            return
        busy = False
        for button in buttons:
            button.state(['!disabled'])
        label.set('')
        if error:
            messagebox.showerror('TCV Direct',str(error),parent=window)
        else:
            callback(result)

    def work(title, function, callback, *args):
        nonlocal busy
        if busy:
            return
        busy = True
        label.set(title)
        for button in buttons:
            button.state(['disabled'])
        def worker():
            try:
                result = function(*args)
            except Exception as exc:
                pending.put((callback,None,exc))
            else:
                pending.put((callback,result,None))
        Thread(target=worker,daemon=True).start()
        window.after(80,poll)

    def scan():
        try:
            selection = (selected_iface(),band.get(),int(width.get()))
        except ValueError as exc:
            messagebox.showerror('No se puede escanear',str(exc),parent=window)
            return
        def display(result):
            count, rows = result
            if (adapters.get(iface.get(), ('',))[0],band.get(),width.get()) != (selection[0],selection[1],str(selection[2])):
                return
            fields[4].configure(values=tuple(str(n) for row in rows for n in row.primaries))
            lines = ['Sin recomendación: no se detectó solapamiento con los candidatos.']
            if rows and count and any(c.visible for c in rows):
                lines = [f'Recomendado en este escaneo: canal {rows[0].channel}.',
                         'Menor solapamiento estimado con las redes visibles; no mide ocupación ni predice estabilidad.',
                         'Elige ese canal en el selector si quieres usarlo. El escaneo no cambia tu selección.']
            lines += ['', 'Detalles:'] + [f"Bloque {', '.join(map(str,c.block))} · primarios {', '.join(map(str,c.primaries))} · índice {c.score:.3f}" for c in rows]
            show('\n'.join(lines))
        work('Escaneando…',actions.scan,display,*selection)

    def start():
        try:
            if not adapters.get(iface.get(), ('',False,False))[2]:
                raise ValueError('La interfaz seleccionada no está libre; pulsa Detectar para actualizar')
            base = servers.get(port.get(),port.get())
            args = (selected_iface(),name.get(),band.get(),int(channel.get()),int(width.get()),int(base))
            Request(*args,dhcp=automatic.get()).validate()
        except ValueError as exc:
            messagebox.showerror('Configuración inválida',str(exc),parent=window)
            return
        show_secret.set(False)
        entry.configure(show='*')
        key = secret.get()
        def started(result):
            nonlocal active_wifi
            active_wifi = (result['ssid'],key,result['artemis'],result.get('dhcp',False))
            show_status(result)
        work('Activando… autoriza el enlace si el escritorio lo solicita.',actions.start,started,*args,key,automatic.get())

    def show_qr():
        nonlocal qr_window
        if not active_wifi:
            messagebox.showinfo('QR Wi-Fi','Activa la red desde esta ventana para generar su QR.',parent=window)
            return
        if qr_window is not None and qr_window.winfo_exists():
            qr_window.lift()
            return
        ssid, key, address, dhcp = active_wifi
        try:
            rows = matrix(ssid,key)
        except (ValueError,RuntimeError) as exc:
            messagebox.showerror('QR Wi-Fi',str(exc),parent=window)
            return
        qr_window = tk.Toplevel(window)
        qr_window.title('Compartir Wi-Fi · TCV Direct')
        ttk.Label(qr_window,text=f'Escanea para conectar a {ssid}').pack(padx=16,pady=(14,4))
        scale = max(4, 300//len(rows))
        size = scale*len(rows)
        canvas = tk.Canvas(qr_window,width=size,height=size,background='white',highlightthickness=0)
        canvas.pack(padx=16,pady=6)
        for y, row in enumerate(rows):
            for x, dark in enumerate(row):
                if dark:
                    canvas.create_rectangle(x*scale,y*scale,(x+1)*scale,(y+1)*scale,fill='black',width=0)
        ttk.Label(qr_window,justify='left',padding=12,text=(
            'El QR comparte nombre y contraseña. Solo muéstralo a quien quieras conectar.\n'
            + ('En la tablet: deja Ajustes de IP en DHCP.\n' if dhcp else
               'En la tablet: IP estática 10.77.77.2 · prefijo 24.\nPuerta de enlace: 10.77.77.254 solo si Android la exige.\n')
            + f'En Artemis: {address}')).pack()

    def stopped(result):
        nonlocal active_wifi, qr_window
        active_wifi = None
        if qr_window is not None and qr_window.winfo_exists():
            qr_window.destroy()
        qr_window = None
        secret.set('')
        show_secret.set(False)
        entry.configure(show='*')
        show_status(result)

    fields[0].bind('<<ComboboxSelected>>',select_radio)
    fields[2].bind('<<ComboboxSelected>>',update_widths)
    fields[3].bind('<<ComboboxSelected>>',lambda _: fields[4].configure(values=()))
    for text, action in (('Detectar',lambda: work('Detectando…',inventory,show_inventory)),('Escanear',scan),('Activar',start),
                         ('QR Wi-Fi',show_qr),('Estado',lambda: work('Consultando…',actions.status,show_status)),
                         ('Detener',lambda: work('Limpiando…',actions.stop,stopped))):
        button = ttk.Button(bar,text=text,command=action,style='Action.TButton')
        button.pack(side='left',padx=(0,8))
        buttons.append(button)
    def close():
        if busy:
            return
        if state.exists() and not messagebox.askyesno('Sesión registrada','Cerrar la ventana no detiene el hotspot. ¿Cerrar de todos modos?',parent=window):
            return
        window.destroy()
    window.protocol('WM_DELETE_WINDOW',close)
    work('Detectando…',inventory,show_inventory)
    window.mainloop()


if __name__ == '__main__':
    main()
