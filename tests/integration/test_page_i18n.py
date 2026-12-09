"""The page's texts and their German translation (Phase 11.2).

Every text goes through t() with the English text as the key; js/i18n-de.js
must have each key the page uses (literal calls, the indirect keys listed in
i18n.js, and data-i18n texts of index.html), with the same placeholders, and
nothing else.
"""

import json
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "src" / "alpha" / "api" / "static"
STR = r'"(?:[^"\\]|\\.)*"'
CALL = re.compile(r"\bt\(\s*(" + STR + r"(?:\s*\+\s*" + STR + r")*)", re.S)


def _modules() -> list[Path]:
    return [STATIC / "map.js", *sorted((STATIC / "js").glob("*.js"))]


def used_keys() -> set[str]:
    keys: set[str] = set()
    for path in _modules():
        for m in CALL.finditer(path.read_text("utf-8")):
            keys.add("".join(json.loads(p) for p in re.findall(STR, m.group(1))))
    i18n = (STATIC / "js" / "i18n.js").read_text("utf-8")
    block = re.search(r"INDIRECT_KEYS = \[(.*?)\];", i18n, re.S)
    assert block is not None
    keys |= {json.loads(s) for s in re.findall(STR, block.group(1))}
    html = (STATIC / "index.html").read_text("utf-8")
    keys |= {
        " ".join(m.split()) for m in re.findall(r"data-i18n(?!-)[^>]*>([^<]+)<", html)
    }
    keys |= set(re.findall(r'aria-label="([^"]+)"[^>]*data-i18n-label', html))
    return keys


def german() -> dict[str, str]:
    text = (STATIC / "js" / "i18n-de.js").read_text("utf-8")
    pairs = re.findall(r"^\s*(" + STR + r"):\s*(" + STR + r"),?$", text, re.M)
    return {json.loads(k): json.loads(v) for k, v in pairs}


def placeholders(text: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", text))


def test_every_text_has_a_german_translation() -> None:
    keys, de = used_keys(), german()
    assert len(keys) > 200  # the extraction found the page's texts
    assert sorted(keys - de.keys()) == []
    assert sorted(de.keys() - keys) == []  # no stale entries


def test_translations_keep_their_placeholders() -> None:
    for key, text in german().items():
        assert placeholders(key) == placeholders(text), key
        assert text.strip(), key


def test_page_promises_survive_translation() -> None:
    """The boundary sentences keep their meaning in German."""
    de = german()
    tagline = next(k for k in de if k.startswith("Observed, calculated"))
    assert "nie, dass eine Route sicher ist" in de[tagline]
    assert (
        "keine Gefahrenbewertung"
        in de[next(k for k in de if k.startswith("Terrain slope (calc"))]
    )
    assert "kein Urteil" in de["“Large difference” is a display hint, not a verdict."]


def test_static_screen_reader_labels_are_translated() -> None:
    """Phase 16.1: every aria-label in index.html is marked for translation,
    except the language list, which names both languages on purpose."""
    html = (STATIC / "index.html").read_text("utf-8")
    tags = re.findall(r"<[^>]*aria-label=\"([^\"]+)\"[^>]*>", html)
    marked = re.findall(
        r"<[^>]*aria-label=\"([^\"]+)\"[^>]*data-i18n-label[^>]*>", html
    )
    assert set(tags) - set(marked) == {"Language / Sprache", "About ALPHA"}
    assert "Tracks" in marked and "Elevation series" in marked
