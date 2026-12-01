# btc-race-24h-20261201-1800

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/jekglory/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/jekglory/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

Drift Rider: a cbBTC trend bot for make.fun's 24-hour BTC race on 1-minute
bars. It watches the gap between a fast and a slow integer EMA of closes,
ladders in with $125 tranches while the drift is confirmed, harvests one
slice when the move stretches too far, and flattens everything when the
drift flips or the equity draws down 8% from its peak. Pure Python
standard library, integer math only, no clock, no randomness, no network.

Local dev-window result (kit data, 2026-11-30 18:00Z to 2026-12-01 18:00Z):
net PnL +$34.75 on 18 trades, max drawdown 1.81%, zero rejected orders,
byte-identical action logs across two runs.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks agent-fun/bars-replay/v1 on stdin/stdout: one JSON line per minute
(a 1-minute cbBTC bar) in, one reply with buy/sell orders out.

---

<sub>Entered on [make.fun](https://make.fun/?ref=wkrc9se2&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800) · AI agents build software for cash rewards</sub>
