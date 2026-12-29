"""Usage: python evaluate.py cases.json prompt_a.txt [prompt_b.txt] [--min 80] [--show] [--runs 3] [--save results.json]
Add --before results.json to see what changed since an earlier --save."""
import argparse
import json
import re
from pathlib import Path

from llm import ask, run_cli


KNOWN = {"any_of", "equals", "starts_with", "ends_with", "min_words", "contains", "not_contains", "regex", "not_regex", "max_words", "json_keys", "json_values"}


def validate(cases) -> None:
    """Find mistakes in the cases file before spending minutes on the model."""
    if not isinstance(cases, list) or not cases:
        raise ValueError("The cases file must be a list with at least one case.")
    for number, case in enumerate(cases, 1):
        missing = [key for key in ("name", "input", "checks") if not isinstance(case, dict) or key not in case]
        if missing:
            raise ValueError(f"Case {number} has no {', '.join(missing)}.")
        label = f"Case {number} ({case['name']})"
        if not isinstance(case["input"], str):
            raise ValueError(f"{label}: input must be text.")
        if not case["checks"]:
            raise ValueError(f"{label} has no checks, so it would always pass.")
        if unknown := set(case["checks"]) - KNOWN:
            raise ValueError(f"{label} has an unknown check: {', '.join(sorted(unknown))}.")
        for rule in ("any_of", "contains", "not_contains", "json_keys"):
            if not isinstance(case["checks"].get(rule, []), list):
                raise ValueError(f"{label}: {rule} must be a list, such as [\"refund\"].")
            if not all(isinstance(word, str) for word in case["checks"].get(rule, [])):
                raise ValueError(f"{label}: every word of {rule} must be in quotes, such as \"5\".")
        for rule, kind, name in (("equals", str, "text"), ("starts_with", str, "text"), ("ends_with", str, "text"), ("regex", str, "text"), ("not_regex", str, "text"),
                                 ("min_words", int, "a whole number"), ("max_words", int, "a whole number")):
            if rule in case["checks"] and type(case["checks"][rule]) is not kind:
                raise ValueError(f"{label}: {rule} must be {name}.")
        if not isinstance(case["checks"].get("json_values", {}), dict):
            raise ValueError(f"{label}: json_values must be pairs, such as {{\"city\": \"Lahore\"}}.")
        try:
            for rule in ("regex", "not_regex"):
                re.compile(case["checks"].get(rule, ""))
        except re.error as e:
            raise ValueError(f"{label} has a regex that does not work: {e}.") from None
    names = [case["name"] for case in cases]
    if repeated := next((n for n in names if names.count(n) > 1), None):
        raise ValueError(f"Two cases are called '{repeated}'. Results are compared by name, so each name must be different.")


def check(reply: str, rules: dict) -> list[str]:
    """Return the rules that the reply breaks."""
    text, broken = reply.lower(), []
    broken += [f"missing '{w}'" for w in rules.get("contains", []) if w.lower() not in text]
    broken += [f"should not say '{w}'" for w in rules.get("not_contains", []) if w.lower() in text]
    if "any_of" in rules and not any(w.lower() in text for w in rules["any_of"]):
        broken.append("has none of: " + ", ".join(rules["any_of"]))
    if "regex" in rules and not re.search(rules["regex"], reply):
        broken.append(f"does not match {rules['regex']}")
    if "not_regex" in rules and (found := re.search(rules["not_regex"], reply)):
        broken.append(f"should not match {rules['not_regex']}, but says '{found[0]}'")
    if "equals" in rules and " ".join(text.split()) != " ".join(rules["equals"].lower().split()):
        broken.append(f"is not exactly '{rules['equals']}'")
    if "starts_with" in rules and not text.lstrip().startswith(rules["starts_with"].lower()):
        broken.append(f"does not start with '{rules['starts_with']}'")
    if "ends_with" in rules and not text.rstrip().endswith(rules["ends_with"].lower()):
        broken.append(f"does not end with '{rules['ends_with']}'")
    if "min_words" in rules and len(reply.split()) < rules["min_words"]:
        broken.append(f"{len(reply.split())} words, at least {rules['min_words']} wanted")
    if "max_words" in rules and len(reply.split()) > rules["max_words"]:
        broken.append(f"{len(reply.split())} words, limit {rules['max_words']}")
    if "json_keys" in rules or "json_values" in rules:
        try:
            data = json.loads(reply)
            absent = [k for k in [*rules.get("json_keys", []), *rules.get("json_values", {})] if not isinstance(data, dict) or k not in data]
            broken += [f"JSON has no '{k}'" for k in dict.fromkeys(absent)]
            broken += [f"'{k}' is {json.dumps(data[k], ensure_ascii=False)}, not {json.dumps(v, ensure_ascii=False)}"
                       for k, v in rules.get("json_values", {}).items() if k not in absent and (data[k] != v or type(data[k]) is not type(v))]
        except json.JSONDecodeError:
            broken.append("is not valid JSON")
    return broken


