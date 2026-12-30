import pytest

from devbrain.infrastructure.redaction import PatternRedactor
from devbrain.infrastructure.sqlite.text import split_identifiers, to_fts_query
from devbrain.infrastructure.system import EstimatingTokenCounter


def test_identifiers_are_split() -> None:
    assert split_identifiers("AppCoordinator") == "app coordinator"
    assert split_identifiers("parseURLRequest snake_case") == "parse url request snake case"
    assert split_identifiers("plain words") == ""


@pytest.mark.parametrize("text", ["", "  ", '"*()-:^', "!!!"])
def test_text_without_words_gives_no_query(text: str) -> None:
    assert to_fts_query(text) is None


def test_query_quotes_operators_and_drops_stop_words() -> None:
    assert to_fts_query("the navigation OR NEAR(x)") == '"navigation"* OR "near"* OR "x"'
    assert to_fts_query("what is this") == '"what"* OR "is" OR "this"*'


# Assembled at run time, so that no credential-shaped literal is committed.
SECRETS = [
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "ghp_" + "a1" * 18,
    "github_pat_" + "a1" * 20,
    "sk-" + "ant-api03-" + "a1" * 20,
    "eyJ" + "hbGciOiJI" + ".eyJ" + "zdWIiOiIx" + ".c2lnbmF0",
    "-----BEGIN RSA PRIVATE " + "KEY-----\nabc\n-----END RSA PRIVATE KEY-----",
    "-----BEGIN PRIVATE " + "KEY-----\ncut off",
]


@pytest.mark.parametrize("secret", SECRETS)
def test_known_secrets_are_removed(secret: str) -> None:
    text, count = PatternRedactor().redact(f"before {secret}")
    assert (text, count) == ("before [REDACTED]", 1)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("password = hunter2hunter2", "password = [REDACTED]"),
        ('"API_KEY": "abc123def456"', '"API_KEY": "[REDACTED]"'),
        ("Authorization: Bearer abc123def456ghi789", "Authorization: Bearer [REDACTED]"),
        ("postgres://app:pa55@db/x", "postgres://app:[REDACTED]@db/x"),
    ],
)
def test_only_the_value_is_removed(text: str, expected: str) -> None:
    assert PatternRedactor().redact(text) == (expected, 1)


@pytest.mark.parametrize(
    "text",
    [
        "Access token: refreshed by an actor",
        "The password screen uses SecureField",
        "See https://example.com:8080/path@v2",
        "commit f30d31186b470d5075ad91b9398756269e9b5ddc",
    ],
)
def test_ordinary_text_is_kept(text: str) -> None:
    assert PatternRedactor().redact(text) == (text, 0)


def test_token_estimate_counts_cyrillic_as_denser() -> None:
    counter = EstimatingTokenCounter()
    assert counter.count("") == 0
    assert counter.count("навігація") > counter.count("navigatio")
