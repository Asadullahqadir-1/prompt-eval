import json
import sys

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


def test_show_prints_only_the_failed_replies(monkeypatch, tmp_path, capsys):
    cases = [{"name": n, "input": n, "checks": {"contains": ["ok"]}} for n in ("good", "bad")]
    (tmp_path / "cases.json").write_text(json.dumps(cases))
    (tmp_path / "p.txt").write_text("prompt")
    monkeypatch.setattr(app, "ask", lambda prompt, text: "ok fine" if text == "good" else "line one\nline two")
    files = [str(tmp_path / "cases.json"), str(tmp_path / "p.txt")]
    monkeypatch.setattr(sys, "argv", ["evaluate.py", *files])
    app.main()
    assert "line one" not in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["evaluate.py", *files, "--show"])
    app.main()
    shown = capsys.readouterr().out
    assert "        line one\n        line two" in shown and "ok fine" not in shown


def test_a_case_must_pass_every_time(monkeypatch):
    replies, options = iter(["ok", "no", "ok", "ok", "ok", "ok"]), []
    monkeypatch.setattr(app, "ask", lambda *a, **o: options.append(o) or next(replies))
    cases = [{"name": n, "input": n, "checks": {"contains": ["ok"]}} for n in ("shaky", "steady")]
    shaky, steady = evaluate("p", cases, runs=3)
    assert (shaky["passed"], shaky["reply"], bool(shaky["broken"])) == (2, "no", True)
    assert (steady["passed"], steady["broken"]) == (3, [])
    assert options == [{"temperature": 0.7}] * 6


def test_results_can_be_saved_once(monkeypatch, tmp_path):
    (tmp_path / "cases.json").write_text(json.dumps([{"name": "one", "input": "x", "checks": {"contains": ["ok"]}}]))
    (tmp_path / "p.txt").write_text("prompt")
    monkeypatch.setattr(app, "ask", lambda *a: "ok")
    saved = tmp_path / "results.json"
    monkeypatch.setattr(sys, "argv", ["evaluate.py", str(tmp_path / "cases.json"), str(tmp_path / "p.txt"), "--save", str(saved)])
    app.main()
    report = json.loads(saved.read_text(encoding="utf-8"))
    assert report[0]["pass_rate"] == 100 and report[0]["results"][0]["reply"] == "ok"
    with pytest.raises(ValueError, match="already exists"):
        app.main()


def test_exact_answers_beginnings_and_shortest_length():
    assert check(" Positive\n", {"equals": "positive", "starts_with": "POS", "min_words": 1}) == []
    assert check("It is positive", {"equals": "positive", "starts_with": "pos", "min_words": 4}) == [
        "is not exactly 'positive'", "does not start with 'pos'", "3 words, at least 4 wanted"]


@pytest.mark.parametrize("checks", [{"max_words": "40"}, {"min_words": True}, {"equals": 5}, {"regex": ["a"]}])
def test_values_of_the_wrong_kind_are_found_early(checks):
    with pytest.raises(ValueError, match="must be (text|a whole number)"):
        validate([{"name": "one", "input": "x", "checks": checks}])


def test_results_are_compared_with_an_earlier_run(tmp_path, monkeypatch, capsys):
    case = lambda name, word: {"name": name, "input": "x", "checks": {"contains": [word]}}
    (tmp_path / "cases.json").write_text(json.dumps([case("new case", "good"), case("b", "good"), case("a", "bad")]))
    (tmp_path / "p.txt").write_text("prompt")
    old = [{"prompt": "p", "results": [{"name": "a", "broken": []}, {"name": "b", "broken": ["missing"]}]}]
    (tmp_path / "old.json").write_text(json.dumps(old))
    monkeypatch.setattr(app, "ask", lambda *a, **k: "good")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["evaluate.py", "cases.json", "p.txt", "--before", "old.json"])
    app.main()
    assert capsys.readouterr().out.endswith("Since old.json:\n  fixed: b\n  newly broken: a\n")
    for text in ("{}", "[]", "oops"):
        (tmp_path / "old.json").write_text(text)
        with pytest.raises(ValueError, match="not written by --save"):
            app.main()


