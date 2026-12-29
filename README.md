# Prompt Eval

Unit tests for prompts: run the same cases against two versions and see which one is better.

Runs on your own computer with a free local model. No API key, no paid service.

## Set up

Install [Ollama](https://ollama.com) and Python 3.11 or newer, then:

```
ollama create local-ai -f Modelfile
pip install -r requirements.txt
```

If your computer is slow, set the environment variable `OLLAMA_TIMEOUT` to the number of seconds to wait
for a reply. Without it, that is 300.

## Use it

```
python evaluate.py example/cases.json example/short.txt example/friendly.txt
python evaluate.py example/cases.json example/short.txt --save monday.json
python evaluate.py example/cases.json example/short.txt --before monday.json   # what changed since then
```

While you work on one problem, add `--only refund` to run just the cases with that word in their name.

## How it works

1. Each case has an input and checks: `contains`, `any_of`, `not_contains`, `equals`, `starts_with`, `ends_with`,
   `regex`, `not_regex`, `min_words`, `max_words`, `json_keys`, `json_values`.
2. Every case runs against each prompt.
3. The report shows the pass rate, and which cases the new prompt fixed or broke.
4. `--min 80` makes the command fail below 80%, for use in automated checks.
5. `--runs 3` asks every case three times, and all three replies must pass.
6. `--save results.json` keeps every reply and score, so you can compare them later.
   A name such as `results.md` gives a table to paste into a pull request instead.
7. `--show` prints the full reply of every failed case, so you can see what went wrong.

## Limits

- The checks are exact rules. They cannot judge tone or whether a fact is true.
- A handful of cases gives only a rough score. Add real examples as you find them.
- The automated tests (`pytest`) use a stand-in for the model. Answer quality with a real model
  has not been measured.
