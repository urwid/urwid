from __future__ import annotations

import sys
import unittest
from decimal import Decimal
from itertools import product

from urwid.command_map import CommandMap
from urwid.numedit import FloatEdit, IntegerEdit, NumEdit


class IntegerEditNegativeDefaultTest(unittest.TestCase):
    def test_negative_string_defaults(self):
        for default, base, expected in (("-42", 10, -42), ("-101", 2, -5), ("-ff", 16, -255), ("-Z", 36, -35)):
            with self.subTest(default=default, base=base):
                edit = IntegerEdit(default=default, base=base, allow_negative=True)
                self.assertEqual(default, edit.edit_text)
                self.assertEqual(Decimal(expected), edit.value())
                self.assertEqual(expected, int(edit))
                edit.keypress((10,), "home")
                edit.keypress((10,), "delete")
                self.assertEqual(-expected, int(edit))

    def test_negative_string_defaults_require_opt_in(self):
        for default, base in (("-42", 10), ("-101", 2), ("-ff", 16)):
            with self.subTest(default=default, base=base), self.assertRaises(ValueError):
                IntegerEdit(default=default, base=base)

    def test_invalid_negative_defaults(self):
        for default, base in (("-", 10), ("--42", 10), ("4-2", 10), ("-102", 2), ("-FG", 16), ("+42", 10)):
            with self.subTest(default=default, base=base), self.assertRaises(ValueError):
                IntegerEdit(default=default, base=base, allow_negative=True)

    def test_nonnegative_defaults(self):
        for default, base, expected in (("42", 10, 42), ("101", 2, 5), ("ff", 16, 255), ("", 10, None)):
            with self.subTest(default=default, base=base):
                edit = IntegerEdit(default=default, base=base, allow_negative=True)
                self.assertEqual(default, edit.edit_text)
                self.assertEqual(expected, edit.value())


class IntegerEditNumericDefaultTest(unittest.TestCase):
    def test_invalid_bases_are_rejected(self):
        for base in (-1, 0, 1, 37):
            for default in (None, "", 42):
                with self.subTest(base=base, default=default), self.assertRaises(ValueError):
                    IntegerEdit(default=default, base=base)

    def test_numeric_defaults_preserve_value_in_each_base(self):
        for base, text in ((2, "101010"), (8, "52"), (10, "42"), (16, "2A"), (36, "16")):
            for default in (42, Decimal(42)):
                with self.subTest(base=base, default=default):
                    edit = IntegerEdit(default=default, base=base)
                    self.assertEqual(text, edit.edit_text)
                    self.assertEqual(Decimal(42), edit.value())
                    self.assertEqual(42, int(edit))

    def test_negative_numeric_defaults_use_the_selected_base(self):
        for base, text in ((2, "-101010"), (16, "-2A"), (36, "-16")):
            for default in (-42, Decimal(-42)):
                with self.subTest(base=base, default=default):
                    edit = IntegerEdit(default=default, base=base, allow_negative=True)
                    self.assertEqual(text, edit.edit_text)
                    self.assertEqual(-42, int(edit))

    def test_string_defaults_stay_radix_literals(self):
        for default, base, value in (("42", 16, 66), ("0010", 2, 2), ("ff", 16, 255)):
            with self.subTest(default=default, base=base):
                edit = IntegerEdit(default=default, base=base)
                self.assertEqual(default, edit.edit_text)
                self.assertEqual(value, int(edit))

    def test_zero_numeric_default(self):
        zeros = (0, Decimal(0), Decimal("-0"), Decimal("0E+5000"))
        for base, default, allow_negative in product((2, 8, 10, 16, 36), zeros, (False, True)):
            with self.subTest(base=base, default=default, allow_negative=allow_negative):
                edit = IntegerEdit(default=default, base=base, allow_negative=allow_negative)
                self.assertEqual("0", edit.edit_text)
                self.assertEqual(0, int(edit))

    def test_non_integer_bases_are_rejected(self):
        for base in (16.0, "16", Decimal(16)):
            with self.subTest(base=base), self.assertRaises(TypeError):
                IntegerEdit(default=42, base=base)

    def test_bool_defaults_are_rejected(self):
        for default, base in product((True, False), (2, 10, 16)):
            with self.subTest(default=default, base=base), self.assertRaises(ValueError):
                IntegerEdit(default=default, base=base)

    def test_negative_numeric_defaults_require_opt_in(self):
        for default, base in product((-42, Decimal(-42)), (2, 10, 16)):
            with self.subTest(default=default, base=base), self.assertRaises(ValueError):
                IntegerEdit(default=default, base=base)

    def test_integral_decimal_with_positive_exponent(self):
        for base, text in ((10, "100"), (16, "64")):
            with self.subTest(base=base):
                edit = IntegerEdit(default=Decimal("1E+2"), base=base)
                self.assertEqual(text, edit.edit_text)
                self.assertEqual(100, int(edit))

    def test_non_integral_decimals_are_rejected(self):
        for default, base in product(("10.0", "0.5", "NaN", "sNaN", "Infinity", "-Infinity"), (10, 16)):
            with self.subTest(default=default, base=base), self.assertRaises(ValueError):
                IntegerEdit(default=Decimal(default), base=base, allow_negative=True)

    def test_string_defaults_with_trailing_newline_are_rejected(self):
        for default, base in (("42\n", 10), ("ff\n", 16), ("-42\n", 10)):
            with self.subTest(default=default, base=base), self.assertRaises(ValueError):
                IntegerEdit(default=default, base=base, allow_negative=True)

    @unittest.skipUnless(sys.get_int_max_str_digits(), "the integer string conversion length limit is disabled")
    def test_defaults_over_the_digit_limit_are_rejected(self):
        limit = sys.get_int_max_str_digits()
        for default, base in (
            (10**limit, 10),
            (10**limit, 2),
            (Decimal(f"1E+{limit}"), 16),
            (3**limit, 3),
            ("Z" * (limit + 1), 36),
        ):
            with self.subTest(default=type(default).__name__, base=base), self.assertRaises(ValueError):
                IntegerEdit(default=default, base=base)


