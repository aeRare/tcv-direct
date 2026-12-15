# TCV Direct — candidata nativa 0.2.0

La instalación nativa y el desarrollo de esta rama se documentan en [INSTALL.md](INSTALL.md). El resto de este archivo describe el piloto anterior (0.1.0a5), no la instalación recomendada. Para candidatos visuales, abre [design/ventanas.html](design/ventanas.html).

Candidato local, no publicado. La CLI y la ventana experimental llaman al mismo `Engine` (`core.py`); selección de canales (`radio.py`), integración Linux (`linux.py`) y argumentos (`__main__.py`) son capas separadas. No sustituye NetworkManager ni modifica Sunshine. Sin servicio propio.

## Requisitos y límites

Linux, Python ≥3.10 (Tk para la ventana), `nmcli` con `channel-width`, `iw`, `ip`, `ss` y `firewalld` activo con zona `block` sin aperturas ajenas en el enlace. Modo IP automática: `dnsmasq`, `nft` y systemd del sistema; autorización con Polkit en la ventana y sudo en CLI. Un usuario local y una sesión a la vez; DHCP ofrece una dirección para una sola tablet. Interfaz dedicada, desconectada y con modo AP. 2,4 GHz: 20 MHz; 5 GHz: 20, 40 u 80 MHz según lo anunciado por la radio, sin DFS. 6 GHz solo se informa. No ejecutar la CLI entera con sudo. No se usa NAT ni se cambia el dominio regulatorio.

El índice de escaneo pondera señal y proximidad entre canales de las BSS detectadas por la radio del host. No mide ocupación, ancho de las redes vecinas, interferencia no Wi-Fi ni el entorno de la tablet. El candidato de 80 MHz exige los cuatro canales permitidos; el ancho efectivo se verifica al arrancar. Si `start` no recibe canal, usa la primera recomendación cuando hay datos. La línea de comandos puede sobreescribir un perfil.

## Probar en MEI sin instalar

Ejecuta desde este directorio **en MEI**, tras extraer el paquete:

```bash
python3 -m tcv_direct scan --interface wlp4s0 --band 5 --width 80
python3 -m tcv_direct scan --interface wlp4s0 --band 2.4 --width 20
python3 -m tcv_direct --json status
```

Primera prueba activa **en MEI**, desde la misma carpeta. Abre un hotspot WPA2 temporal, aplica reglas firewalld de 30 minutos para `10.77.77.2` y conserva las rutas por defecto. La clave se pide en la terminal y no va en argumentos, estado ni log; un archivo temporal privado en el runtime de usuario se elimina al concluir la activación normal. Si el proceso sufre SIGKILL, puede quedar hasta limpieza de dicho runtime.

```bash
python3 -m tcv_direct start --interface wlp4s0 --band 5 --width 80 --channel 36 --name TCV-Direct --port 48989
python3 -m tcv_direct status
```

En la **S9**, configura IPv4 estática `10.77.77.2/24`, gateway `10.77.77.254` solo si es obligatorio, y abre `10.77.77.1:48989` en Artemis. `status` debe mostrar `active: True`, `ap: True`, `zone: block`, `client_route: wlp4s0`, cuatro reglas y luego una estación asociada. Si no conecta, no abras puertos estándar adicionales ni cambies Sunshine. No uses esta alfa para una sesión que dependa del Wi-Fi de MEI para control remoto.

Al terminar, **en MEI**:

```bash
python3 -m tcv_direct stop
python3 -m tcv_direct status
ip -4 route show default
```

`stop` es idempotente y usa el registro local para borrar solo el UUID de la sesión y sus reglas temporales; si algo falla, conserva el estado para reintentar. `stop` debe informar `active: False`; conserva la ruta en `enp3s0`. Si se interrumpe el proceso, no borres el registro a mano: intenta `stop` desde la misma cuenta. Las reglas expiran, no el AP. La herramienta no escanea con la interfaz en uso ni cambia de canal en caliente.

## Perfiles opcionales

En `~/.config/tcv-direct/profiles.json` puedes usar estas entradas y luego `start --profile oficina` (en MEI):

```json
{
  "oficina": {"interface":"wlp4s0","name":"TCV-Direct","band":"5","width":80,"channel":36,"port":48989},
  "living": {"interface":"wlp4s0","name":"TCV-Direct","band":"5","width":80,"channel":149,"port":48989}
}
```

## Ventana experimental en MEI

**DHCP** está marcado por defecto en la ventana; en CLI se activa con `--dhcp`. En MEI, `sudo dnf install dnsmasq` instala la dependencia: revisa la transacción y no habilites el servicio permanente. La app usa `dnsmasq` en una unidad transitoria, sin DNS, sin puerta de enlace anunciada y solo en la interfaz del AP. Una tabla nftables temporal bloquea el tránsito IP entre esa interfaz y otras redes. Stop detiene la unidad, elimina el perfil y las reglas propias, y luego retira la tabla. No se modifican rutas de otras interfaces, política global de forwarding ni firewall persistente. Durante la prueba inicial, cierra primero cualquier sesión alfa anterior con su botón Detener. Usa un SSID nuevo y deja la tablet en DHCP; si DHCP falla, conserva el mensaje y prueba el modo estático solo como respaldo, no como prueba de IP automática.

El ZIP incluye el wheel de la dependencia QR. **En MEI, desde la carpeta extraída**: `/usr/bin/python3 -m venv .venv`, `.venv/bin/python -m pip install --no-index wheels/qrcode-8.2-py3-none-any.whl` y `.venv/bin/python -m tcv_direct.desktop`. Activa el AP y pulsa **QR Wi-Fi**: comparte el SSID y la clave activa. En modo automático, la tablet consigue su IP después de asociarse; la dirección de Artemis se muestra junto al QR. No se crea un archivo QR ni se escribe la clave en los registros. La ventana QR se cierra al detener la sesión. Si ejecutas la app sin la dependencia, el resto sigue funcionando.

Desde este directorio **en una terminal local de MEI**, ejecuta `/usr/bin/python3 -m tcv_direct.desktop` sin sudo. Detectar lista adaptadores y candidatos Sunshine/Apollo a partir de sockets locales visibles; no explora la LAN ni certifica streaming. Si el proceso no es visible o usa otra configuración, escribe el puerto base. Escanear muestra los bloques y explica la recomendación sin cambiar el canal seleccionado. El campo de contraseña permanece en memoria y se vacía al detener; no se guarda. Para validar la ventana con la configuración ya probada en la oficina, fija canal 36, 80 MHz y puerto 48989 antes de Activar. El escritorio puede pedir autorización de firewalld mediante Polkit. No cambies sus permisos si falla: conserva el mensaje y usa la CLI como respaldo. Pulsa Estado después de asociar la tablet y Detener al terminar; cerrar la ventana no detiene el AP.

## Desarrollo y empaquetado

Desde el directorio del proyecto **en el equipo de desarrollo**: `python3 -m unittest discover -s tests -v`. Instalar el wheel dentro de un venv habilita `tcv-direct`. En una futura GUI local, la capa de permisos para operaciones del host debe mantenerse separada de la interfaz, sin ejecutar toda la GUI como root. KAI, operación concurrente, GUI y empaquetado para distribución deben verificarse por separado.
