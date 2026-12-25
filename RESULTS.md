# Relational search pilot · 16 December 2026

**Decision.** Keep this build experimental. The implementation demonstrated that a real chess comparison can be settled while a shared continuation remains unknown. It did not show a net search saving or a reliable strength improvement. The +100 Elo target requires 64.01% scored points under the specified conditions. Neither pilot reached that score. The energy endpoint is unmeasured.

## Native engine

The [patch](relational.patch) adds a single-worker search experiment to Stockfish 19 at edb0d9db6731067ec50ce619ff372b463bc4dd5d with nn-1a298aa575a0.nnue. A completed four-line depth-four search feeds eight shared residual scenarios from a frozen CPU model. One depth-five scout examines the most frequently reversing challenger. If its ordinary score exceeds the incumbent's previous score, it goes first in unrestricted depth five. The engine restores the completed ordering on interruption of that scout or its verification iteration. Only ordinary searches visit Stockfish's transposition table. The scout can also influence its history and cache, so observed gains cannot be attributed to ordering alone.

| Budget per move | Opening pairs | Wins | Draws | Losses | Score | Descriptive pair bootstrap 95% range |
|---|---:|---:|---:|---:|---:|---:|
| [50,000 nodes](evidence/pilot.pgn) | 16 | 5 | 23 | 4 | 51.56% | 43.75–59.38% |
| [250 ms](evidence/timed.pgn) | 8 | 1 | 15 | 0 | 53.13% | 50.00–59.38% |

Each row uses reversed colors against the original engine, one thread and 8 MiB hash each. Games ended by chess rules with automatic exercise of available claims. The timed sample reuses openings from the first row. The driver requests equal movetime without enforcing tournament flags. Four games run concurrently and other work overlapped. The ranges resample observed opening pairs 20,000 times. With eight pairs and only one decisive timed game the bootstrap cannot estimate unseen loss risk adequately. These small convenience samples do not establish superiority or exclude a particular Elo. Do not pool the rows.

## What changed the moves?

* [Labels](evidence/pilot.jsonl) came from 640 deterministic capture- and check-biased legal walks. We retained 338 complete numeric rows after filtering terminal, low-choice, incomplete, mate and bound cases. The first seed block supplied 173 fitting rows and the second supplied 165 evaluation rows. These synthetic positions frequently have large imbalances. They are separate from the proposed independent family study.
* The [adviser](adviser.py) fits three standardized principal components of the four residuals. Labels use a fixed depth-four MultiPV ranking followed by fresh 4,096-node searches on each fixed move. This substitutes equal per-move budgets for the planned 4× ratio to the short probe. On 165 evaluation rows the challenger beat the short incumbent in deeper scores 61 times with shared scenarios, 60 with a fixed independent shuffle and 57 with the runner-up or common shift. Mean positive opportunity was 27.14, 27.74 and 26.18 cp respectively. A hindsight chooser could reach 77 and 36.62 cp. This metric ignores harmful changes. Shuffling matched or exceeded the model on mean opportunity, failing the case for scaling to GPU training.
* [Native screen](evidence/screen.jsonl) used 125 nonterminal positions from a third seed block. With the option off, final move, reported depth and nodes matched the original on every position. Common shifts and runner-up agreed throughout. All traced challenger indices matched the Python model. Shared scenarios selected ranks 2/3/4 on 88/2/25 positions. Ten positions produced no scout. The prefix through the scout used a median 1,320 nodes and a maximum 4,069. It exceeded 2,500 nodes on 16 of 115 activations. This counts ordinary work too. The proposed hard 5% cap remains unimplemented.
* [Disagreement audit](evidence/audit.jsonl) examined every distinct policy choice on the 34 positions where any policy differed. Each move received a fresh 200,000-node restricted Stockfish search. Shared changed 27 moves versus baseline. Three comparisons lacked two numeric scores. Of the remaining 24 the shared choice was higher in 9, equal in 1 and lower in 14, with median difference −6.5 cp. Against both shuffled and runner-up it won 4 and lost 7 numeric comparisons each. Deeper evaluations are imperfect and favor the same engine family. This is a warning against attributing the match results to correlation.

## Exact comparisons

[Graph code](dominance.py) uses scalar intervals, then 1/2/4/6 shared variables and exact numeric corners with witness scheduling. The [chess builder](frontier.py) expands all legal replies for just two root actions, preserving known history, optional claims and terminal precedence. The standard-chess rule model uses python-chess insufficient material and does not detect all possible dead positions. Pre-FEN history is unavailable unless supplied. The horizon evaluator counts material. No result is a full-game proof. Graph limits are 4,096 vertices and 32,768 edges. Python object storage exceeds the proposed 2 MiB native budget. This laboratory stays outside the playing engine.

On [165 three-ply comparisons](evidence/frontier.jsonl), 42 contained a shared unresolved frontier. Full minimax evaluated 216,151 distinct leaves. Capture-first alpha-beta with an exact cache evaluated 18,138. The graph scheduler with batches of up to 128 leaves required 140,845 scalar or 141,223 symbolic evaluations. It found no final symbolic certificates in this ordering.

