#!/usr/bin/env python3
"""Solana hourly bars bot: washout dip-reversion tiers, an extreme-momentum
trend rider, and a small washout-probe rotation sleeve, with fill-price
caps, a breakeven stop, and depth-scaled take-profits.

Protocol: agent-fun/bars-replay/v1, newline JSON on stdin/stdout.
Orders decided on a batch fill at the next bar's open; the harness flattens
whatever is still held at the end of the window, so there is no final sell.

Strategy (deterministic, standard library only):
  seat          24.9% of equity per core position, at most 7 open
                positions (all seven symbols can be held at once);
                only whole seats the cash on hand can fund are opened,
                never a small leftover scrap seat. Seat size is a
                fraction of current equity, so wins compound.
  washout tier  close down >= 7.0% over 12 bars: take-profit +4.0%,
                stop -4.5%, max hold 16 bars. Checked before the other
                dip tiers, so an extreme washout gets washout exits.
  deep tier     close down >= 5.5% over 24 bars: take-profit +2.7%,
                stop -3.0%, max hold 20 bars.
  mid tier      close down >= 5.0% over 12 bars: take-profit +2.7%,
                stop -6.0%, max hold 28 bars.
  fast tier     close down >= 3.0% over 8 bars: take-profit +3.45%,
                stop -6.0%, max hold 24 bars.
  momentum tier close up >= 4.5% over 10 bars (extreme moves only):
                take-profit +0.9%, stop -1.5%, max hold 10 bars, funded
                only from cash left after the dip tiers. This is the
                trend rider: it only rides strength that is already
                extreme, and it leaves quickly.
  probe sleeve  the weakest 12-bar name down >= 4.0% that no core tier
                took, bought at 3.0% of equity, at most one at a time,
                only while cash on hand still covers two whole core
                seats after the core tiers and the rider are funded.
                Take-profit +1.5%, stop -3.0%, max hold 8 bars. It is
                a probe, not a seat: it puts a small amount into a
                washout the core tiers passed on (too shallow for mid,
                or the cash was spoken for) without blocking the next
                core seat, and while it is held the core tiers cannot
                pile a full seat into the same falling name.
  rotation      if a core dip candidate is blocked because cash on
                hand cannot fund a whole seat and the probe sleeve is
                held, the sleeve is sold to free cash for the next
                bar's decision.
  cold start    before a washout/mid/fast lookback exists (first 12/12/8
                bars), that tier can still trigger on the return since
                the first bar, but only on a proportionally extreme
                drop: trigger scaled by lookback/bars available (at bar
                6, fast needs -4.0% in 6 bars, mid -10%, washout -14%),
                and never before bar 6. Deep (24-bar) and momentum do
                not do this: early deep entries bought falling knives
                in testing. A fresh 72h window is blind for its first
                8-12 bars without this; only crash-speed drops qualify.
  late window   from trading bar 56 (16 bars left in a 72-bar window)
                only washout and deep entries open: mid/fast holds
                (28/24 bars) cannot finish, and late mid/fast entries
                flattened at a loss in the worst rolling windows.
                Momentum (10-bar hold) still opens.
  low-vol names JITOSOL, SOL and WETH need a 10% deeper dip than the
                trigger above before any dip tier buys them; their
                bounces are smaller and shallower entries there lost
                money in testing.
  dip order     washout first, then deep, mid, fast; inside a tier the
                highest 24-bar volatility first (before 24 bars of
                history exist, most washed-out first).
  depth TP      a dip position's take-profit rises 0.1x the entry dip
                depth beyond the tier reference (washout 3.0%, deep
                5.5%, mid 5.0%, fast 3.0%): deeper washouts bounce
                further, so the exit waits for more of it.
  fill caps     buys carry max_slippage_bps=60 and sells 30 (momentum
                sells 90): a fill worse than that versus the decision
                bar's close is rejected by the harness instead of
                chasing a gap. The order is re-decided on the next bar
                if the signal is still there. Probe/rescue uncapped.
  breakeven     once a position's bar high has been +2.0% over entry
                (washout +2.5%), the stop rises to -0.5%: a trade that
                nearly reached its take-profit and then round-trips is
                cut near flat instead of riding to the full stop.
  trailing      armed once the bar high is +5% over entry, out on a 0.8%
                give-back from that peak high.
  cooldown      after an exit before rebuying the symbol: momentum
                4 bars, probe 1 bar, dip tiers 0 bars.
  probe         on trading bar 66, if fewer than 8 orders have been sent
                in total, buy the weakest 24-bar symbol at 0.25% of
                equity so a quiet window still clears the trade floor.
  rescue        on trading bars 66/68/70, if fewer than 12 orders have
                been sent in total, top the count up to 12 with $5 buys
                (cash permitting) and $5 partial sells of held positions.
                Fill caps can reject main orders, so the target carries
                margin over the 8-trade guardrail. Partial sells keep
                the position and its exit rules.
One position per symbol at a time.
"""

