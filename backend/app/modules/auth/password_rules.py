"""Passwords that are too easy to guess (phone test, 2027-01-01).

A new password (sign-up or password change) is refused when it is:
- one of the most common passwords (the list below, compared without case);
- one character repeated ("11111111") or a short group repeated ("abababab", "123123123");
- a run along the digits, the alphabet or a keyboard row, either way ("12345678",
  "87654321", "abcdefgh", "qwertyui").

Only the whole password is compared: "my-password-7" is accepted even though it contains
"password". No symbols or capitals are required (M1 decision 3 keeps 8 to 128 characters).
The app runs the same checks before sending (mobile/lib/features/auth/validators.dart);
keep the two lists in step.
"""

# The most common passwords of 8 characters or more in public leak lists, and a few local
# ones. Shorter ones are already refused by the 8-character minimum.
COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password12",
        "password123",
        "passw0rd",
        "p@ssw0rd",
        "p@ssword",
        "iloveyou",
        "princess",
        "sunshine",
        "football",
        "baseball",
        "superman",
        "starwars",
        "whatever",
        "trustno1",
        "welcome1",
        "welcome123",
        "letmein1",
        "admin123",
        "administrator",
        "qwerty123",
        "qwerty12",
        "1q2w3e4r",
        "1q2w3e4r5t",
        "q1w2e3r4",
        "zaq12wsx",
        "1qaz2wsx",
        "qazwsxedc",
        "asdf1234",
        "abcd1234",
        "abc12345",
        "12345qwert",
        "aa123456",
        "a1234567",
        "1234qwer",
        "computer",
        "michelle",
        "jennifer",
        "internet",
        "changeme",
        "eldercare",
        "eldercare1",
        "eldercare123",
        "mohamed123",
        "ahmed123",
        "egypt123",
    }
)

# Runs along these, read either way, count as sequences.
_RUNS = (
    "01234567890",
    "abcdefghijklmnopqrstuvwxyz",
    "qwertyuiop",
    "asdfghjkl",
    "zxcvbnm",
)

# The longest group that counts as "repeated" ("1234" in "12341234").
_MAX_GROUP = 4


def _is_run(value: str) -> bool:
    return any(value in run or value in run[::-1] for run in _RUNS)


def _is_repeat(value: str) -> bool:
    for size in range(1, _MAX_GROUP + 1):
        group = value[:size]
        if len(value) >= 2 * size and (group * (len(value) // size + 1)).startswith(value):
            return True
    return False


def is_easy_to_guess(password: str) -> bool:
    """True if the password is common, a repeat, or a run (see the module docstring)."""
    value = password.strip().lower()
    return value in COMMON_PASSWORDS or _is_repeat(value) or _is_run(value)
