"""Single-window Qt Widgets client. All writes go to the system service."""

import sys
from textwrap import fill

from PySide6 import QtCore as C
from PySide6 import QtGui as G
from PySide6 import QtWidgets as W

from . import profiles, saved_services
from .client import BusClient
from .core import Request
from .i18n import configure, tr
from .language_picker import LanguagePicker
from .linux import LinuxHost
from .radio import parse_phy, rank, recommend
from .services import parse_custom_text
from .theme import apply_medianoche
from .wifi_qr import matrix


def error_text(message):
    return tr("Error: {detail}", detail=message)


class HelpHint(W.QLabel):
    def __init__(self, text, hint):
        super().__init__("ⓘ")
        self.hint = hint
        self.setAccessibleName(tr("Help: {label}", label=text))
        self.setAccessibleDescription(hint)
        self.setFocusPolicy(C.Qt.FocusPolicy.TabFocus)
        self.setStyleSheet("color: #b3c8ff; padding: 0 3px")

    def reveal(self):
        W.QToolTip.showText(
            self.mapToGlobal(self.rect().bottomLeft()),
            fill(self.hint, 54),
            self,
            self.rect(),
            12000,
        )

    def enterEvent(self, event):
        super().enterEvent(event)
        self.reveal()

    def leaveEvent(self, event):
        W.QToolTip.hideText()
        super().leaveEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.reveal()

    def focusOutEvent(self, event):
        W.QToolTip.hideText()
        super().focusOutEvent(event)


class Job(C.QThread):
    result = C.Signal(object, object)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.result.emit(self.fn(), None)
        except Exception as exc:
            self.result.emit(None, str(exc))


