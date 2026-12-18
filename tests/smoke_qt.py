"""Offscreen smoke for Qt; the network is simulated, widgets are native."""

from os import environ
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6 import QtTest
from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, QTimer
from PySide6.QtGui import QEnterEvent

from tcv_direct.discovery import Listener
from tcv_direct.i18n import configure, tr
from tcv_direct.linux import LinuxHost
from tcv_direct.profiles import profile_path
from tcv_direct.qt_window import HelpHint, Window
from tcv_direct.radio import Neighbor
from tcv_direct.saved_services import load as load_services
from tcv_direct.saved_services import service_path
from tcv_direct.theme import apply_medianoche


class Radio:
    scans = 0

    def has_steam(self):
        return True

    def adapters(self):
        return [("wlp4s0", "MediaTek RZ608", True, True)]

    def streaming_hosts(self):
        return [Listener("sunshine", 1, 48989)]

    def radio_capabilities(self, iface, **kwargs):
        return LinuxHost().radio_capabilities(iface, **kwargs)

    def phy(self, iface):
        return (
            " * AP\nBand 1:\n * 2412 MHz [1]\nBand 2:\n HT20/HT40\n VHT Capabilities\n"
            " * 5745 MHz [149]\n * 5765 MHz [153]\n * 5785 MHz [157]\n * 5805 MHz [161]\n"
            "Band 4:\n HE Iftypes: AP\n HE40/HE80/5GHz\n * 5955 MHz [1] (no IR)"
        )

    def scan_neighbors(self, iface):
        self.scans += 1
        return [Neighbor(5785, 90)]


class Client:
    active = False

    def status(self):
        return (
            dict(
                active=True,
                ssid="TCV-Direct",
                interface="wlp4s0",
                channel=36,
                width_mhz=80,
                dhcp=True,
                dhcp_running=True,
                stations=0,
                rules_present=5,
                rules_expected=5,
                artemis="10.77.77.1:48989",
                gateway="10.77.77.1",
            )
            if self.active
            else {"active": False}
        )

    def start(self, r, secret):
        if r.service == "custom":
            raise RuntimeError("custom denied: tcp/8001.")
        assert r.channel == 36
        self.last_request = r
        self.active = True
        return self.status()

    def stop(self):
        self.active = False
        return self.status()


class TrayWindow(Window):
    def tray_available(self):
        return True  # Offscreen Qt has no desktop tray host.


def main():
    with TemporaryDirectory() as config, patch.dict(environ, {"XDG_CONFIG_HOME": config}):
        configure()
        check_window()


