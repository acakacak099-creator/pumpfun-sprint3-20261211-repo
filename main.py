"""Pump.fun 6h Paper Sprint entry: buy proven coins on a dip, scalp the bounce.

Strategy (designed fresh for this competition from the kit's market mechanics,
then tuned on the kit's published dev window with an offline replay):

Chasing early momentum on bonding curves loses after the ~2.5% round-trip
curve fees: by the time a launch looks hot, the next move is usually down.
What the dev window rewarded instead is buying coins that already proved
real demand and then pulled back:

Entry, all required, evaluated on every batch for coins traded in it:
  * age at most 4000 slots since the CreateEvent;
  * real quote reserves 5..70 SOL (established curve; the 1%-of-reserve
    order cap then allows a meaningful stake);
  * at least 15 distinct buyers and 20 buy trades (broad demand);
  * the creator has not sold, and the creator's own buys are at most 35%
    of total buy volume;
  * price is at least 25% below its peak since launch (the dip), while
    still at least 0.8x the first-trade price (not a dead coin);
  * net signed flow over the last 75 slots is at least +0.25 SOL
    (buyers are already stepping back in).
Stake is min(1.0 SOL, the order cap), at least 0.01 SOL. One entry per mint.

Exits are a quick scalp, checked every batch against the position's curve
mark (sell-quote-out divided by cost):
  * take profit at 1.15x;
  * stop loss at 0.90x;
  * creator sells while we hold: sell immediately;
  * time stop after 300 slots held.

Fully deterministic: no clock, no environment, no randomness; iteration is
over the batch's own event order and insertion-ordered dicts only.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry filters -----------------------------------------------------------
MAX_AGE_SLOTS = 4000
MIN_REAL_SOL = 5.0
MAX_REAL_SOL = 70.0
MIN_BUYERS = 15
MIN_BUY_TRADES = 20
MAX_DEV_BUY_SHARE = 0.35
MIN_PRICE_RISE = 0.8
MAX_PRICE_RISE = 20.0
DIP_FROM_PEAK = 0.25
FLOW_WINDOW_SLOTS = 75
MIN_NET_FLOW_SOL = 0.25
STAKE_LAMPORTS = int(1.0 * SOL)
MIN_STAKE_LAMPORTS = int(0.01 * SOL)
BUY_SLIPPAGE_BPS = 800

# --- exits -------------------------------------------------------------------
TAKE_PROFIT_MARK = 1.15
STOP_LOSS_MARK = 0.90
MAX_HOLD_SLOTS = 300
SELL_SLIPPAGE_BPS = 1500

MAX_BUYS_PER_BATCH = 4


class Coin:
    __slots__ = (
        "creator", "created_slot", "buyers", "buy_trades", "buy_vol", "dev_buy_vol",
        "dev_sold", "first_price", "peak_price", "flow", "entered",
    )

    def __init__(self, creator, created_slot):
        self.creator = creator
        self.created_slot = created_slot
        self.buyers = set()
        self.buy_trades = 0
        self.buy_vol = 0
        self.dev_buy_vol = 0
        self.dev_sold = False
        self.first_price = None
        self.peak_price = 0.0
        self.flow = deque()  # (slot, signed lamports)
        self.entered = False


coins = {}       # mint -> Coin, insertion ordered
holds = {}       # mint -> entry decision slot
pending_exit = {}  # mint -> exit decision slot (retry if still held 5 slots later)


def price_of(curve):
    if curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def mark_of(state, mint):
    """Sell-quote-out over cost for a held position, or None if unknown."""
    pos = state.positions.get(mint)
    curve = state.curves.get(mint)
    if pos is None or curve is None or pos.cost_lamports <= 0:
        return None
    t = pos.token_amount
    quote_out = t * curve.virtual_quote_reserves // (curve.virtual_token_reserves + t)
    return quote_out / pos.cost_lamports


def track_events(state, batch):
    """Fold this batch's events into per-coin tape statistics. Returns mints traded."""
    traded = []
    seen = set()
    for e in batch["events"]:
        mint = e["mint"]
        kind = e["event"]
        if kind == "CreateEvent":
            if mint not in coins:
                coins[mint] = Coin(e.get("creator"), e["slot"])
            continue
        if kind != "TradeEvent":
            continue
        coin = coins.get(mint)
        if coin is None:
            coin = Coin(e.get("creator"), None)
            coins[mint] = coin
        amount = int(e.get("quote_amount") or e.get("sol_amount") or 0)
        if e.get("is_buy"):
            coin.buy_trades += 1
            coin.buy_vol += amount
            coin.buyers.add(e.get("user"))
            if e.get("user") == coin.creator:
                coin.dev_buy_vol += amount
            coin.flow.append((e["slot"], amount))
        else:
            if e.get("user") == coin.creator:
                coin.dev_sold = True
            coin.flow.append((e["slot"], -amount))
        if mint not in seen:
            seen.add(mint)
            traded.append(mint)
    # Price landmarks are read once per batch from the latest reserves, the
    # same snapshot the entry decision sees.
    for mint in traded:
        coin = coins[mint]
        curve = state.curves.get(mint)
        if curve is None:
            continue
        price = price_of(curve)
        if price is None:
            continue
        if coin.first_price is None:
            coin.first_price = price
        if price > coin.peak_price:
            coin.peak_price = price
    return traded