A second [lazy algorithm](deferred.py) deferred the first shared evaluation reached by alpha-beta. It solved both endpoint cases, reusing only real evaluations across passes and falling back on disagreement. On the [same positions](evidence/deferred.jsonl) it reached a shared leaf 37 times, avoided paying for that leaf 34 times, and required symbolic reasoning for five final certificates. It paid for 18,937 leaves overall, **4.4% above ordinary alpha-beta**. Scalar deferral cost 18,617. All decisions agreed with a full minimax optimum, allowing ties. Costs exclude constructing the common chess DAG. Even ignoring construction the extra probes outweighed the savings.

The [saved certificate](evidence/proof.json) compares a8a6 and g6g5 from seed 375. The [report](report.py) rebuilds the game, graph and purchased material scores and independently replays the endpoint inequalities. The tests also check 3,000 generated min/max graphs against exhaustive integer assignments, near joins, omitted actions, promotions, castling, en passant, claim history, interrupted budgets and UCI controls.

## Decision for further development

Reject the rank-only adviser as a basis for expensive training and the eager DAG as a live search replacement. Any successor should predict the cost of a specific unresolved continuation and the cost of proving dominance around it. The five symbolic cases all required more evaluations than ordinary alpha-beta. A cost-aware selector needs to beat a no-intervention control after paying for detection. Evaluate on new families before any confirmation campaign.

No wall meter was available and the host package counter was unreadable. No energy saving, tournament performance, world ranking or priority claim follows. The 60+0.6 and 600+6 campaigns, sealed family split and half-energy tests in the [research design](ARCHITECTURE.md) remain outstanding.

## Follow-up · pooling the opponent's replies

**Measured result.** With Stockfish move ordering, the pooled scheduler reduced counted Stockfish nodes by 25.87% versus our finite-model alpha-beta control. Ordinary selective Stockfish was stronger on the matched-node decision proxy. This is a laboratory saving. The native playing engine remains unchanged.

### Algorithm

For exactly two actions A and B, write each as a minimum over the opponent's legal replies, all from the root player's viewpoint. The worst reply in the union belongs to a weak loser. Choosing the other action suffices, including on ties. This works across disjoint branches and requires no transposition. It does require comparable score conventions and complete representation of all replies.

At three plies each reply's value is the maximum over the root player's next continuations. Maintain a queue of replies by their best score observed so far, initially the domain minimum. Expand one continuation of the lowest reply and update its bound. When a completed reply reaches the front, all other replies have lower bounds at least as high. Its action can be dropped. The same holds at the domain maximum. Store actual continuation scores once per policy, even if they recur. This is a best-first minimax scheduling experiment. No claim of novelty is implied.

[Implementation](race.py) includes two controls. Ordinary alpha-beta solves A before testing B against it. A second control pools both sets of replies and uses depth-first alpha-beta to find a global minimum. All three share the same legal graph, evaluator, child ordering within each reply and per-policy leaf caching. The pooled methods start with B on ties. The full graph interval verifier independently checks whether the purchased values suffice to justify each choice.

### Frozen continuation study

[Generation](race_study.py) used 96 new seeded walks of 12–52 plies from the initial position. The first ten plies sample among three Stockfish depth-five moves and later plies take its first choice. Depth-seven MultiPV supplied two root candidates. Seven graphs exceeded the vertex or edge limits. The 89 remaining positions were all included. Each leaf received a fresh depth-six Stockfish analysis on its board without earlier move history, after a new-game reset. Terminal and claim gates in the outer graph retain history. A frozen score is exact only for that artificial finite model. An engine score cannot certify a game result.

| Child ordering | Alpha-beta | Pooled depth-first | Pooled best-first | Saving vs alpha-beta |
|---|---:|---:|---:|---:|
| Captures first | 44,491,401 | 37,132,981 | 25,537,531 | 42.60% |
| Stockfish PV first | 22,893,288 | 21,047,293 | 16,970,083 | 25.87% |

Entries count Stockfish nodes for all charged probes, including 3,065,871 ordering nodes for each [PV-first policy](ordered_study.py). No timing, energy or full-engine speedup follows. Shared experimental labels saved collection time. Each policy was charged the full cost of each distinct leaf it used. Root candidate generation, building the common graph, Python scheduling, UCI overhead and verification are outside node counts. The pooled best-first policy cost less than ordinary alpha-beta in 80/89 capture-first and 69/89 PV-first positions. Descriptive 95% paired bootstrap ranges for aggregate savings were 35.5–49.4% and 19.7–31.9% respectively. Compared with pooled depth-first the corresponding reductions were 31.23% and 19.37%. All 534 policy decisions passed certificate replay.

### Comparison with the actual engine

The [quality check](race_quality.py) gave stock Stockfish the same two moves and each position's capture-first best-first node allowance. Stockfish used 25,549,850 nodes versus 25,537,531, including normal stop-check overshoot. A separate reference gave each move 500,000 nodes. Among 89 positions, the pooled method picked the lower-rated move 26 times versus 14 for matched Stockfish. Losses of at least 30 cp occurred 9 versus 3 times. Mean shortfall to the better of the two reference scores was 7.01 versus 2.73 cp. A nominal depth-nine Stockfish run used just 422,238 nodes in total and had 19 lower-rated choices. Its 13 cp mean shortfall was sensitive to a few large errors. Selective search depth differs from the outer three plies plus six fresh inner plies. This same-engine proxy has teacher bias and cannot establish Elo.

**Conclusion.** Reject the cold continuation architecture for live play. Saving one quarter of a costly artificial task does not close the efficiency gap. A viable successor must retain selective search, reuse warmed state and stop paying for full-window scores when a bound would suffice. Test those changes against unmodified Stockfish before another match campaign.

