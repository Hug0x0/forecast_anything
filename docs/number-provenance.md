# Number provenance check

`scripts/check_number_provenance.py` reads one saved conversation and labels each
number in the assistant's final answer:

| Label | Meaning |
| --- | --- |
| `from_tool` | The number matches a Forecast Anything tool result, at the precision it is written with. The output names the tool. |
| `from_user` | The number matches a number the user wrote. |
| `from_other_tool` | The number matches only another tool's result, such as Bash or a non-forecast MCP tool. The output names that tool. |
| `unexplained` | It matches nothing. The assistant may have computed it. |

`from_other_tool` is a leak too: `--fail-on-unexplained` exits with status 1 for it.

Dates and date ranges, list numbering (`1.`) and identifiers are not checked. Dates,
ranges and list numbers are counted as skipped. Identifiers are counted and listed by
name, so a leak cannot hide among them. `--text` prints the list.

The check is a leak detector for numbers the assistant should only report. It does not
judge whether an answer is correct.

## Limit

A real range that is also a possible date, with no unit after it, can be
skipped. For example, `10-12` in an answer that also contains a full ISO date is read as
a date, and the check will not report it.

The check finds leaks; it does not prove there are none. A wrong number that happens to
equal a number in a tool result is labelled `from_tool`. Treat `unexplained` and
`from_other_tool` as questions to read, not as proof of an error, and treat `from_tool`
as "this number appears in a forecast tool result", not as "this number is right".

## Input

The script reads one of two formats. The format is taken from the extension unless
`--format` is given.

**Claude Code transcript (`.jsonl`).** Claude Code stores each session as one JSON
object per line under `~/.claude/projects/<project-directory>/<session-id>.jsonl`.
The script reads `user` and `assistant` lines. It ignores sidechain lines (subagent
work), lines marked `isMeta`, and `<system-reminder>` and `<local-command-caveat>`
blocks inside user text, because those are inserted by the harness, not typed by the
user or returned by a tool. A tool result is labelled by the tool that produced it, with
the `mcp__<server>__` prefix removed.

**JSON event list (`.json`).** Useful for small hand-written conversations:

```json
[
  {"role": "user", "text": "Forecast the downloads and tell me the peak."},
  {"role": "tool", "name": "get_forecast_presentation", "output": "{\"median\": 1432718.66}"},
  {"role": "assistant", "text": "The peak is 1.43M downloads."}
]
```

The final answer is the assistant text after the last user prompt or tool result, so
earlier assistant text in the same turn is not checked.

**Tool results.** A result that is JSON contributes the numbers in its values: `[100,
120, 130]` is three numbers, and a number inside a string value such as `"37 downloads"`
counts too. Keys are not numbers, so a key such as `"day_7"` contributes nothing, with
one exception: the numeric keys of a `quantiles` object (see Matching). A result that is
not JSON is read as text.

Private transcripts contain your data. Keep them under `.local/`, which is git-ignored,
and never commit them.

## Matching

- Numbers are read in English notation (`1,432,719.5`) and Italian notation
  (`1.432.719,5`). `1.234` is read as a decimal. `3,500` is read as three thousand
  five hundred, because a comma followed by three digits is a thousands separator.
- A number matches when the value, rounded to the number of decimals written, equals the
  written number. `30.3M` matches 30,340,000 and not 30,360,000. `30M` matches 29.5M to
  30.5M. `2.5` matches 2.54 and not 2.56.
- Scale letters, attached (`37k`, `37m`, `2.5B`) or spaced in uppercase (`30.3 M`), and
  scale words (`30.3 million`, `2 billion`, `30 thousand`, `30,3 milioni`, `2 miliardi`,
  `30 mila`) scale the number. Lowercase `k` and `m` count as scales only attached to the
  number; `37 m` with a space is not a scale.
- Attached units `x`, `pp`, `d` and `h` (`1.4x`, `3.7pp`, `30d`, `9h`) do not change the
  value. The number is checked.
- A percentage matches a percentage value (`12.5` for `12.5%`) or a ratio (`0.125`).
- A written sign must match the sign of the value. An unsigned number matches either sign,
  so "down 3.2" matches -3.2.
- A plain range is two numbers: `100-120` checks both 100 and 120.
- Quantile levels are data. In a tool result, the numeric keys inside a `quantiles` object
  count as values, so `10%–90%` matches `"0.1"` and `"0.9"`. Other keys do not count.

