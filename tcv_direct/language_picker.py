"""Keep a language change independent of active sessions and unsaved edits."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox

from .i18n import catalogs, current_language, save_language, saved_language, tr


class LanguagePicker(QComboBox):
    notice = Signal(str)
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(tr("Language"))
        self.setToolTip(tr("Language"))
        for code, (name, _) in catalogs().items():
            self.addItem(code.upper(), code)
            self.setItemData(self.count() - 1, name, Qt.ItemDataRole.ToolTipRole)
            self.setItemData(self.count() - 1, name, Qt.ItemDataRole.AccessibleTextRole)
        self.setCurrentIndex(self.findData(current_language()))
        self.activated.connect(self.save)

    def save(self, index):
        try:
            save_language(self.itemData(index))
        except (ValueError, OSError) as exc:
            self.setCurrentIndex(max(0, self.findData(saved_language())))
            self.failed.emit(str(exc))
            return
        self.notice.emit(tr("Restart TCV Direct from the tray to apply the new language."))
