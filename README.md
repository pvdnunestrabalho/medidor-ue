# Medidor UE

A small Windows app that shows how much you use Claude Code, measured in **UE** (*Unidade de Esforço*, "effort unit").
It works 100% offline: no internet access, no API key, no login. It only reads the files Claude Code already keeps on your PC.

The interface is in Portuguese (Brazil) or English: switch with the PT / EN buttons at the top.

## What it shows

- A dashboard in a stock-market style, with two charts kept apart on purpose:
  - **Me**: UE you spend per day, the 7-day average, and whether last week was above or below the weeks before.
  - **Claude**: how much work (UE) fits in 1% of the limit, like a stock quote. If it falls, the same work uses more of
    the plan.
  - **Diagnosis**: % of the limit used = your usage ÷ value of 1%, so it says whether the plan runs out faster because
    of you or because of the limit.
  - A "?" next to each number explains it.
- Your usage in the current 5-hour window and in the current week, as a share of the limit.
- Sessions and totals per day, month and year.
- A small always-on-top widget.
- How the size of your limits changes over the weeks.
- When available, the official plan percentage that Claude Code shows in its status line, and how much work fits in 1% of it.

## Privacy: what it reads

Medidor UE reads Claude Code's conversation logs (`~/.claude/projects/**/*.jsonl`).
**Those files contain your conversations, but the app only uses the counts**: timestamps, model name, token counts,
session id, the project folder name and the number of tool calls. It never stores or shows the text of a conversation.

It writes only to `~/.medidor-ue/` on your PC:

| File | What it holds |
|---|---|
| `config.json` | Window position, language and a fallback weekly reset time |
| `historico.db` (+ hourly copy) | The counts already read, so usage is not lost when a conversation file is deleted |
| `oficial.jsonl` | The official plan percentages captured by the status line script (optional) |

Nothing is sent anywhere.

## How UE is calculated

**1 UE = US$ 0.01 at API list prices.** Each kind of token is weighted by what it costs on the model that produced it:

```
dollars = ( input        × input_price
          + output       × output_price
          + cache_read   × cache_read_price
          + cache_write_5m × input_price × 1.25
          + cache_write_1h × input_price × 2 ) / 1,000,000
UE = dollars × 100
```

Why not just count tokens? In real use most tokens are cache reads, which cost 20 to 40 times less than writing.
Counted as raw tokens, usage looks far bigger than it is. Prices live in the `PRECOS` table in `medidor/nucleo.py`.

**Limits are measured, not guessed.** When you hit a limit, Claude Code writes a notice such as
"You've hit your 5-hour limit · resets 3:40am". The app adds up the UE spent in that window until the notice:
that is the size of the limit. 100% on the bars is the median of the last 5 hits.

- The 5-hour window starts at the 10-minute mark of the first message.
- The weekly window resets at the time taken from the weekly notice.
- Official percentage (optional): `barra_status.py` can be set as Claude Code's `statusLine` command, or you can type
  the percentages shown in Settings > Usage in the Limit tab. Between two readings of the same window that rose at
  least 5 points (and stayed below 100%), mostly on one model, UE spent ÷ points = how much 1% is worth.
- No exact conversion from UE to limit points exists: the same spend moves the meter by different amounts from window
  to window. So each limit is shown as a median and a typical range (1st to 3rd quartile), by both methods side by side,
  with a warning when they disagree.

## Install

Requirements: Windows and Python 3 (developed and tested with Python 3.15; only the standard library, with tkinter).

```powershell
git clone https://github.com/pvdnunestrabalho/medidor-ue.git
cd medidor-ue
.\instalar-atalho.ps1            # Start menu + desktop shortcut
.\instalar-atalho.ps1 -ComWindows  # also opens the widget when Windows starts
.\instalar-atalho.ps1 -Remover     # removes the shortcuts
```

Or run it directly: `pythonw medidor-ue.pyw` (`--so-widget` opens only the widget).

Optional status line, in `~/.claude/settings.json` (keep a copy of your current one first):

```json
{ "statusLine": { "type": "command", "command": "python C:/path/to/medidor-ue/barra_status.py" } }
```

Run the tests with `python -m unittest`.

## Known limits

- It only sees Claude Code on this PC. Usage on claude.ai, the mobile app or another computer counts toward the same
  limits but does not show up here.
- A model missing from the price table counts as 0 UE (the app warns how many requests that affects).
- Anthropic does not publish its limit formula and can change it at any time. UE is an estimate based on API prices,
  not the official accounting.
- Some long-context price tiers are not modelled.

## About

Built by a vibe coder with AI (Claude Code). Expect rough edges, and read the code before trusting the numbers.
Issues and suggestions are welcome.

Not affiliated with Anthropic. "Claude" and "Claude Code" are trademarks of Anthropic.

## License

[MIT](LICENSE)