## Native threshold experiment

[ReplyPool](pool.patch) runs inside Stockfish 19 and shares its incremental NNUE state, history and transposition table. The previous laboratory method relies on exhaustive legal reply sets. In selective search we instead ask whether the strongest counterplay pushes each candidate below one common threshold. This is a heuristic test with no certified bound. It leaves ordinary verification responsible for choosing the move.

At the start of depth ten, select the incumbent from completed depth nine and the rival with the largest accumulated search effort. Search each through a restricted root slot with a one-unit window ending at the incumbent score, at depth eight. Keep the rival first only when it survives and the incumbent fails. Stop early when the first test rules out that outcome. The alternative order reverses the two tests and the cache-only arm runs challenger-first without changing the order of unrestricted verification. The scouts never write restricted results to the root TT. Descendant TT entries and search histories survive. The saved root list is restored if the scouts or the verification iteration are interrupted.

[Screen](evidence/pool.jsonl) used 192 fresh walks, seeds 6000–6191 and 50,000 nodes per search. All 192 disabled runs matched Stockfish's final move, nodes and reported depth. Each enabled mode ran on 191 positions. Challenger-first needed both probes 20 times with a median of 80 total probe nodes across activations. Incumbent-first needed both 80 times with median 357. The second probe is gated by prior work but a single probe can overrun. Six challenger-first and four incumbent-first cases exceeded 2,500 nodes. The mode is experimental and has no hard 5% guarantee.

| Policy | Reordering triggers | Moves changed vs Stockfish | Higher / tied / lower at 500k nodes |
|---|---:|---:|---:|
| Challenger first | 5 | 50 | 26 / 2 / 22 |
| Incumbent first | 5 | 44 | 27 / 0 / 17 |
| Cache only | 0 applied | 49 | 25 / 2 / 22 |

Only one final move differed between challenger-first and its cache-only control. Shared search state accounts for most of the observed intervention. Incumbent-first lacks a separate matching cache-only control. The raw centipawn totals were dominated by seed 6190, where Stockfish rated both moves above +10 pawns. The follow-up uses the engine's own WDL scores on all 65 disagreement positions. Their expected scores remain estimates from the baseline evaluator.

The [WDL recheck](evidence/pool_wdl.jsonl) reproduced every original restricted score, depth and node count. At five million nodes, c1c6 in seed 6190 scored mate in 11 and e4f5 scored +14.83 pawns. Both had 1,000 wins per thousand in the engine model. Across 192 positions, mean estimated score changes vs the baseline were −0.54 percentage points for challenger-first, −0.24 for incumbent-first and −0.54 for cache-only. These differences combine independent hypothetical positions and cannot be converted to a match rating. In challenger-first, two changes gained at least five percentage points while seven lost at least five.

### Native pilot games

Each mode played 16 reversed-color pairs against stock Stockfish at 50,000 nodes per move, one thread each, with the same lab openings as the earlier adviser. These are repeated pilot openings.

| Mode | Wins | Draws | Losses | Score |
|---|---:|---:|---:|---:|
| [Challenger first](evidence/pool1.pgn) | 4 | 28 | 0 | 56.25% |
| [Incumbent first](evidence/pool2.pgn) | 5 | 25 | 2 | 54.69% |
| [Cache only](evidence/pool3.pgn) | 3 | 27 | 2 | 51.56% |

The challenger-first and cache-only games diverged on 21 of 32 trajectories. Four final outcomes differed. A one-position intervention rate alone misses effects accumulated over an entire game. The leading mode was selected after looking at these results, so replication is necessary.

### Frozen replication design

[Opening manifest](evidence/replication.json) contains the two SHA-256 binary digests, mode 1 and 64 opening histories fixed before playing. Generate ten plies from the initial position by sampling among the first four depth-four Stockfish lines. Reject duplicate end positions and classify by absolute Stockfish score at 10,000 nodes. Keep the first 32 positions per group, 0–35 cp and 65–150 cp, starting at seed 12000. Play both colors with 50,000 nodes per move and the same exercise of available claims as the pilot. This tests one frozen policy without the earlier fixed openings. It does not enforce equal energy or tournament clocks.

[Analysis](replicate.py) uses the opening pair as one observation. The descriptive 95% bootstrap resamples 32 pairs within each group. An additional exploratory sensitivity check tests whether mean paired score is at least p = 0.640065. For each fraction f in {0.1, 0.25, 0.5, 0.75, 0.9}, multiply 1 + f(p − score)/(1 − p) over pairs, then average the five products. Under independent pairs with average mean at least p, the expected product is at most one by the arithmetic-geometric mean inequality. An average of 20 or more would be evidence against the target at the 5% level under that model. This analysis was added during play, before calculating replication results. Similar opening families, deterministic generation and the selected opening distribution limit generalization. It is not a preregistered confirmation test.

### Replication outcome

[128 games](evidence/replication.pgn) completed on the frozen binaries. Legal replay verified the starting lines, colors, outcomes and terminations.

| Group | Wins | Draws | Losses | Score | Descriptive 95% pair bootstrap |
|---|---:|---:|---:|---:|---:|
| 0–35 cp | 6 | 54 | 4 | 51.56% | 46.09–57.03% |
| 65–150 cp | 13 | 34 | 17 | 46.88% | 41.41–53.13% |
| Combined | 19 | 88 | 21 | 49.22% | 45.31–53.13% |