class IntegerEditBytesCaptionTest(unittest.TestCase):
    def test_typing_with_bytes_caption(self):
        for caption in ("", b""):
            for default, base, allow_negative, keys, expected, value in (
                (0, 10, False, ("end", "7"), "7", 7),
                ("0f", 16, False, ("end", "a"), "0fa", 250),
                (None, 10, True, ("-", "0", "5"), "-5", -5),
                (None, 10, True, ("5", "home", "-", "home", "-"), "-5", -5),
            ):
                with self.subTest(caption=caption, keys=keys):
                    edit = IntegerEdit(caption, default, base=base, allow_negative=allow_negative)
                    for key in keys:
                        edit.keypress((10,), key)
                    typed_expected = expected.encode("ascii") if isinstance(caption, bytes) else expected
                    self.assertEqual(typed_expected, edit.edit_text)
                    self.assertEqual(Decimal(value), edit.value())
                    self.assertEqual(value, int(edit))

    def test_yank_with_bytes_caption(self):
        class ReadlineIntegerEdit(IntegerEdit):
            _command_map = CommandMap()
            _command_map.bind_readline()

        for caption, killed, expected in (
            ("", "-42", "-42"),
            (b"", b"-42", b"-42"),
            ("", "4x", ""),
            (b"", b"4x", b""),
        ):
            with self.subTest(caption=caption, killed=killed):
                edit = ReadlineIntegerEdit(caption, allow_negative=True)
                edit.kill_buffer = [killed]
                edit.keypress((10,), "ctrl y")
                self.assertEqual(expected, edit.edit_text)