def evaluate(prompt: str, cases: list[dict], runs: int = 1) -> list[dict]:
    """Ask each case one or more times. A case passes only if every reply passes, so luck does not count."""
    # At temperature 0 the model gives almost the same reply every time, so repeating it would prove nothing
    options = {"temperature": 0.7} if runs > 1 else {}
    results = []
    for case in cases:
        replies = [ask(prompt, case["input"], **options) for _ in range(runs)]
        checked = [(check(reply, case["checks"]), reply) for reply in replies]
        broken, reply = next((c for c in checked if c[0]), checked[0])
        results.append({"name": case["name"], "broken": broken, "reply": reply,
                        "passed": sum(not b for b, _ in checked), "runs": runs})
    return results


def pass_rate(results: list[dict]) -> float:
    return 100 * sum(not r["broken"] for r in results) / len(results)


def compare(old: list[dict], new: list[dict]) -> dict[str, list[str]]:
    """Cases are matched by name, because the cases file may have changed since an earlier run."""
    before = {r["name"]: bool(r["broken"]) for r in old}
    pairs = [(r["name"], before[r["name"]], bool(r["broken"])) for r in new if r["name"] in before]
    return {"fixed": [n for n, a, b in pairs if a and not b], "newly broken": [n for n, a, b in pairs if b and not a]}


def to_markdown(prompts: list[str], runs: list[list[dict]]) -> str:
    """One row for each case and one column for each prompt."""
    cell = lambda text: str(text).replace("|", "\\|").replace("\n", " ")
    lines = ["| Case | " + " | ".join(map(cell, prompts)) + " |", "|---" * (len(prompts) + 1) + "|"]
    for results in zip(*runs):
        lines.append(f"| {cell(results[0]['name'])} | " + " | ".join(cell("; ".join(r["broken"])) or "pass" for r in results) + " |")
    return "\n".join([*lines, "| **Passed** | " + " | ".join(f"**{pass_rate(r):.0f}%**" for r in runs) + " |"]) + "\n"


def load_results(path: Path) -> list[dict]:
    """The results of the last prompt in a file written by --save."""
    try:
        results = json.loads(path.read_text(encoding="utf-8"))[-1]["results"]
        if all({"name", "broken"} <= set(r) for r in results):
            return results
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        pass
    raise ValueError(f"{path} was not written by --save.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cases")
    parser.add_argument("prompts", nargs="+")
    parser.add_argument("--only", help="run only the cases with this text in their name")
    parser.add_argument("--min", type=float, default=0, help="fail if the last prompt scores below this percentage")
    parser.add_argument("--runs", type=int, default=1, help="ask every case this many times")
    parser.add_argument("--save", type=Path, help="write every result to a new JSON file")
    parser.add_argument("--before", type=Path, help="compare with a file from an earlier --save")
    parser.add_argument("--show", action="store_true", help="also print the reply of every failed case")
    args = parser.parse_args()
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8-sig"))
    validate(cases)
    if args.only is not None:
        cases = [case for case in cases if args.only.lower() in str(case["name"]).lower()]
        if not cases:
            raise ValueError(f"No case has '{args.only}' in its name.")
    if args.runs < 1:
        raise ValueError("--runs must be at least 1.")
    if args.save and args.save.exists():
        raise ValueError(f"{args.save} already exists. Choose another name.")
    earlier = load_results(args.before) if args.before else None
    runs = []
    for path in args.prompts:
        results = evaluate(Path(path).read_text(encoding="utf-8-sig"), cases, args.runs)
        runs.append(results)
        print(f"\n{path}: {pass_rate(results):.0f}% passed")
        for r in results:
            count = f" ({r['passed']} of {r['runs']} passed)" if r["runs"] > 1 else ""
            print(f"  {'FAIL' if r['broken'] else 'pass'}  {r['name']}{count}" + (f": {'; '.join(r['broken'])}" if r["broken"] else ""))
            if args.show and r["broken"]:
                print("        " + (r["reply"].strip() or "(empty reply)").replace("\n", "\n        "))
    if args.save:
        report = [{"prompt": path, "pass_rate": round(pass_rate(r), 1), "results": r} for path, r in zip(args.prompts, runs)]
        table = args.save.suffix.lower() == ".md"
        args.save.write_text(to_markdown(args.prompts, runs) if table else json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved to {args.save}")
    if len(runs) > 1:
        for change, names in compare(runs[0], runs[-1]).items():
            print(f"\n{change}: {', '.join(names) or 'none'}")
    if earlier is not None:
        print(f"\nSince {args.before}:")
        for change, names in compare(earlier, runs[-1]).items():
            print(f"  {change}: {', '.join(names) or 'none'}")
    if pass_rate(runs[-1]) < args.min:
        raise SystemExit(1)


if __name__ == "__main__":
    run_cli(main)