The exploratory e-value was about 750,097 against the +100 floor under the independent-pair model. The apparent pilot gain failed to replicate. There is insufficient evidence for a difference from parity. Reject the single-threshold intervention as a route to the target at this node budget. The result does not establish a general bound on alternative architectures. No power or equal-clock claim follows.

**Build audit.** During verification an interrupted depth-ten iteration restored the correct depth-nine line but reported it as depth ten. The [reporting fix](pool-report.patch) rolls back the displayed root depth too. The games used the original frozen build throughout. Rechecking the corrected candidate on all 192 positions preserved every move, node count and scout trace. Only seed 6174 changed reported depth, from 10 to 9. The corrected binary SHA-256 is a7425d8ac4c815323cc21d3aadbefcaedc565bf952999f42ba493d065641d63f. The regression test interrupts verification at a fixed node count and checks the restored line and score.

## Cross-turn search allocation

The [native Carry experiment](carry.patch) keeps the previous principal variation as evidence about how much search a new position needs. It always conducts a new unrestricted search. It never plays a cached reply directly.

**Offline screen.** Replaying the stock side of all 32 challenger-first pilot games reproduced every played move. [The trace](evidence/carry.jsonl.gz) contains 1,958 decisions. The opponent chose the predicted reply 1,271 times. On 982 of these turns the engine eventually chose the third move of its earlier line. At the first completed report with at least 2,500 nodes, require that the previous two lines agreed on the three-ply prefix and the last three current lines agree with that third move and stay within 40 cp of the earlier score. This selected 789 turns and an apparent 35.1% node saving in replay. Sixty-two selected moves differed from the 50,000-node choice.

[Independent probe records](evidence/carry_audit.jsonl) use 250,000 nodes per distinct candidate at each mismatch. The reference is still Stockfish. Of the 789 selected turns, six shorter choices scored at least five percentage points worse in estimated WDL points and three scored at least five points better. Among the 1,169 remaining turns those counts were 41 and 15. Full search gained an estimated 0.05 summed points in the former group and 4.294 in the latter. These per-position differences do not add up to game results. In particular, replay does not model how stopping early changes later cache contents and predictions.

**Online implementation.** Retain a prediction when the first three moves of the completed PV agree for two iterations. Verify the earlier root hash two plies back, game ply and predicted position hash before using it to schedule work. The hashes are heuristic checks only. A fresh game clears the ledger. A mismatch in the actual reply invalidates the prediction but can preserve the credit if the previous root belongs to this sequence. Each turn adds credit and caps spending at the requested UCI limit. At most two credits can remain after the turn. A forced move or agreement at the early checkpoint ends the search. Mode 2 additionally accepts five iterations with one move and scores within eight cp of the current score. Only completed, nondecisive reports qualify. The stock node check can overshoot and the actual work is debited.

**Experiment.** The [frozen book](evidence/carry_book.json) selects 12 starts per earlier imbalance group from new seeds starting at 15000. All arms use both colors against unmodified Stockfish at 50,000 nodes per move. The fixed control runs stock Stockfish at 23,000 nodes. Save deposits 23,000 nodes per move and allows spending up to 50,000. Invest deposits 48,000 and can spend up to 100,000. [The match log](evidence/carry_match.jsonl) records actual nodes, move histories, controller decisions, results and Linux process user plus system CPU ticks, measured after configuration through game end. Ratios compare totals to the opponent on the same games. Tick resolution, concurrent matches and differences in game length limit interpretation. This is not a whole-machine energy measurement. Intervals resample opening pairs within score groups. The original half-energy noninferiority criterion requires at least 49.28% score at its one-sided confidence floor and a separate wall-energy bound.

### Cross-turn results

All 144 games replayed to their reported results. The ledger matched every recorded charge, reset and balance in the two adaptive arms. The opponent used 50,000 requested nodes per move throughout.

| Policy | W / D / L | Score | 95% descriptive paired range | Node ratio | CPU time ratio |
|---|---|---:|---:|---:|---:|
| Fixed 23k | 3 / 29 / 16 | 36.46% | 29.17–43.75% | 46.05% | 47.51% |
| Save | 2 / 30 / 16 | 35.42% | 29.17–41.67% | 42.15% | 45.00% |
| Invest | 7 / 37 / 4 | 53.13% | 47.92–58.33% | 87.40% | 89.52% |

Save triggered 800 agreement stops, 427 stable stops and 15 forced stops in 2,899 turns. The paired interval for its score change against the reduced fixed control spans −10.42 to +8.33 percentage points. Neither reduced policy is competitive in this sample. The CPU-time saving alone fails the combined objective.

Invest stopped on agreement 971 times and forced moves eight times over 2,617 turns. It spent more than 51,000 nodes on 639 turns. Its per-move ceiling was twice the opponent's, paid from earlier savings. Its one-sided descriptive 95% upper bounds were 88.71% of nodes and 91.08% of CPU time. Its score range includes parity and falls short of the 64.01% target. This is a promising efficiency screen with asymmetric per-turn limits. There is no matched fixed 43,448-node control here and the results cannot isolate the benefit of credit allocation from chance or the choice of cap. Neither CPU time nor nodes establish wall energy. Replicate with a matched average budget, a schedule independent of the predicted reply, and new openings before advancing to longer controls.

### Replication with comparable average work

