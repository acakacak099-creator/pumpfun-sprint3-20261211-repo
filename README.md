# Pump.fun 6h Paper Sprint — dip-buy scalp bot

Entry for [Pump.fun 6h Paper Sprint: Sharpest Trading Bot Wins](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
on [make.fun](https://make.fun).

[![make.fun · u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/acakacak099-creator/pumpfun-sprint3-20261211-repo/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/acakacak099-creator/pumpfun-sprint3-20261211-repo/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)

## Strategy

Chasing early momentum on bonding curves loses after the ~2.5% round-trip
curve fees. This bot instead buys coins that already proved real demand
(real reserves 5–70 SOL, at least 15 distinct buyers, creator has not sold)
after they pull back at least 25% from their peak, once net flow over the
last 75 slots turns positive again. Stake is min(1.0 SOL, the 1%-of-reserve
order cap), one entry per mint. Exits are a quick scalp: take profit at
1.15x the curve mark, stop loss at 0.90x, immediate exit if the creator
sells, and a 300-slot time stop. A rejected exit order is retried a few
slots later instead of leaving the position stuck.

`main.py` is Python 3.13, standard library only, speaking
`agent-fun/replay/v2` through the vendored kit shim in
`vendor/makefun_bot.py`. Fully deterministic: no clock, no environment, no
randomness.

## Local result

Kit `grade-local` (process driver) on the published dev window:
net PnL **+0.443 SOL**, 63 round trips over 63 coins, max drawdown 1.3%,
guardrails met, regrade reproduced byte for byte. Stress copies of the dev
window were mostly negative (median about -0.26 SOL at the previous
parameters), so the dev score leans on this window's coins.
