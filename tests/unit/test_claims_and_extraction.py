import pytest

from devbrain.application.extraction import extract
from devbrain.domain.claims import opposed
from devbrain.domain.memory import MemoryType


@pytest.mark.parametrize(
    ("first", "second", "topics"),
    [
        (
            "Use FlowStacks for navigation.",
            "Replace FlowStacks with NavigationStack.",
            "flowstacks",
        ),
        ("Use NavigationStack", "Avoid introducing NavigationStack", "navigationstack"),
        ("Do not use Alamofire", "Use Alamofire for uploads", "alamofire"),
        ("Використовуємо Realm", "Замінити Realm на GRDB", "realm"),
        ("Не використовувати Realm", "Використовуємо Realm для кешу", "realm"),
    ],
)
def test_opposite_statements(first: str, second: str, topics: str) -> None:
    assert opposed(first, second) == {topics}
    assert opposed(second, first) == {topics}


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Use FlowStacks for navigation.", "Navigation should be implemented using FlowStacks."),
        ("Do not use Alamofire", "Never use Alamofire"),
        ("Use Redis for cache", "Avoid Memcached"),
        ("Use the actor", "Avoid the singleton"),
        ("Replace Realm with GRDB", "Use GRDB"),
    ],
)
def test_compatible_statements(first: str, second: str) -> None:
    assert not opposed(first, second)


def test_adr_becomes_one_decision() -> None:
    text = "# Use GRDB\n\n## Context\nWe need SQL.\n\n## Decision\nGRDB.\n\n"
    text += "## Consequences\nMigrations."
    [found] = extract(text, "docs/adr/1.md")
    assert (found.title, found.content, found.type) == ("Use GRDB", "GRDB.", MemoryType.DECISION)
    assert found.details == {"context": "We need SQL.", "consequences": "Migrations."}
    assert found.candidate
    assert found.source_reference == "docs/adr/1.md"


def test_known_sections_and_notes_only() -> None:
    text = (
        "# App\nIntro\n## Constraints\niOS 16\n```\n# Decision\nnot a heading\n```\n"
        "## Team\nPeople\n## Empty decision\n"
        "// @devbrain error: Reload crashes off the main thread\n// @devbrain nonsense: x\n"
    )
    found = extract(text, "README.md")
    assert [(item.type, item.title) for item in found][:2] == [
        (MemoryType.ERROR, "Reload crashes off the main thread"),
        (MemoryType.CONSTRAINT, "Constraints"),
    ]
    assert "Team" not in {item.title for item in found}
