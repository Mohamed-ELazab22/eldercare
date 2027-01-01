"""Unit tests for the easy-to-guess password rules (phone test, 2027-01-01)."""

import pytest

from app.modules.auth.password_rules import is_easy_to_guess


@pytest.mark.parametrize(
    "password",
    [
        "12345678",
        "123456789",
        "1234567890",
        "87654321",
        "01234567",
        "11111111",
        "aaaaaaaa",
        "00000000",
        "abababab",
        "12121212",
        "123123123",
        "abcdabcd",
        "12341234",
        "abcdefgh",
        "hgfedcba",
        "qwertyui",
        "qwertyuiop",
        "asdfghjk",
        "mnbvcxz",
        "password",
        "PASSWORD",
        "Password1",
        "password123",
        "iloveyou",
        "qwerty123",
        "1q2w3e4r",
        "eldercare",
    ],
)
def test_easy_passwords_are_refused(password):
    assert is_easy_to_guess(password)


@pytest.mark.parametrize(
    "password",
    [
        "my-password-7",  # contains "password" but is not only that
        "test-password-1",
        "a-good-password",
        "12345679",  # breaks the run
        "k9-tx7qa",
        "سر-حلو-جدا",
        "shams-el-asr",
        "1357913579",  # repeat of a 5-character group is allowed
    ],
)
def test_other_passwords_are_accepted(password):
    assert not is_easy_to_guess(password)
