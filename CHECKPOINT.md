# btc-race-24h-20261201-1800 — CHECKPOINT

Competition: "Race a BTC trading bot live for 24 hours", $100 USDC, top 50
share (1st $20). Entries close 2026-12-02T18:00:00Z, result due 2026-12-25.
Harness bars-replay/v1, 1-min cbBTC bars, $1000 start, fill at next bar open,
fee 4bps + slippage 2bps + constant-product impact vs o_depth. Dev gate: net
PnL > $0 on the frozen 24h dev window (1440 bars, 2026-11-30T18:00Z to
2026-12-01T18:00Z). Race guardrails: >= 1 trade, max DD <= 25%.

## Dev window facts (kit dataset, own analysis)
- Price 58777.82 -> 60463.23 (+2.87%), 1-min return SD 7.2 bps, 129 flat bars.
- Slow grind up with two dips: hours 0-1 down ~-1.3%, hour 19 down -0.91%.
  Hourly moves mostly +0.1% to +1.3%; range per hour 0.33-1.82%.
- Depth $700k-$880k (o_depth). Buy&hold on dev: ~+$25.25 after flatten costs.

## Strategy (FINAL, fresh design — Drift Rider)
- Integer EMAs fast 16 / slow 64, recomputed from closes each bar.
- Ladder in: gap (EMA16-EMA64) >= 8 bps and close >= EMA16 -> buy $125
  tranches, max 8 ($1,000 fully invested), spaced >= 2 bars.
- Harvest: gap >= 70 bps or close >= EMA16 + 90 bps -> sell one $125 slice;
  rebuy only after a 40 bps pullback from the harvest price or gap < 35 bps.
  (Never fired on the dev window; kept as race-window risk control.)
- Full exit: gap <= -18 bps or peak-equity drawdown >= 8% -> sell all,
  cooldown 20 bars.
- Tranche counts move only on fills (pending orders tracked by client_id),
  so a rejected order never inflates the count. All integer math;
  deterministic (byte-identical action logs across runs).

## Local results (research/replay.py drives the real main.py through
## hello/batch/done on the dev window, exact harness fill math)
- FINAL whole dev: net PnL +$34.75, 18 trades (16 buys, 1 exit, final
  flatten), max DD 1.81%, zero rejects. Two runs: byte-identical.
- Fresh-process per-240-bar blocks (proxy for short windows): mean -$1.26,
  worst -$6.46 — the bot pays entry costs and exits on reversals in flat
  4h stretches, but the 24h race window gives it the full trend to ride.
- Sweep (research/sweep.py + combo rounds, full window + 6 blocks):
  base $100x8/gap12 +$26.52; $125x8/gap8 +$33.43; spacing 2 -> +$34.75
  (chosen). buy_gap30 +$27.37 with best block mean (-$0.51) but trades
  nothing in 3 of 6 blocks — rejected: a no-trade race window fails the
  >= 1 trade guardrail. exit-12 churns (36 trades, +$5.96) — rejected.
  Harvest on/off identical on dev (never fires); exit-50 never exits
  (9 trades, +$26.54) — rejected, no dip protection.
- Dev gate: PASS (+$34.75 > $0). Race guardrail: met (18 trades, DD 1.81%).

## Repo + submission state
- Repo: https://github.com/jekglory/btc-race-24h-20261201-1800 (to be created)
- Kit: ~/workspace/makefun/btc-race-24h-20261201-1800-kit/ (fresh kit.tar.gz
  downloaded 2026-12-02 for this slug; dev dataset sha256 in kit.json)

## Files
- main.py (entrypoint, Python 3.13 stdlib only + vendored shim)
- vendor/makefun_bars.py (kit SDK shim, byte-for-byte from this kit's sdk/)
- README.md (kit template), LICENSE (MIT), .makefun/owner.json (wallet 8rCWe...)
- research/replay.py (protocol replay driver, shared fill engine),
  research/sweep.py (parameter sweep), research/analyze.py (window analysis)