def test_two_cases_cannot_share_a_name():
    case = {"name": "refund", "input": "x", "checks": {"contains": ["y"]}}
    with pytest.raises(ValueError, match="Two cases are called 'refund'"):
        validate([case, {**case, "name": "other"}, case])


def test_endings():
    assert check("Goodbye, Team\n", {"ends_with": "team"}) == []
    assert check("Goodbye", {"ends_with": "team"}) == ["does not end with 'team'"]


def test_one_of_several_words_is_enough():
    assert check("We will repay you", {"any_of": ["refund", "repay"]}) == []
    assert check("Sorry", {"any_of": ["refund", "repay"]}) == ["has none of: refund, repay"]
    with pytest.raises(ValueError, match="any_of must be a list"):
        validate([{"name": "one", "input": "x", "checks": {"any_of": "refund"}}])


def test_values_in_a_json_reply():
    rules = {"json_values": {"city": "لاہور", "count": 1}}
    assert check('{"city": "لاہور", "count": 1, "x": 0}', rules) == []
    assert check('{"city": "Multan", "count": true}', rules) == ["'city' is \"Multan\", not \"لاہور\"", "'count' is true, not 1"]
    assert check('{"city": "لاہور"}', {**rules, "json_keys": ["count"]}) == ["JSON has no 'count'"]
    with pytest.raises(ValueError, match="must be pairs"):
        validate([{"name": "one", "input": "x", "checks": {"json_values": ["a"]}}])


def test_only_some_cases_run(tmp_path, monkeypatch, capsys):
    (tmp_path / "c.json").write_text(json.dumps([{"name": n, "input": n, "checks": {"contains": ["ok"]}} for n in ("Refund late", "Greeting")]))
    (tmp_path / "p.txt").write_text("prompt")
    asked = []
    monkeypatch.setattr(app, "ask", lambda prompt, text: asked.append(text) or "ok")
    monkeypatch.setattr(sys, "argv", ["evaluate.py", str(tmp_path / "c.json"), str(tmp_path / "p.txt"), "--only", "refund"])
    app.main()
    assert asked == ["Refund late"]
    monkeypatch.setattr(sys, "argv", ["evaluate.py", str(tmp_path / "c.json"), str(tmp_path / "p.txt"), "--only", "zzz"])
    with pytest.raises(ValueError, match="No case has"):
        app.main()


def test_a_table_for_a_pull_request():
    result = lambda name, *broken: {"name": name, "broken": list(broken)}
    table = app.to_markdown(["a.txt", "b.txt"], [[result("x|y", "missing 'refund'"), result("two")], [result("x|y"), result("two")]])
    assert table.splitlines() == ["| Case | a.txt | b.txt |", "|---|---|---|", "| x\\|y | missing 'refund' | pass |",
                                  "| two | pass | pass |", "| **Passed** | **50%** | **100%** |"]


def test_numbers_without_quotes_are_found_early():
    with pytest.raises(ValueError, match="every word of contains must be in quotes"):
        validate([{"name": "a", "input": "b", "checks": {"contains": [5]}}])
    with pytest.raises(ValueError, match="input must be text"):
        validate([{"name": "a", "input": 5, "checks": {"contains": ["5"]}}])


def test_files_from_notepad(tmp_path, monkeypatch):
    (tmp_path / "c.json").write_text('[{"name": "a", "input": "b", "checks": {"contains": ["ok"]}}]', encoding="utf-8-sig")
    (tmp_path / "p.txt").write_text("Be kind", encoding="utf-8-sig")
    prompts = []
    monkeypatch.setattr(app, "ask", lambda prompt, text: prompts.append(prompt) or "ok")
    monkeypatch.setattr(sys, "argv", ["evaluate.py", str(tmp_path / "c.json"), str(tmp_path / "p.txt")])
    app.main()
    assert prompts == ["Be kind"]


def test_not_regex():
    rules = {"not_regex": r"\d{4,}"}
    assert check("Call us", rules) == [] and "but says '12345'" in check("Call 12345", rules)[0]
    with pytest.raises(ValueError, match="does not work"):
        validate([{"name": "a", "input": "b", "checks": {"not_regex": "("}}])
