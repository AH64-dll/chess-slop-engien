# Can one calculation answer many chess branches?

**Historical first proposal.** The [reviewed comparison architecture](ARCHITECTURE.md) supersedes the +50 target and its confirmation criteria. The original controls and energy protocol remain useful.

Theory and proposed experiments • 16 December 2026 • Standard chess, ordinary laptop

**Decision.** Use Stockfish 19 as the reproducible opponent. Investigate whether groups of different positions can share the work of discovering and checking a refutation. Fund a measurement of the opportunity first. There is no defensible success percentage, demonstration of priority or measured gain yet.

## What counts as a breakthrough?

I propose two simultaneous targets for the same frozen engine on the same laptop.

* Gain at least **50 Elo** at equal clocks with no increase in measured energy per game.
* Retain strength within **5 Elo** at **half the energy** under the same maximum clock. Report separately whether the engine also wins outright at half energy.

These are ambitious decision thresholds chosen for this project. For scale, +50 Elo corresponds to about 57.15% of game points including draws under the logistic Elo convention. A win over one release would still require independent replication against contemporary engines before claiming world leadership.

## Why Stockfish?

[CCRL Blitz on December 12](https://computerchess.org.uk/404/index.html) ranked Stockfish 19 first on eight CPUs at 3805 ±21 over 629 games. The [December 14 longer list](https://computerchess.org.uk/4040/rating_list_all.html) showed four-CPU Stockfish 19 at 3649 ±15 and Stockfish 18 at 3649 ±12. These are separate populations. The [TCEC Season 29 final](https://ramachess.com/tournaments/tcec-s29-superfinal/) ended 59–41 for Stockfish over Reckless, evidence about the family before version 19 shipped. Lists change and none measures this laptop's energy efficiency.

Pin the [GPL engine at sf_19](https://github.com/official-stockfish/Stockfish/tree/edb0d9db6731067ec50ce619ff372b463bc4dd5d) and its distributed network. [The release report](https://stockfishchess.org/blog/2026/stockfish-19/) describes up to 44 Elo over 18 in its own tests. Recheck the development head at experimental freeze. Include [Leela Chess Zero](https://lczero.org/dev/overview/) with a network that fits the GPU as a contrasting open-source challenger. Run its own time and energy curves.

Local hardware inspected here includes a Ryzen 5 8645HS, 12 logical CPUs, 22 GiB visible RAM and RTX 4050 Laptop GPU with 6 GiB. No power meter reading or engine benchmark has been taken.

## The main idea

Consider this constructed position with White to move. Black has a king on a8 and rook on e8. White has a king on g1, knight on b1 and pawns on f2, g2 and h2.

    k3r3/8/8/8/8/8/5PPP/1N4K1 w - - 0 1

After either **1.Na3** or **1.Nc3**, Black has **1...Re1#**. Yet after **1.Nd2 Re1+**, White has **2.Nf1**, blocking the check. After **1.h3 Re1+**, White has **2.Kh2**. The same attacking move is legal on all four boards. Only two share the mate. A cache keyed just by the king and nearby pawns would miss the knight defense. This example illustrates the logic, with no claim of a speedup on four tiny branches.

The larger goal is to learn a **conditional sequence of replies** once, then carry it across sibling branches and actual turns. A move hint is cheap but weak. An exact proof can be decisive but rare. The experiment asks whether enough work lies between these extremes to change how search scales.

### How the proposed engine would work

1. During ordinary search, collect short, expensive refutations that recur across different candidate moves. Store a small graph of proposed replies and responses with origin, depth and cost. Keep it within a fixed memory budget taken from the existing hash allocation. Retain useful graphs after a real move, discard unreachable branches, and clear between games.
2. Group positions that can try the same reply. For up to 64 boards, one bit per board can represent where a piece occupies a particular square. Boolean operations on those masks can test the same condition across boards. This is an extra dimension alongside ordinary chess bitboards, where bits represent squares. Charge for packing, gathering and splitting. Begin with scalar replay as the control.
3. At an attacking turn, one winning legal move suffices for each board. At a defending turn, **every** legal reply on that board must lose. Propagate masks by union for attacker choices and intersection over applicable defenses. Missing defenses, unexamined branches and expired budgets return unknown. Resolve terminals first. Replay on actual states with side, rights, en passant, promotions, draw claims, automatic draws and repetition history. A pattern match alone never proves a score.
4. For ordinary middlegames, learn which opposing reply will defeat the most candidate lines per unit cost. Train first on the engine's own completed searches, with unused candidates treated as unknown. An adviser can reorder legal moves and schedule verification. Only existing search or a checked proof can supply a cutoff. Start without training by ranking replies by observed reuse divided by replay cost.
5. When boards diverge or groups are too small, return them to ordinary search. Never wait to fill a batch. Test learning, batching and cross-turn retention independently. Move ordering can still affect selective pruning and must earn its place in games.

For a bounded forced mate, the mask rule follows by induction from the terminal result. For each board the attacker needs one successful child and the defender must have no escape. Applying the same Boolean recurrence bit by bit preserves each individual result if successor generation and history are correct. This establishes a correctness condition only. It says nothing about speed or the usefulness of transferring strategic ideas.

### What is already known?

Stockfish already [reuses positions](https://github.com/official-stockfish/Stockfish/blob/sf_19/src/tt.cpp), [learns move tendencies](https://github.com/official-stockfish/Stockfish/blob/sf_19/src/history.h) and [adjusts its time](https://github.com/official-stockfish/Stockfish/blob/sf_19/src/search.cpp#L560-L611). [Refutation tables](https://icga.org/icga/games/chess/anatomy.php), [PARADISE](https://www.sciencedirect.com/science/article/pii/0004370280900399), [relevance zones](https://cdn.aaai.org/ojs/21278/21278-13-25291-1-2-20220628.pdf) and [symbolic chess endgame verification](https://gilith.com/papers/chess.pdf) anticipate parts of this. [Graph history interaction](https://webdocs.cs.ualberta.ca/~mmueller/ps/kishimoto-mueller-infsci-ghi.pdf) explains why identical boards can disagree on draws.

The specific research question is whether **online grouping of different boards by a reusable reply graph, with a learned estimate of verification cost**, can beat scalar replay and ordinary Stockfish on unrestricted games. This preliminary review cannot establish that nobody has tried it.

## How large must the opportunity be?

Let f be the share of baseline energy in genuinely replaceable work after existing caches and ordering. Let k be its effective acceleration and h the added fraction of baseline energy for grouping, missed cutoffs, memory and fallback. For equal decision quality and otherwise unchanged work,

    energy ratio = 1 − f + f/k + h
    half energy requires f ≥ (0.50 + h)/(1 − 1/k)

If k = 4 and h = 0.05, at least **73.3%** of baseline energy must be replaceable. Even free execution needs 55% at that overhead. If only 20% qualifies, the fourfold scenario saves just 10% overall. These examples are sensitivity calculations. They are why a mate-only accelerator is a correctness demonstration, insufficient by itself to justify this program.

For a group of m boards, let D be discovery cost per board, V verification cost per additional board and B total grouping overhead. Under equal independent discovery costs, sharing pays when (m − 1)(D − V) > B. In practice compare with actual residual costs after Stockfish's own shortcuts. A spectacular speedup on a late branch counts for nothing if ordinary alpha-beta would never visit it.

**The strongest objection** is that alpha-beta depends on earlier results to avoid later work. Batching can resurrect discarded branches. Repeated cheap threats may already be handled by history, leaving expensive lines too different to share. A second possibility is that stronger ordering buys better decisions with fewer nodes. That changes the tree and needs a separate experiment beyond the fixed-work equation.

## First experiment to authorize later

Before building a new engine, measure an optimistic ceiling on recorded searches.

* Freeze 600 independent game families before looking at outcomes. Use 200 for design, 200 for calibration and 200 sealed for validation. Sample ordinary openings, quiet middlegames, tactical positions and endings from game trajectories. Keep all positions from one game or opening family together. Report a representative mix separately from curated stress tests.
* Trace one thread first. Log sibling replies, response sequences, search bounds, cost, cutoffs, previous hash hits and whether a reply was known when it could have helped. Compare tracing overhead to a clean build. Count disjoint work once. Separate same-position cache hits, one-move reuse and multi-move reuse. Never count descendants twice.
* Compute two ceilings for the specified graph family. Give an offline oracle free knowledge of repeated successful lines, then restrict it to lines already discovered. Credit at most the removable work on actually searched branches. Report cycles as a proxy until energy is measured. Compare against an oracle supplied only the best first reply. A small difference undermines the case for graphs.
* If even the optimistic upper confidence limit on replaceable energy is below 50%, close the fixed-work half-energy claim for this mechanism. If only the future-aware oracle wins, investigate prediction before batching. If enough work survives, compare stock, one-reply hints, scalar graph replay, packed replay and replay with cross-turn retention. Require exact agreement on the bounded proof suite, including evasions and draw histories. Any false proof blocks score use.
* For the strength route, use independent longer searches and exact endgames to estimate changes in expected game points. Include damaging decisions. Disagreement alone is inconclusive. If an adviser with privileged reply ordering fails to improve held-out decisions at matched cost, deprioritize learning that ordering. Confirm any surviving result by games.

## How to test a world-class claim

Freeze compiler, network hashes, power profile, thread counts, total memory, tablebases, adjudication, opening file and seed. Disable pondering. Start with one and six physical cores separately. Compare 12 logical threads independently. Control heat, battery charging, background load and test order. Avoid running contestants concurrently on shared resources.

Use paired openings with reversed colors at 60+0.6 and confirm on untouched families at 600+6 seconds per side. Count time losses. Use an external whole-system meter synchronized to each side's thinking intervals. Record total match energy and idle baseline separately. Validate resolution before enforcing a per-side joule budget. If only component counters are available, limit claims accordingly. Charge GPU wake and idle tails. Report training energy and the number of games required to recover it separately.

Estimate game-point fractions from opening pairs. Use pilot variance of pair fractions to plan a fixed sample before confirmation. For a single one-sided 5% test with 80% power, approximate pairs = (2.487 × pair SD / target score gap)². For example, distinguishing +70 from a +50 threshold at SD 0.20 takes roughly 318 independent pairs. Demonstrating noninferiority within 5 Elo when truly equal takes roughly 4,780. Recalculate with real variance and independent opening clusters. Do not keep checking until a win appears.

For the frozen finalist, bootstrap paired opening families and convert score bounds by 400 log10(p/(1−p)). Require a one-sided 95% lower bound above +50 at equal clocks and above −5 at half budget, plus upper energy-ratio bounds meeting the respective caps. Require all endpoints. Report inconclusive outcomes honestly. Refit nothing on confirmation games. Publish games, logs, build identifiers, meter calibration and failures before seeking independent replication.

## Other bets and implementation choices

[DeepSeek's search study](SEARCH.md) supplies a rival explanation for improvements through extra attention to one challenger. [Gemini's evaluation study](EVALUATION.md) asks whether a cheaper neural prefix can avoid work. Test each independently before combining. Their savings may overlap.

C++ and Rust both compile branching and parallel programs into machine instructions. Binary encoding changes no algorithm. The [Stockfish release](https://stockfishchess.org/blog/2026/stockfish-19/) already selects CPU-specific vector code. Even doubling a kernel responsible for 10% of time yields only 1/0.95 ≈ 1.053× overall speed under unchanged work. Keep the original engine as control. Consider intrinsics, assembly or Rust only for a measured bottleneck under identical search semantics. The proposed board masks exploit classical parallelism without assuming a quantum speedup.
