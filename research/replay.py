"""Local replay driver for the bars-replay/v1 bot: drives a bot through
hello/batch/done on the kit dev window, with the published fill math
(fee 4bps, slippage 2bps, constant-product impact vs o_depth, fill at the
next bar's open). Written from the protocol schema + RULES, own code.

Two drivers share one fill engine:
  - SubprocessDriver: runs main.py as a subprocess (the real wire path).
  - InProcessDriver: drives a bot object in-process via the kit shim's
    BarsState (fast, for parameter sweeps).
Usage: python3 replay.py [main.py path] [start_bar] [end_bar] [runs]
"""
import gzip
import importlib.util
import json
import os
import subprocess
import sys

KIT = "/home/hatch/workspace/makefun/btc-race-24h-20261201-1800-kit/btc-race-24h-20261201-1800-kit"
SYMBOL = "CBBTC"
MINT = "cbbtcf3aa214zXHbiAZQwf4122FBYbraNdFqgw4iMij"
PRICE_SCALE = 5
QTY_SCALE = 8
QUOTE_SCALE = 6
START_CASH = 1_000_000_000  # $1000 in micro-USDC
FEE_BPS = 4
SLIP_BPS = 2


def load_bars():
    bars = []
    with gzip.open(KIT + "/dataset/bars/CBBTC.ndjson.gz", "rt") as f:
        for line in f:
            bars.append(json.loads(line))
    return bars


def value_of(qty, price):
    """qty (1e-8 BTC) at price (1e-5 USD) -> micro-USDC, truncated."""
    return qty * price // 10 ** (QTY_SCALE + PRICE_SCALE - QUOTE_SCALE)


def qty_for(notional, price):
    return notional * 10 ** (QTY_SCALE + PRICE_SCALE - QUOTE_SCALE) // price


def make_hello(first_close_ms):
    return {
        "type": "hello",
        "protocol": "agent-fun/bars-replay/v1",
        "seed": "1",
        "symbols": [{"symbol": SYMBOL, "mint": MINT,
                     "price_scale": PRICE_SCALE, "qty_scale": QTY_SCALE}],
        "capital": {"quote": "USDC", "quote_scale": QUOTE_SCALE,
                    "quote_units": str(START_CASH)},
        "bar_interval": "1m",
        "first_close_ms": first_close_ms,
        "caps": {"max_open_positions": 1, "max_orders_per_bar": 16,
                 "max_weight_bps": 10000, "shorts": False, "leverage": False},
        "fees": {"fee_bps": FEE_BPS, "slippage_bps": SLIP_BPS},
        "latency_bars": 1,
        "warmup_bars": 0,
    }