class FloatEditBytesCaptionTest(unittest.TestCase):
    def test_typing_and_value_with_bytes_caption(self):
        for caption in ("", b""):
            for default, separator, allow_negative, keys, expected, value, as_float in (
                ("1.5", ".", False, ("end", "2"), "1.52", Decimal("1.5"), 1.52),
                (None, ".", False, ("1", ".", "5"), "1.5", Decimal("1.5"), 1.5),
                (None, ",", False, ("1", ",", "2"), "1,2", Decimal("1.2"), 1.2),
                (None, ".", True, ("-", "1", ".", "2", "5"), "-1.25", Decimal("-1.25"), -1.25),
            ):
                with self.subTest(caption=caption, separator=separator, keys=keys):
                    edit = FloatEdit(caption, default, decimal_separator=separator, allow_negative=allow_negative)
                    for key in keys:
                        edit.keypress((10,), key)
                    typed_expected = expected.encode("ascii") if isinstance(caption, bytes) else expected
                    self.assertEqual(typed_expected, edit.edit_text)
                    self.assertEqual(value, edit.value())
                    self.assertEqual(as_float, float(edit))

    def test_second_separator_is_refused_with_bytes_caption(self):
        for caption in ("", b""):
            for separator in (".", ","):
                with self.subTest(caption=caption, separator=separator):
                    text = "1" + separator + "5"
                    edit = FloatEdit(caption, text, decimal_separator=separator)
                    self.assertFalse(edit.valid_char(separator))
                    self.assertEqual(separator, edit.keypress((10,), separator))
                    expected = text.encode("ascii") if isinstance(caption, bytes) else text
                    self.assertEqual(expected, edit.edit_text)
                    self.assertEqual(Decimal("1.5"), edit.value())
                    self.assertEqual(1.5, float(edit))


class FloatEditNoPreservePrecicionTest(unittest.TestCase):
    def test(self):
        # "1" is just an int, and "1." a forced float 1.0 with a trimmed end
        for v in ("1.01", "2.5", "300", "4.100", "5.001", "1", "1."):
            with self.subTest(v):
                f = FloatEdit(preserve_significance=False)
                f.set_edit_text(v)
                print(f.value(), Decimal(v))
                self.assertEqual(Decimal(v), f.value())


class FloatEditPreservePrecicionTest(unittest.TestCase):
    def test(self):
        for v, sig, sep in product(("1.010", "2.500", "300.000", "4.100", "5.001"), (0, 1, 2, 3), (".", ",")):
            with self.subTest(v, significance=sig, separator=sep):
                precision_template = "0." + "0" * sig
                expected = Decimal(v).quantize(Decimal(precision_template))
                f = FloatEdit(
                    preserve_significance=True, default=precision_template.replace(".", sep), decimal_separator=sep
                )

                f.set_edit_text(v.replace(".", sep))
                self.assertEqual(expected, f.value(), f"{f.value()} != {expected} (significance={sig!r})")


class FloatEditDeprecatedArgumentsTest(unittest.TestCase):
    def test_camel_case_arguments_warn_and_keep_working(self):
        with self.assertWarns(DeprecationWarning):
            f = FloatEdit(default="0.00", preserveSignificance=True)
        f.set_edit_text("1.5")
        self.assertEqual(Decimal("1.50"), f.value())
        with self.assertWarns(DeprecationWarning):
            f = FloatEdit(decimalSeparator=",")
        f.set_edit_text("1,5")
        self.assertEqual(Decimal("1.5"), f.value())


class FloatEditDefaultSeparatorTest(unittest.TestCase):
    def test_defaults_use_the_configured_separator(self):
        for default in ("1,250", Decimal("1.250")):
            for preserve_significance in (False, True):
                with self.subTest(default=default, preserve_significance=preserve_significance):
                    edit = FloatEdit(
                        default=default, decimal_separator=",", preserve_significance=preserve_significance
                    )
                    self.assertEqual("1,250", edit.edit_text)
                    self.assertEqual(Decimal("1.250"), edit.value())
                    self.assertEqual(1.25, float(edit))
                    edit.set_edit_text("2,5")
                    self.assertEqual(
                        Decimal("2.500" if preserve_significance else "2.5").as_tuple(), edit.value().as_tuple()
                    )

    def test_string_defaults_reject_the_wrong_separator(self):
        for separator, default in ((",", "1.250"), (".", "1,250"), (",", "1.2,50")):
            for preserve_significance in (False, True):
                with (
                    self.subTest(separator=separator, default=default, preserve_significance=preserve_significance),
                    self.assertRaises(ValueError),
                ):
                    FloatEdit(default=default, decimal_separator=separator, preserve_significance=preserve_significance)

    def test_deprecated_separator_applies_to_default(self):
        with self.assertWarns(DeprecationWarning):
            edit = FloatEdit(default="1,25", decimalSeparator=",")
        self.assertEqual("1,25", edit.edit_text)
        self.assertEqual(Decimal("1.25"), edit.value())