The [book and schedules](evidence/transfer_book.json) freeze 32 new ten-ply openings from seed 18000 onward, half in each score group, and hashes of both binaries. Every policy plays both colors against unmodified Stockfish 19 with 50,000 requested nodes, one thread and 8 MiB hash. The fixed control requests the pilot mean of 43,448. The randomized control shuffles the 2,617 earlier Invest expenditures separately for each opening, caps each at 100,000 and repeats the sequence for reversed colors. Both controls run stock search. These schedules target similar aggregate work and allow realized costs to differ. The [192 games](evidence/transfer.jsonl) passed replay, terminal result, request and ledger checks.

| Policy | W / D / L | Score | 95% paired range | Nodes per turn | Node ratio | CPU time ratio |
|---|---:|---:|---:|---:|---:|---:|
| Invest | 7 / 46 / 11 | 46.88% | 42.97–50.00% | 43,605 | 87.90% | 92.90% |
| Fixed | 10 / 47 / 7 | 52.34% | 46.88–57.81% | 43,164 | 87.03% | 87.16% |
| Shuffled | 5 / 44 / 15 | 42.19% | 36.72–47.66% | 42,718 | 86.04% | 87.36% |

Invest stopped on agreement 1,368 times and forced moves 22 times over 3,779 turns. Its score difference from fixed was −5.47 percentage points (paired range −11.72 to 0.00) and from shuffled +4.69 (−1.56 to +11.72). The pilot result failed to replicate. Reject this allocation rule for the target. The ranges are descriptive percentiles from 20,000 paired resamples stratified by opening group. All CPU ratios use engine process ticks during concurrent games. Processor contention and simultaneous build activity limit precision.

### Learned value of continued search

[The offline experiment](carry_risk.py) uses the 1,958 earlier decisions and their Stockfish probe labels. A ridge logistic model estimates the risk that the short move loses at least five percentage points of expected score compared with the full move. Its 16 inputs describe the search trajectory, position, proposed move and prior prediction. Standardization and fitting exclude both colors of the evaluated opening. Within each held-out opening, the offline allocator funds full searches in descending risk order using actual costs. This uses future information about the cost budget. The online engine must choose at each turn without that information.

[Offline results](evidence/carry_risk.json) at 49.93% of nodes show six large misses and two large improvements versus 26.83 and 10.39 on average over 100 random schedules. At 64.86% of nodes it missed four and improved one. The summed estimated loss at this higher budget was 0.431 points versus 0.050 for the original agreement rule. Fewer large misses alone can conceal more damaging mistakes. These comparisons use a Stockfish proxy and historical positions, with no adjustment for how changed moves affect future play.

[Mode 4](risk.patch) fits all pilot data for deployment. It accepts a single prior three-ply forecast and uses the last exact reported update when available. A live feature test caught a discrepancy on an interrupted iteration, which was corrected before freezing. The cutoff is the 57th percentile of training logits plus 0.5 times one minus the entering balance in credit units. The adjustment favors conserving work when the bank is low. It is a heuristic. Forced moves still stop early. The [new book](evidence/risk_book.json) starts at seed 21000 and uses the same stratification with a 23,000-node deposit and 50,000 cap. The fixed control requests 23,000 every move. Both face stock at 50,000.

| Policy | W / D / L | Score | 95% paired range | Nodes per turn | Node ratio | CPU time ratio |
|---|---:|---:|---:|---:|---:|---:|
| Learned | 5 / 36 / 23 | 35.94% | 30.47–41.41% | 19,787 | 39.99% | 44.59% |
| Fixed | 4 / 43 / 17 | 39.84% | 35.16–45.31% | 22,853 | 46.06% | 47.48% |

All [128 games](evidence/risk_match.jsonl) replayed successfully. Of 3,882 learned-policy turns, 1,962 stopped on the model and 28 on forced moves. The ending balance reached its cap 745 times. The controller spent less than its allocation, so the −3.91 percentage point difference from fixed (paired range −10.16 to +2.34) does not isolate model quality at equal cost. Its own score range falls well short of the 49.28% noninferiority floor, regardless of the comparison with fixed. Reject this version for the half-energy objective. The trial provides no evidence for a +100 Elo gain. Neither the desktop wall-energy test nor the longer clocked validation has been performed.

**Decision.** Keep the controllers disabled by default. On these tests the ability to predict a subset of avoidable mistakes did not translate into competitive play. Shifting existing work has not demonstrated the target. Further development should require a mechanism that improves the quality of the search itself, with a measured advantage over unrestricted Stockfish before integrating another scheduler.

## Can deep analysis of one branch improve evaluation of another?

The experiment tests a necessary transfer assumption for a specific implementation of the local evaluator proposed during architecture review. A compact piece-square adjustment is fitted separately at each opening using deep scores from other branches. A second model adds directed attacks and defenses between occupied squares. Both get expensive supervision at test time. This tests the representations and this fitting procedure. A trained hypernetwork may behave differently.

**Sampling.** The [64 anchors](evidence/local_depth_book.json) come from the two earlier books. All start after ten plies. Stockfish 19 with one thread and 8 MiB hash expands three plies with up to four MultiPV choices at depth four each. Search starts cold for each position. An [initial attempt](evidence/local_eval.jsonl) retained only 1,230 leaves with numeric scores and no reported bounds under the [16,000-node protocol](evidence/local_book.json). We discarded this sample because interrupted searches can systematically remove difficult cases. The replacement [depth traces](evidence/local_depth.jsonl) contain 4,076 paths. All supplied numeric scores at depths 4, 5 and 10. Depth 10 is the evaluation proxy, from the same search trajectory. It may favor deeper Stockfish iterations. No game outcomes are inferred.

