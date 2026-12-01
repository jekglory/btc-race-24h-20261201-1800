"""Drift Rider: a pure-stdlib BTC trend bot for make.fun bars-replay/v1.

Strategy (fresh design, written for the 24h race):
  - Integer EMAs (fast 16 / slow 64) recomputed from closes each bar.
  - Ladder in: when the fast EMA sits above the slow one by >= 8 bps and
    price holds above the fast EMA, buy $125 tranches (max 8, spaced >= 2
    bars apart) so the bot scales into a confirmed drift instead of
    betting everything on one minute.
  - Harvest overextension: when the EMA gap stretches past 70 bps, or
    price runs 90 bps above the fast EMA, sell one $125 slice and wait
    for a 40 bps pullback (or the gap to cool below 35 bps) before
    buying again. The harvest banked the overshoot; the pullback rebuy
    keeps the bot in the trend.
  - Full exit: when the EMA gap flips to <= -18 bps the drift is gone,
    so sell everything and sit out 20 bars. A peak-equity drawdown over
    8% also flattens the book and cools down for 20 bars.
  - Long only, no leverage, no clock, no randomness, no network: every
    decision is integer math on the bars seen so far, so two runs on the
    same data produce the same orders.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
TRANCHE = 125_000_000          # $125 per ladder step, in micro-USDC
MAX_TRANCHES = 8               # at most $1,000 invested: the whole stake rides
FAST = 16
SLOW = 64
BUY_GAP_BPS = 8                # fast-over-slow gap that confirms the drift
BUY_SPACING = 2                # bars between ladder buys
HARVEST_GAP_BPS = 70           # gap so stretched the move is overextended
HARVEST_EXT_BPS = 90           # price this far above the fast EMA: same
REBUY_DIP_BPS = 40             # pullback from the harvest price that re-arms buys
REBUY_GAP_BPS = 35             # ...or the gap cooling to this
EXIT_GAP_BPS = -18             # drift gone: flatten everything
COOLDOWN_BARS = 20
STOP_DD_BPS = 800              # 8% peak-equity drawdown: flatten everything
SLIPPAGE_BPS = 150             # 1.5% cap vs the latest close (1-min moves are ~7 bps SD)
MIN_HOLD_VALUE = 120_000_000  # harvest only while at least ~$120 is held


def _ema(closes, period):
    """Integer EMA of a close series (price_scale 5 ints)."""
    ema = closes[0]
    k = 2
    n = period + 1
    for c in closes[1:]:
        ema += (c - ema) * k // n
    return ema


class DriftRider:
    def __init__(self):
        self.closes = []
        self.tranches = 0
        self.last_buy_seq = -10 ** 9
        self.cool_until = -1
        self.harvest_price = None
        self.peak_equity = 0
        # Orders sent on the previous batch, by client_id: the fill for one
        # arrives in the next batch, and only a filled order counts.
        self.pending = {}

    def on_batch(self, state, batch):
        # Fold the fills of the orders decided on the previous batch: only
        # a fill that actually landed moves the tranche count, so a
        # rejected order never inflates it.
        for fill in batch.get("fills", []):
            sent = self.pending.pop(fill.get("client_id", ""), None)
            if sent is None or fill.get("status") != "filled":
                continue
            if sent == "buy":
                self.tranches += 1
            elif sent == "exit":
                self.tranches = 0
            elif sent == "harvest":
                self.tranches = max(0, self.tranches - 1)
        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)
        if state.equity > self.peak_equity:
            self.peak_equity = state.equity
        holding = state.positions.get(SYMBOL)
        held_qty = holding.qty if holding else 0
        held_value = state.value(SYMBOL, held_qty) if held_qty else 0
        # Keep the tranche count honest against the real position.
        if held_qty == 0:
            self.tranches = 0

        orders = []
        if len(self.closes) < SLOW + 1:
            return []
        fast = _ema(self.closes, FAST)
        slow = _ema(self.closes, SLOW)
        gap = (fast - slow) * 10000 // slow

        # --- risk exits first -------------------------------------------
        dd = 0
        if self.peak_equity:
            dd = (self.peak_equity - state.equity) * 10000 // self.peak_equity
        if held_qty and (gap <= EXIT_GAP_BPS or dd >= STOP_DD_BPS):
            self.cool_until = state.seq + COOLDOWN_BARS
            self.harvest_price = None
            cid = "x%d" % state.seq
            self.pending[cid] = "exit"
            return [{"side": "sell", "symbol": SYMBOL, "qty": held_qty,
                     "client_id": cid,
                     "max_slippage_bps": SLIPPAGE_BPS}]

        # --- harvest an overextended move -------------------------------
        ext = (close - fast) * 10000 // fast
        if (held_qty and held_value >= MIN_HOLD_VALUE
                and (gap >= HARVEST_GAP_BPS or ext >= HARVEST_EXT_BPS)):
            slice_qty = TRANCHE * 10 ** 7 // close
            if 0 < slice_qty < held_qty:
                self.harvest_price = close
                cid = "h%d" % state.seq
                self.pending[cid] = "harvest"
                return [{"side": "sell", "symbol": SYMBOL, "qty": slice_qty,
                         "client_id": cid,
                         "max_slippage_bps": SLIPPAGE_BPS}]

        # --- ladder into a confirmed drift -------------------------------
        if state.seq < self.cool_until:
            return []
        if self.harvest_price is not None:
            dip = (self.harvest_price - close) * 10000 // self.harvest_price
            if dip < REBUY_DIP_BPS and gap >= REBUY_GAP_BPS:
                return []
            self.harvest_price = None
        if (gap >= BUY_GAP_BPS and close >= fast
                and self.tranches < MAX_TRANCHES
                and state.seq - self.last_buy_seq >= BUY_SPACING
                and state.cash >= TRANCHE):
            self.last_buy_seq = state.seq
            cid = "b%d" % state.seq
            self.pending[cid] = "buy"
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": TRANCHE, "client_id": cid,
                     "max_slippage_bps": SLIPPAGE_BPS}]
        return []


def main():
    rider = DriftRider()
    makefun_bars.run(rider.on_batch)


if __name__ == "__main__":
    main()
