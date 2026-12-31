"""The lab pipe has four permitted byte values and no command syntax."""
import unittest

from touch.channel import decode


class ChannelProtocol(unittest.TestCase):
    def test_complete_alphabet(self):
        allowed = {b"1": (3, "left"), b"2": (3, "right"), b"3": (4, "left"), b"4": (4, "right")}
        for number in range(256):
            code = bytes([number])
            with self.subTest(number=number):
                if code in allowed:
                    self.assertEqual(decode(code), allowed[code])
                else:
                    with self.assertRaises(RuntimeError):
                        decode(code)

    def test_empty_or_multibyte_token(self):
        for token in (b"", b"left", b"11", b"1\n"):
            with self.assertRaises(RuntimeError):
                decode(token)