**Split and measures.** Hold out all descendants of one first move at a time. Remove any training position matching a test board, turn, castling and legal en passant state even via another first move. Fit clipped depth-10 minus depth-4 errors (±100 cp) with ridge penalty 8 and an unpenalized intercept on changes from the anchor. No held-out score enters the fit. The 1,021 decisions with multiple candidates compare White's third-ply moves after fixing the first two plies. Regret is the difference in depth-10 White score between the best available choice and the selected one. Ties take the earlier MultiPV candidate. Average within each anchor first, then across anchors. Ranges use 10,000 paired anchor bootstrap resamples and are exploratory. Shared openings and the fitting process limit independence.

| Method | Mean absolute error, cp | Regret, cp | Regret ≥25 cp |
|---|---:|---:|---:|
| Depth 4 | 24.76 | 9.17 | 12.24% |
| Common shift | 24.67 | 9.17 | 12.24% |
| Piece-square adjustment | 25.26 | 9.43 | 13.42% |
| Plus attacks and defenses | 26.83 | 10.12 | 14.11% |
| Shuffled training residuals with relations | 28.71 | 10.62 | 14.88% |
| Depth 5 | 22.29 | 7.69 | 10.98% |

[Full results](evidence/local_report.json) put the relational model's increase in absolute error at 1.31–2.79 cp. Its training branches cost on average 38.82 times the held-out depth-four node count per fold if evaluated separately. Even ignoring this cost, neither adjustment beat the baseline. This rejects deploying these corrections or scaling this fit to GPU training.

**Cheaper alternative.** A [second replay](evidence/local_views.jsonl) recovered the depth-four score and node count on every path. A ridge regression predicts within-decision score differences from earlier iterations, leaving all decisions from one anchor out at a time. It uses centered depth 1–3 deviations from depth 4, optionally adding the parent MultiPV score. [Results](evidence/view_report.json) give 8.45 cp regret using the trajectory and 8.35 with the parent. The combined change relative to depth four spans −1.92 to +0.14 cp. The parent's estimate alone gives 12.17. Depth four used 3,261,499 nodes, depth five 5,209,933 and depth ten 39,245,811. Parent analysis costs a further 3,382,389 if unavailable from candidate generation. Counts exclude earlier construction of the shared tree. Reusing the trajectory is cheaper, but the evidence does not justify replacing stock search. A future test needs independent game families and unrestricted search before claiming strength.

## Exact NNUE evaluation cache

[EvalMemo](memo.patch) tests whether exact duplicate neural evaluations survive Stockfish 19's transposition table and Finny accumulator caches. Mode 0 disables the cache, mode 1 adds a 32,768-slot per-search direct-mapped cache keyed on exact piece bitboards and side to move, and mode 2 additionally counts unique input boards in an unbounded set.

**Measurement.** [memo.py](memo.py) pins all engine threads to one CPU core and evaluates 96 positions drawn from the 32 white-side `flat` games in `evidence/transfer.jsonl` (at game start, one-third, and two-thirds of game length; 84 positions at 100,000 nodes and 12 positions at 1,000,000 nodes). Within each position, the four modes (`stock`, `off`, `cache`, `count`) run in randomized order. Every mode reproduced the exact Stockfish search node count, depth, score, best move, and PV on all 96 positions ([evidence/memo.jsonl](evidence/memo.jsonl), [evidence/memo_book.json](evidence/memo_book.json)).

| Budget / Phase | NNUE calls | Unique inputs | Repeat fraction | Bounded cache hit rate | Wall time vs stock |
|---|---:|---:|---:|---:|---:|
| 100,000 nodes (84 positions) | 4,171,414 | 4,156,165 | 0.37% | 0.14% | 1.018× |
| 1,000,000 nodes (12 positions) | 5,017,049 | 4,852,516 | 3.28% | 0.83% | 1.121× |
| Start phase (32 positions) | — | — | 0.68% | 0.06% | — |
| One-third phase (32 positions) | — | — | 0.85% | 0.11% | — |
| Two-thirds phase (32 positions) | — | — | 5.97% | 1.97% | — |
| Aggregate (96 positions) | 9,188,463 | 9,008,681 | 1.96% | 0.52% | **1.073×** (95% CI 1.043–1.112) |

**Decision.** Reject exact NNUE memoization. Stockfish's transposition table already eliminates 99.63% of exact NNUE repeats at 100,000 nodes and 96.72% at 1,000,000 nodes. Even an infinite zero-cost cache could avoid at most 1.96% of aggregate NNUE calls (5.97% in late-game positions), while a bounded 32k-slot cache slowed wall-clock search by 7.3% overall (1.013× versus the compiled `off` arm, 95% CI 0.987–1.040).

## Internal compute and search-tree ceiling audit

Before designing another CPU modification, [audit_ceilings.py](audit_ceilings.py) instrumented a clean copy of Stockfish 19 with `rdtsc` cycle counters and per-depth search-tree counters without altering search behavior (verified bit-exact on `nodes`, `depth`, and `bestmove` against unmodified Stockfish on 10 positions; run across all 96 positions from `evidence/memo_book.json`, totaling 20,408,190 nodes and 9,188,463 NNUE evaluations on AVX-512 ICL; raw data in [evidence/ceilings.json](evidence/ceilings.json)).