class FloatEditDefaultValidationTest(unittest.TestCase):
    def test_exponent_string_default_uses_editable_characters(self):
        for default in ("1e5", Decimal("1E+5")):
            with self.subTest(default=default):
                edit = FloatEdit(default=default)

                self.assertEqual("100000", edit.edit_text)
                self.assertEqual(Decimal(100000), edit.value())

    def test_non_finite_defaults_are_rejected(self):
        for default in ("inf", "-inf", "nan", Decimal("Infinity"), Decimal("NaN")):
            with self.subTest(default=default), self.assertRaises(ValueError):
                FloatEdit(default=default)

    def test_bool_defaults_are_rejected(self):
        for default in (True, False):
            with self.subTest(default=default), self.assertRaises(ValueError):
                FloatEdit(default=default)

    def test_negative_defaults_require_opt_in(self):
        for default, separator, expected in (
            ("-1.5", ".", Decimal("-1.5")),
            ("-1,5", ",", Decimal("-1.5")),
            ("-0", ".", Decimal("-0")),
            (-2, ".", Decimal(-2)),
            (Decimal("-1.5"), ",", Decimal("-1.5")),
        ):
            with self.subTest(default=default, separator=separator):
                with self.assertRaises(ValueError):
                    FloatEdit(default=default, decimal_separator=separator)
                edit = FloatEdit(default=default, decimal_separator=separator, allow_negative=True)
                self.assertEqual(expected, edit.value())

    def test_long_value_preserves_significance(self):
        edit = FloatEdit(default="1.0000", preserve_significance=True)
        edit.set_edit_text("123456789012345678901234567890")

        self.assertEqual(
            Decimal("123456789012345678901234567890.0000").as_tuple(),
            edit.value().as_tuple(),
        )


class NumEditLeadingZerosTest(unittest.TestCase):
    def test_lone_zero_is_kept(self):
        for edit in (IntegerEdit(), FloatEdit()):
            with self.subTest(widget=type(edit).__name__):
                edit.keypress((10,), "0")
                edit.keypress((10,), "0")
                self.assertEqual("0", edit.edit_text)
                self.assertEqual(Decimal(0), edit.value())

    def test_zero_default_is_kept(self):
        for edit in (IntegerEdit(default=0), FloatEdit(default="0")):
            with self.subTest(widget=type(edit).__name__):
                edit.keypress((10,), "end")
                self.assertEqual("0", edit.edit_text)
                self.assertEqual(Decimal(0), edit.value())

    def test_zero_before_decimal_separator_is_kept(self):
        for separator in (".", ","):
            with self.subTest(separator=separator):
                edit = FloatEdit(decimal_separator=separator)
                edit.keypress((10,), "0")
                edit.keypress((10,), separator)
                self.assertEqual(f"0{separator}", edit.edit_text)
                self.assertEqual(Decimal(0), edit.value())
                edit.keypress((10,), "5")
                self.assertEqual(f"0{separator}5", edit.edit_text)
                self.assertEqual(Decimal("0.5"), edit.value())

    def test_zeros_before_digits_are_trimmed(self):
        for edit, keys, expected in (
            (IntegerEdit(), "007", "7"),
            (FloatEdit(), "007", "7"),
            (NumEdit("0123456789ABCDEF", "", ""), "0f", "f"),
            (IntegerEdit(allow_negative=True), "-007", "-7"),
            (IntegerEdit(allow_negative=True), "-00", "-0"),
            (FloatEdit(allow_negative=True), "-00.5", "-0.5"),
        ):
            with self.subTest(widget=type(edit).__name__, keys=keys):
                for key in keys:
                    edit.keypress((10,), key)
                self.assertEqual(expected, edit.edit_text)

    def test_zeros_after_sign_are_trimmed_behind_the_cursor(self):
        edit = IntegerEdit(allow_negative=True)
        for key in "-007":
            edit.keypress((10,), key)
        self.assertEqual(("-7", 2), (edit.edit_text, edit.edit_pos))

        edit = IntegerEdit(default="-007", allow_negative=True)
        for key, expected in (("home", ("-007", 0)), ("right", ("-007", 1)), ("right", ("-07", 1))):
            with self.subTest(key=key, expected=expected):
                edit.keypress((10,), key)
                self.assertEqual(expected, (edit.edit_text, edit.edit_pos))


