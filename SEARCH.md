# Which alternative deserves a second search?

DeepSeek V4.1 Flash proposed using a helper to investigate moves close to the leader relative to their score fluctuations. This revised design accounts for the information actually available in Stockfish 19. It serves as a control for the larger proposal in [RESEARCH.md](RESEARCH.md).

## The measurement problem

Read the [root move update](https://github.com/official-stockfish/Stockfish/blob/sf_19/src/search.cpp#L1439-L1502) alongside the [stopping rule](https://github.com/official-stockfish/Stockfish/blob/sf_19/src/search.cpp#L560-L611). The engine accumulates effort, smooths scores and tracks changes of leader. Its signed second moment uses v × |v|. That can be negative, so it cannot serve as a variance. Worse, a failed narrow search may establish only an upper bound. Treating every result as an exact score makes a numerical gap misleading. Search bounds themselves are conditional on selective search.

## Revised test

1. At completed iterations, record move identity, depth, effort increment, search window, bound type and score. Exclude interrupted searches, mates and tablebase results. Keep repeated attempts at a depth separate from independent depth changes.
2. For a challenger with three consecutive comparable, exact observations, compute the leader-minus-challenger gap at each depth. Use the median absolute change of the gap as a rough scale. Flag a challenger if its current gap is at most that scale. This is a heuristic, with no normality or independence assumption. Report coverage first. Single-line search may provide almost no eligible pairs.
3. For the sparse case, test a separate rule. Flag the nonleader whose share of the iteration's nodes increased most over the previous iteration while the leader stayed unchanged. Compare with the largest effort alone. Neither rule needs extra full-window searches to collect features.
4. Give one helper a capped search of the flagged move against the leader's threshold. A fail-high is a request for ordinary verification. Only the normal search may adopt a new leader. Never feed a restricted helper's result into the final thread vote. Charge all helper time, cache disruption and abandoned probes. Budget at most 5% of the total node allowance for probes, including a reserve for stopping latency. A small fraction of legal moves can consume nearly the entire search.

## What could falsify it?

Use untouched games to test whether the next deeper search prefers a materially better move, measured by an independent longer evaluation of both candidates. Count harmful as well as beneficial changes. Compare against unmodified search, random legal challengers with matched cost, the previous runner-up when available, and the effort-only rule. Hold thread count and hash memory constant. Test whether reserving a worker by itself explains the effect.

Drop the score rule if coverage is negligible. Drop the helper if it fails to beat cheap ordering on held-out decisions after charging its cost. No Elo estimate follows from score volatility. [Prior work on search and memory](https://liacs.leidenuniv.nl/~plaata1/papers/acm-final.pdf) and [Stockfish's worker selection](https://github.com/official-stockfish/Stockfish/blob/sf_19/src/thread.cpp) make a novelty claim premature.