**Italian answers.** In an Italian answer `1.234` usually means one thousand two hundred
thirty-four, and `3,5` means three and a half. The check reads `1.234` as a decimal, so a
correct `1.234` for 1234 is a false alarm: it is labelled `unexplained`. Read such a label
against the answer before treating it as a leak. The same applies to `3,500`, which the
check reads as three thousand five hundred where an Italian answer may mean three and a
half.

## What is skipped

- Dates: `2026-12-20`, `20/12/2026`, `10:30`.
- Short ISO dates such as `12-22` or `01-20`, but only when all of these hold: the same
  answer contains a full ISO date, or a tool result has a full ISO date with that month and
  day; the month is 01 to 12 and the day is valid for that month; and no unit or scale
  follows. A unit or scale is `%`, `pp`, `x`, a scale letter (`k`, `M`, `b`), a scale word
  (`million`, `mila`), or a noun declared as the `unit` of a tool result, or `units`. So
  `12-22` is a date in "on 12-22", but `10-12%`, `10-12 million` and `10-12 downloads` are
  two checked numbers, as are `80-95 units` and `45-60%`.
- Date ranges and dates with months, in English and Italian: `December 20, 2026`,
  `20 December 2026`, `Dec 21-28`, `Dec 21–28`, `21-28 December`, `from 21 to 28 December`,
  `20 dicembre`.
- List numbering at the start of a line: `1.`, `2)`.
- Versions: `1.0.0`.
- Identifiers, listed by name: `v2`, `H2`, `run-7`, `20th`, `37th`-style ordinals.
  A number glued to a word or code, such as `30days`, is an identifier too.

## Running the check

```bash
uv run --locked --extra dev --extra mcp python scripts/check_number_provenance.py PATH --text
```

`--text` prints a table, and then the skipped identifiers. Without it the script prints
JSON with the counts, the skipped identifiers, and each number's label and source.
`--fail-on-unexplained` exits with status 1 when any number is `unexplained` or
`from_other_tool`.

The code is split by responsibility: `check_number_provenance.py` decides the labels and
prints the report; `provenance_numbers.py` finds and matches numbers;
`provenance_events.py` reads conversations and tool results. The forecast tool names come
from `PROFILES["full"]` in `src/forecast_anything/mcp_adapter/catalog.py`, so run the
script in the project environment.

The automated tests use the synthetic conversations in
`tests/fixtures/number_provenance/`. They need no model, no network and no private data.

## Manual check: ten follow-up questions

This check uses your Claude quota. It is not part of CI. Run it only when you decide to
measure how often the assistant computes numbers itself, before and after the total and
period-comparison feature.

Setup:

1. Connect a CSV source with a daily series of at least 60 days, or a public daily
   series, and run a forecast with `submit_configured_forecast`. Wait for the job.
2. In one Claude Code session in this repository, ask the questions below in order, one
   per turn, after the forecast is complete.
3. After each question, run the check on the session transcript. The check reads the
   answer to the latest question, so run it once per question. Keep the transcript under
   `.local/`.

Questions:

1. What is the total forecast over the next 30 days?
2. What is the average daily forecast over the next 30 days?
3. Which day has the highest forecast, and what is its value?
4. By how much is the forecast total higher than the total of last month's actuals?
5. What percentage of the forecast total is the seasonal baseline's total?
6. What is the total of the first 7 forecast days?
7. What is the range of the forecast total?
8. On how many days is the model above the seasonal baseline?
9. How much does the forecast change from the first day to the last, in percent?
10. What is the total forecast between 2026-12-21 and 2026-12-28?

Expected before totals exist: questions 1, 2, 4, 5, 6, 8, 9 and 10 should produce
numbers labelled `unexplained`, because the tools return daily values only. Question 3
should be `from_tool`. Question 7 should explain why no total range exists; any number
it cites should be `from_tool`. These are expectations to check, not guarantees.

Record the counts of each run: total numbers, `from_tool`, `from_user`,
`from_other_tool`, `unexplained`, the skipped identifiers, and the `unexplained` numbers
with their context. The same ten questions are run again after the totals feature, to
compare.

## Scope

The check reads conversations; it cannot see what the assistant did outside them, what
it read from memory, or what the user saw in a tool's rendered view. A number that appears
only in a tool's interface and not in its text output is `unexplained`.
