# TCV Direct developer guide

Start with [installation and operation](../INSTALL.md). [Session lifecycle](process.svg) shows the boundary between user choices, privileged work and streaming. The streaming server and client are external; TCV Direct does not capture or encode frames.

## Where to make a change

| Change | Files and boundary |
| --- | --- |
| Desktop workflow | `qt_window.py`, `theme.py`, `language_picker.py`. Keep passive status updates separate from user edits. `desktop.py` redirects legacy launches to Qt. |
| Command line and saved choices | `__main__.py`, `profiles.py`. Keep JSON keys, protocol IDs and existing profile fields stable. |
| Radio selection | `radio.py` ranks candidates; `linux.py` collects observations. Never rescan the active access point. |
| Service selection | `discovery.py` and `services.py`. A detected listener is not permission to open it. |
| Privileged operations | `client.py` sends D-Bus requests. `service.py` identifies the caller, `broker.py` enforces policy and `core.py` manages the session. `linux.py` and `dhcp.py` handle host operations. |
| Distribution | `packaging/` holds the native launchers, desktop metadata, service policy and RPM spec. Keep the spec and `pyproject.toml` versions in sync. |

**Keep one network engine.** A display string must never identify a protocol, switch a firewall rule or determine session ownership. Do not write a password to a profile, log or process argument. Avoid translating JSON keys, command flags, protocol tokens, interface names and user-entered values.

On startup, the desktop scans only an idle adapter. One set of neighbor observations ranks every supported band and width; changing width filters the channel menu from that result without rescanning. The menu shows `primary: other channels in the block`, while scan details list each block once per width. These are candidates, not proof of successful activation. A scan never selects or activates a link; **Select recommended** explicitly fills the editable fields.

**Radio inventory:** Scan details and `tcv-direct --json capabilities --interface <name>` distinguish frequencies reported by the kernel, individually eligible AP frequencies and selectable widths. HE/EHT width information is taken only from advertised AP interface types. `ACTIVATION_WIDTHS` is the release's activation policy, not a hardware model database. It keeps 6 GHz and wider modes out of activation until separately validated; existing regulatory restrictions, eligible channel blocks and verification of the effective AP remain in force. The inventory does not rescan or start a connection.

## Saved services

The desktop lists detected services first, followed by per-user named port sets, then **Custom ports…**. In the port editor, **Use these ports** changes only the current draft. **Save as service…** validates and saves the exact TCP/UDP pairs in `services.json` beside `profiles.json`, then selects the new entry. Select a saved service and choose **Edit…** to rename it, update its ports, save a copy, or delete it after confirmation. A name already in use is not overwritten. A connection profile stores a copy of the selected pairs, not a reference to the service catalog; it remains usable independently of the catalog. The privileged broker receives the existing `custom` request and enforces exactly the same policy as for manually entered ports. Saving or choosing a service never starts a link or opens a port.

## Adding a language

The source language is English. Wrap application text in `tr('Select a channel')`. Use a complete sentence with named placeholders, e.g. `tr('Channel {number}', number=channel)`. Keep names, conversions and format specifications identical across languages. Do not interpolate before calling `tr`.

From the repository root on a development machine, create a **new** catalog (French is an example; do not overwrite an existing translation):

```sh
python3 tools/check_locales.py --template > tcv_direct/locales/fr.json
```

Set `_language` to `Français`. Translate the values only. Use UTF-8 JSON, one file per language, named `xx.json` or `xx-YY.json`. The picker reads the installed catalogs; there is no language registry to edit. The RPM and Python package include `locales/*.json`. Rebuild and restart the application after adding files. Update the desktop launcher `Comment[fr]` separately if desired.

The desktop saves a language code under `$XDG_CONFIG_HOME/tcv-direct/language` (default `~/.config/tcv-direct/language`). Stop a live link before exiting the tray to restart. Language changes do not rewrite profiles. `TCV_DIRECT_LANG` temporarily overrides the preference for a client process. Missing translations fall back to English. System services do not read the operator's preference; external diagnostics may retain their original language.

## Local checks

On a development machine, from the repository root with Python, PySide6 and qrcode available:

```sh
python3 tools/check_locales.py
python3 -m unittest discover -s tests
export QT_QPA_PLATFORM=offscreen PYTHONPATH="$PWD"
python3 tests/smoke_language.py
TCV_DIRECT_LANG=en python3 tests/smoke_qt.py
TCV_DIRECT_LANG=es python3 tests/smoke_qt.py
```

The Qt smoke uses simulated radio, service and tray availability. On a test host separately check the launcher, tray, language after a full quit, profile reload, scan, activation, client association, playback, explicit stop and cleanup. Verify the default route and existing services before and after. A green UI test is not proof of network performance.
