# Comparing chess moves without solving either position

Reviewed research design • 16 December 2026 • See [implementation and pilot results](RESULTS.md)

**Decision.** Save this for a feasibility study. Replace the scalar answer at the top of search with a conditional answer to a different question. Under exactly which unresolved continuations could another move be better? Spend the next search on a continuation capable of reversing the choice. The technical result below makes one part of this implementable without training. The frequency and value of those opportunities in strong chess remain unknown.

**Target.** Supersede the earlier +50 goal with +100 logistic Elo against the [pinned Stockfish 19 release](https://github.com/official-stockfish/Stockfish/tree/edb0d9db6731067ec50ce619ff372b463bc4dd5d) at equal clocks and no more wall energy per game. Retain the separate half-energy test within 5 Elo. Both apply to one frozen candidate on the Ryzen 5 8645HS laptop. No claim of first discovery, probability of success or world ranking follows from the theory.

## 1. The opportunity

Suppose the opponent can steer either of our choices into the same expensive position X. After other replies have been resolved, the two candidate scores from our perspective are

    A = min(X, 70)          B = min(X, 40)          −100 ≤ X ≤ 100

Their separate intervals overlap. Yet A is at least as good for every X. When X is low the opponent forces it in either line. When X is high the other reply limits B more severely. We can choose A without searching X. A conventional transposition table can share work once a score or bound is found. The opportunity here is to avoid obtaining it altogether. A well-ordered scalar search may already avoid much of that work, so it is the benchmark.

The starting position gives a real common frontier after **1.d4 a6 2.e4** and **1.e4 a6 2.d4**. Both finish with the same side, pieces and rights, a reset halfmove clock and no legal en passant capture. The last pawn move cuts off earlier repetitions. This illustrates a join only. The numbers above are constructed and say nothing about the relative merits of those openings.

## 2. The exact result

Fix a finite directed acyclic graph with scores in one total order from the root player's perspective. Internal nodes take only min or max. Leaves are constants or interval-bounded unknowns. An unknown occurring on multiple paths must have exactly the same value on each. Score conventions, horizon and rules must be fixed.

Select k unresolved positions shared by A and B. For each of the 2^k assignments of low or high endpoints to them, propagate the following two numbers.

* Lower A gives every other unknown its lowest valid value.
* Upper B gives every other unknown its highest valid value.

If lower A ≥ upper B **in every corresponding assignment**, A weakly dominates B over the entire allowed domain. Keep one representative on equality. Failure is inconclusive because the untracked variables may be coupled.

**Proof.** Monotonicity makes the independent pessimistic and optimistic replacements safe. Suppose the reduced expressions violate the inequality somewhere. Choose a threshold t with lower A < t ≤ upper B there. Thresholding a max yields OR and thresholding a min yields AND. For each tracked variable choose its high endpoint if it was at least t, otherwise its low endpoint. Every leaf remains on the same side of t. Both root truth values are unchanged, so that corner also violates the inequality. Contradiction. With all shared variables tracked and the remaining private ranges independently attainable, the test is also necessary for dominance over that box.

This is a direct application of [lattice polynomial theory](https://www.math.u-szeged.hu/~twaldha/cikkek/2013_3.pdf). It needs no assumption about how likely the corners are. For one variable only two scalar comparisons are needed. Six variables require 64 numeric lanes, **not** one 64-bit arithmetic instruction. At a single threshold, 64 Boolean lanes fit in one word. Passing a single threshold cannot establish full score dominance.

### Where the proof ends

* An exact WDL graph with unresolved leaves in [loss, win] can yield a genuine game comparison if every rule and legal alternative is represented. A fixed horizon with deterministic static leaves proves only a result for that horizon. A hand-picked subset proves only a comparison on that subset.
* At an unexpanded node keep the entire score range. At a partially expanded node include an unknown child covering all omitted legal moves. Missing replies at a min node cannot raise a lower bound. Handle checkmate and stalemate before expansion. Treat available draw claims as optional actions, including valid claims by intended move. Honor automatic draws and terminal precedence.
* Match pieces, side, castling, legally effective en passant, halfmove counter, relevant repetition history including rights to claim, remaining depth, score convention and leaf policy. Start with full equality of the relevant history since an irreversible reset. Use hashes for lookup and verify the underlying data. Keep the root perspective fixed. Never merge by board image alone.
* A selective search score, empirical interval, context-dependent evaluation or neural prediction carries **no exact bound** here. Updates using arithmetic bonuses, averaging, path-dependent extensions or score negation inside the graph fall outside the proof. A shared variable with opposite signs defeats the corner argument. For example min(x,−x) ≤ −½ at both endpoints of [−1,1] and fails at zero.

## 3. Proposed engine architecture

The decision graph owns the allocation of work among candidate moves. Ordinary CPU search remains a subordinate service for tactical examination and a fallback. The following sizes are initial experimental limits, chosen to bound cost.

| Component | Consumes | Produces and owns |
|---|---|---|
| Candidate search | Full legal state, time and energy allowance | Last completed legal choice, move ordering and probe results with bound type |
| Graph builder | Replayable legal paths and immutable evaluation context | Interned states, child edges, omitted-action flags, parent lists and version |
| Comparator | Two action IDs, graph version and score domain | Dominance with checkable dependencies, or assignments where reversal remains possible |
| Scheduler | Reversal assignments, frontier costs and deadline | Next legal expansion, ordinary search request or fallback |
| Optional adviser | Shared structural context and frontier features | Correlated numerical scenarios for ordering work only |

### First version to implement later

1. Start with the ordinary engine's completed choice. Use its two highest ranked legal candidates for the experimental comparison. Keep all others in ordinary search. Use one thread first. Allocate at most 5% of the move budget to the experimental controller including graph construction and probes. No work starts without a stopping reserve. This cap tests overhead and coverage, not the final strength ceiling.
2. Construct only the upper four plies from the root, initially from existing paths. Include unvisited children as unknowns. Limit to 4,096 vertices, 32,768 edges and 2 MiB total including history and scratch space taken from the engine's hash budget. On any limit return unknown. Compare equal total memory. Rebuild each turn initially.
3. Use one common unresolved state first. Rank states reachable from both actions by the number of paths on which changing its interval endpoint can still affect the comparison, breaking ties by lower observed probe cost and then stable state ID. For an inexpensive candidate filter propagate possible influence through unsaturated min/max gates. Increase k to 2, 4, then 6 only on unresolved comparisons. Keep all unselected unknowns conservative. Do not enumerate pairs of entire trees.
4. Start with a scalar interval pass. Skip symbolic work if already separated or no shared frontier survives. Only propagate lane vectors through affected ancestors. For k = 6, two arrays of 64 signed 16-bit scores per vertex cost 1 MiB at 4,096 vertices before metadata. Use compact score ranges with explicit sentinels or reject overflow. Stream lanes in blocks if needed.
5. When a corner permits B to beat A, trace the minimizing or maximizing children responsible for lower A and upper B. Rank unresolved leaves by the count of such corners on whose active paths they occur divided by estimated expansion time. Count each leaf once per corner. Include untracked leaves and omitted groups. Break ties by stable ID. Counts prioritize work and have no probability interpretation. An ordinary probe can suggest which move to expand. Exact mode tightens only from rule-correct expansion, verified outcomes or the declared finite evaluator. Recompute affected ancestors after each change. Invalidate old assignments when a tracked leaf expands.
6. When the comparison succeeds, save the two action IDs, context, graph snapshot, variable domains, endpoint order, supporting bounds and result for independent replay. A proof permits elimination only in the same domain. Never discard both members of a tie. A comparison against one rival cannot settle other rivals. On interruption return the ordinary completed move. Keep heuristic and certified caches separate.

### How it could affect real play

The exact method alone faces a serious coverage problem. Most tactical branches diverge. To go beyond transpositions, Gemini proposed generating a small position-specific evaluator from a strategic anchor. The revised model represents **shared errors** in related evaluations. It asks whether a plan still wins when a common assumption about king safety, a pawn break or a trapped piece changes.

For a first CPU-only study use a frozen ordinary score v(s) and a small vector w(s) of sensitivities. In scenario j each frontier receives v(s) + w(s)·z(j), with the same latent vector z(j) throughout one anchor. Back up each scenario separately through min/max. Use eight possible sign combinations of three factors initially. Fit sensitivities on grouped differences between short and longer searches on training families only. One concrete baseline is three principal components of residuals across aligned sibling-move ranks within an anchor, with a ridge regression from material, king-zone attacks, pawn structure and short-search features to the factor loadings. Freeze orientation, scaling, missing-rank masks and regularization on the design split. Check held-out sibling covariance and move-ranking accuracy. The signs are stress cases, never posterior probabilities.

For a minimal reproducible fitting alternative, use exactly four ranked continuations per anchor with complete labels, standardize each rank on training data, take the three leading covariance eigenvectors scaled by square-root eigenvalues, then undo rank scaling and add the rank means. Use these rank loadings directly for the four continuations. This avoids regression and exposes rank-only artifacts. Test against independent sign shuffles, a common scalar shift and no residual. Use fixed reference moves when measuring residuals to avoid selection by the longer search.

Use reversal scenarios to choose which continuation receives the next ordinary probe. A scenario that changes the leader can request verification. Only normal unrestricted root search may adopt a new move in this play mode. Reserve routine tactical examination regardless of scenario agreement. Drop an anchor on material, pawn-structure or castling change, or after four plies. Never write adjusted values to the ordinary transposition table. If a fixed four-rank model cannot generalize, stop before considering a learned GPU generator.

For the first four-rank study, use one anchor at the root. Rank four legal root moves by a completed shallow search with four principal variations. Exclude positions with fewer than four choices or nonnumeric results from this model. Keep them in the overall match. Use the same per-move budgets for all four follow-up evaluations. Start with a 4× node budget for the longer training label relative to the short probe. Record signed differences from the root player’s perspective. Label generation is an offline cost. After training, use only short scores and frozen loadings at inference. Count how often each challenger outranks the incumbent across the eight scenarios. Send the most frequent challenger for one extra probe, with ties broken by the original ranking. Feed its best verified line into ordinary move ordering for the next unrestricted iteration. If the line is illegal on replay or the iteration does not finish, use the previous completed choice. Compare against the same four-line overhead with an extra probe of the runner-up. This first study tests scheduling alone. It cannot validate a deeper model of subtree errors.

A larger second version would move budget control to the graph throughout the upper search, with many more than two candidates. Advance only if a budget sweep improves independent match performance. The exact and predictive routes can succeed or fail separately. Neither requires a language rewrite.

## 4. Why this might fail

Gemini independently reviewed the comparison design after proposing the anchor alternative. DeepSeek V4.1 located prior work and draw-rate evidence. The following decisions incorporate checks of both contributions.

| Objection | Consequence and decision |
|---|---|
| Same board, different draw history | A false equality can reverse a result. Require rule-state equality and negative tests for near matches. |
| No common unresolved state | Independent intervals give the same answer. Exit immediately and measure the cost of finding that out. |
| More than six necessary dependencies | A bounded comparator can miss real dominance. Treat as unknown. Measure lost opportunities on small exhaustive graphs. |
| A seventh variable makes a proof too expensive | Worst-case work scales exponentially with tracked variables. No worst-case speedup over alpha-beta is claimed. |
| Sacrifices invalidate an anchor | Charge refreshes and tactical misses. Compare independently shuffled scenarios and disable anchors when their structure changes. |
| All scenarios miss the same quiet defense | Require ordinary verification, examine harmful changes and preserve unmodeled alternatives. Agreement is insufficient for pruning. |
| Exact success applies only to tiny horizons | Fail the strength case if benefits vanish as horizons grow. An algebraic win on toy graphs is insufficient. |

[Dynamic Move Chains](https://arxiv.org/abs/1403.0778) already reuses sequences. [Partition search](https://mlanthology.org/aaai/1996/ginsberg1996aaai-partition/) generalizes across positions. [Conspiracy numbers](https://www.sciencedirect.com/science/article/pii/0004370288900197) assess what could change a decision. [Structured best-arm identification](https://proceedings.mlr.press/v76/huang17a/huang17a.pdf) studies sufficient proof sets. [Partially ordered AND/OR search](https://www.lamsade.dauphine.fr/~cazenave/papers/0661.pdf) addresses graph-valued search. [Proof-number search](https://webdocs.cs.ualberta.ca/~mmueller/ps/ICGA2012PNS.pdf) and [history interaction](https://cdn.aaai.org/AAAI/2004/AAAI04-102.pdf) constrain safe reuse. The research claim to investigate is the combined use of shared frontier endpoint comparisons and correlated counterexamples to control chess search. Priority remains unresolved.

## 5. Quantitative rejection tests

**How much must change?** Logistic +100 needs p = 1/(1 + 10^(−100/400)) ≈ 0.640065. Thus wins minus losses must exceed 28.01 percentage points for a result above target. With draw fraction d, even winning every decisive game yields only 1 − d/2. At 88.5% draws that is 55.75%. The candidate's own match must have d ≤ 71.99% to reach target. Historical draws do not impose a fixed ceiling on a new engine.

Relative to a 50% matched control, the required improvement is about 0.1401 game points per game. Under coupled deterministic play, if a new policy changes the outcome of only fraction q of games, it can gain at most q points per game. If all gains are one result step, it needs at least 28.01% of games to improve with zero regressions. For a tighter optimistic screen, count only the first opportunity per control game and give the candidate full credit for converting each such game to a win. With control result y and opportunity indicator I, its ceiling is mean[I × (1 − y)]. If an upper confidence limit is below 0.1401, reject that frozen opportunity rule as a sole route. This requires identical play, timing and state before the first opportunity. If saved time or altered caches can change earlier decisions, this bound no longer applies. Never apply it to an untested wider policy.

**How much work must disappear?** For a fixed search task let f be baseline energy spent on disjoint work actually avoided after normal pruning and cache reuse, and h the added fraction for the controller and fallback. Half energy requires f ≥ 0.5 + h. For the optional anchor adviser with extra CPU fraction e, GPU cost per anchor equal to r ordinary probes, and K usable probes per anchor, matched-work energy scales as 1 + e + r/K. It can pay only through better decisions or fewer probes. No universal conversion to Elo is justified by [Stockfish's historical time-odds data](https://official-stockfish.github.io/docs/stockfish-wiki/Useful-data.html#elo-gain-with-time-odds).

### Order of experiments after authorization

1. **Correctness before chess claims.** Compare all returned certificates with exhaustive minimax on tiny graphs with integer leaves in {−1,0,1}. Include repeated variables, disjoint arms, a missing reply, opposite signs, equality cycles in the elimination list and more than six shared leaves. Test the worked example and reject false joins after changed draw history, en passant, castling, promotion, horizon or viewpoint. One false certificate stops proof use.
2. **Opportunity before optimization.** Use the 200 design families from the [earlier protocol](RESEARCH.md). Use complete game trajectories for the game-level screen. Log the first eligible join, extra comparisons beyond scalar intervals, work skipped after normal cutoffs, controller cost, tactical misses and changed decisions. Compare plain full-width minimax with alpha-beta and a transposition table at identical fixed horizons, then measure against unmodified selective Stockfish separately. Equal minimax values at a fixed horizon establish correctness only.
3. **Isolate the cause.** Compare ordinary Stockfish, an equal-cost extra ordinary probe, scalar intervals, exact shared endpoints, independent scenarios, common scenarios and the combined controller. Match memory, energy and clocks. Charge all fallback and re-search costs. Reject symbolic control if it costs more than the work saved and gives no ranking benefit. Reject learned correlation if shuffled loadings perform as well on held-out decision losses. No GPU training unless the CPU scenario model first earns its budget.
4. **Calibration and freeze.** Use the 200 calibration families to freeze controller settings. Seal 200 independent families for screening. Keep all transposed openings and game relatives in one split. Use a separately frozen, larger confirmation sample for matches. No datasets have been collected. Report balanced openings separately from deliberately imbalanced starts and publish results for both. Never select openings after observing candidate results.
5. **Confirmation.** Screen at 60+0.6 and confirm at 600+6 with alternating colors, clocks in seconds. Use the energy controls in [RESEARCH.md](RESEARCH.md). Freeze sample size from independent pilot variance. A one-sided 5% planning approximation with 80% power, pair-score SD 0.20 and true +120 versus a +100 floor requires about 364 independent opening pairs before clustering adjustments. A true result exactly at the floor is unlikely to clear it with confidence. The half-energy noninferiority endpoint may need thousands of pairs. Require a one-sided 95% lower bound above +100 at equal clocks, above −5 at half energy, and upper energy-ratio bounds no greater than 1 and 0.5 respectively. Report raw W/D/L and paired score distributions. Use untouched contemporary opponents for external replication.

**Final assessment.** The comparison algorithm is specified well enough to implement later. The mathematical result establishes when a decision can be made with an unsolved continuation. The scientific roadblock to forecasting +100 is the unknown prevalence of decision-changing, cheaply recoverable structure after Stockfish's existing search. Neither this review nor literature on other engines supplies that measurement.
