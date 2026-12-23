import pytest

import evaluate as app
from evaluate import check, compare, evaluate, pass_rate


def test_each_kind_of_check():
    assert check("Refund in 5 days", {"contains": ["refund"], "regex": r"\d+ days", "max_words": 5}) == []
    assert len(check("I cannot help", {"contains": ["refund"], "not_contains": ["cannot"], "max_words": 2})) == 3
    assert check('{"a": 1}', {"json_keys": ["a"]}) == []
    assert check('[1]', {"json_keys": ["a"]}) == ["JSON has no 'a'"]
    assert check("oops", {"json_keys": ["a"]}) == ["is not valid JSON"]


def test_typo_in_a_check_is_an_error_not_a_pass():
    with pytest.raises(ValueError):
        check("x", {"containz": ["y"]})


def test_comparison_shows_fixes_and_regressions(monkeypatch):
    cases = [{"name": n, "input": n, "checks": {"contains": ["ok"]}} for n in ("one", "two")]
    monkeypatch.setattr(app, "ask", lambda prompt, text: "ok" if (prompt, text) in {("old", "one"), ("new", "two")} else "no")
    old, new = evaluate("old", cases), evaluate("new", cases)
    assert pass_rate(old) == 50
    assert compare(old, new) == {"fixed": ["two"], "newly broken": ["one"]}
