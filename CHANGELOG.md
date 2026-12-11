# Changelog

All notable changes to this project are listed here. Dates are YYYY-MM-DD.

## [0.1.0] - 2026-12-11

First public release.

- Usage of Claude Code in UE (1 UE = US$ 0.01 at API prices), weighting input, output, cache reads and cache writes
  (5 min and 1 h) by model price.
- 5-hour and weekly windows, with limit sizes measured from Claude Code's own "you've hit your limit" notices.
- Week-over-week comparison of limit sizes.
- Optional status line script that records the official plan percentage and estimates how much UE fits in 1%.
- Local history (SQLite) so usage is kept when a conversation file is deleted. Stores counts only, never text.
- Main tab with line charts; dashed lines where there is no measurement.
- Always-on-top mini widget and Start menu shortcut installer.
