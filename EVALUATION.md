# Can a small part of the network safely answer most questions?

Gemini 4 Neon proposed training a shared network with an inexpensive early output and an optional GPU adviser. This revised analysis separates those bets and removes unmeasured power, latency and strength forecasts.

[Stockfish 19](https://stockfishchess.org/blog/2026/stockfish-19/) retired its secondary network after weaknesses in some positions. Its [architecture](https://github.com/official-stockfish/Stockfish/blob/sf_19/src/nnue/nnue_architecture.h) includes threat and pawn-pair features. A new design has to beat this single network, including its incremental updates. [Nested representations](https://arxiv.org/abs/2205.13147) provide a training precedent. They give no chess-specific guarantee.

## CPU experiment

Train one network with losses on a quarter-width prefix and on the full representation. Add a prefix head predicting the risk of a consequential disagreement with the full output. Calibrate on held-out game families. Use the actual [evaluation](https://github.com/official-stockfish/Stockfish/blob/sf_19/src/evaluate.cpp) after scaling and the relevant downstream decision threshold. Alpha and beta alone miss static evaluation uses in pruning and move reductions.

Start in shadow mode. Always compute the full answer while measuring what the prefix would change. Split by checks, sacrifices, quiet moves, endgames and direction of error. Include positions reached by the proposed policy in later tests to detect distribution shift. A learned confidence is never a proof. Keep full evaluation in sensitive contexts and isolate caches when results depend on search context.

Let f be the fraction of baseline energy spent on work that can actually be shortened, r the prefix cost relative to that work, p the escalation frequency, and h additional energy as a fraction of baseline. With perfect reuse the energy ratio for identical visited nodes is

    R = 1 − f(1 − r)(1 − p) + h

For an illustrative f = 0.50, r = 0.25, p = 0.30 and h = 0.03, R = 0.7675. Even those assumptions miss a 50% reduction. Maintaining all channels eagerly limits f. Deferring them can require replaying several moves on escalation. Include that in h and measure the changed tree separately. Stop if savings vanish with replay or if the full joint model loses against an equally trained full-only control.

## GPU experiment

Only after CPU evidence, compare a small batched adviser against CPU-only proposals for the branch groups in [RESEARCH.md](RESEARCH.md). Let it rank likely common replies. Avoid changing evaluation weights during play, which could make cached scores stale. Compare cold and warm starts, including wake, transfer, idle tail and any CPU throttling. Reject the GPU path if saved wall energy is less than these costs or the same budget buys better play on CPU. [Lc0](https://lczero.org/dev/overview/) demonstrates a different search built around batching. [Amortized chess planning](https://proceedings.neurips.cc/paper_files/paper/2024/hash/78f0db30c39c850de728c769f42fc903-Abstract-Conference.html) motivates a learned adviser but requires accounting for training and label generation separately.
