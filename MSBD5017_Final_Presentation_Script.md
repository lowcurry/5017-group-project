# MSBD 5017 Final Presentation Speaker Script (3-Minute Version)

- **Project:** An Auditable Investigation Agent for Curve 3pool (Group 08)
- **Presenter:** WANG Hanyang (Team: HE Yuequn, WANG Hanyang, WU Yuxuan)
- **Target Duration:** ~2 min 45 s – 2 min 55 s (under 3:00 limit)
- **Word Count:** ~370 words (~130–135 words/min, including slide transitions)

---

## Slide 1 — Cover (0:00 – 0:15 | ~30 words)

> Good morning, everyone. I'm Wang Hanyang from Group 8, presenting on behalf of He Yuequn, Wu Yuxuan, and myself. Today I'll share our post-interim updates for our Curve 3pool investigation agent—covering risk-cost routing, citation recovery, and held-out validation.

---

## Slide 2 — Project Recap & Interim Baseline (0:15 – 0:50 | ~75 words)

> Briefly recapping our system: an AI agent drafts Curve 3pool balance and swap-quote claims, dual-source verification checks numerical claims against two independent RPC archives, and on-chain hashing anchors evidence integrity. Evidence guidance raised reproducible accuracy from 34 out of 48 to 43 out of 48.
>
> On 36 historical decisions across the FTX and USDC events, verification eliminated the one automatic error, dropping errors from 1 to 0. However, human referrals jumped from 1 to 10—and 8 of those 9 extra referrals were actually correct claims missing full hourly citations. That bottleneck drove our post-interim updates.

---

## Slide 3 — Update 01: Risk-Cost & Lightweight Routing (0:50 – 1:35 | ~95 words)

> First, instead of verifying every claim blindly, we introduced risk-cost routing with three actions: use the answer directly when expected loss is low, verify first when checking avoids a costly error, or escalate to a human reviewer.
>
> Comparing routing policies on the 36 historical decisions under the default cost scenario, direct model output costs 3.17 units per decision with one error, and verifying every case costs 2.27 with 10 referrals. A simple fixed risk rule and logistic regression both tie for the lowest modeled cost at 0.65—cutting referrals to 2 with zero errors. Both neural variants cost 1.18, and tuning the final encoder layer did not reduce cost.

---

## Slide 4 — Update 02: Citation Recovery & Independent Verification (1:35 – 2:15 | ~85 words)

> Second, we addressed why valid claims were being deferred. Take June 15, 2023: the agent correctly identified 09:00 UTC as the highest sampled pool-imbalance hour, but cited only that single hour. Because proving a sampled peak requires comparing all 25 hourly observations from 00:00 to 24:00 UTC, strict verification flagged it.
>
> Our local citation-recovery step deterministically attaches the missing hourly evidence IDs with zero extra LLM calls, re-runs dual-source V2 checks alongside exact-fraction balance math, and publishes both the 09:00 UTC sampled peak and the 10:00 UTC quote of 1.002886 USDT per USDC.

---

## Slide 5 — Held-Out Validation: End-to-End Engineering Result (2:15 – 2:50 | ~85 words)

> Finally, we ran a paired held-out evaluation on the exact same saved reports across three unseen event windows—June 2023, October 2023, and January 2024—totaling 54 paired decisions.
>
> Adding evidence recovery reduced human referrals from 12 down to 3: reaching 100 percent automation in June and January, and cutting October referrals in half. Published correct claims rose from 120 to 132, with zero observed automatic errors in either path.
>
> Overall, lightweight routing and deterministic citation recovery cut review overhead without sacrificing auditability. Thank you, and I'm happy to take your questions.

---

## Delivery Cues (3-Minute Pacing)

- **0:50 mark:** Finish Slide 2 and transition cleanly to Slide 3 (do not over-explain the interim architecture).
- **1:35 mark:** Finish Slide 3 — emphasize `0.65` vs `1.18` and `2.27` clearly.
- **2:15 mark:** Finish Slide 4 — stress "zero extra LLM calls" and "all 25 hourly observations".
- **2:50 mark:** Finish Slide 5 — pause briefly on `12 to 3`, `120 to 132`, and `zero observed automatic errors`, leaving ~10 seconds buffer before the 3:00 timer.
