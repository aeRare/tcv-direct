import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch


class LanguageTest(unittest.TestCase):
    def test_language_is_per_user_and_survives_restart(self):
        from tcv_direct import i18n

        with (
            TemporaryDirectory() as root,
            patch.dict(os.environ, {"XDG_CONFIG_HOME": root, "TCV_DIRECT_LANG": ""}),
        ):
            self.addCleanup(i18n.configure, "en")
            self.assertEqual(i18n.configure(), "en")
            i18n.save_language("es")
            self.assertEqual(i18n.configure(), "es")
            self.assertEqual(i18n.tr("Language"), "Idioma")
            self.assertEqual(i18n.configure("unknown"), "en")
            self.assertEqual(i18n.tr("Language"), "Language")
            with self.assertRaises(ValueError):
                i18n.save_language("../other")
            os.environ["TCV_DIRECT_LANG"] = "en"
            self.assertEqual(i18n.configure(), "en")
            self.assertEqual(i18n.saved_language(), "es")