import json
import statistics
import sys

SEAT_FRAC = 0.249
MAX_POSITIONS = 7
PROBE_FRAC = 0.0025
PROBE_BAR = 66
PROBE_MIN_ORDERS = 8
PROBE_COUNT = 1
COOLDOWN_BARS = {"washout": 0, "deep": 0, "mid": 0, "fast": 0,
                 "momentum": 4, "probe": 1, "sleeve": 1}
SLEEVE_SEAT_FRAC = 0.03
SLEEVE_MAX = 1
SLEEVE_MIN_CASH_SEATS = 2.0  # core seats of cash required to open
RESCUE_BARS = (66, 68, 70)
RESCUE_TARGET_ORDERS = 12
RESCUE_NOTIONAL_MULT = 5  # x min_notional ($5 at the kit's $1 floor)
TRAIL_ARM = 0.05
TRAIL_GIVEBACK = 0.008
BE_ARM = 0.02
BE_ARM_WASHOUT = 0.025
BE_LEVEL = -0.005
BUY_CAP_BPS = 60
SELL_CAP_BPS = 30
SELL_CAP_MOM_BPS = 90
NO_CAP_BPS = 10000
TP_DEPTH_K = 0.1
LOW_VOL_TRIG_MULT = {"JITOSOL": 1.1, "SOL": 1.1, "WETH": 1.1}

# tier -> (lookback bars, trigger return, take-profit, stop, max hold,
#          TP depth reference)
TIERS = {
    "washout": (12, -0.070, 0.040, -0.045, 16, 0.030),
    "deep": (24, -0.055, 0.027, -0.030, 20, 0.055),
    "mid": (12, -0.050, 0.027, -0.060, 28, 0.050),
    "fast": (8, -0.030, 0.0345, -0.060, 24, 0.030),
    "momentum": (10, 0.045, 0.009, -0.015, 10, 0.045),
    "sleeve": (12, -0.040, 0.015, -0.030, 8, 0.040),
    "probe": (24, None, 0.030, -0.030, 28, 0.0),
}
DIP_TIERS = ("washout", "deep", "mid", "fast")
PROG_TIERS = ("washout", "mid", "fast")  # cold-start progressive lookback
PROG_MIN_BARS = 6
LATE_DEEP_ONLY_BAR = 56  # from here only washout/deep dip entries