class FloatEditDecimalSeparatorInputTest(unittest.TestCase):
    def test_second_separator_is_refused(self):
        for separator in (".", ","):
            with self.subTest(separator=separator):
                edit = FloatEdit(decimal_separator=separator)
                for key in ("1", separator, "2"):
                    edit.keypress((10,), key)
                self.assertEqual(separator, edit.keypress((10,), separator))
                edit.keypress((10,), "home")
                self.assertEqual(separator, edit.keypress((10,), separator))
                self.assertEqual(f"1{separator}2", edit.edit_text)
                self.assertEqual(Decimal("1.2"), edit.value())


class NumEditKeyBeforeSignTest(unittest.TestCase):
    def test_key_before_the_minus_sign_is_refused(self):
        for caption, edit_type, number, keys in (
            ("", IntegerEdit, int, "30"),
            (b"", IntegerEdit, int, "30"),
            ("", FloatEdit, float, "30."),
        ):
            for key in keys:
                with self.subTest(caption=caption, widget=edit_type.__name__, key=key):
                    edit = edit_type(caption, "-5", allow_negative=True)
                    text = edit.edit_text
                    edit.keypress((10,), "home")
                    self.assertEqual(key, edit.keypress((10,), key))
                    self.assertEqual((text, 0), (edit.edit_text, edit.edit_pos))
                    self.assertEqual(Decimal(-5), edit.value())
                    self.assertEqual(-5, number(edit))

    def test_key_after_or_instead_of_the_minus_sign_is_typed(self):
        edit = IntegerEdit(default="-5", allow_negative=True)
        edit.set_edit_pos(1)
        self.assertIsNone(edit.keypress((10,), "3"))
        self.assertEqual("-35", edit.edit_text)

        edit.set_edit_pos(0)
        edit.highlight = (0, 2)
        self.assertIsNone(edit.keypress((10,), "4"))
        self.assertEqual("45", edit.edit_text)

        edit = IntegerEdit(default="-5", allow_negative=True)
        edit.overwrite = True
        edit.set_edit_pos(0)
        self.assertIsNone(edit.keypress((10,), "3"))
        self.assertEqual("35", edit.edit_text)


class PartialNumberValueTest(unittest.TestCase):
    """A sign or decimal separator typed before any digit holds no number yet, like empty text."""

    def test_integer_sign_only(self):
        for base in (2, 10, 16):
            with self.subTest(base=base):
                edit = IntegerEdit(base=base, allow_negative=True)
                edit.keypress((10,), "-")
                self.assertEqual("-", edit.edit_text)
                self.assertIsNone(edit.value())
                self.assertEqual(0, int(edit))
                edit.keypress((10,), "1")
                self.assertEqual(Decimal(-1), edit.value())
                self.assertEqual(-1, int(edit))

    def test_float_sign_or_separator_only(self):
        cases = (
            (FloatEdit(allow_negative=True), "-"),
            (FloatEdit(), "."),
            (FloatEdit(allow_negative=True), "-."),
            (FloatEdit(decimal_separator=","), ","),
            (FloatEdit(decimal_separator=",", allow_negative=True), "-,"),
        )
        for edit, keys in cases:
            with self.subTest(keys=keys):
                for key in keys:
                    edit.keypress((10,), key)
                self.assertEqual(keys, edit.edit_text)
                self.assertIsNone(edit.value())
                self.assertEqual(0.0, float(edit))

    def test_float_partial_then_digit(self):
        edit = FloatEdit(allow_negative=True)
        for key in "-.5":
            edit.keypress((10,), key)
        self.assertEqual(Decimal("-0.5"), edit.value())
        self.assertEqual(-0.5, float(edit))


if __name__ == "__main__":
    unittest.main()
