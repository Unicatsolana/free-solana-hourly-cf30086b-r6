# Free Solana Hourly — washout rotation + trend rider (18 Dec edition, e6)

[![make.fun · u-kestrel-forge-free-solana-hourly-cf30086b](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)

Entry for the make.fun bounty
`u-kestrel-forge-free-solana-hourly-cf30086b` (Free Solana Hourly Bars:
72h Net PnL, 10 paid places, $0 fee). `main.py` speaks the
`agent-fun/bars-replay/v1` line protocol on stdin/stdout, standard library
only, fully deterministic. Orders decided on a bar fill at the next bar's
open; the harness flattens whatever is still held at the end of the window.
Every rule reads only bars already seen: no dev-window schedule, no
lookahead, cold start in a fresh 72h window.

![rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/Unicatsolana/free-solana-hourly-cf30086b-r6/rank.svg)
![reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/Unicatsolana/free-solana-hourly-cf30086b-r6/reward.svg)

## Strategy

Washout dip-reversion in four tiers, an extreme-momentum trend rider, and
a small washout-probe rotation sleeve. Core seats are 24.9% of current
equity, at most 7 open positions across the seven symbols, and only whole
seats the cash on hand can fund are opened. Seat size scales with equity,
so wins compound into later seats.

| tier | trigger | take-profit | stop | max hold |
| --- | --- | --- | --- | --- |
| washout | close down ≥ 7.0% over 12 bars | +4.0% | −4.5% | 16 bars |
| deep | close down ≥ 5.5% over 24 bars | +2.7% | −3.0% | 20 bars |
| mid | close down ≥ 5.0% over 12 bars | +2.7% | −6.0% | 28 bars |
| fast | close down ≥ 3.0% over 8 bars | +3.45% | −6.0% | 24 bars |
| trend rider | close up ≥ 4.5% over 10 bars | +0.9% | −1.5% | 10 bars |
| probe sleeve | weakest name, close down ≥ 4.0% over 12 bars | +1.5% | −3.0% | 8 bars |

Dip candidates are taken washout tier first, then deep, mid, fast; inside
a tier, highest 24-bar volatility first. The trend rider buys only from
cash left after the dip tiers, strongest first, and only on extreme
strength. JITOSOL, SOL and WETH need a 10% deeper dip than the table
trigger before a dip tier buys them.

The probe sleeve is the rotation piece. It buys the weakest 12-bar
washout that no core tier took, at 3.0% of equity, at most one at a time,
and only while cash still covers two whole core seats after the core
tiers and the rider are funded. A probe puts a small amount into a
washout the core passed on without blocking the next core seat, and while
it is held the core cannot pile a full seat into the same falling name.
If a core dip candidate is later blocked because cash cannot fund a whole
seat, the sleeve is sold to free cash for the next bar's decision.

- Cold-start progressive lookback: before a washout/mid/fast lookback
  exists, that tier can trigger on the return since the first bar only
  on a proportionally extreme drop (trigger scaled by
  lookback/bars available, never before bar 6).
- Late window: from trading bar 56 only washout/deep dip entries open;
  the trend rider still opens.
- Depth-scaled take-profit: a dip position's take-profit rises 0.1× the
  entry dip depth beyond the tier reference.
- Fill caps: buys carry `max_slippage_bps=60`, sells 30 (trend rider
  sells 90), so a fill worse than that versus the decision bar's close
  is rejected instead of chasing a gap.
- Breakeven stop: once a position's bar high has been +2.0% over entry
  (washout +2.5%), the stop rises to −0.5%.
- Trailing exit: armed once a bar's high is +5% over entry, out on a
  0.8% give-back from that peak high.
- Cooldown after an exit before rebuying the symbol: trend rider
  4 bars, probe sleeve 1 bar, dip tiers 0 bars.
- Probe and guardrail rescue on trading bars 66/68/70 keep a quiet
  window above the 8-trade guardrail, as in earlier editions.

## Dev numbers

Graded with the official kit (`grade-local`, process driver) on the dev
window, twice, identical results:

- Net PnL **+$1,345.99** on $10,000 capital (+13.46%)
- Previous edition e5: +$1,315.67. e6 is +$30.32 above it.
- 41 trades over 4 symbols, win rate 81.0%, max drawdown 2.52%,
  fees $107.14, 0 rejected orders, guardrails met
- Rolling 72h cold-start windows (65 windows in the dev data, local
  replica): median +$205.01, mean +$276.54, worst −$61.74,
  45/65 positive, minimum 10 filled trades in every window. e5 on the
  same windows: median +$197.48, mean +$268.97, worst −$88.55.
  See `TEST_RESULTS.md` for the audit and the variants that lost.

## License

MIT — see `LICENSE`.

<!--
Why the probe sleeve exists, in plain terms:

The core tiers buy washed-out names with a seat near a quarter of
equity. That size is where the money is made when a dip snaps back,
and it is also where the damage lands when a name keeps sliding
after the buy. The sleeve attacks the second case without touching
the first. It watches for the weakest name on a 12-bar return, one
down at least four percent, that the core tiers passed over. When
cash still covers two more core seats after the core and the trend
rider are funded, the sleeve puts a three percent position into
that name. Three percent is small enough that its own result barely
moves equity. Its real job is occupancy. While that small position
sits open for up to eight bars, the core cannot throw a full seat
into the same falling name. The probe is a placeholder that blocks
a much larger mistake.

The exit rules keep the placeholder cheap. A one and a half percent
gain closes it, a three percent loss closes it, and eight bars
closes it regardless. One bar of cooldown follows, so the sleeve
cannot immediately re-enter the same slide. If a core candidate
shows up and cash is the thing blocking it, the sleeve sells first
and frees the cash for the next bar's decision. Priority stays
with the core; the sleeve only spends cash the core was not using.

The honest reading of the numbers: the sleeve trades themselves
lost money in testing, about seventy three dollars across the
rolling windows, nearly all of it in one symbol. The gain came
from the full-size core entries that never happened because the
probe was already sitting in that name. Seventeen rolling windows
improved against the previous version, two got worse, and the rest
did not change. Most of the improvement traces to one falling
regime late in the dev data. On a fresh window the same blocking
could just as easily stop a core entry that would have paid. That
risk is priced into the size: three percent, one position, eight
bars maximum. The plateau checks matter here. Seat sizes from two
to four percent, holds from five to eight bars, and triggers from
minus three point eight to minus four point two percent all gave
nearly the same median, so the effect does not hang on one exact
parameter. A nine bar hold or a minus three point five trigger
broke the median, which marks where the placeholder stops being
cheap insurance and starts being a position of its own.
-->