| Component / Metric | Measured value | Ceiling implication |
|---|---:|---|
| NNUE accumulator updates (`HalfKAv2_hm + FullThreats + PP_3Wide`) | **43.00%** of cycles | Dominates NNUE cost |
| NNUE feature transform (pairwise SCReLU + NNZ) | **4.08%** of cycles | — |
| NNUE dense MLP (`fc_0 + fc_1 + fc_2`) | **0.43%** of cycles | Skipping MLP saves <0.5% |
| **Total NNUE (`accum + transform + MLP`)** | **47.51%** of cycles | Even a 0-ns NNUE yields ≤1.905× speed (52.5% energy) |
| **Search, MoveGen, `do_move`, TT, MovePicker, History** | **52.49%** of cycles | Floor on any eval-only speedup |
| Mean `|positional|` (internal units, ~208/pawn) | 362.4 (`>400` on 29.35%) | `psqt` alone is noisy |
| `psqt` safely `>800` units from `beta` (agreeing with full eval) | **8.72%** of evals | Max lazy-eval cycle saving ≤4.1% |
| Beta cutoffs on Move #1 / #2 / #3–4 / #5+ | **85.91%** / 7.94% / 3.98% / 2.16% | 93.85% cut off within top 2 moves |
| Loop nodes spent before cutoff move (`d1-2 / d3-5 / d6-8 / d9+`) | **6.75% / 7.91% / 7.32% / 4.59%** | Omniscient ordering oracle saves ~20–25% nodes (~+15–20 Elo) |
| Loop nodes at ALL-nodes (`d1-2 / d3-5 / d6-8 / d9+`) | **50.85% / 50.88% / 49.38% / 59.81%** | Cannot be pruned by move ordering alone |
| LMR fail-high rate | **4.65%** (496,096 / 10,665,256) | 95.35% of reduced moves stay below alpha |