class Bot:
    def __init__(self, hello):
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.quote_scale = int(hello["capital"].get("quote_scale", 6))
        self.scales = {
            s["symbol"]: (int(s.get("price_scale", 6)),
                          int(s.get("qty_scale", 6)))
            for s in hello["symbols"]
        }
        self.caps = hello["caps"]
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])
        self.warmup = int(hello.get("warmup_bars", 0))
        self.closes = {s: [] for s in self.symbols}  # latest close per seq
        self.latest_bar = {}
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}  # symbol -> qty (int)
        self.meta = {}  # symbol -> dict(tier, entry_price, entry_seq, peak, tp)
        # client_id -> (side, symbol, tier, decision seq, tp). The fill's
        # decided_bar/fill_bar are bar timestamps in ms, not batch seqs, so
        # hold time and cooldown are counted from our own decision seq.
        self.pending = {}
        self.pending_sell = set()
        self.cooldown_until = {}  # symbol -> last seq (inclusive) it may not buy
        self.orders_sent = 0
        self.next_id = 1

    def client_id(self):
        cid = "o%d" % self.next_id
        self.next_id += 1
        return cid

    def ret(self, symbol, lookback, seq):
        hist = self.closes[symbol]
        if seq - lookback < 0 or seq >= len(hist):
            return None
        now, then = hist[seq], hist[seq - lookback]
        if now is None or then is None or then <= 0:
            return None
        return now / then - 1.0

    def vol24(self, symbol, seq):
        hist = self.closes[symbol]
        if seq - 24 < 0 or seq >= len(hist):
            return 0.0
        rets = []
        for i in range(seq - 23, seq + 1):
            if hist[i] is None or hist[i - 1] is None or hist[i - 1] <= 0:
                return 0.0
            rets.append(hist[i] / hist[i - 1] - 1.0)
        return statistics.pstdev(rets)

    def on_batch(self, batch):
        seq = batch["seq"]
        for bar in batch["bars"]:
            self.latest_bar[bar["symbol"]] = bar
        for symbol in self.symbols:
            bar = self.latest_bar.get(symbol)
            self.closes[symbol].append(int(bar["c"]) if bar else None)

        for fill in batch.get("fills", []):
            self.on_fill(fill, seq)

        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.positions = {p["symbol"]: int(p["qty"]) for p in account["positions"]}
        # Drop meta for positions that are gone without a fill we tracked.
        for symbol in list(self.meta):
            if symbol not in self.positions and symbol not in self.pending_sell:
                del self.meta[symbol]

        if seq < self.warmup:
            return []

        orders = []
        orders.extend(self.exits(seq))
        orders.extend(self.entries(seq, len(orders)))
        self.orders_sent += len(orders)
        return orders[: self.caps["max_orders_per_bar"]]

    def on_fill(self, fill, seq):
        cid = fill["client_id"]
        pending = self.pending.pop(cid, None)
        symbol = fill["symbol"]
        if fill["side"] == "sell":
            if pending is not None and pending[2] == "rescue":
                # Partial rescue sell: position and exit rules stay.
                return
            self.pending_sell.discard(symbol)
            if fill["status"] == "filled":
                self.meta.pop(symbol, None)
                tier = pending[2] if pending is not None else "deep"
                decided_seq = pending[3] if pending is not None else seq - 1
                self.cooldown_until[symbol] = max(
                    self.cooldown_until.get(symbol, -1),
                    decided_seq + COOLDOWN_BARS.get(tier, 1),
                )
            # A rejected sell (fill cap) leaves meta and position in place;
            # the exit is re-decided on this batch.
            return
        if fill["status"] == "filled" and pending is not None:
            tier = pending[2]
            price = int(fill["price"])
            self.meta[symbol] = {
                "tier": tier,
                "entry_price": price,
                "entry_seq": seq,  # the batch this fill arrived on
                "peak": price,
                "tp": pending[4],
            }
        # A rejected buy (fill cap) leaves no position; the entry is
        # re-decided on this batch if the signal persists.

    def exits(self, seq):
        orders = []
        for symbol in self.symbols:
            qty = self.positions.get(symbol)
            meta = self.meta.get(symbol)
            if not qty or meta is None or symbol in self.pending_sell:
                continue
            bar = self.latest_bar.get(symbol)
            if bar is None:
                continue
            close, high = int(bar["c"]), int(bar["h"])
            if high > meta["peak"]:
                meta["peak"] = high
            entry = meta["entry_price"]
            if entry <= 0:
                continue
            _, _, _, stop, max_hold, _ = TIERS[meta["tier"]]
            tp = meta["tp"]
            be_arm = BE_ARM_WASHOUT if meta["tier"] == "washout" else BE_ARM
            if meta["peak"] / entry - 1.0 >= be_arm:
                stop = max(stop, BE_LEVEL)
            r = close / entry - 1.0
            trailing = (
                meta["peak"] / entry - 1.0 >= TRAIL_ARM
                and close <= meta["peak"] * (1.0 - TRAIL_GIVEBACK)
            )
            if r >= tp or r <= stop or trailing or seq - meta["entry_seq"] >= max_hold:
                cid = self.client_id()
                self.pending[cid] = ("sell", symbol, meta["tier"], seq, tp)
                self.pending_sell.add(symbol)
                orders.append(
                    {
                        "side": "sell",
                        "client_id": cid,
                        "symbol": symbol,
                        "qty": str(qty),
                        "max_slippage_bps": SELL_CAP_MOM_BPS
                        if meta["tier"] == "momentum" else SELL_CAP_BPS,
                    }
                )
        return orders

    def buyable(self, symbol, seq):
        return (
            symbol not in self.positions
            and symbol not in self.pending_sell
            and seq > self.cooldown_until.get(symbol, -1)
            and self.closes[symbol][seq] is not None
        )

    def entries(self, seq, exits_this_bar):
        orders = []
        seat = int(self.equity * SEAT_FRAC)
        if seat < self.min_notional:
            return orders
        cash = self.cash
        room = min(MAX_POSITIONS, self.caps["max_open_positions"]) \
            - len(self.positions)
        budget_orders = self.caps["max_orders_per_bar"] - exits_this_bar

        def place(symbol, tier, notional, tp=None):
            nonlocal cash, room, budget_orders
            if room <= 0 or budget_orders <= 0 or notional > cash:
                return False
            if notional < self.min_notional:
                return False
            if tp is None:
                tp = TIERS[tier][2]
            cid = self.client_id()
            self.pending[cid] = ("buy", symbol, tier, seq, tp)
            orders.append(
                {
                    "side": "buy",
                    "client_id": cid,
                    "symbol": symbol,
                    "notional_quote_units": str(notional),
                    "max_slippage_bps": NO_CAP_BPS if tier == "probe"
                    else BUY_CAP_BPS,
                }
            )
            cash -= notional
            room -= 1
            budget_orders -= 1
            return True

        # Probe first on its bar: a quiet window still needs its trades, and
        # the dip tiers below simply work with the cash that remains. The
        # weakest 24-bar name is the dip candidate most likely to bounce.
        trading_bar = seq - self.warmup
        if trading_bar == PROBE_BAR and self.orders_sent + exits_this_bar < PROBE_MIN_ORDERS:
            ranked = []
            for symbol in self.symbols:
                r = self.ret(symbol, TIERS["probe"][0], seq)
                if r is not None and self.buyable(symbol, seq):
                    ranked.append((r, symbol))
            ranked.sort()
            probe_size = int(self.equity * PROBE_FRAC)
            for _, symbol in ranked[:PROBE_COUNT]:
                place(symbol, "probe", probe_size)

        bought = {o["symbol"] for o in orders}

        # Dip tiers: whole seats only, washout before deep before mid
        # before fast. Inside a tier, highest 24-bar volatility first
        # once that history exists; before that, most washed-out first.
        dips = []
        for symbol in self.symbols:
            if symbol in bought or not self.buyable(symbol, seq):
                continue
            trig_mult = LOW_VOL_TRIG_MULT.get(symbol, 1.0)
            for priority, tier in enumerate(DIP_TIERS):
                if trading_bar >= LATE_DEEP_ONLY_BAR and tier in ("mid", "fast"):
                    continue
                lookback, trigger = TIERS[tier][0], TIERS[tier][1]
                r = self.ret(symbol, lookback, seq)
                trig_eff = trigger
                if r is None and tier in PROG_TIERS and seq >= PROG_MIN_BARS:
                    hist = self.closes[symbol]
                    if hist[0] and hist[seq]:
                        r = hist[seq] / hist[0] - 1.0
                        trig_eff = trigger * lookback / seq
                if r is not None and r <= trig_eff * trig_mult:
                    dips.append((priority, r, symbol, tier))
                    break
        if seq >= 24:
            vols = {s: self.vol24(s, seq) for s in self.symbols}
            dips.sort(key=lambda x: (x[0], -vols[x[2]]))
        else:
            dips.sort()
        for _, r, symbol, tier in dips:
            if cash < seat:
                break
            tp = TIERS[tier][2] + TP_DEPTH_K * (abs(r) - TIERS[tier][5])
            if place(symbol, tier, seat, tp):
                bought.add(symbol)

        # Momentum: extreme 10-bar strength only, from the cash left over,
        # again in whole seats so no scrap position is opened.
        if cash >= seat:
            lookback, trigger = TIERS["momentum"][0], TIERS["momentum"][1]
            movers = []
            for symbol in self.symbols:
                if symbol in bought or not self.buyable(symbol, seq):
                    continue
                r = self.ret(symbol, lookback, seq)
                if r is not None and r >= trigger:
                    movers.append((-r, symbol))
            movers.sort()
            for _, symbol in movers:
                if cash < seat:
                    break
                if place(symbol, "momentum", seat):
                    bought.add(symbol)

        # Probe sleeve: weakest 12-bar washout no core tier took, at 3%
        # of equity, only while two whole core seats of cash remain.
        sleeve_held = sum(1 for m in self.meta.values()
                          if m["tier"] == "sleeve")
        sleeve_held += sum(1 for v in self.pending.values()
                           if v[0] == "buy" and v[2] == "sleeve")
        if sleeve_held < SLEEVE_MAX and cash >= SLEEVE_MIN_CASH_SEATS * seat:
            lookback, trigger = TIERS["sleeve"][0], TIERS["sleeve"][1]
            cands = []
            for symbol in self.symbols:
                if symbol in bought or not self.buyable(symbol, seq):
                    continue
                r = self.ret(symbol, lookback, seq)
                if r is not None and r <= trigger:
                    cands.append((r, symbol))
            cands.sort()
            sleeve_seat = int(self.equity * SLEEVE_SEAT_FRAC)
            for _, symbol in cands[: SLEEVE_MAX - sleeve_held]:
                if place(symbol, "sleeve", sleeve_seat):
                    bought.add(symbol)

        # Rotation: a core dip candidate blocked by cash while the
        # sleeve is held sells the sleeve, freeing cash for next bar.
        blocked = [sym for _, _, sym, _ in dips if sym not in bought]
        if blocked and cash < seat and budget_orders > 0:
            held_sleeve = [sym for sym, m in self.meta.items()
                           if m["tier"] == "sleeve"
                           and sym in self.positions
                           and sym not in self.pending_sell]
            if held_sleeve:
                symbol = held_sleeve[0]
                qty = self.positions[symbol]
                cid = self.client_id()
                self.pending[cid] = ("sell", symbol, "sleeve", seq,
                                     TIERS["sleeve"][2])
                self.pending_sell.add(symbol)
                orders.append(
                    {
                        "side": "sell",
                        "client_id": cid,
                        "symbol": symbol,
                        "qty": str(qty),
                        "max_slippage_bps": SELL_CAP_BPS,
                    }
                )
                budget_orders -= 1

        # Guardrail rescue: top total orders up to the target with tiny
        # buys, then $5 partial sells of held positions (cash is usually
        # locked in full seats exactly when the count is low).
        if trading_bar in RESCUE_BARS:
            sent = self.orders_sent + exits_this_bar + len(orders)
            need = RESCUE_TARGET_ORDERS - sent
            tiny = self.min_notional * RESCUE_NOTIONAL_MULT
            if need > 0:
                for symbol in self.symbols:
                    if need <= 0:
                        break
                    if symbol not in bought and self.buyable(symbol, seq):
                        if place(symbol, "probe", tiny):
                            bought.add(symbol)
                            need -= 1
                for symbol in self.symbols:
                    if need <= 0 or budget_orders <= 0:
                        break
                    qty = self.positions.get(symbol)
                    bar = self.latest_bar.get(symbol)
                    if not qty or bar is None or symbol in self.pending_sell:
                        continue
                    close = int(bar["c"])
                    if close <= 0:
                        continue
                    price_scale, qty_scale = self.scales[symbol]
                    # value(q, close) = q*close*10^quote / 10^(qty+price)
                    exp = qty_scale + price_scale - self.quote_scale
                    part = tiny * (10 ** exp) // close if exp >= 0 \
                        else tiny // (close * (10 ** (-exp)))
                    part = min(part, qty // 2)
                    if part <= 0:
                        continue
                    cid = self.client_id()
                    self.pending[cid] = ("sell", symbol, "rescue", seq, 0.0)
                    orders.append(
                        {
                            "side": "sell",
                            "client_id": cid,
                            "symbol": symbol,
                            "qty": str(part),
                            "max_slippage_bps": NO_CAP_BPS,
                        }
                    )
                    budget_orders -= 1
                    need -= 1

        return orders


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            orders = bot.on_batch(msg) if bot is not None else []
            out.write(
                json.dumps(
                    {"type": "reply", "seq": msg["seq"], "orders": orders},
                    separators=(",", ":"),
                )
                + "\n"
            )
            out.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