class Window(W.QMainWindow):
    initial_height = 588
    details_height = 96

    def __init__(self, host=None, client=None):
        super().__init__()
        self.host, self.client = host or LinuxHost(), client or BusClient()
        self.current = {}
        self.job = None
        self.status_job = None
        self.generation = 0
        self.active_key = ""
        self.active_ssid = ""
        self.state_message = ""
        self.tray = None
        self.exiting = False
        self.saved_profiles = {}
        self.service_presets = {}
        self.custom = ()
        self.setWindowTitle("TCV Direct")
        self.resize(645, self.initial_height)
        wrapper = W.QWidget()
        self.setCentralWidget(wrapper)
        layout = W.QVBoxLayout(wrapper)
        layout.setContentsMargins(10, 8, 10, 6)
        layout.setSpacing(5)
        self.build_profile_row(layout)
        self.build_connection_form()
        self.build_client_panel(layout)
        self.build_scan_panel(layout)
        self.connect_actions()

    def build_profile_row(self, layout):
        profile_row = W.QHBoxLayout()
        self.profile = W.QComboBox()
        profile_row.addWidget(
            self.help_label(
                tr("Profile"),
                self.profile,
                tr(
                    "Use a profile when you repeat the same setup. Use Manual configuration to adjust values without loading a profile. Selecting one neither starts the link nor restores the password."
                ),
            )
        )
        profile_row.addWidget(self.profile, 1)
        self.save_profile = W.QPushButton(tr("Save as profile…"))
        profile_row.addWidget(self.save_profile)
        self.language = LanguagePicker(self)
        self.language.failed.connect(self.show_error)
        self.language.notice.connect(self.language_notice)
        profile_row.addWidget(W.QLabel(tr("Language")))
        profile_row.addWidget(self.language)
        layout.addLayout(profile_row)
        self.profile.activated.connect(lambda _: self.select_profile(self.profile.currentData()))
        self.save_profile.clicked.connect(self.save_current_profile)

    def build_connection_form(self):
        self.network = W.QGroupBox(tr("Connection"))
        form = W.QFormLayout(self.network)
        form.setVerticalSpacing(4)
        self.interface = W.QComboBox()
        self.ssid = W.QLineEdit("TCV-Direct")
        self.password = W.QLineEdit()
        self.password.setEchoMode(W.QLineEdit.EchoMode.Password)
        self.band = W.QComboBox()
        self.width = W.QComboBox()
        self.channel = W.QComboBox()
        self.channel.setEditable(True)
        self.channel.setInsertPolicy(W.QComboBox.InsertPolicy.NoInsert)
        self.channel.activated.connect(self.select_channel_candidate)
        self.channel_plans = {}
        self.port = W.QComboBox()
        self.port.setSizeAdjustPolicy(
            W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.port.setMinimumContentsLength(16)
        self.port.activated.connect(self.service_selected)
        dhcp_label = tr("Assign IP automatically")
        self.dhcp = W.QCheckBox(dhcp_label)
        self.dhcp.setChecked(True)
        password_row = W.QWidget()
        password_layout = W.QHBoxLayout(password_row)
        password_layout.setContentsMargins(0, 0, 0, 0)
        self.reveal = W.QPushButton()
        self.reveal.setCheckable(True)
        self.reveal.toggled.connect(self.set_password_visibility)
        self.set_password_visibility(False)
        password_layout.addWidget(self.password, 1)
        password_layout.addWidget(self.reveal)
        self.settings = (
            self.interface,
            self.ssid,
            self.band,
            self.width,
            self.channel,
            self.port,
            self.dhcp,
        )
        service_row = W.QWidget()
        service_layout = W.QHBoxLayout(service_row)
        service_layout.setContentsMargins(0, 0, 0, 0)
        service_layout.addWidget(self.port, 1)
        self.edit_service = W.QPushButton(tr("Edit…"))
        service_layout.addWidget(self.edit_service)
        self.edit_service.clicked.connect(self.edit_ports)
        self.port.currentIndexChanged.connect(
            lambda _: self.edit_service.setVisible(self.custom_choice(self.port.currentData()))
        )
        self.edit_service.hide()
        radio_row = W.QWidget()
        radio_layout = W.QHBoxLayout(radio_row)
        radio_layout.setContentsMargins(0, 0, 0, 0)
        radio_layout.addWidget(self.band, 1)
        radio_layout.addWidget(
            self.help_label(
                tr("Width (MHz)"),
                self.width,
                tr(
                    "Width determines how much spectrum the network uses. Try 80 MHz when there is little interference and you need more capacity. If the link fluctuates or there are many nearby networks, try 40 or 20 MHz. Change one thing at a time and compare stability."
                ),
            )
        )
        radio_layout.addWidget(self.width, 1)
        self.band.setAccessibleName(tr("Band in GHz"))
        self.width.setAccessibleName(tr("Width in MHz"))
        fields = (
            (
                tr("Adapter"),
                self.interface,
                self.interface,
                tr(
                    "Choose which Wi-Fi radio will broadcast the network. Use one marked Free that you do not need for Internet access. If you have several, try the one with the strongest signal where you will use the client."
                ),
            ),
            (
                tr("Wi-Fi name"),
                self.ssid,
                self.ssid,
                tr(
                    "This is the name you will look for on the device that connects. Use one that is easy to recognize and different from your other networks. Changing it does not improve speed."
                ),
            ),
            (
                tr("Password"),
                self.password,
                password_row,
                tr(
                    "Protects access to the network. Use a long key different from your usual network; the QR saves you from typing it on the client. The key is not saved in the profile."
                ),
            ),
            (
                tr("Band (GHz)"),
                self.band,
                radio_row,
                tr(
                    "Start with 5 GHz if you are nearby and want more capacity. Consider 2.4 GHz if the signal drops with distance or obstacles, or if your client does not support 5 GHz. Compare stability where you will use it."
                ),
            ),
            (
                tr("Channel"),
                self.channel,
                self.channel,
                tr(
                    "The channel fixes which part of the band the network transmits on. Start with the one recommended at the place of use. If there are drops, try another block with less overlap and compare; the scan does not measure actual traffic."
                ),
            ),
            (
                tr("Service"),
                self.port,
                service_row,
                tr(
                    "Choose a detected service or a saved port set. Use Custom ports to enter exact TCP/UDP ports for this session or save them as a reusable service."
                ),
            ),
        )
        for label, field, widget, hint in fields:
            form.addRow(self.help_label(label, field, hint), widget)
        dhcp_hint = tr(
            "Leave this enabled if you want the client to receive its address automatically. Disable it only if you prefer to configure it manually with the values shown by the link. This option does not share Internet."
        )
        self.dhcp.setToolTip(dhcp_hint)
        dhcp_row = W.QHBoxLayout()
        dhcp_row.addWidget(self.dhcp)
        dhcp_row.addWidget(self.help_button(dhcp_label, dhcp_hint))
        dhcp_row.addStretch()
        dhcp_widget = W.QWidget()
        dhcp_row.setContentsMargins(0, 0, 0, 0)
        dhcp_widget.setLayout(dhcp_row)
        form.addRow("", dhcp_widget)

    def build_client_panel(self, layout):
        body = W.QHBoxLayout()
        body.addWidget(self.network, 3)
        self.join = W.QGroupBox(tr("Connect the tablet"))
        join = W.QVBoxLayout(self.join)
        self.join_hint = W.QLabel(self.inactive_join_hint())
        self.join_hint.setWordWrap(True)
        join.addWidget(self.join_hint)
        self.endpoint = W.QLabel()
        self.endpoint.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse)
        join.addWidget(self.endpoint)
        self.qr = W.QPushButton(tr("Show QR"))
        join.addWidget(self.qr)
        self.qr_panel = W.QWidget()
        qr_layout = W.QVBoxLayout(self.qr_panel)
        qr_layout.setContentsMargins(0, 0, 0, 16)
        qr_layout.setSpacing(8)
        qr_layout.setSizeConstraint(W.QLayout.SizeConstraint.SetMinimumSize)
        self.qr_image = W.QLabel()
        self.qr_image.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
        self.qr_image.hide()
        qr_layout.addWidget(self.qr_image, alignment=C.Qt.AlignmentFlag.AlignHCenter)

        self.qr_panel.hide()
        join.addWidget(self.qr_panel)
        join.addStretch()
        body.addWidget(self.join, 2)
        layout.addLayout(body)

    def build_scan_panel(self, layout):
        tools = W.QHBoxLayout()
        self.scan = W.QPushButton(tr("Scan channels"))
        self.action = W.QPushButton(tr("Activate"))
        self.action.setDefault(True)
        self.action.setObjectName("primary")
        self.recommend_button = W.QPushButton(tr("Select recommended"))
        tools.addWidget(self.scan)
        tools.addWidget(self.recommend_button)
        tools.addStretch()
        tools.addWidget(self.action)
        layout.addLayout(tools)
        self.summary = W.QLabel(tr("Scanning adapters…"))
        self.summary.setObjectName("scanSummary")
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.summary)
        self.error = W.QPlainTextEdit()
        self.error.setObjectName("errorMessage")
        self.error.setReadOnly(True)
        self.error.setFrameShape(W.QFrame.Shape.NoFrame)
        self.error.setFixedHeight(3 * self.error.fontMetrics().lineSpacing() + 10)
        policy = self.error.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.error.setSizePolicy(policy)
        self.error.hide()
        layout.addWidget(self.error)
        scan_hint = tr(
            "Each list shows blocks for its band and width. Before the colon is the primary. A lower overlap index is better within the same band and width. Overlapping BSS counts detected Wi-Fi transmitters used by the estimate. Neither metric measures airtime or verifies activation."
        )
        self.details = W.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setFixedHeight(self.details_height)
        self.details.setPlainText(tr("No results yet. Press Scan channels."))
        self.details.setToolTip(scan_hint)
        layout.addWidget(self.help_label(tr("Scan details"), self.details, scan_hint))
        layout.addWidget(self.details)
        layout.addStretch()
        self.qr.setToolTip(
            tr(
                "Show or hide the QR code of the active Wi-Fi network. The QR contains the password."
            )
        )
        self.scan.setToolTip(
            tr("Scans channels on the free radio and refreshes detected services.")
        )
        self.recommend_button.setToolTip(
            tr(
                "Scans the radio and applies a compatible band, width and channel. It does not activate the link or save the profile."
            )
        )
        self.save_profile.setToolTip(
            tr("Saves current settings under a name, without the Wi-Fi password.")
        )
        self.statusBar().showMessage(tr("Checking status…"))

    def connect_actions(self):
        self.scan.clicked.connect(lambda: self.inventory(True))
        self.action.clicked.connect(self.toggle)
        self.qr.clicked.connect(self.show_qr)
        self.recommend_button.clicked.connect(
            lambda: self.inventory(True, apply_recommendation=True)
        )
        self.interface.currentIndexChanged.connect(lambda _: self.capabilities())
        self.band.currentIndexChanged.connect(lambda _: self.widths())
        self.width.currentIndexChanged.connect(lambda _: self.channels())
        self.setup_tray()
        try:
            self.refresh_profiles(profiles.load())
        except (ValueError, OSError) as exc:
            self.summary.setText(str(exc))
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(3500)
        self.update_buttons()
        C.QTimer.singleShot(0, lambda: self.inventory(True))

    def inactive_join_hint(self):
        return tr("Activate the link to show the QR code and how to connect the client.")

    def help_label(self, text, field, hint):
        widget = W.QWidget()
        row = W.QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)
        label = W.QLabel(text)
        label.setBuddy(field)
        label.setToolTip(hint)
        field.setToolTip(hint)
        row.addWidget(label)
        row.addWidget(self.help_button(text, hint))
        row.addStretch()
        return widget

    def help_button(self, text, hint):
        return HelpHint(text, hint)

    def fit_content(self, preferred=None):
        self.centralWidget().layout().activate()
        self.layout().activate()
        target = max(self.initial_height, self.minimumSizeHint().height(), preferred or 0)
        if self.height() != target:
            self.resize(self.size().width(), target)

    def run(self, fn, callback):
        if self.job:
            return
        self.clear_error()
        self.generation += 1
        job = Job(fn, self)
        self.job = job
        self.update_buttons()
        job.result.connect(lambda result, error: self.finished(callback, result, error))
        job.finished.connect(job.deleteLater)
        job.start()

    def finished(self, callback, result, error):
        self.job = None
        if error:
            self.statusBar().showMessage(error)
            self.show_error(error)
        else:
            callback(result)
        self.update_buttons()

    def update_buttons(self):
        active = bool(self.current.get("active"))
        for field in self.settings:
            field.setEnabled(not self.job and not active)
        self.edit_service.setEnabled(not self.job and not active)
        self.password.setReadOnly(bool(self.job) or active)
        self.reveal.setEnabled(not self.job and (not active or bool(self.active_key)))
        self.scan.setEnabled(not self.job and not active)
        self.recommend_button.setEnabled(self.scan.isEnabled())
        self.profile.setEnabled(not self.job and not active)
        self.save_profile.setEnabled(not self.job and not active)
        self.action.setText(tr("Stop") if active or "ssid" in self.current else tr("Activate"))
        self.action.setEnabled(not self.job)
        self.qr.setEnabled(not self.job and active and bool(self.active_key))
        if self.tray:
            self.tray_start.setEnabled(not self.job and not active and "ssid" not in self.current)
            self.tray_stop.setEnabled(not self.job and (active or "ssid" in self.current))
            self.tray_profiles.setEnabled(not self.job and not active)
            self.tray_exit.setEnabled(not self.job)
            self.tray.setToolTip(
                tr("TCV Direct · link active") if active else tr("TCV Direct · link inactive")
            )

    def poll(self):
        if self.job or self.status_job:
            return
        generation = self.generation
        job = Job(self.client.status, self)
        self.status_job = job
        job.result.connect(lambda result, error: self.status_received(generation, result, error))
        job.finished.connect(job.deleteLater)
        job.start()

    def status_received(self, generation, result, error):
        self.status_job = None
        # Ignore results superseded by a user action, including Start and Stop.
        if generation != self.generation or self.job:
            return
        if error:
            self.statusBar().showMessage(error)
        elif (
            result == self.current
            and self.state_message
            and self.statusBar().currentMessage() == self.state_message
        ):
            return
        else:
            self.display_status(result)
            self.update_buttons()

    def set_link_state(self, message):
        self.state_message = message
        self.statusBar().showMessage(message)

    def display_status(self, s):
        self.current = s
        if not s.get("active"):
            if self.active_key:
                self.reveal.setChecked(False)
                self.password.clear()
            self.active_key = ""
            self.active_ssid = ""
            self.endpoint.clear()
            self.join_hint.setText(self.inactive_join_hint())
            self.hide_qr()
            self.set_link_state(
                tr("Link inactive") if "ssid" not in s else tr("Incomplete session · press Stop")
            )
            return
        if self.active_ssid != s.get("ssid"):
            if self.active_key:
                self.reveal.setChecked(False)
                self.password.clear()
            self.active_key = ""
            self.hide_qr()
        ready = s.get("rules_present") == s.get("rules_expected") and (
            not s.get("dhcp") or s.get("dhcp_running")
        )
        state = (
            (
                tr("Device connected to Wi-Fi")
                if s.get("stations")
                else tr("Network ready · waiting for device")
            )
            if ready
            else tr("Incomplete link · check DHCP and rules")
        )
        self.set_link_state(state)
        if s.get("artemis"):
            self.endpoint.setText(tr("Artemis: {address}", address=s["artemis"]))
        elif s.get("service") == "steam":
            self.endpoint.setText(tr("Open Steam Link on the tablet."))
        else:
            self.endpoint.setText(
                tr("Local host: {address}", address=s.get("gateway", "10.77.77.1"))
            )
        if self.active_key:
            hint = (
                tr("Scan the Wi-Fi QR code. The IP is assigned automatically.")
                if s.get("dhcp")
                else tr("Tablet static IP: {ip}.", ip=s.get("client_ip", ""))
            )
        else:
            hint = tr("Link active. The QR code is only available in the window that activated it.")
        self.join_hint.setText(hint)
        self.summary.setText(
            tr(
                "{ssid} · channel {channel} · {width} MHz",
                ssid=s.get("ssid", ""),
                channel=s.get("channel"),
                width=s.get("width_mhz"),
            )
        )

    def inventory(self, scan=False, *, apply_recommendation=False):
        old = self.interface.currentData()
        port = self.port.currentData()

        def fetch():
            devices = self.host.adapters()
            listeners = self.host.streaming_hosts()
            iface = (
                old
                if any(row[0] == old and row[2] for row in devices)
                else next((row[0] for row in devices if row[2] and row[3]), None)
            )
            free = any(dev == iface and idle for dev, _, _, idle in devices)
            result = self.radio_inventory(iface, scan and free, apply_recommendation)
            return devices, listeners, iface, result, self.host.has_steam()

        def loaded(data):
            devices, listeners, iface, result, steam = data
            self.interface.blockSignals(True)
            self.interface.clear()
            for dev, product, ap, idle in devices:
                self.interface.addItem(
                    f"{product} ({dev}) · "
                    + (tr("Free") if ap and idle else tr("In use") if ap else tr("No AP")),
                    dev,
                )
            self.interface.setCurrentIndex(self.interface.findData(iface))
            self.interface.blockSignals(False)
            self.port.clear()
            for item in listeners:
                self.port.addItem(f"{item.program.title()} · {item.port}", item.port)
            if steam:
                self.port.addItem(
                    tr("Steam Remote Play / Steam Link · UDP 27031, 27036 · TCP 27036, 27037"),
                    "steam",
                )
            try:
                self.service_presets = saved_services.load()
            except (ValueError, OSError) as exc:
                self.service_presets = {}
                self.show_error(str(exc))
            for name in sorted(self.service_presets, key=str.casefold):
                self.add_service_preset_item(name)
            self.port.addItem(tr("Custom ports…"), "custom")
            i = self.port.findData(port)
            if i >= 0:
                self.port.setCurrentIndex(i)
            elif port is not None or len(listeners) + int(steam) != 1:
                self.port.setCurrentIndex(-1)
            radio, plans, scanned, selected = result
            self.load_radio_inventory(radio, plans, scanned)
            if selected:
                b, w = selected
                self.band.setCurrentText(b)
                self.width.setCurrentText(str(w))
            if selected:
                channel = plans[selected][0].channel
                self.channel.setEditText(str(channel))
                self.refresh_profiles(self.saved_profiles)
                self.summary.setText(
                    tr(
                        "Last recommendation: {band} GHz · {width} MHz · channel {channel}.",
                        band=b,
                        width=w,
                        channel=channel,
                    )
                    + " "
                    + tr("Activate uses the values currently shown in Connection.")
                )
            self.poll()

        self.run(fetch, loaded)

    def radio_inventory(self, iface, scan, apply_recommendation=False):
        if apply_recommendation and not scan:
            raise ValueError(tr("Select a free Wi-Fi adapter to look for recommendations"))
        if not iface:
            return {}, {}, False, None
        raw = self.host.phy(iface)
        radio = self.host.radio_capabilities(iface, phy=raw)
        options = {band: row["selectable_widths_mhz"] for band, row in radio.items()}
        phy = parse_phy(raw)
        neighbors = self.host.scan_neighbors(iface) if scan else []
        plans = {
            (band, width): rank(phy, neighbors, band, width)
            for band, widths in options.items()
            for width in widths
        }
        selected = recommend(phy, neighbors, options)[:2] if apply_recommendation else None
        return radio, plans, scan, selected

    def load_radio_inventory(self, radio, plans, scanned, _selected=None):
        self.channel_plans = plans
        self.set_radio(radio)
        self.show_scan(plans, scanned, radio)

    def capabilities(self):
        dev = self.interface.currentData()
        if dev:

            def fetch():
                free = any(
                    name == dev and ap and idle for name, _, ap, idle in self.host.adapters()
                )
                return self.radio_inventory(dev, free)

            self.run(fetch, lambda result: self.load_radio_inventory(*result))

    def set_radio(self, radio):
        self.options = {band: row["selectable_widths_mhz"] for band, row in radio.items()}
        old = self.band.currentText()
        self.band.blockSignals(True)
        self.band.clear()
        self.band.addItems(
            [b for b in sorted(self.options, key=float, reverse=True) if self.options[b]]
        )
        self.band.setCurrentText(old)
        self.band.blockSignals(False)
        self.widths()
        self.summary.setText(
            tr(
                "Choose a channel or press Scan channels.",
            )
        )

    def widths(self):
        old = self.width.currentText()
        opts = getattr(self, "options", {}).get(self.band.currentText(), ())
        self.width.blockSignals(True)
        self.width.clear()
        self.width.addItems([str(w) for w in reversed(opts)])
        self.width.setCurrentText(old)
        self.width.blockSignals(False)
        self.channels()

    def channels(self):
        old = self.channel.currentText()
        self.channel.clear()
        width = self.width.currentText()
        if width.isdecimal():
            for row in self.channel_plans.get((self.band.currentText(), int(width)), ()):
                for primary in (row.channel, *(n for n in row.primaries if n != row.channel)):
                    rest = " / ".join(str(n) for n in row.block if n != primary)
                    self.channel.addItem(f"{primary}: {rest}" if rest else str(primary), primary)
        self.channel.setEditText(old)

    def select_channel_candidate(self, index):
        primary = self.channel.itemData(index)
        if primary is not None:
            self.channel.setEditText(str(primary))

    def show_scan(self, plans, scanned, radio):
        self.summary.setText(
            tr("Scan complete. Candidates are verified only when you activate the link.")
            if scanned
            else tr("No live scan. Listed candidates are based on radio capabilities only.")
        )
        sections = []
        for (band, width), rows in plans.items():
            if not rows:
                continue
            section = [f"{band} GHz · {width} MHz"]
            for row in rows:
                block = " / ".join(map(str, row.block))
                primaries = ", ".join(map(str, row.primaries))
                section.append(
                    tr(
                        "Block {block} · primaries {primaries} · suggested {primary} · overlap index {score} · overlapping BSS {count}",
                        block=block,
                        primaries=primaries,
                        primary=row.channel,
                        score=f"{row.score:.3f}",
                        count=row.visible,
                    )
                    if scanned
                    else tr(
                        "Block {block} · primaries {primaries}", block=block, primaries=primaries
                    )
                )
            sections.append("\n".join(section))
        inventory = [tr("Radio capabilities (reported, not verified)")]
        for band, data in radio.items():
            inventory.append(
                tr(
                    "{band} GHz · {reported} frequencies · {allowed} AP candidates · reported widths: {widths} · selectable widths: {selectable} MHz",
                    band=band,
                    reported=data["channels_reported"],
                    allowed=data["channels_ap_candidates"],
                    widths=", ".join(map(str, data["widths_reported_mhz"])) or "—",
                    selectable=", ".join(map(str, data["selectable_widths_mhz"])) or "—",
                )
            )
            if "activation_policy" in data["limitations"]:
                inventory.append(
                    tr("Some reported modes are not enabled for activation in this release.")
                )
            if "channel_restrictions" in data["limitations"]:
                inventory.append(
                    tr(
                        "Some frequencies are restricted or no complete eligible block is available."
                    )
                )
        self.details.setPlainText("\n\n".join(["\n".join(inventory), *sections]))

    def request_from_form(self):
        choice = self.port.currentData()
        if choice is None:
            raise ValueError(tr("Select a service"))

        service = (
            "sunshine"
            if isinstance(choice, int)
            else "custom"
            if self.custom_choice(choice)
            else choice
        )
        ports = self.ports_for_choice(choice)
        req = Request(
            self.interface.currentData() or "",
            self.ssid.text(),
            self.band.currentText(),
            int(self.channel.currentText()),
            int(self.width.currentText()),
            choice if service == "sunshine" else 0,
            self.dhcp.isChecked(),
            service,
            ports,
        )
        req.validate()
        return req

    def language_notice(self, message):
        W.QMessageBox.information(self, tr("Language"), message)

    def show_error(self, message):
        self.error.setPlainText(error_text(message))
        self.error.show()

    def clear_error(self):
        self.error.clear()
        self.error.hide()

    @staticmethod
    def custom_choice(choice):
        return isinstance(choice, str) and (choice == "custom" or choice.startswith("saved:"))

    def ports_for_choice(self, choice):
        if choice == "custom":
            return self.custom
        if self.custom_choice(choice):
            return self.service_presets[choice.removeprefix("saved:")]
        return ()

    def add_service_preset_item(self, name, index=None):
        if index is None:
            index = self.port.count()
        self.port.insertItem(index, tr("{name} (saved)", name=name), "saved:" + name)
        self.port.setItemData(
            index, ", ".join(self.service_presets[name]), C.Qt.ItemDataRole.ToolTipRole
        )

    def service_selected(self, _index):
        if self.port.currentData() == "custom":
            self.edit_ports()

    def edit_ports(self):
        choice = self.port.currentData()
        original = (
            choice.removeprefix("saved:")
            if self.custom_choice(choice) and choice != "custom"
            else None
        )
        sheet = W.QDialog(self)
        sheet.setWindowTitle(
            tr("Edit saved service") if original is not None else tr("Custom ports")
        )
        layout = W.QVBoxLayout(sheet)
        name_field = W.QLineEdit(original or "")
        if original is not None:
            name_row = W.QFormLayout()
            name_row.addRow(tr("Service name:"), name_field)
            name_field.setAccessibleName(tr("Service name:"))
            layout.addLayout(name_row)
        hint = W.QLabel(
            tr(
                "Type or paste the ports. Separate them with lines, commas or semicolons. To remove one, delete it from the text."
            )
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        editor = W.QPlainTextEdit("\n".join(self.ports_for_choice(choice)))
        editor.setAccessibleName(tr("TCP and UDP ports"))
        editor.setPlaceholderText("TCP/48984\nTCP/48989\nUDP 48998")
        editor.setTabChangesFocus(True)
        layout.addWidget(editor)
        sheet.resize(390, 235)
        message = W.QLabel()
        message.setObjectName("errorMessage")
        message.setWordWrap(True)
        layout.addWidget(message)
        buttons = W.QDialogButtonBox(
            W.QDialogButtonBox.StandardButton.Save | W.QDialogButtonBox.StandardButton.Cancel
        )
        layout.addWidget(buttons)

        use = buttons.button(W.QDialogButtonBox.StandardButton.Save)
        use.setText(tr("Save changes") if original is not None else tr("Use these ports"))
        save_as = buttons.addButton(
            tr("Save as service…"), W.QDialogButtonBox.ButtonRole.ActionRole
        )

        def parsed():
            try:
                return parse_custom_text(editor.toPlainText())
            except ValueError as exc:
                message.setText(error_text(str(exc)))
                editor.setFocus()
                return None

        def finish(choice):
            self.port.setCurrentIndex(self.port.findData(choice))
            self.clear_error()
            sheet.accept()

        def refresh_saved_items():
            for index in reversed(range(self.port.count())):
                value = self.port.itemData(index)
                if self.custom_choice(value) and value != "custom":
                    self.port.removeItem(index)
            for name in sorted(self.service_presets, key=str.casefold):
                self.add_service_preset_item(name, self.port.findData("custom"))

        def use_ports():
            ports = parsed()
            if ports is not None:
                self.custom = ports
                finish("custom")

        def save_service(*, update=False):
            ports = parsed()
            if ports is None:
                return
            if update:
                name = name_field.text()
            else:
                name, accepted = W.QInputDialog.getText(
                    sheet, tr("Save as service…"), tr("Service name:")
                )
                if not accepted:
                    return
            try:
                self.service_presets = saved_services.save(
                    name, ports, original=original if update else None
                )
            except (ValueError, OSError) as exc:
                message.setText(error_text(str(exc)))
                return
            name = name.strip()
            refresh_saved_items()
            finish("saved:" + name)

        def delete_service():
            answer = W.QMessageBox.question(
                sheet,
                tr("Delete saved service"),
                tr(
                    "Delete {name} from saved services? Existing connection profiles will keep their ports.",
                    name=original,
                ),
                W.QMessageBox.StandardButton.Yes | W.QMessageBox.StandardButton.No,
                W.QMessageBox.StandardButton.No,
            )
            if answer != W.QMessageBox.StandardButton.Yes:
                return
            try:
                self.service_presets = saved_services.remove(original)
            except (ValueError, OSError) as exc:
                message.setText(error_text(str(exc)))
                return
            refresh_saved_items()
            finish(None)

        if original is not None:
            delete = buttons.addButton(
                tr("Delete saved service"), W.QDialogButtonBox.ButtonRole.DestructiveRole
            )
            delete.clicked.connect(delete_service)
        buttons.accepted.connect(
            use_ports if original is None else lambda: save_service(update=True)
        )
        save_as.clicked.connect(lambda: save_service())
        buttons.rejected.connect(sheet.reject)
        sheet.exec()
        sheet.deleteLater()

    def toggle(self):
        self.clear_error()
        if self.current.get("active") or "ssid" in self.current:
            self.statusBar().showMessage(tr("Stopping…"))
            self.run(self.client.stop, self.stopped)
            return
        try:
            req = self.request_from_form()
        except (ValueError, TypeError) as exc:
            if not self.isVisible():
                self.open_window()
            self.show_error(str(exc))
            return
        secret = self.password.text()
        if not secret:
            self.open_window()
            self.password.setFocus()
            self.show_error(tr("Enter the Wi-Fi password and press Activate."))
            return
        self.reveal.setChecked(False)

        def started(s):
            self.active_key = secret
            self.active_ssid = s.get("ssid")
            self.display_status(s)

        self.statusBar().showMessage(tr("Activating…"))
        self.run(lambda: self.client.start(req, secret), started)

    def stopped(self, s):
        self.display_status(s)
        self.summary.setText(tr("The link stopped. You can activate it again."))

    def set_password_visibility(self, visible):
        self.password.setEchoMode(
            W.QLineEdit.EchoMode.Normal if visible else W.QLineEdit.EchoMode.Password
        )
        self.reveal.setText(tr("Hide") if visible else tr("Show"))
        self.reveal.setAccessibleName(
            tr("Hide Wi-Fi password") if visible else tr("Show Wi-Fi password")
        )

    def hide_qr(self):
        self.join_hint.setMinimumHeight(0)
        self.qr_image.clear()
        self.qr_image.hide()

        self.qr.setText(tr("Show QR"))
        self.qr_panel.hide()

    def show_qr(self):
        if self.qr_image.isVisible():
            self.hide_qr()
            return
        try:
            rows = matrix(self.current["ssid"], self.active_key)
        except (ValueError, RuntimeError, KeyError) as exc:
            self.show_error(str(exc))
            return
        scale = max(3, 156 // len(rows))
        image = G.QImage(scale * len(rows), scale * len(rows), G.QImage.Format.Format_RGB32)
        image.fill(C.Qt.GlobalColor.white)
        painter = G.QPainter(image)
        for y, row in enumerate(rows):
            for x, cell in enumerate(row):
                if cell:
                    painter.fillRect(x * scale, y * scale, scale, scale, C.Qt.GlobalColor.black)
        painter.end()
        self.qr_image.setPixmap(G.QPixmap.fromImage(image))
        self.qr_image.setFixedSize(image.size())
        self.qr_image.show()

        self.qr_panel.show()
        self.qr.setText(tr("Hide QR"))
        # A wrapped label's minimum size does not reserve all its lines.
        self.join_hint.setMinimumHeight(
            max(0, self.join_hint.heightForWidth(self.join_hint.width()))
        )
        self.fit_content(self.height())

    def tray_available(self):
        return W.QSystemTrayIcon.isSystemTrayAvailable()

    def setup_tray(self):
        if not self.tray_available():
            return
        icon = G.QIcon.fromTheme(
            "org.tcv.Direct1", G.QIcon("/usr/share/icons/hicolor/scalable/apps/org.tcv.Direct1.svg")
        )
        if icon.isNull():
            icon = self.style().standardIcon(W.QStyle.StandardPixmap.SP_ComputerIcon)
        self.setWindowIcon(icon)
        self.tray = W.QSystemTrayIcon(icon, self)
        menu = W.QMenu(self)
        self.tray_start = menu.addAction(tr("Activate link"), self.toggle)
        self.tray_stop = menu.addAction(tr("Deactivate link"), self.toggle)
        self.tray_status = menu.addAction(tr("Show status"), self.show_from_tray)
        self.tray_profiles = menu.addMenu(tr("Select profile"))
        self.tray_profiles.menuAction().setVisible(False)
        menu.addSeparator()
        self.tray_open = menu.addAction(tr("Open TCV Direct"), self.open_window)
        menu.addSeparator()
        self.tray_exit = menu.addAction(tr("Exit TCV Direct"), self.exit_from_tray)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()

    def tray_activated(self, reason):
        if reason in (
            W.QSystemTrayIcon.ActivationReason.Trigger,
            W.QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_window()

    def open_window(self):
        was_hidden = not self.isVisible() or self.isMinimized()
        self.showNormal()
        if was_hidden:
            self.place_near_tray()
        self.raise_()
        self.activateWindow()

    def place_near_tray(self):
        app = W.QApplication.instance()
        if app.platformName().startswith("wayland"):
            return
        anchor = self.tray.geometry() if self.tray else C.QRect()
        screen = app.screenAt(anchor.center()) if anchor.isValid() else None
        screen = screen or self.screen() or app.primaryScreen()
        if not screen:
            return
        area = screen.availableGeometry()
        size = self.frameGeometry().size()
        margin = 10
        x = (
            anchor.right() - size.width() + 1
            if anchor.isValid()
            else area.right() - size.width() - margin + 1
        )
        y = (
            anchor.top() - size.height() - margin
            if anchor.isValid() and anchor.center().y() > area.center().y()
            else area.bottom() - size.height() - margin + 1
        )
        self.move(
            max(area.left(), min(x, area.right() - size.width() + 1)),
            max(area.top(), min(y, area.bottom() - size.height() + 1)),
        )

    def show_from_tray(self):
        self.open_window()
        self.poll()

    def refresh_profiles(self, data, selected=None):
        self.saved_profiles = data
        self.profile.clear()
        self.profile.addItem(tr("Manual configuration"), None)
        if self.tray:
            self.tray_profiles.clear()
            self.tray_profiles.menuAction().setVisible(bool(data))
        for label in sorted(data, key=str.casefold):
            self.profile.addItem(label, label)
            if self.tray:
                action = self.tray_profiles.addAction(label)
                action.setCheckable(True)
                action.setChecked(label == selected)
                action.triggered.connect(lambda _checked, name=label: self.select_profile(name))
        self.profile.setCurrentIndex(max(0, self.profile.findData(selected)))

    def select_profile(self, label):
        if not label:
            self.refresh_profiles(self.saved_profiles)
            return
        try:
            settings = profiles.with_defaults(self.saved_profiles[label])
            req = Request(**settings)
            req.validate()
            index = self.interface.findData(req.interface)
            if index < 0:
                raise ValueError(tr("Adapter unavailable: {interface}", interface=req.interface))
        except (ValueError, TypeError, KeyError) as exc:
            self.refresh_profiles(self.saved_profiles)
            self.open_window()
            self.summary.setText(tr("Could not load profile: {error}", error=exc))
            return

        same_adapter = self.interface.currentData() == req.interface

        def apply(result):
            radio, plans, scanned, _ = result
            if req.width not in radio.get(req.band, {}).get("selectable_widths_mhz", ()):
                self.refresh_profiles(self.saved_profiles)
                self.open_window()
                self.summary.setText(tr("The radio does not advertise the saved width."))
                return
            self.interface.blockSignals(True)
            self.interface.setCurrentIndex(index)
            self.interface.blockSignals(False)
            if same_adapter:
                self.set_radio(radio)
            else:
                self.load_radio_inventory(radio, plans, scanned)
            self.band.setCurrentText(req.band)
            self.width.setCurrentText(str(req.width))
            self.channel.setEditText(str(req.channel))
            choice = req.port if req.service == "sunshine" else req.service
            port_index = self.port.findData(choice)
            self.port.setCurrentIndex(port_index)
            self.custom = tuple(req.ports) if req.service == "custom" else self.custom
            self.ssid.setText(req.name)
            self.dhcp.setChecked(req.dhcp)
            self.reveal.setChecked(False)
            self.password.clear()
            self.refresh_profiles(self.saved_profiles, label)
            self.summary.setText(
                tr("Profile selected: {profile}. The link has not been activated.", profile=label)
            )
            if port_index < 0:
                self.show_error(
                    tr(
                        "The saved service was not detected. Refresh the scan or choose another service."
                    )
                )

        self.run(lambda: self.radio_inventory(req.interface, False), apply)

    def save_current_profile(self):
        try:
            req = self.request_from_form()
        except (ValueError, TypeError) as exc:
            self.show_error(str(exc))
            return
        label, ok = W.QInputDialog.getText(
            self, tr("Save profile"), tr("Profile name:"), text=self.profile.currentData() or ""
        )
        if not ok:
            return
        label = label.strip()
        if (
            label in self.saved_profiles
            and W.QMessageBox.question(
                self, tr("Save profile"), tr("Replace the existing profile?")
            )
            != W.QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.refresh_profiles(profiles.put(label, req), label)
        except (ValueError, OSError) as exc:
            self.show_error(str(exc))
            return
        self.summary.setText(
            tr("Profile saved: {profile}. The password was not saved.", profile=label)
        )

    def hide_to_tray(self):
        self.reveal.setChecked(False)
        self.hide_qr()
        self.hide()

    def changeEvent(self, event):
        super().changeEvent(event)
        if (
            event.type() == C.QEvent.Type.WindowStateChange
            and self.isMinimized()
            and self.tray
            and self.tray_available()
        ):
            C.QTimer.singleShot(0, self.hide_if_minimized)

    def hide_if_minimized(self):
        if self.isMinimized() and self.tray and self.tray_available():
            self.hide_to_tray()

    def exit_from_tray(self):
        if self.job:
            return
        if self.current.get("active") or "ssid" in self.current:
            self.open_window()
            if (
                W.QMessageBox.question(self, tr("Exit TCV Direct"), tr("Stop the link and exit?"))
                != W.QMessageBox.StandardButton.Yes
            ):
                return

            def stopped_and_exit(result):
                self.stopped(result)
                self.complete_exit()

            self.run(self.client.stop, stopped_and_exit)
        else:
            self.complete_exit()

    def complete_exit(self):
        self.exiting = True
        self.timer.stop()
        if self.tray:
            self.tray.hide()
        self.hide_to_tray()
        self.password.clear()
        self.active_key = ""
        self.finish_when_idle()

    def finish_when_idle(self):
        if any(job.isRunning() for job in self.findChildren(Job)):
            C.QTimer.singleShot(25, self.finish_when_idle)
            return
        self.close()
        W.QApplication.instance().quit()

    def closeEvent(self, event):
        if not self.exiting and self.tray and self.tray_available():
            event.ignore()
            self.hide_to_tray()
            return
        if any(job.isRunning() for job in self.findChildren(Job)):
            event.ignore()
            return
        if (
            self.current.get("active")
            and W.QMessageBox.question(
                self, tr("Link active"), tr("Closing does not stop the hotspot. Close anyway?")
            )
            != W.QMessageBox.StandardButton.Yes
        ):
            event.ignore()
            return
        event.accept()


def main():
    import os

    configure()
    if os.geteuid() == 0:
        raise SystemExit(tr("The window must be started as a regular user."))
    app = W.QApplication(sys.argv)
    app.setDesktopFileName("org.tcv.Direct1")
    apply_medianoche(app)
    window = Window()
    window.open_window()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