def check_window():
    app = W.QApplication([])
    apply_medianoche(app)
    assert app.palette().window().color().name() == "#161d2c"
    w = TrayWindow(Radio(), Client())
    w.show()

    def idle():
        for _ in range(80):
            QtTest.QTest.qWait(25)
            if not w.job:
                return
        raise RuntimeError("worker still busy")

    idle()
    assert w.interface.currentData() == "wlp4s0"
    assert w.language.findData("es") >= 0 and w.language.findData("en") >= 0
    assert w.language.currentData() == environ.get("TCV_DIRECT_LANG", "en")
    assert w.action.text() == ("Activar" if w.language.currentData() == "es" else "Activate")
    helps = w.findChildren(HelpHint)
    assert len(helps) == 10 and all(b.accessibleDescription() for b in helps)
    with patch.object(W.QToolTip, "showText") as info:
        for b in helps:
            app.sendEvent(b, QEnterEvent(QPointF(), QPointF(), QPointF()))
            assert " ".join(info.call_args.args[1].split()) == b.accessibleDescription()
    assert w.band.findText("6") == -1 and "6 GHz" in w.details.toPlainText()
    assert w.details.isVisible() and w.host.scans == 1 and not w.client.active
    assert (
        tr(
            "Block {block} · primaries {primaries} · suggested {primary} · overlap index {score} · overlapping BSS {count}",
            block="149 / 153 / 157 / 161",
            primaries="149, 153, 157, 161",
            primary=149,
            score="0.810",
            count=1,
        )
        in w.details.toPlainText()
    )
    assert all(f"5 GHz · {width} MHz" in w.details.toPlainText() for width in (20, 40, 80))
    for width, example in ((20, "149"), (40, "149: 153"), (80, "149: 153 / 157 / 161")):
        w.width.setCurrentText(str(width))
        assert w.channel.itemText(w.channel.findData(149)) == example
    assert w.host.scans == 1 and not w.channel.currentText()
    index = w.channel.findData(153)
    w.channel.setCurrentIndex(index)
    w.channel.activated.emit(index)
    assert w.channel.currentText() == "153"
    initial_height = w.height()
    form_size = w.network.size()
    w.show_error("Diagnostic detail " * 100)
    QtTest.QTest.qWait(30)
    assert w.network.size() == form_size, "A long error must not resize Connection"
    w.clear_error()
    assert w.port.findData("steam") >= 0 and w.port.itemData(w.port.count() - 1) == "custom"
    w.channel.setEditText("36")
    w.port.setCurrentIndex(w.port.findData(48989))
    assert w.port.findData("sunshine-manual") < 0 and w.request_from_form().port == 48989
    w.channel.setEditText("36")
    w.port.setCurrentIndex(-1)
    w.action.click()
    assert w.error.isVisible() and tr("Select a service") in w.error.toPlainText()
    w.port.setCurrentIndex(w.port.findData("custom"))
    w.action.click()
    assert w.error.isVisible() and "16" in w.error.toPlainText()

    def fill_sheet():
        sheet = app.activeModalWidget()
        field = sheet.findChild(W.QPlainTextEdit)
        save = sheet.findChild(W.QDialogButtonBox).button(W.QDialogButtonBox.StandardButton.Save)
        field.setPlainText("48989")
        save.click()
        assert (
            sheet.isVisible()
            and not w.custom
            and "48989" in sheet.findChild(W.QLabel, "errorMessage").text()
        )
        field.clear()
        app.clipboard().setText("tcp/8001\nTCP/48989, UDP 48998; udp/49000")
        field.paste()
        save.click()

    QTimer.singleShot(0, fill_sheet)
    w.edit_ports()
    assert w.custom == ("tcp/8001", "tcp/48989", "udp/48998", "udp/49000")
    assert not service_path().exists() and not profile_path().exists()

    def save_named():
        sheet = app.activeModalWidget()
        sheet.findChild(W.QPlainTextEdit).setPlainText("TCP/8001\nUDP/9000")
        buttons = sheet.findChild(W.QDialogButtonBox).buttons()
        next(button for button in buttons if button.text() == tr("Save as service…")).click()

    with patch.object(W.QInputDialog, "getText", return_value=("My stream", True)):
        QTimer.singleShot(0, save_named)
        w.edit_ports()
    named = "saved:My stream"
    assert w.port.currentData() == named and not w.client.active
    assert w.port.findData(48989) < w.port.findData(named) == w.port.count() - 2
    assert load_services() == {"My stream": ("tcp/8001", "udp/9000")}
    req = w.request_from_form()
    assert (req.service, req.ports) == ("custom", ("tcp/8001", "udp/9000"))
    w.password.setText("test-only-pass")
    w.action.click()
    idle()
    assert w.error.isVisible() and "tcp/8001" in w.error.toPlainText()
    w.poll()
    QtTest.QTest.qWait(150)
    assert w.error.isVisible()
    if target := environ.get("TCV_ERROR_SCREENSHOT"):
        assert w.grab().save(target)
    w.channel.setEditText("36")
    w.scan.click()
    idle()
    assert w.port.currentData() == named

    def update_named():
        sheet = app.activeModalWidget()
        sheet.findChild(W.QLineEdit).setText("Renamed stream")
        sheet.findChild(W.QPlainTextEdit).setPlainText("UDP/9001")
        sheet.findChild(W.QDialogButtonBox).button(W.QDialogButtonBox.StandardButton.Save).click()

    QTimer.singleShot(0, update_named)
    w.edit_service.click()
    assert w.port.currentData() == "saved:Renamed stream"
    assert load_services() == {"Renamed stream": ("udp/9001",)}
    assert w.request_from_form().ports == ("udp/9001",)

    def delete_named():
        sheet = app.activeModalWidget()
        buttons = sheet.findChild(W.QDialogButtonBox)
        delete = next(b for b in buttons.buttons() if b.text() == tr("Delete saved service"))
        with patch.object(W.QMessageBox, "question", return_value=W.QMessageBox.StandardButton.No):
            delete.click()
        assert "Renamed stream" in load_services() and sheet.isVisible()
        with patch.object(W.QMessageBox, "question", return_value=W.QMessageBox.StandardButton.Yes):
            delete.click()

    QTimer.singleShot(0, delete_named)
    w.edit_service.click()
    assert not load_services() and w.port.currentData() is None and not w.client.active
    assert w.port.findData("saved:Renamed stream") == -1
    w.port.setCurrentIndex(w.port.findData(48989))
    assert w.channel.currentText() == "36" and w.host.scans == 2
    assert "149 / 153 / 157 / 161" in w.details.toPlainText() and w.height() == initial_height
    w.band.setCurrentText("2.4")
    w.channel.setEditText("1")
    w.recommend_button.click()
    idle()
    assert (w.band.currentText(), w.width.currentText(), w.channel.currentText()) == (
        "5",
        "40",
        "149",
    )
    assert w.host.scans == 3 and not w.client.active and w.port.currentData() == 48989
    assert not profile_path().exists()
    w.width.setCurrentText("80")
    w.channel.setEditText("36")
    assert w.summary.text().startswith(
        tr(
            "Last recommendation: {band} GHz · {width} MHz · channel {channel}.",
            band="5",
            width=40,
            channel=149,
        )
    )
    w.timer.stop()
    w.interface.showPopup()
    QtTest.QTest.qWait(20)
    assert w.interface.view().isVisible()
    w.poll()
    assert w.interface.isEnabled(), "background status must not disable the form"
    QtTest.QTest.qWait(150)
    assert w.interface.view().isVisible(), "background status closed the open picker"
    w.interface.hidePopup()
    w.activateWindow()
    QtTest.QTest.qWait(30)
    editor = w.channel.lineEdit()
    editor.setFocus()
    editor.setCursorPosition(1)
    QtTest.QTest.qWait(20)
    assert editor.hasFocus()
    w.poll()
    QtTest.QTest.qWait(150)
    assert editor.hasFocus() and editor.cursorPosition() == 1 and editor.text() == "36"
    w.password.setText("test-only-pass")
    w.reveal.click()
    assert w.password.echoMode() == W.QLineEdit.EchoMode.Normal
    w.reveal.click()
    assert w.password.echoMode() == W.QLineEdit.EchoMode.Password
    w.action.click()
    idle()
    sent = w.client.last_request
    assert (sent.band, sent.width, sent.channel) == ("5", 80, 36)
    assert not profile_path().exists(), "Activation must not save a profile"
    assert w.qr.isEnabled() and w.statusBar().currentMessage() == tr(
        "Network ready · waiting for device"
    )
    for service in ("sunshine", "steam", "custom"):
        w.display_status({**w.client.status(), "service": service})
        assert w.endpoint.text() == tr("Host IP: {address}", address="10.77.77.1")
    w.display_status(w.client.status())
    assert w.password.echoMode() == W.QLineEdit.EchoMode.Password and w.password.isReadOnly()
    w.reveal.click()
    assert w.password.displayText() == "test-only-pass"
    w.reveal.click()
    assert not w.qr_image.isVisible()
    w.qr.click()
    assert w.qr_image.isVisible() and not w.qr_image.pixmap().isNull()
    assert w.qr_image.pixmap().width() <= 160
    assert w.action.isVisible() and not w.findChildren(W.QScrollArea)
    for control in (w.action, w.qr_image, w.details):
        assert w.rect().contains(control.mapTo(w, control.rect().bottomRight())), (
            control,
            w.size(),
        )
    assert w.height() == initial_height and w.details.isVisible()
    assert w.qr_image.contentsRect().height() >= w.qr_image.pixmap().height()
    if environ.get("TCV_TEST_LARGE_QR_TEXT"):
        font = w.join.font()
        font.setPointSize(26)
        w.join.setFont(font)
        w.join_hint.setFont(font)
        w.qr.click()
        w.qr.click()
        QtTest.QTest.qWait(50)
    assert not any(
        label.isVisible() and label.text() for label in w.qr_panel.findChildren(W.QLabel)
    ), "The QR panel should contain only the image, without a caption."
    bottom = w.qr_image.mapTo(w.join, w.qr_image.rect().bottomRight())
    assert w.join.contentsRect().bottom() - bottom.y() >= 16, "QR needs clear space below it"
    assert not any(dialog.isVisible() for dialog in w.findChildren(W.QDialog))
    w.qr.click()
    assert not w.qr_image.isVisible() and w.qr_image.pixmap().isNull()
    w.qr.click()
    if target := environ.get("TCV_SCREENSHOT"):
        assert w.grab().save(target)

    w.action.click()
    idle()
    assert w.action.text() == tr("Activate")
    assert not w.endpoint.text() and not w.qr.isEnabled()
    assert not w.qr_image.isVisible() and w.qr_image.pixmap().isNull() and not w.password.text()

    assert not w.tray_profiles.menuAction().isVisible()
    w.password.setText("test-only-pass")
    with patch.object(W.QInputDialog, "getText", return_value=("Oficina", True)):
        w.save_profile.click()
    assert w.profile.currentData() == "Oficina" and w.tray_profiles.menuAction().isVisible()
    assert "test-only-pass" not in profile_path().read_text()
    w.channel.setEditText("149")
    w.tray_profiles.actions()[0].trigger()
    idle()
    assert w.channel.currentText() == "36" and not w.password.text() and not w.client.active
    w.close()
    w.tray_start.trigger()
    assert (
        w.isVisible()
        and not w.client.active
        and tr("Enter the Wi-Fi password and press Activate.") in w.error.toPlainText()
    )
    assert w.tray is not None
    w.showMinimized()
    QtTest.QTest.qWait(30)
    assert not w.isVisible()
    w.tray_open.trigger()
    assert w.isVisible() and not w.isMinimized()
    w.close()
    assert not w.isVisible() and w.tray.isVisible()
    w.tray_open.trigger()
    assert w.isVisible()
    w.password.setText("test-only-pass")
    w.tray_start.trigger()
    idle()
    assert w.tray_stop.isEnabled()
    with patch.object(W.QMessageBox, "question", return_value=W.QMessageBox.StandardButton.No):
        w.tray_exit.trigger()
        assert w.client.active and w.isVisible()
    with patch.object(W.QMessageBox, "question", return_value=W.QMessageBox.StandardButton.Yes):
        w.tray_exit.trigger()
        idle()
    assert not w.client.active and not w.isVisible() and not w.tray.isVisible()
    print(
        "Qt Widgets: scan, activate, QR, stop, minimize/X to tray, reopen and exit (network and tray availability simulated)"
    )


if __name__ == "__main__":
    main()
