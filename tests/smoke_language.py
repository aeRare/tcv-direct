"""Exercise the actual desktop preference in an isolated configuration directory."""

import os
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from tcv_direct import i18n


def main():
    app = QApplication([])
    with (
        TemporaryDirectory() as root,
        patch.dict(os.environ, {"XDG_CONFIG_HOME": root, "TCV_DIRECT_LANG": ""}),
    ):
        from tcv_direct.language_picker import LanguagePicker

        assert i18n.configure() == "en"
        picker = LanguagePicker()
        assert picker.currentText() == "EN"
        assert picker.itemText(picker.findData("es")) == "ES"
        picker.setCurrentIndex(picker.findData("es"))
        picker.activated.emit(picker.currentIndex())
        app.processEvents()
        assert i18n.current_language() == "en"
        assert i18n.configure() == "es"
        reopened = LanguagePicker()
        assert reopened.currentText() == "ES"
        reopened.setCurrentIndex(reopened.findData("en"))
        reopened.activated.emit(reopened.currentIndex())
        assert i18n.configure() == "en"
        print("English -> Spanish -> English: persisted preference, no in-session reset")


if __name__ == "__main__":
    main()
