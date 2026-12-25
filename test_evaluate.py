import pytest

import evaluate as app
from evaluate import check, compare, evaluate, pass_rate, validate


def test_each_kind_of_check():
    assert check("Refund in 5 days", {"contains": ["refund"], "regex": r"\d+ days", "max_words": 5}) == []
    assert len(check("I cannot help", {"contains": ["refund"], "not_contains": ["cannot"], "max_words": 2})) == 3
    assert check('{"a": 1}', {"json_keys": ["a"]}) == []
    assert check('[1]', {"json_keys": ["a"]}) == ["JSON has no 'a'"]
    assert check("oops", {"json_keys": ["a"]}) == ["is not valid JSON"]


@pytest.mark.parametrize("change, message", [
    ({"checks": {"containz": ["y"]}}, "unknown check: containz"),
    ({"checks": {"contains": "refund"}}, "must be a list"),
    ({"checks": {"regex": "("}}, "does not work"),
    ({"checks": {}}, "always pass"),
])
def test_mistakes_are_found_before_the_model_runs(change, message):
    good = {"name": "one", "input": "x", "checks": {"contains": ["y"]}}
    validate([good])
    with pytest.raises(ValueError, match=message):
        validate([good, {**good, **change}])


def test_cases_file_must_have_complete_cases():
    for wrong in ([], {}, [{"name": "one"}], ["text"]):
        with pytest.raises(ValueError):
            validate(wrong)


def test_comparison_shows_fixes_and_regressions(monkeypatch):
    cases = [{"name": n, "input": n, "checks": {"contains": ["ok"]}} for n in ("one", "two")]
    monkeypatch.setattr(app, "ask", lambda prompt, text: "ok" if (prompt, text) in {("old", "one"), ("new", "two")} else "no")
    old, new = evaluate("old", cases), evaluate("new", cases)
    assert pass_rate(old) == 50
    assert compare(old, new) == {"fixed": ["two"], "newly broken": ["one"]}