def net_flow(coin, slot):
    cutoff = slot - FLOW_WINDOW_SLOTS
    while coin.flow and coin.flow[0][0] < cutoff:
        coin.flow.popleft()
    return sum(a for _, a in coin.flow)


def entry_stake(state, mint, slot):
    """Stake in lamports if the coin passes every entry filter, else 0."""
    coin = coins[mint]
    curve = state.curves.get(mint)
    if curve is None or curve.complete or coin.entered or coin.created_slot is None:
        return 0
    if slot - coin.created_slot > MAX_AGE_SLOTS:
        return 0
    real_sol = curve.real_quote_reserves / SOL
    if real_sol < MIN_REAL_SOL or real_sol > MAX_REAL_SOL:
        return 0
    if len(coin.buyers) < MIN_BUYERS or coin.buy_trades < MIN_BUY_TRADES:
        return 0
    if coin.dev_sold:
        return 0
    if coin.buy_vol > 0 and coin.dev_buy_vol / coin.buy_vol > MAX_DEV_BUY_SHARE:
        return 0
    price = price_of(curve)
    if price is None or not coin.first_price or coin.peak_price <= 0:
        return 0
    rise = price / coin.first_price
    if rise < MIN_PRICE_RISE or rise > MAX_PRICE_RISE:
        return 0
    if price > coin.peak_price * (1.0 - DIP_FROM_PEAK):
        return 0
    if net_flow(coin, slot) < MIN_NET_FLOW_SOL * SOL:
        return 0
    stake = min(STAKE_LAMPORTS, state.max_buy_lamports(mint))
    if stake < MIN_STAKE_LAMPORTS:
        return 0
    return stake


def exit_orders(state, slot):
    orders = []
    for mint in list(holds):
        if mint not in state.positions:
            # Buy still in flight, rejected, or position closed by the harness.
            if mint in pending_exit:
                holds.pop(mint, None)
                pending_exit.pop(mint, None)
            continue
        if mint in pending_exit and slot - pending_exit[mint] < 5:
            # Exit in flight; if it was rejected the position is still here
            # a few slots later and the exit is retried below.
            continue
        mark = mark_of(state, mint)
        coin = coins.get(mint)
        sell = False
        if coin is not None and coin.dev_sold:
            sell = True
        elif mark is not None and (mark >= TAKE_PROFIT_MARK or mark <= STOP_LOSS_MARK):
            sell = True
        elif slot - holds[mint] >= MAX_HOLD_SLOTS:
            sell = True
        if sell:
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": state.positions[mint].token_amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
            pending_exit[mint] = slot
    return orders


def on_batch(state, batch):
    slot = batch["slot"]
    traded = track_events(state, batch)
    orders = exit_orders(state, slot)

    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    slots_free = caps["max_open_positions"] - state.committed_position_count()
    buys = 0
    for mint in traded:
        if buys >= MAX_BUYS_PER_BATCH or slots_free <= 0:
            break
        if len(orders) >= caps["max_orders_per_batch"]:
            break
        if mint in state.positions or mint in holds:
            continue
        stake = entry_stake(state, mint, slot)
        if stake <= 0 or free < stake + tx:
            continue
        orders.append({
            "side": "buy",
            "mint": mint,
            "quote_lamports": stake,
            "max_slippage_bps": BUY_SLIPPAGE_BPS,
        })
        coins[mint].entered = True
        holds[mint] = slot
        free -= stake + tx
        slots_free -= 1
        buys += 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
