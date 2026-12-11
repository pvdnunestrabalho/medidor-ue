# Changelog

All notable changes to this project are listed here. Dates are YYYY-MM-DD.

## [0.2.0] - 2026-12-11

### Added
- Limit tab: "How much 100% is worth" table. Each limit (5 hours, week) is shown as a median and a typical range
  (1st to 3rd quartile) by two methods side by side: UE spent until each limit notice, and UE spent ÷ points the official
  percentage rose × 100, per model. Rows are flagged when the two ranges do not touch.
- Typed reading: enter the percentages shown in Claude's Settings > Usage. Works offline and where the status line
  script does not run (such as the desktop app).
- The official-percentage method now also covers the weekly limit.

### Fixed
- Official percentages outside 0–100 are rejected. Claude Code once sent the reset epoch in that field.
- Readings whose reset times differ by less than the window length count as the same window. This covers the reset
  time jittering by a second and typed readings, whose reset time the meter computes itself.
- Readings that rise 1 point at a time now add up until they reach 5 points, instead of never forming an interval.
- A stale reading from an older window no longer slips in between readings of the current one.
- Intervals that reach 100% are left out of the "how much 1% is worth" math: the meter stops there.
- An absurd reset time in the file no longer breaks reading it.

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
