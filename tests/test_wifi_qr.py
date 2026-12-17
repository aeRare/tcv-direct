import unittest

from tcv_direct.wifi_qr import matrix, payload


class WifiQrTest(unittest.TestCase):
    def test_escapes_wifi_fields(self):
        self.assertEqual(
            payload("Sala:TCV;2", "pass,word123"), r"WIFI:T:WPA;S:Sala\:TCV\;2;P:pass\,word123;;"
        )

    def test_matrix_has_quiet_border(self):
        image = matrix("TCV-Direct", "test-only-pass")
        self.assertGreater(len(image), 20)
        self.assertTrue(all(len(row) == len(image) for row in image))
        self.assertFalse(any(any(row) for row in image[:4]))
        self.assertTrue(any(any(row) for row in image))

    def test_rejects_values_that_legacy_android_may_misparse(self):
        for name, secret in [("TCV\\", "test-only-pass"), ("TCV", "passphrase\\")]:
            with self.assertRaises(ValueError):
                payload(name, secret)
