"""Analyze the 24h dev window bars (own analysis, fresh)."""
import gzip, json, math

KIT = "/home/hatch/workspace/makefun/btc-race-24h-20261201-1800-kit/btc-race-24h-20261201-1800-kit"
bars = []
with gzip.open(KIT + "/dataset/bars/CBBTC.ndjson.gz", "rt") as f:
    for line in f:
        bars.append(json.loads(line))
print("bars:", len(bars))
print("keys:", sorted(bars[0].keys()))
print("first:", bars[0])
print("last:", bars[-1])
closes = [int(b["c"]) / 10**5 for b in bars]  # price_scale 5
opens = [int(b["o"]) / 10**5 for b in bars]
print("price start %.2f end %.2f change %.2f%%" % (closes[0], closes[-1], 100*(closes[-1]/closes[0]-1)))
rets = [math.log(closes[i+1]/closes[i]) for i in range(len(closes)-1)]
sd = (sum(r*r for r in rets)/len(rets))**0.5
print("1m log-ret SD %.1f bps, flat bars: %d" % (sd*10000, sum(1 for r in rets if r == 0)))
# hourly blocks of 60 bars
for h in range(24):
    seg = closes[h*60:(h+1)*60]
    ch = 100*(seg[-1]/seg[0]-1)
    print("hour %02d: %8.2f -> %8.2f  %+6.2f%%  range %.2f%%" % (h, seg[0], seg[-1], ch, 100*(max(seg)/min(seg)-1)))
# depth
depths = [int(b.get("o_depth", 0)) for b in bars]
print("o_depth min %.0f med %.0f max %.0f (USDC raw)" % (min(depths), sorted(depths)[len(depths)//2], max(depths)))
print("depth USDC median: %.0f" % (sorted(depths)[len(depths)//2]/1e6))