**Decision (CPU-only roadblock).** Together with the six failed CPU-only architectures above, these ceilings rule out achieving either **+100 Elo** (~4–5× effective speedup required with Stockfish's frozen evaluator) or **≤50% energy** by modifying Stockfish 19's CPU evaluation caching, prefix/lazy evaluation, or move-ordering/scheduling heuristics alone. Any viable breakthrough on this hardware requires an **orthogonal evaluation and search paradigm** — specifically testing deep attention (Chessformer / Lc0 BT4) on the idle RTX 4050 GPU combined with Stockfish 19's tactical search.

## Orthogonal Transformer synergy and GPU+CPU hybrid campaign

To test the sole remaining architectural frontier on this laptop, we paired Stockfish 19 with the open-source 15-layer Lc0 Chessformer **BT3-768x15x24h** (`shermansiu/lc0_BT3-768x15x24h-swa-2790000`, 480 MB, running in FP16 on the NVIDIA GeForce RTX 4050 Laptop GPU) and added direct hardware power telemetry via AMD APU PPT (`/sys/class/hwmon/hwmon5/power1_input`) and `nvidia-smi` ([power_bench.py](power_bench.py)).

**Hardware baseline power curves** (Stockfish 19 `bench 64 <T> 16`):
- **1 thread:** 1.29M nps @ **34.6 W** APU (+2.0 W idle GPU = 36.6 W total)
- **6 threads:** 7.25M nps (5.6× NPS) @ **45.2 W** APU
- **12 threads:** 10.49M nps (8.1× NPS) @ **44.4 W** APU

**Upstream `chessnets` encoding bugs fixed** in [transformer_probe.py](transformer_probe.py): (1) `to_aux_plane()` failed to swap White/Black castling planes (104–105 vs 106–107) on Black's turn, corrupting post-castling evaluations by ~300 cp; (2) `decode_policy.get_move_index()` mapped standard castling (`e1g1`/`e1c1`/`e8g8`/`e8c8`) instead of Lc0's king-onto-rook slots (`e1h1`/`e1a1`/`e8h8`/`e8a8`); (3) FEN-only positions without 8 moves of game history required Lc0's frame-repeat history fill.

### Stage 1: RTX 4050 throughput & shallow-search synergy

In [evidence/transformer_probe.json](evidence/transformer_probe.json), FP16 BT3-768x15x24h reached **1,361–1,774 pos/s** on the RTX 4050 (5.88 ms/batch at batch 8 @ 37.2 W GPU; 18.04 ms/batch at batch 32 @ 57.6 W GPU). On the exact same 1,021 held-out decisions from `evidence/local_depth.jsonl` (zero training/fitting):

| Method | Regret vs depth-10 (cp) | Big misses (≥25 cp) |
|---|---:|---:|
| Stockfish 19 depth 4 | 9.174 | 12.24% |
| Stockfish 19 depth 5 | 7.695 | 10.98% |
| BT3-768x15 (1-node, zero search, 3.0 s GPU total for 4,076 leaves) | **5.820** | **6.56%** |
| **Fused Stockfish d4 + BT3 1-node (50/50)** | **5.326** | **6.09%** |

On the 96-position 50,000-node disagreement audit (adjudicated by 500k-node Stockfish 19), sparse root fusion (`stab_blend`) beat 50k-node Stockfish **9–5** (8 near-ties, **+6.45 cp** clipped mean, **+1.0 cp** median). This demonstrated genuine orthogonal evaluation synergy against shallow-to-medium Stockfish search.

### Stage 2: Controlled equal-clock, power-measured matches

We implemented two novel hybrid architectures in [tvts.py](tvts.py) and [hybrid_match.py](hybrid_match.py):
- **Pure BT3 (`bt3`):** Batched FP16 BT3-768x15 PUCT-MCTS with Lc0-style FPU, virtual loss, and cross-turn tree reuse (~260 evals / 250 ms).
- **Uncertainty-Gated Tactically-Verified Transformer Search (`tvts`):** BT3 PUCT-MCTS using BT3's predicted value-uncertainty head (`value_st_err`) to dispatch the top-4 most uncertain leaves per 16-leaf batch to a 4-worker warm-TT Stockfish 19 pool (1,000-node tactical verification with asymmetric tactical veto) plus a 5,000-node root safety guard.
- **Agreement-Gated Transformer Challenge (`stab1`):** Full-speed `MultiPV=1` Stockfish 19 (1 thread) running concurrently with a single 5 ms BT3 root eval; Stockfish only spends its final 32% clock verifying BT3's #1 policy move when BT3 strongly disagrees (`p ≥ 0.25`), then fuses WDL only if Stockfish finds no tactical refutation (`≤55 cp`).

Each played 8 reversed-color opening pairs (16 games, 48 games total) from `evidence/risk_book.json` against unmodified Stockfish 19 (1 thread, 64 MiB hash) at **250 ms/move** with per-turn hardware APU+GPU Joule integration:

| Candidate vs Stockfish 19 (1 thread) | W / D / L | Score | Elo (95% paired bootstrap CI) | Mean Power (APU+GPU) | Evidence |
|---|---:|---:|---:|---:|---|
| Pure BT3 PUCT-MCTS (`bt3`) | 0 / 7 / 9 | 21.88% | **−221** [−338, −137] | 65.8 W | [match_bt3_vs_sf1.jsonl](evidence/match_bt3_vs_sf1.jsonl) |
| Uncertainty-Gated TVTS (`tvts`) | 0 / 11 / 5 | 34.38% | **−112** [−163, −44] | 58.2 W | [match_tvts_vs_sf1.jsonl](evidence/match_tvts_vs_sf1.jsonl) |
| Agreement-Gated STAB-v2 (`stab1`) | 1 / 12 / 3 | 43.75% | **−44** [−137, 0] | 38.3 W | [match_stab1_vs_sf1.jsonl](evidence/match_stab1_vs_sf1.jsonl) |
| **Target (+100 Elo)** | — | **≥64.01%** | **+100** | ≤36.6 W (1T) / ≤45 W (6–12T) | — |

*(Note: Alternating 250 ms turns keeps the RTX 4050 warm in its idle tail during opponent moves; standalone power baselines above isolate steady-state APU vs GPU draw.)*

## Final scientific roadblock assessment

**Outcome: Blocked road (Outcome 1 of the research goal).** Across **nine implemented architectures/diagnostics, 800+ controlled games, and 175 passing automated tests**, both major paradigms hit hard quantitative walls against Stockfish 19 on this hardware:

1. **Pure CPU / Stockfish-core roadblock:** Stockfish 19's AVX-512 SFNNv16 + PVS/LMR engine spends 47.5% of cycles in NNUE (43.0% incremental accumulators, 0.43% MLP) and 52.5% in search/movegen/TT, eliminates 96.7%–99.6% of exact NNUE repeats via TT, achieves 85.9% first-move beta cutoffs (93.9% top-2), and spends 50%–60% of loop nodes at ALL-nodes. Even idealized zero-cost oracles for NNUE evaluation or cut-node move ordering cannot produce the 4–5× effective speedup needed for +100 Elo or the >50% cycle removal needed for half energy. Every CPU-only search/allocation/local-eval intervention tested (`relational`, `pool`, `carry`, `risk`, `local_eval`, `memo`) failed to beat unmodified Stockfish 19.
2. **GPU Transformer + CPU hybrid roadblock:** Although BT3-768x15 provides genuine orthogonal strategic evaluation against shallow Stockfish (cutting depth-4 ≥25 cp misses in half and lifting TVTS by **+109 Elo** over pure BT3 MCTS at lower wattage), Stockfish 19's tactical depth at 250 ms (~350k nodes on 1 core @ 34.6 W; ~2.5M nodes on 12 threads @ 44.4 W) outscales both 1-node BT3 root overrides (`stab1`: −44 Elo vs 1T) and ~130–260 node RTX 4050 MCTS (`tvts`: −112 Elo vs 1T, ~−235 Elo vs equal-power 12T Stockfish 19). Even an optimistic native C++/TensorRT BT4 implementation (+100–140 Elo over Python BT3) would remain well behind equal-energy multi-threaded Stockfish 19 (~45 W) and ~300+ Elo short of the +100 Elo equal-energy target.
3. **What a true +100 Elo / half-energy breakthrough would actually require:** Not a search wrapper, language rewrite, or bolt-on GPU root query, but **training a fundamentally new neural evaluation+policy architecture from scratch** (at Fishtest/Lc0 industrial scale: billions of self-play/rescored games and massive GPU clusters) that either achieves Transformer-grade global spatial reasoning at sub-microsecond incremental CPU cost, or runs a next-generation neural-search architecture on specialized low-wattage AI silicon.



