"""The plain-language rules linter over the code-rendered strings (lib/plain_language.py, #1735).

No model runs: the rules are the data in ``plain-language-rules.yaml``. Every string
``plain_english.rendered_lines()`` names must carry no finding of severity ``breach``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from lib.plain_english import rendered_lines
from lib.plain_language import RULES_FILE, breaches, check, mask_prose, plain, rules_path, split_sentences
from lib.plain_language_pages import page_lines, pieces


@pytest.fixture(scope="module")
def rules() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(rules_path().read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="module")
def lines() -> dict[str, str]:
    return rendered_lines()


def _rule_ids(text: str, rules: dict[str, Any]) -> list[str]:
    return [f["rule"] for f in breaches(text, rules)]


def test_every_code_rendered_string_has_no_breach(rules: dict[str, Any], lines: dict[str, str]) -> None:
    found = {key: [(f["rule"], f["sentence"]) for f in breaches(text, rules)] for key, text in lines.items()}
    assert {key: hits for key, hits in found.items() if hits} == {}


@pytest.mark.parametrize("prefix", [
    "card.", "GATE_CHANGE.", "GATE_NOUN.", "GATE_TASK.", "GATE_GAP.", "DISCLOSURES.", "guidance.", "hint.",
    "not_found.", "default.row.", "default.step.", "citizen.row.", "handover.row.", "fleet.fleet_front.",
    "fleet.fleet_next_steps.", "fleet.fleet_page_live.", "fleet.fleet_page_assets.", "source.top_card.",
    "source.headline.",
])
def test_each_source_of_rendered_text_is_read(prefix: str, lines: dict[str, str]) -> None:
    assert any(key.startswith(prefix) and text for key, text in lines.items())


@pytest.mark.parametrize(("planted", "rule"), [
    ("Run " + "the very " * 10 + "check.", "instruction-length"),
    ("The scan reads " + "one more " * 12 + "file.", "description-length"),
    ("Open the report and then run the check.", "one-instruction"),
    ("Merge the change after it is used.", "active-voice"),
    ("The gate holds after merging.", "no-ing-nouns"),
    ("The rubric names the gate.", "glossary"),
])
def test_a_planted_breach_fails(planted: str, rule: str, rules: dict[str, Any], lines: dict[str, str]) -> None:
    shipped = lines["GATE_GAP.linters"]
    assert _rule_ids(f"{shipped}.", rules) == []
    assert _rule_ids(f"{shipped}. {planted}", rules) == [rule]


def test_a_code_span_is_masked_before_the_joiners_and_counts_as_one_word(rules: dict[str, Any]) -> None:
    assert _rule_ids("Run `cd app; run the suite` in CI.", rules) == []
    assert _rule_ids("Add `lint and test` as the job name.", rules) == []
    assert _rule_ids("Name the job `a b c d e f g h i j k l m n o p q r s t u v`.", rules) == []
    assert _rule_ids("Run the app; run the suite.", rules) == ["one-instruction"]
    # an end mark inside code ends no sentence, and a glossary word inside code is not prose
    assert _rule_ids("Read `docs/a. rubric.md` first.", rules) == []


def test_a_double_backtick_span_is_one_span_and_hides_no_later_prose(rules: dict[str, Any]) -> None:
    assert _rule_ids("Read ``rubric item`name`` first.", rules) == []
    assert _rule_ids("Read ``a`b`` in the rubric `now`.", rules) == ["glossary"]


def test_single_quoted_script_prose_and_bold_words_are_read() -> None:
    script = "(function () {\n  x = 1; // the page's note\n  return '<p>The rubric names every gate.</p>';\n})();"
    assert pieces(script) == ["The rubric names every gate."]
    assert pieces("**The rubric**.") == ["**The rubric**."]


def test_markdown_reads_as_its_words(rules: dict[str, Any]) -> None:
    link = "**Start here:** [run the check](https://example.invalid/a/very/long/path) now."
    assert check(link, rules) == []


def test_a_passive_description_is_advice_and_is_not_a_breach(rules: dict[str, Any]) -> None:
    sentence = "The file is used by every build."
    assert [(f["rule"], f["severity"]) for f in check(sentence, rules)] == [("active-voice", "advice")]
    assert breaches(sentence, rules) == []


def test_a_participial_adjective_before_its_noun_passes(rules: dict[str, Any]) -> None:
    assert check("The page shows a list of existing files.", rules) == []
    assert _rule_ids("The job stops after missing the deadline.", rules) == ["no-ing-nouns"]


def test_page_prose_is_read_from_literals_and_from_the_script_they_hold(tmp_path: Path) -> None:
    module = tmp_path / "fleet_page_demo.py"
    module.write_text(
        '''"""A docstring is never page text, even a long one."""
NAME = "an_id"
LINE = f"Open the {NAME} page and read it."
SCRIPT = r"""(function () {
  // A comment is never page text either.
  var out = "<h2>One heading of four</h2><p>The rubric names "
    + "every gate here.</p>";
})();"""
''', encoding="utf-8")
    (tmp_path / "fleet_demo_schema.py").write_text('X = "A schema description is not page text."\n', encoding="utf-8")
    assert sorted(page_lines(tmp_path).values()) == [
        "One heading of four", "Open the N page and read it.", "The rubric names every gate here."]
    assert pieces("word") == [] and pieces("an_id") == []
    assert pieces(":root{--a:#fff} .x{color: red and blue}") == []
    assert pieces('Answer in this shape: {"label": "one"}') != []


def test_two_literals_on_one_line_are_both_read(tmp_path: Path) -> None:
    (tmp_path / "fleet_page_demo.py").write_text('X = ("The first sentence.", "The second sentence.")\n',
                                                 encoding="utf-8")
    assert sorted(page_lines(tmp_path).values()) == ["The first sentence.", "The second sentence."]


def test_the_bundled_rules_file_wins_over_the_deslop_original(tmp_path: Path) -> None:
    skill = tmp_path / "skills" / "assess"
    assert rules_path(skill) == tmp_path / "skills" / "deslop" / "references" / RULES_FILE
    bundled = skill / "references" / RULES_FILE
    bundled.parent.mkdir(parents=True)
    bundled.write_text("version: 1\n", encoding="utf-8")
    assert rules_path(skill) == bundled


def test_public_prose_helpers() -> None:
    assert plain("**Run** [the guide](x.md).") == "Run the guide."
    assert mask_prose("Run `a.b; if` [now](x).") == "Run codespan now."
    assert split_sentences("Run `a. b`. Then stop!", (".", "!")) == ["Run `a. b`.", "Then stop!"]
