"""The plain-language rules file and the `/deslop --plain` mode (#1734).

`skills/deslop/references/plain-language-rules.yaml` is data only: the deslop skill
applies it by reading, and the `/assess` linter (#1735) applies it with no model. The
small checker below is a reference reading of the file. It proves the data alone is
enough to flag each rule on an invented fixture, and to pass a clean one.

The fixture `tests/fixtures/deslop_plain/passage.txt` also carries deslop's own tells,
because the mode runs the deslop pass first and the plain-language rules on top.
`expected.yaml` lists both sets of findings.
"""
import re
from pathlib import Path

import pytest
import yaml  # required: the plugin contract job installs pyyaml

REPO = Path(__file__).resolve().parent.parent
DESLOP = REPO / "skills" / "deslop"
RULES_PATH = DESLOP / "references" / "plain-language-rules.yaml"
SKILL_MD = DESLOP / "SKILL.md"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "deslop_plain"

RULE_IDS = {
    "instruction-length", "description-length", "one-instruction",
    "active-voice", "no-ing-nouns", "glossary",
}


def _rules() -> dict:
    return yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))


def _by_id(rules: dict) -> dict:
    return {r["id"]: r for r in rules["rules"]}


# ── the reference checker: everything it knows comes from the rules file ────

def _sentences(text: str, rules: dict) -> list:
    ends = "".join(re.escape(c) for c in rules["sentences"]["end_marks"])
    parts = re.split(rf"(?<=[{ends}])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _words(sentence: str) -> list:
    # A backticked span counts as one word, as the rules file says.
    sentence = re.sub(r"`[^`]*`", "CODE", sentence)
    return [w for w in sentence.split() if re.search(r"\w", w)]


def _lower_words(sentence: str) -> list:
    return [w.strip(".,;:!?\"'()").lower() for w in _words(sentence)]


def _kind(sentence: str, rules: dict) -> str:
    words = _lower_words(sentence)
    opener = rules["sentences"]["instruction"]
    first_two = " ".join(words[:2])
    if words and (first_two in opener["phrases"] or words[0] in opener["phrases"]):
        return "instruction"
    if words and words[0] in opener["verbs"]:
        be_forms = _by_id(rules)["active-voice"]["detect"]["be_forms"]
        window = words[1:1 + opener["noun_opener_window"]]
        return "description" if any(w in be_forms for w in window) else "instruction"
    return "description"


def _too_long(rule: dict, sentence: str, words: list, rules: dict) -> bool:
    if "description" not in rule["applies_to"]:
        return len(_words(sentence)) > rule["max_words"]
    # A description's list items, split at a semicolon, are measured one at a time.
    marks = "".join(re.escape(m) for m in rules["sentences"]["description_item_marks"])
    return any(len(_words(item)) > rule["max_words"] for item in re.split(rf"[{marks}]", sentence))


def _stacked(rule: dict, sentence: str, words: list, rules: dict) -> bool:
    verbs = "|".join(map(re.escape, rules["sentences"]["instruction"]["verbs"]))
    # A word joiner must start a word; a punctuation joiner follows a word directly.
    joiners = rule["detect"]["joiners"]
    words_j = "|".join(re.escape(j) for j in joiners if j[0].isalpha())
    marks_j = "|".join(re.escape(j).replace(r"\ ", r"\s*") for j in joiners if not j[0].isalpha())
    pattern = rf"(?:(?<!\w)(?:{words_j})|{marks_j})\s+(?:{verbs})\b"
    return bool(re.search(pattern, sentence.lower()))


def _passive(rule: dict, sentence: str, words: list, rules: dict) -> bool:
    d = rule["detect"]
    for i, w in enumerate(words[:-1]):
        if w not in d["be_forms"]:
            continue
        nxt = words[i + 1]
        if nxt in d["may_come_between"] and i + 2 < len(words):
            nxt = words[i + 2]
        if nxt in d["not_participles"]:
            continue
        if nxt in d["irregular_participles"] or any(
            nxt.endswith(e) and len(nxt) > len(e) + 2 for e in d["participle_endings"]
        ):
            return True
    return False


def _ing_noun(rule: dict, sentence: str, words: list, rules: dict) -> bool:
    d = rule["detect"]
    joins = {*d["after_determiners"], *d["after_prepositions"], *d["determiner_then"]}
    for i, w in enumerate(words[1:], start=1):
        if not w.endswith("ing") or w in d["not_ing_forms"] or len(w) < 5:
            continue
        before = words[i - 1]
        after = words[i + 1] if i + 1 < len(words) else None
        adjective = w in d["participial_adjectives"] and before not in d["gerund_prepositions"]
        if adjective and after is not None and after not in joins:
            continue  # an adjective before its noun
        if before in d["after_prepositions"] or (
            before in d["after_determiners"] and (after is None or after in d["determiner_then"])
        ):
            return True
    return False


def _off_glossary(rule: dict, sentence: str, words: list, rules: dict) -> bool:
    lowered = sentence.lower()
    return any(
        re.search(rf"\b{re.escape(a.lower())}\b", lowered)
        for entry in rules["glossary"] for a in entry["avoid"]
    )


DETECTORS = {
    "instruction-length": _too_long,
    "description-length": _too_long,
    "one-instruction": _stacked,
    "active-voice": _passive,
    "no-ing-nouns": _ing_noun,
    "glossary": _off_glossary,
}


def _check_sentence(sentence: str, rules: dict) -> list:
    kind = _kind(sentence, rules)
    words = _lower_words(sentence)
    hits = []
    for rule in rules["rules"]:
        severity = rule["applies_to"].get(kind)
        if severity and DETECTORS[rule["id"]](rule, sentence, words, rules):
            hits.append((rule["id"], severity))
    return hits


def _check(text: str, rules: dict) -> list:
    return [(rid, sev, s) for s in _sentences(text, rules) for rid, sev in _check_sentence(s, rules)]


# ── the file is data, holds each rule, and uses no protected name ───────────

def test_rules_file_is_plain_data():
    rules = _rules()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                assert isinstance(k, str)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        else:
            assert isinstance(node, (str, int, bool)), f"not plain data: {node!r}"

    walk(rules)
    assert set(rules) == {"version", "source", "sentences", "rules", "glossary"}


def test_rules_file_holds_each_rule_with_its_limits():
    by_id = _by_id(_rules())
    assert set(by_id) == RULE_IDS
    assert by_id["instruction-length"]["max_words"] == 20
    assert by_id["description-length"]["max_words"] == 25
    for rule in by_id.values():
        assert rule["statement"].strip()
        assert set(rule["applies_to"]) <= {"instruction", "description"}
        assert set(rule["applies_to"].values()) <= {"breach", "advice"}


def test_glossary_fixes_the_toolkit_terms():
    terms = {e["term"] for e in _rules()["glossary"]}
    assert {"gate", "Step", "hazard", "condition", "not measured", "maturity model"} <= terms
    for entry in _rules()["glossary"]:
        assert entry["means"].strip() and entry["avoid"]


@pytest.mark.parametrize("path", [RULES_PATH, SKILL_MD])
def test_no_protected_standard_name(path):
    # The licence check on #1733 found no grant to restate or name the standard.
    text = path.read_text(encoding="utf-8")
    for name in ("STE100", "ASD-STE", "Simplified Technical English", "--ste"):
        assert name not in text, f"{path.name} names {name}"
    assert not re.search(r"\bSTE\b", text), f"{path.name} names STE"


# ── each rule fires on the fixture, and the clean fixture passes ────────────

def test_each_rule_fires_on_the_fixture():
    rules = _rules()
    findings = _check((FIXTURES / "passage.txt").read_text(encoding="utf-8"), rules)
    expected = yaml.safe_load((FIXTURES / "expected.yaml").read_text(encoding="utf-8"))
    got = {(rid, s) for rid, sev, s in findings if sev == "breach"}
    for item in expected["plain"]:
        assert any(rid == item["rule"] and item["quote"] in s for rid, s in got), item
    assert {rid for rid, _ in got} == RULE_IDS
    # Nothing beyond the expected findings.
    assert len(got) == len(expected["plain"])


def test_clean_fixture_passes():
    findings = _check((FIXTURES / "clean.txt").read_text(encoding="utf-8"), _rules())
    assert findings == []


@pytest.mark.parametrize("sentence", [
    "The report is written to the scratchpad.",
    # A verb opener used as a noun makes a description, not an instruction.
    "Test coverage is measured on every push.",
    "Report output was written to the scratchpad.",
])
def test_passive_in_a_description_is_advice_not_a_breach(sentence):
    assert _check(sentence, _rules()) == [("active-voice", "advice", sentence)]


def test_a_description_list_measures_each_item_but_an_instruction_is_one_sentence():
    item = " ".join(["word"] * 20)
    assert _check(f"The scan found {item}; {item}.", _rules()) == []
    long_item = " ".join(["word"] * 26)
    assert [r for r, _, _ in _check(f"The scan found {long_item}; x.", _rules())] == ["description-length"]
    assert ("instruction-length", "breach") in {(r, s) for r, s, _ in _check(f"Run {item}; {item}.", _rules())}


def test_a_negative_contraction_of_be_is_passive():
    sentence = "A lock file isn't used."
    assert _check(sentence, _rules()) == [("active-voice", "advice", sentence)]


def test_the_passive_is_used_is_flagged():
    # A short regular participle fails the ending check's length guard, so the file lists it (#1735).
    sentence = "A lock file is used for every build."
    assert _check(sentence, _rules()) == [("active-voice", "advice", sentence)]


@pytest.mark.parametrize("sentence", [
    "The scan reads a list of existing files.",
    "The report names the check for missing tests.",
    "The page shows the number of failing jobs.",
])
def test_a_participial_adjective_before_its_noun_is_no_ing_noun(sentence):
    assert _check(sentence, _rules()) == []


@pytest.mark.parametrize("sentence", [
    "The scan stops after missing the deadline.",
    "The job ends without failing.",
    # after a preposition that takes a verb form, a noun after it does not make it an adjective
    "The scan stops after matching files.",
])
def test_a_listed_adjective_used_as_a_noun_is_still_flagged(sentence):
    assert ("no-ing-nouns", "breach", sentence) in _check(sentence, _rules())


@pytest.mark.parametrize("sentence", [
    "Click the button and then open the report.",
    "Open the file; run the suite.",
    "Open the file, then run the suite.",
])
def test_each_joiner_flags_a_second_instruction(sentence):
    assert ("one-instruction", "breach", sentence) in _check(sentence, _rules())


# ── the mode runs deslop first, and both rule sets fire on one passage ──────

def _mode_section() -> str:
    text = SKILL_MD.read_text(encoding="utf-8")
    m = re.search(r"^## Plain-language mode\n(.*?)(?=^## )", text, re.S | re.M)
    assert m, "SKILL.md has no '## Plain-language mode' section"
    return m.group(1)


def test_deslop_tells_fire_on_the_same_passage():
    passage = (FIXTURES / "passage.txt").read_text(encoding="utf-8")
    skill = SKILL_MD.read_text(encoding="utf-8")
    expected = yaml.safe_load((FIXTURES / "expected.yaml").read_text(encoding="utf-8"))
    assert expected["deslop"] and expected["plain"]
    for item in expected["deslop"]:
        assert item["quote"] in passage
        heading = re.search(rf"^### {item['tell']}\. .*?(?=^### |^## )", skill, re.S | re.M)
        assert heading and item["watch"] in heading.group(0), item


def test_mode_section_names_the_file_order_and_precedence():
    section = _mode_section()
    assert "`/deslop --plain`" in section
    assert "references/plain-language-rules.yaml" in section
    # The deslop pass comes before the rules file, and the stricter rule wins.
    assert section.index("normal deslop pass first") < section.index(
        "Then apply `references/plain-language-rules.yaml`"
    )
    assert "the stricter rule wins" in section
    # Gate mode stays silent; findings are reported in audit mode only.
    assert "Gate mode stays silent" in section
    # Every rule id is named, so the findings list can cite it.
    for rid in RULE_IDS:
        assert f"`{rid}`" in section, rid
