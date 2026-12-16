# Instalación de prueba: Fedora/Nobara

Candidata privada. No es un lanzamiento público ni un paquete firmado. El RPM se instala sin arrancar ni crear un AP. Antes de probar en MEI, pulsa Detener en cualquier alfa anterior. Instalar y autorizar son los únicos pasos administrativos previstos. No instalar sobre una sesión del servicio activa. No se eliminan conexiones ajenas.

**En MEI**, con el RPM descargado en `~/Downloads`:

```bash
sudo dnf install ~/Downloads/tcv-direct-0.2.0-0.10.alpha.noarch.rpm
sudo tcv-direct-enroll aerare 47989 48989
```

El segundo comando fija la cuenta y los puertos base que pueden usarse; reemplaza la autorización anterior de TCV Direct. Luego abre **TCV Direct** desde el menú. No ejecutes la app con sudo. Selecciona `48989`, canal 36, 80 MHz, un SSID nuevo e IP automática. Activa → QR → Artemis en la S9 → Detener. Comprueba ausencia de diálogos de elevación y permanencia de la ruta por Ethernet. La autorización se comprueba en el servicio con el UID real de D-Bus; no se acepta un puerto que no esté simultáneamente autorizado y detectado. Las aperturas runtime conservan el límite de 30 minutos de la alfa.

**En MEI**, diagnóstico sin elevar: `tcv-direct status`. Si no puedes detener desde la cuenta autorizada, root puede usar `sudo tcv-direct stop` como recuperación. Una vez detenido, `sudo dnf remove tcv-direct` quita el paquete; conserva `/etc/tcv-direct/operators.json` para permitir restauración. Eliminar esa autorización, si el administrador lo decide, es una acción separada. No eliminar archivos de `/run/tcv-direct` para forzar el cierre; el registro indica qué retirar.

Servicio activado por D-Bus/sistema, estado privado en `/run/tcv-direct`, NetworkManager para el AP, DHCP y reglas solo para la sesión. La app usa Qt 6 Widgets; las otras variantes de `design/ventanas.html` son maquetas, no otros frontends implementados. La entrega no habilita un demonio DHCP global ni abre un socket de red para el control.

Si el escritorio ofrece bandeja, minimizar o cerrar con la X oculta la ventana sin detener el enlace. El icono permite activar, desactivar, mostrar estado, seleccionar un perfil, abrir o salir. Salir con un enlace activo pide confirmación y lo detiene primero. La app no se añade al arranque de la sesión gráfica; sin bandeja conserva el cierre normal.

Configura el enlace y pulsa **Guardar como perfil…**. La ventana y la bandeja seleccionan los mismos perfiles que `tcv-direct start --profile NOMBRE`. Se guardan en `$XDG_CONFIG_HOME/tcv-direct/profiles.json` (por defecto `~/.config/tcv-direct/profiles.json`), sin contraseña. Seleccionar un perfil solo rellena la configuración; si falta la clave al activar desde la bandeja, se abre la ventana para ingresarla. No se cambia de perfil durante un enlace activo.

## Modo Personalizado

Para ingresar manualmente una instancia de Sunshine o Apollo usa **Servicio → Sunshine / Apollo · puerto base manual…**, no **Personalizado…**. El puerto base se guarda con el perfil y usa las mismas reglas que una instancia detectada por la ventana. El servicio sigue comprobando que el puerto base esté autorizado y que la instancia esté en escucha antes de abrir el enlace. Personalizado abre exclusivamente los pares de protocolo y puerto que se escriben allí.

**En MEI**, para habilitarlo una sola vez sobre el alta existente: `sudo tcv-direct-enroll --allow-custom`. Conserva la cuenta, los puertos base, Steam y los permisos anteriores. La opción autoriza a la cuenta a abrir puertos TCP/UDP individuales del host hacia la tablet, exclusivamente durante la sesión en la interfaz dedicada. Luego se eligen en la ventana, sin más sudo ni autorizaciones por puerto. Solo añade lo necesario: la tablet podrá llegar a cualquier servicio que escuche en los puertos elegidos. Para una instalación que requiera una lista cerrada, no habilites el modo y utiliza `--custom-port` al dar el alta.

## Construcción reproducible

El selector **Servicio** detecta instancias locales de Sunshine/Apollo y muestra Steam Remote Play cuando ve un socket UDP 27036 de un proceso `steam` en escucha IPv4 no restringida a loopback. Steam Link es el cliente; descubrir el socket no comprueba una partida ni el emparejamiento sin Internet. **Personalizado…** permite editar puertos individuales TCP/UDP; para conservarlos usa **Guardar como perfil…**. El servicio privilegiado solo abre las entradas autorizadas. **En MEI**, para autorizar Steam además de los puertos de Sunshine, `sudo tcv-direct-enroll aerare 47989 48989 --steam`. Para cada puerto personalizado revisado agrega `--custom-port tcp/PUERTO` o `--custom-port udp/PUERTO`; el alta reemplaza toda la lista, así que conserva las opciones que quieras mantener. En uso diario no se eleva la ventana.

**En un entorno de desarrollo Fedora/Nobara** con `rpm-build`, desde el repositorio:

```bash
mkdir -p ~/rpmbuild/{SOURCES,RPMS}
git archive --prefix=tcv-direct-0.2.0/ HEAD | gzip > ~/rpmbuild/SOURCES/tcv-direct-0.2.0.tar.gz
rpmbuild -bb packaging/tcv-direct.spec
```

Para editar: clona el bundle en una carpeta, crea una rama desde `work/native-package`, revisa tu diff y crea un commit antes de reconstruir. No hay remoto ni despliegue automático. La licencia de publicación queda por decidir con el titular; la etiqueta del RPM solo identifica esta entrega privada.