class Engine:
    """The harness side: holds cash/position, fills orders at next open."""

    def __init__(self, bars):
        self.bars = bars
        self.cash = START_CASH
        self.qty = 0
        self.cost = 0
        self.trades = 0
        self.rejects = []
        self.peak = START_CASH
        self.max_dd_bps = 0
        self.equity_curve = []
        self.actions = []
        self.buys = 0
        self.sells = 0

    def _account(self, close):
        eq = self.cash + value_of(self.qty, close)
        return {"cash_quote_units": str(self.cash),
                "positions": ([{"symbol": SYMBOL, "qty": str(self.qty),
                                "cost_quote_units": str(self.cost)}]
                               if self.qty else []),
                "equity_quote_units": str(eq)}

    def fill_pending(self, pending, bar, i, window):
        o = int(bar["o"])
        o_depth = int(bar["o_depth"][0])
        prev_close = int(window[i - 1]["c"]) if i > 0 else o
        fills = []
        for order in pending:
            if i == len(window) - 1:
                fills.append({"client_id": order["client_id"], "status": "rejected",
                              "reason": "after_end"})
                self.rejects.append("after_end")
                continue
            if order["side"] == "buy":
                n = int(order["notional_quote_units"])
                if n < 1_000_000 or n > self.cash:
                    reason = ("below_min_notional" if n < 1_000_000
                              else "insufficient_cash")
                    fills.append({"client_id": order["client_id"],
                                  "status": "rejected", "reason": reason})
                    self.rejects.append(reason)
                    continue
                fee = n * FEE_BPS // 10000
                a = n - fee
                fp = o * (10000 + SLIP_BPS) * (o_depth + a) // (10000 * o_depth)
                if fp > prev_close * (10000 + int(order["max_slippage_bps"])) // 10000:
                    fills.append({"client_id": order["client_id"],
                                  "status": "rejected", "reason": "max_slippage"})
                    self.rejects.append("max_slippage")
                    continue
                q = qty_for(a, fp)
                self.cash -= n
                self.qty += q
                self.cost += n
                self.trades += 1
                self.buys += 1
                fills.append({"client_id": order["client_id"], "status": "filled",
                              "qty": str(q), "price": str(fp),
                              "fee_quote_units": str(fee)})
            else:
                q = int(order["qty"])
                if q > self.qty:
                    fills.append({"client_id": order["client_id"],
                                  "status": "rejected",
                                  "reason": "insufficient_position"})
                    self.rejects.append("insufficient_position")
                    continue
                gross = value_of(q, o)
                if gross < 1_000_000 and q != self.qty:
                    fills.append({"client_id": order["client_id"],
                                  "status": "rejected",
                                  "reason": "below_min_notional"})
                    self.rejects.append("below_min_notional")
                    continue
                a = gross
                fp = o * 10000 * o_depth // ((10000 + SLIP_BPS) * (o_depth + a))
                if fp < prev_close * (10000 - int(order["max_slippage_bps"])) // 10000:
                    fills.append({"client_id": order["client_id"],
                                  "status": "rejected", "reason": "max_slippage"})
                    self.rejects.append("max_slippage")
                    continue
                filled = gross * o_depth // (o_depth + a)
                filled = filled * 10000 // (10000 + SLIP_BPS)
                fee = gross * FEE_BPS // 10000
                self.cost -= self.cost * q // self.qty if self.qty else 0
                self.qty -= q
                self.cash += filled - fee
                self.trades += 1
                self.sells += 1
                fills.append({"client_id": order["client_id"], "status": "filled",
                              "qty": str(q), "price": str(fp),
                              "fee_quote_units": str(fee)})
        return fills

    def run(self, driver, start=0, end=None):
        end = len(self.bars) if end is None else end
        window = self.bars[start:end]
        driver.hello(make_hello(window[0]["t"]))
        pending = []
        for i, bar in enumerate(window):
            close = int(bar["c"])
            fills = self.fill_pending(pending, bar, i, window)
            eq = self.cash + value_of(self.qty, close)
            self.equity_curve.append(eq)
            if eq > self.peak:
                self.peak = eq
            dd = (self.peak - eq) * 10000 // self.peak if self.peak else 0
            if dd > self.max_dd_bps:
                self.max_dd_bps = dd
            batch = {"type": "batch", "seq": i, "t": bar["t"],
                     "bars": [dict(bar, symbol=SYMBOL)], "fills": fills,
                     "account": self._account(close)}
            orders = driver.batch(batch)
            self.actions.append(json.dumps({"seq": i, "orders": orders},
                                           sort_keys=True))
            pending = orders
        # done: flatten at last close vs c_depth
        last = window[-1]
        lc = int(last["c"])
        c_depth = int(last["c_depth"][0])
        if self.qty:
            gross = value_of(self.qty, lc)
            filled = gross * c_depth // (c_depth + gross)
            filled = filled * 10000 // (10000 + SLIP_BPS)
            fee = gross * FEE_BPS // 10000
            self.cash += filled - fee
            self.qty = 0
            self.cost = 0
            self.trades += 1
        driver.done({"type": "done", "seq": len(window), "reason": "window_end",
                     "account": {"cash_quote_units": str(self.cash),
                                 "positions": [],
                                 "equity_quote_units": str(self.cash)}})
        return {"pnl": (self.cash - START_CASH) / 1e6,
                "trades": self.trades, "buys": self.buys, "sells": self.sells,
                "max_dd_bps": self.max_dd_bps, "rejects": self.rejects,
                "actions": self.actions, "final_cash": self.cash,
                "equity_curve": self.equity_curve}


class SubprocessDriver:
    def __init__(self, bot_path):
        self.proc = subprocess.Popen(
            [sys.executable, "-P", "-s", bot_path],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1,
            env={"PATH": "/usr/bin:/bin", "PYTHONHASHSEED": "0"})

    def _send(self, obj):
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def hello(self, hello):
        self._send(hello)

    def batch(self, batch):
        self._send(batch)
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read()
            raise RuntimeError("bot exited early: %s" % err[-2000:])
        reply = json.loads(line)
        assert reply["type"] == "reply" and reply["seq"] == batch["seq"], reply
        return reply.get("orders", [])

    def done(self, done):
        self._send(done)
        self.proc.stdin.close()
        self.proc.wait(timeout=30)
        err = self.proc.stderr.read()
        if err.strip():
            print("bot stderr:", err[-1000:], file=sys.stderr)


class InProcessDriver:
    def __init__(self, bot_factory):
        sys.path.insert(0, os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "vendor"))
        import makefun_bars
        self.makefun_bars = makefun_bars
        self.bot_factory = bot_factory
        self.bot = None
        self.state = None

    def hello(self, hello):
        self.state = self.makefun_bars.BarsState(hello)
        self.bot = self.bot_factory()

    def batch(self, batch):
        self.state.apply_batch(batch)
        result = self.bot.on_batch(self.state, batch)
        orders = self.state.to_orders(result)
        self.state.record_orders(orders)
        return orders

    def done(self, done):
        self.state.apply_done(done)


def load_bot_module(path):
    spec = importlib.util.spec_from_file_location("bot_mod", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if __name__ == "__main__":
    bot = sys.argv[1] if len(sys.argv) > 1 else "main.py"
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    end = int(sys.argv[3]) if len(sys.argv) > 3 else None
    runs = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    bars = load_bars()
    results = []
    for r in range(runs):
        eng = Engine(bars)
        res = eng.run(SubprocessDriver(bot), start, end)
        results.append(res)
        print("run %d: PnL $%+.2f  trades %d (buy %d sell %d)  maxDD %.2f%%  rejects %s" % (
            r + 1, res["pnl"], res["trades"], res["buys"], res["sells"],
            res["max_dd_bps"] / 100.0, res["rejects"][:5]))
    if runs > 1:
        print("deterministic (identical action logs):",
              results[0]["actions"] == results[1]["actions"])
        print("mean PnL: $%+.2f" % (sum(r["pnl"] for r in results) / len(results)))
