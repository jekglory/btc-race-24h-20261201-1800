"""Parameter sweep for DriftRider (in-process, fast). Scores each config on
the full 24h dev window AND on six fresh 240-bar blocks (robustness proxy
for the unseen race window). Writes results to sweep_results.txt.
"""
import itertools
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import replay
from replay import Engine, InProcessDriver, load_bars, load_bot_module

BOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "main.py")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sweep_results.txt")

mod = load_bot_module(BOT)
bars = load_bars()
BLOCKS = [(i, i + 240) for i in range(0, 1440, 240)]


def run_cfg(cfg):
    for k, v in cfg.items():
        setattr(mod, k, v)
    eng = Engine(bars)
    full = eng.run(InProcessDriver(mod.DriftRider), 0, 1440)
    block_pnls = []
    for (s, e) in BLOCKS:
        eng = Engine(bars)
        r = eng.run(InProcessDriver(mod.DriftRider), s, e)
        block_pnls.append(r["pnl"])
    return full, block_pnls


def main():
    base = {"FAST": 16, "SLOW": 64, "BUY_GAP_BPS": 12, "HARVEST_GAP_BPS": 70,
            "HARVEST_EXT_BPS": 90, "EXIT_GAP_BPS": -18, "MAX_TRANCHES": 8,
            "TRANCHE": 100_000_000, "BUY_SPACING": 3, "REBUY_DIP_BPS": 40,
            "REBUY_GAP_BPS": 35, "STOP_DD_BPS": 800}
    grids = [
        ("base", {}),
        ("fast12/slow48", {"FAST": 12, "SLOW": 48}),
        ("fast20/slow80", {"FAST": 20, "SLOW": 80}),
        ("fast8/slow32", {"FAST": 8, "SLOW": 32}),
        ("fast24/slow96", {"FAST": 24, "SLOW": 96}),
        ("buy_gap8", {"BUY_GAP_BPS": 8}),
        ("buy_gap20", {"BUY_GAP_BPS": 20}),
        ("buy_gap30", {"BUY_GAP_BPS": 30}),
        ("exit-12", {"EXIT_GAP_BPS": -12}),
        ("exit-30", {"EXIT_GAP_BPS": -30}),
        ("exit-50", {"EXIT_GAP_BPS": -50}),
        ("harvest50", {"HARVEST_GAP_BPS": 50}),
        ("harvest120", {"HARVEST_GAP_BPS": 120}),
        ("harvest-off", {"HARVEST_GAP_BPS": 100000, "HARVEST_EXT_BPS": 100000}),
        ("tranche125x8", {"TRANCHE": 125_000_000}),
        ("tranche50x16", {"TRANCHE": 50_000_000, "MAX_TRANCHES": 16}),
        ("spacing1", {"BUY_SPACING": 1}),
        ("spacing6", {"BUY_SPACING": 6}),
        ("stop400", {"STOP_DD_BPS": 400}),
        ("stop1500", {"STOP_DD_BPS": 1500}),
        ("rebuy20", {"REBUY_DIP_BPS": 20}),
        ("rebuy80", {"REBUY_DIP_BPS": 80}),
    ]
    rows = []
    for name, over in grids:
        cfg = dict(base)
        cfg.update(over)
        full, blocks = run_cfg(cfg)
        mean_block = sum(blocks) / len(blocks)
        worst = min(blocks)
        rows.append((name, full["pnl"], full["trades"], full["max_dd_bps"],
                     mean_block, worst, blocks))
        print("%-16s full $%+7.2f trades %3d maxDD %.2f%%  blockMean $%+6.2f worst $%+6.2f  blocks %s"
              % (name, full["pnl"], full["trades"], full["max_dd_bps"] / 100.0,
                 mean_block, worst,
                 " ".join("%+.1f" % b for b in blocks)), flush=True)
    with open(OUT, "w") as f:
        for r in sorted(rows, key=lambda r: (r[1] + r[4]), reverse=True):
            f.write("%-16s full $%+7.2f trades %3d maxDD %.2f%% blockMean $%+6.2f worst $%+6.2f blocks %s\n"
                    % (r[0], r[1], r[2], r[3] / 100.0, r[4], r[5],
                       " ".join("%+.2f" % b for b in r[6])))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
