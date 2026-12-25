"""Measure exact CPU cycle breakdown, NNUE lazy-eval ceiling, and search-tree waste in Stockfish 19."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import chess
import chess.engine
import numpy as np

from experiment import BASE, open_engine

AUDIT_BIN = Path(".work/audit_sf19")
AUDIT_SRC = Path(".work/audit_src")
OUT = Path("evidence/ceilings.json")


def patch_sources(src: Path) -> None:
    # 1. Add lightweight per-search audit struct in misc.h
    misc_h = src / "src" / "misc.h"
    t = misc_h.read_text()
    hook = "struct AuditStats {"
    if hook not in t:
        inject = """
struct AuditStats {
    bool enabled = false;
    u64 cyc_total = 0, cyc_accum = 0, cyc_transform = 0, cyc_propagate = 0;
    u64 eval_main = 0, eval_qsearch = 0;
    u64 pos_abs_sum = 0, pos_gt_200 = 0, pos_gt_400 = 0, pos_gt_600 = 0;
    u64 psqt_safe_300 = 0, psqt_safe_500 = 0, psqt_safe_800 = 0, psqt_safe_1200 = 0;
    u64 calls_qsearch = 0, calls_d1_2 = 0, calls_d3_5 = 0, calls_d6_8 = 0, calls_d9_12 = 0, calls_d13p = 0;
    u64 cutoffs_total = 0, cutoffs_m1 = 0, cutoffs_m2 = 0, cutoffs_m3_4 = 0, cutoffs_m5p = 0;
    u64 depth_loop_nodes[4] = {0, 0, 0, 0};     // d1-2, d3-5, d6-8, d9+
    u64 depth_cut_wasted[4] = {0, 0, 0, 0};     // nodes before cutoff move at cut nodes
    u64 depth_cut_winner[4] = {0, 0, 0, 0};     // nodes in cutoff move itself
    u64 depth_all_nodes[4] = {0, 0, 0, 0};      // nodes in loop at non-cutoff (ALL) nodes
    u64 lmr_calls = 0, lmr_fail_highs = 0, lmr_reduced_nodes = 0, lmr_wasted_nodes = 0, lmr_research_nodes = 0;
    void reset(bool en) { *this = AuditStats{}; enabled = en; }
};
extern thread_local AuditStats g_audit;
inline u64 audit_rdtsc() {
#if defined(__x86_64__)
    unsigned int lo, hi;
    __asm__ __volatile__("rdtsc" : "=a"(lo), "=d"(hi));
    return (u64(hi) << 32) | lo;
#else
    return 0;
#endif
}
"""
        t = t.replace("}  // namespace Stockfish", inject + "\n}  // namespace Stockfish", 1)
        misc_h.write_text(t)

    misc_cpp = src / "src" / "misc.cpp"
    t = misc_cpp.read_text()
    t = t.replace('constexpr std::string_view version = "19";',
                  'constexpr std::string_view version = "19 Audit";')
    if "thread_local AuditStats g_audit;" not in t:
        t = t.replace("namespace Stockfish {", "namespace Stockfish {\nthread_local AuditStats g_audit;\n", 1)
    misc_cpp.write_text(t)

    # 2. Instrument network.cpp and nnue_feature_transformer.h for accum / transform / propagate cycles + psqt/positional
    ft_h = src / "src" / "nnue" / "nnue_feature_transformer.h"
    t = ft_h.read_text()
    old_ft = """        accumulatorStack.evaluate(pos, *this, cache);
        const auto& accumulatorState = accumulatorStack.latest();

        const Color perspectives[2]  = {pos.side_to_move(), ~pos.side_to_move()};
        const auto& psqtAccumulation = accumulatorState.psqtAccumulation;
        const auto  psqt =
          (psqtAccumulation[perspectives[0]][bucket] - psqtAccumulation[perspectives[1]][bucket])
          / 2;

        const auto& accumulation = accumulatorState.accumulation;

        for (IndexType p = 0; p < 2; ++p)
            transform_perspective(accumulation[perspectives[p]], output, p, nnzInfo);

        return psqt;"""
    new_ft = """        u64 _t0 = g_audit.enabled ? audit_rdtsc() : 0;
        accumulatorStack.evaluate(pos, *this, cache);
        u64 _t1 = g_audit.enabled ? audit_rdtsc() : 0;
        if (g_audit.enabled) g_audit.cyc_accum += (_t1 - _t0);

        const auto& accumulatorState = accumulatorStack.latest();

        const Color perspectives[2]  = {pos.side_to_move(), ~pos.side_to_move()};
        const auto& psqtAccumulation = accumulatorState.psqtAccumulation;
        const auto  psqt =
          (psqtAccumulation[perspectives[0]][bucket] - psqtAccumulation[perspectives[1]][bucket])
          / 2;

        const auto& accumulation = accumulatorState.accumulation;

        for (IndexType p = 0; p < 2; ++p)
            transform_perspective(accumulation[perspectives[p]], output, p, nnzInfo);
        if (g_audit.enabled) g_audit.cyc_transform += (audit_rdtsc() - _t1);

        return psqt;"""
    assert old_ft in t, "ft_h pattern mismatch"
    t = t.replace('#include "../types.h"', '#include "../types.h"\n#include "../misc.h"', 1)
    ft_h.write_text(t.replace(old_ft, new_ft, 1))

    net_cpp = src / "src" / "nnue" / "network.cpp"
    t = net_cpp.read_text()
    old_net = """    const auto positional = network[bucket].propagate(transformedFeatures, nnzInfo);
    return {static_cast<Value>(psqt / OutputScale), static_cast<Value>(positional / OutputScale)};"""
    new_net = """    u64 _tp0 = g_audit.enabled ? audit_rdtsc() : 0;
    const auto positional = network[bucket].propagate(transformedFeatures, nnzInfo);
    if (g_audit.enabled) {
        g_audit.cyc_propagate += (audit_rdtsc() - _tp0);
        int ap = std::abs(int(positional / OutputScale));
        g_audit.pos_abs_sum += ap;
        if (ap > 200) g_audit.pos_gt_200++;
        if (ap > 400) g_audit.pos_gt_400++;
        if (ap > 600) g_audit.pos_gt_600++;
    }
    return {static_cast<Value>(psqt / OutputScale), static_cast<Value>(positional / OutputScale)};"""
    assert old_net in t, "net_cpp pattern mismatch"
    net_cpp.write_text(t.replace(old_net, new_net, 1))

    # 3. Instrument evaluate.cpp to check psqt vs full eval against window (via a side channel in g_audit)
    # Actually we can check psqt directly in evaluate.cpp? We don't have beta there, so pass nothing to Eval::evaluate,
    # just store last_psqt / last_eval in thread_local and check in search.cpp!
    misc_h_t = misc_h.read_text()
    misc_h_t = misc_h_t.replace("bool enabled = false;",
                                "bool enabled = false;\n    int last_psqt = 0, last_nnue = 0;")
    misc_h.write_text(misc_h_t)

    eval_cpp = src / "src" / "evaluate.cpp"
    t = eval_cpp.read_text()
    old_ev = "    Value nnue = psqt + positional;"
    new_ev = "    Value nnue = psqt + positional;\n    if (g_audit.enabled) { g_audit.last_psqt = psqt; g_audit.last_nnue = nnue; }"
    assert old_ev in t, "eval_cpp pattern mismatch"
    eval_cpp.write_text(t.replace(old_ev, new_ev, 1))

    # 4. Instrument search.cpp
    search_cpp = src / "src" / "search.cpp"
    t = search_cpp.read_text()

    # 4a. Start/end timing & printing in start_searching
    old_start = "    accumulatorStack.reset();"
    new_start = "    accumulatorStack.reset();\n    g_audit.reset(is_mainthread() && threads.size() == 1);\n    u64 _audit_t0 = g_audit.enabled ? audit_rdtsc() : 0;"
    assert old_start in t
    t = t.replace(old_start, new_start, 1)

    old_best = "    main_manager()->updates.onBestmove(bestmove, ponder);"
    new_best = """    if (g_audit.enabled) {
        g_audit.cyc_total = audit_rdtsc() - _audit_t0;
        sync_cout << "info string audit"
                  << " cyc_total=" << g_audit.cyc_total
                  << " cyc_accum=" << g_audit.cyc_accum
                  << " cyc_transform=" << g_audit.cyc_transform
                  << " cyc_propagate=" << g_audit.cyc_propagate
                  << " eval_main=" << g_audit.eval_main
                  << " eval_qsearch=" << g_audit.eval_qsearch
                  << " pos_abs_sum=" << g_audit.pos_abs_sum
                  << " pos_gt_200=" << g_audit.pos_gt_200
                  << " pos_gt_400=" << g_audit.pos_gt_400
                  << " pos_gt_600=" << g_audit.pos_gt_600
                  << " psqt_safe_300=" << g_audit.psqt_safe_300
                  << " psqt_safe_500=" << g_audit.psqt_safe_500
                  << " psqt_safe_800=" << g_audit.psqt_safe_800
                  << " psqt_safe_1200=" << g_audit.psqt_safe_1200
                  << " calls_qsearch=" << g_audit.calls_qsearch
                  << " calls_d1_2=" << g_audit.calls_d1_2
                  << " calls_d3_5=" << g_audit.calls_d3_5
                  << " calls_d6_8=" << g_audit.calls_d6_8
                  << " calls_d9_12=" << g_audit.calls_d9_12
                  << " calls_d13p=" << g_audit.calls_d13p
                  << " cutoffs_total=" << g_audit.cutoffs_total
                  << " cutoffs_m1=" << g_audit.cutoffs_m1
                  << " cutoffs_m2=" << g_audit.cutoffs_m2
                  << " cutoffs_m3_4=" << g_audit.cutoffs_m3_4
                  << " cutoffs_m5p=" << g_audit.cutoffs_m5p
                  << " dloop0=" << g_audit.depth_loop_nodes[0]
                  << " dloop1=" << g_audit.depth_loop_nodes[1]
                  << " dloop2=" << g_audit.depth_loop_nodes[2]
                  << " dloop3=" << g_audit.depth_loop_nodes[3]
                  << " dcutw0=" << g_audit.depth_cut_wasted[0]
                  << " dcutw1=" << g_audit.depth_cut_wasted[1]
                  << " dcutw2=" << g_audit.depth_cut_wasted[2]
                  << " dcutw3=" << g_audit.depth_cut_wasted[3]
                  << " dcutwin0=" << g_audit.depth_cut_winner[0]
                  << " dcutwin1=" << g_audit.depth_cut_winner[1]
                  << " dcutwin2=" << g_audit.depth_cut_winner[2]
                  << " dcutwin3=" << g_audit.depth_cut_winner[3]
                  << " dall0=" << g_audit.depth_all_nodes[0]
                  << " dall1=" << g_audit.depth_all_nodes[1]
                  << " dall2=" << g_audit.depth_all_nodes[2]
                  << " dall3=" << g_audit.depth_all_nodes[3]
                  << " lmr_calls=" << g_audit.lmr_calls
                  << " lmr_fh=" << g_audit.lmr_fail_highs
                  << " lmr_rnodes=" << g_audit.lmr_reduced_nodes
                  << " lmr_wnodes=" << g_audit.lmr_wasted_nodes
                  << " lmr_resnodes=" << g_audit.lmr_research_nodes
                  << sync_endl;
    }
    main_manager()->updates.onBestmove(bestmove, ponder);"""
    assert old_best in t
    t = t.replace(old_best, new_best, 1)

    # 4b. Depth entry counts in search()
    old_se = "    // Dive into quiescence search when the depth reaches zero\n    if (depth <= 0)\n        return qsearch<PvNode ? PV : NonPV>(pos, ss, alpha, beta);"
    new_se = """    // Dive into quiescence search when the depth reaches zero
    if (depth <= 0)
        return qsearch<PvNode ? PV : NonPV>(pos, ss, alpha, beta);
    if (g_audit.enabled) {
        if (depth <= 2) g_audit.calls_d1_2++;
        else if (depth <= 5) g_audit.calls_d3_5++;
        else if (depth <= 8) g_audit.calls_d6_8++;
        else if (depth <= 12) g_audit.calls_d9_12++;
        else g_audit.calls_d13p++;
    }"""
    assert old_se in t
    t = t.replace(old_se, new_se, 1)

    # 4c. Main eval counter + psqt window check
    old_me1 = """        if (!is_valid(unadjustedStaticEval))
            unadjustedStaticEval = evaluate(pos);"""
    new_me1 = """        if (!is_valid(unadjustedStaticEval)) {
            unadjustedStaticEval = evaluate(pos);
            if (g_audit.enabled) {
                g_audit.eval_main++;
                int d_psqt = std::abs(g_audit.last_psqt - int(beta));
                bool agree = (g_audit.last_psqt >= int(beta)) == (int(unadjustedStaticEval) >= int(beta));
                if (agree && d_psqt > 300) g_audit.psqt_safe_300++;
                if (agree && d_psqt > 500) g_audit.psqt_safe_500++;
                if (agree && d_psqt > 800) g_audit.psqt_safe_800++;
                if (agree && d_psqt > 1200) g_audit.psqt_safe_1200++;
            }
        }"""
    assert old_me1 in t
    t = t.replace(old_me1, new_me1, 1)

    old_me2 = """    else
    {
        unadjustedStaticEval = evaluate(pos);"""
    new_me2 = """    else
    {
        unadjustedStaticEval = evaluate(pos);
        if (g_audit.enabled) {
            g_audit.eval_main++;
            int d_psqt = std::abs(g_audit.last_psqt - int(beta));
            bool agree = (g_audit.last_psqt >= int(beta)) == (int(unadjustedStaticEval) >= int(beta));
            if (agree && d_psqt > 300) g_audit.psqt_safe_300++;
            if (agree && d_psqt > 500) g_audit.psqt_safe_500++;
            if (agree && d_psqt > 800) g_audit.psqt_safe_800++;
            if (agree && d_psqt > 1200) g_audit.psqt_safe_1200++;
        }"""
    assert old_me2 in t
    t = t.replace(old_me2, new_me2, 1)

    # 4d. Move loop waste & LMR stats in search()
    old_ml = "    int moveCount = 0;"
    new_ml = """    int moveCount = 0;
    const int _dbkt = depth <= 2 ? 0 : (depth <= 5 ? 1 : (depth <= 8 ? 2 : 3));
    const u64 _loopStartNodes = nodes;
    u64 _moveStartNodes = nodes;
    bool _didCutoff = false;"""
    assert old_ml in t
    t = t.replace(old_ml, new_ml, 1)

    old_mc = "        ss->moveCount = ++moveCount;"
    new_mc = "        ss->moveCount = ++moveCount;\n        _moveStartNodes = nodes;"
    assert old_mc in t
    t = t.replace(old_mc, new_mc, 1)

    old_lmr = """            ss->reduction = newDepth - d;
            value         = -search<NonPV>(pos, ss + 1, -(alpha + 1), -alpha, d, true);
            ss->reduction = 0;

            // Do a full-depth search when reduced LMR search fails high
            // (*Scaler) Shallower searches here don't scale well
            if (value > alpha)
            {
                // Adjust full-depth search based on LMR results - if the result was
                // good enough search deeper, if it was bad enough search shallower.
                const bool doDeeperSearch    = d < newDepth && value > bestValue + 53;
                const bool doShallowerSearch = value < bestValue + 8;

                newDepth += doDeeperSearch - doShallowerSearch;

                if (newDepth > d)
                    value = -search<NonPV>(pos, ss + 1, -(alpha + 1), -alpha, newDepth, !cutNode);"""
    new_lmr = """            u64 _lmr0 = nodes;
            ss->reduction = newDepth - d;
            value         = -search<NonPV>(pos, ss + 1, -(alpha + 1), -alpha, d, true);
            ss->reduction = 0;
            u64 _lmr_rn = nodes - _lmr0;
            if (g_audit.enabled) { g_audit.lmr_calls++; g_audit.lmr_reduced_nodes += _lmr_rn; }

            // Do a full-depth search when reduced LMR search fails high
            // (*Scaler) Shallower searches here don't scale well
            if (value > alpha)
            {
                if (g_audit.enabled) { g_audit.lmr_fail_highs++; g_audit.lmr_wasted_nodes += _lmr_rn; }
                // Adjust full-depth search based on LMR results - if the result was
                // good enough search deeper, if it was bad enough search shallower.
                const bool doDeeperSearch    = d < newDepth && value > bestValue + 53;
                const bool doShallowerSearch = value < bestValue + 8;

                newDepth += doDeeperSearch - doShallowerSearch;

                if (newDepth > d) {
                    u64 _lmr1 = nodes;
                    value = -search<NonPV>(pos, ss + 1, -(alpha + 1), -alpha, newDepth, !cutNode);
                    if (g_audit.enabled) g_audit.lmr_research_nodes += (nodes - _lmr1);
                }"""
    assert old_lmr in t
    t = t.replace(old_lmr, new_lmr, 1)

    old_cut = """                    ss->cutoffCnt += (extension < 2) || PvNode;
                    assert(value >= beta);  // Fail high
                    break;"""
    new_cut = """                    ss->cutoffCnt += (extension < 2) || PvNode;
                    assert(value >= beta);  // Fail high
                    if (g_audit.enabled && !rootNode) {
                        _didCutoff = true;
                        g_audit.cutoffs_total++;
                        if (moveCount == 1) g_audit.cutoffs_m1++;
                        else if (moveCount == 2) g_audit.cutoffs_m2++;
                        else if (moveCount <= 4) g_audit.cutoffs_m3_4++;
                        else g_audit.cutoffs_m5p++;
                        g_audit.depth_cut_wasted[_dbkt] += (_moveStartNodes - _loopStartNodes);
                        g_audit.depth_cut_winner[_dbkt] += (nodes - _moveStartNodes);
                    }
                    break;"""
    assert old_cut in t
    t = t.replace(old_cut, new_cut, 1)

    old_post = "    // Step 23. Check for mate and stalemate, otherwise update bestmove/countermove stats"
    new_post = """    if (g_audit.enabled && !rootNode && moveCount > 0) {
        u64 _ln = nodes - _loopStartNodes;
        g_audit.depth_loop_nodes[_dbkt] += _ln;
        if (!_didCutoff) g_audit.depth_all_nodes[_dbkt] += _ln;
    }
    // Step 23. Check for mate and stalemate, otherwise update bestmove/countermove stats"""
    assert old_post in t
    t = t.replace(old_post, new_post, 1)

    # 4e. qsearch entry & eval counters
    old_qs = "    assert(alpha >= -VALUE_INFINITE && alpha < beta && beta <= VALUE_INFINITE);\n    assert(PvNode || (alpha == beta - 1));"
    # Note: that appears twice (search and qsearch). Use qsearch signature specifically!
    old_qs_sig = "Value Search::Worker::qsearch(Position& pos, Stack* ss, Value alpha, Value beta) {\n"
    idx = t.find(old_qs_sig)
    assert idx != -1
    ins = "    if (g_audit.enabled) g_audit.calls_qsearch++;\n"
    t = t[:idx + len(old_qs_sig)] + ins + t[idx + len(old_qs_sig):]

    old_qe1 = """            if (!is_valid(unadjustedStaticEval))
                unadjustedStaticEval = evaluate(pos);"""
    new_qe1 = """            if (!is_valid(unadjustedStaticEval)) {
                unadjustedStaticEval = evaluate(pos);
                if (g_audit.enabled) {
                    g_audit.eval_qsearch++;
                    int d_psqt = std::abs(g_audit.last_psqt - int(beta));
                    bool agree = (g_audit.last_psqt >= int(beta)) == (int(unadjustedStaticEval) >= int(beta));
                    if (agree && d_psqt > 300) g_audit.psqt_safe_300++;
                    if (agree && d_psqt > 500) g_audit.psqt_safe_500++;
                    if (agree && d_psqt > 800) g_audit.psqt_safe_800++;
                    if (agree && d_psqt > 1200) g_audit.psqt_safe_1200++;
                }
            }"""
    assert old_qe1 in t
    t = t.replace(old_qe1, new_qe1, 1)

    old_qe2 = """        else
        {
            unadjustedStaticEval = evaluate(pos);"""
    new_qe2 = """        else
        {
            unadjustedStaticEval = evaluate(pos);
            if (g_audit.enabled) {
                g_audit.eval_qsearch++;
                int d_psqt = std::abs(g_audit.last_psqt - int(beta));
                bool agree = (g_audit.last_psqt >= int(beta)) == (int(unadjustedStaticEval) >= int(beta));
                if (agree && d_psqt > 300) g_audit.psqt_safe_300++;
                if (agree && d_psqt > 500) g_audit.psqt_safe_500++;
                if (agree && d_psqt > 800) g_audit.psqt_safe_800++;
                if (agree && d_psqt > 1200) g_audit.psqt_safe_1200++;
            }"""
    assert old_qe2 in t
    t = t.replace(old_qe2, new_qe2, 1)

    search_cpp.write_text(t)


def build():
    if AUDIT_SRC.exists():
        shutil.rmtree(AUDIT_SRC)
    AUDIT_SRC.mkdir(parents=True)
    subprocess.run(
        f"git -C .work/sf archive HEAD | tar x -C {AUDIT_SRC}",
        shell=True, check=True
    )
    shutil.copy(".work/sf/src/nn-1a298aa575a0.nnue", AUDIT_SRC / "src/")
    patch_sources(AUDIT_SRC)
    subprocess.run(
        ["make", "-C", str(AUDIT_SRC / "src"), "-j6", "build", "ARCH=native"],
        check=True
    )
    shutil.copy(AUDIT_SRC / "src" / "stockfish", AUDIT_BIN)


def run_audit():
    book = json.loads(Path("evidence/memo_book.json").read_text())
    cases = book["cases"]
    totals = {}
    verified = 0
    with open_engine(BASE) as stock, open_engine(str(AUDIT_BIN)) as aud:
        for idx, c in enumerate(cases):
            b = chess.Board()
            for m in c["history"]:
                b.push_uci(m)
            # Verify first 10 positions match stock bit-for-bit
            stats = None
            with aud.analysis(b, chess.engine.Limit(nodes=c["budget"]), game=object()) as s:
                for info in s:
                    msg = info.get("string", "")
                    if msg.startswith("audit "):
                        stats = {k: int(v) for k, v in (p.split("=") for p in msg.split()[1:])}
                amove = s.wait().move
                ainfo = s.info
            assert stats is not None
            if idx < 10:
                with stock.analysis(b, chess.engine.Limit(nodes=c["budget"]), game=object()) as s0:
                    smove = s0.wait().move
                    sinfo = s0.info
                assert amove == smove and ainfo["nodes"] == sinfo["nodes"] and ainfo["depth"] == sinfo["depth"]
                verified += 1
            for k, v in stats.items():
                totals[k] = totals.get(k, 0) + v
            totals["nodes_reported"] = totals.get("nodes_reported", 0) + ainfo["nodes"]

    ct = totals["cyc_total"]
    ca = totals["cyc_accum"]
    ctr = totals["cyc_transform"]
    cp = totals["cyc_propagate"]
    cr = ct - (ca + ctr + cp)
    ev = totals["eval_main"] + totals["eval_qsearch"]
    cuts = totals["cutoffs_total"]

    summary = {
        "positions": len(cases),
        "verified_exact_match": verified,
        "totals": totals,
        "cycle_share": {
            "accum_pct": round(100 * ca / ct, 2),
            "transform_pct": round(100 * ctr / ct, 2),
            "propagate_pct": round(100 * cp / ct, 2),
            "nnue_total_pct": round(100 * (ca + ctr + cp) / ct, 2),
            "search_movegen_tt_pct": round(100 * cr / ct, 2),
        },
        "eval_stats": {
            "eval_per_node": round(ev / totals["nodes_reported"], 3),
            "main_share_pct": round(100 * totals["eval_main"] / ev, 2),
            "qsearch_share_pct": round(100 * totals["eval_qsearch"] / ev, 2),
            "mean_abs_positional_internal": round(totals["pos_abs_sum"] / ev, 1),
            "pos_gt_200_pct": round(100 * totals["pos_gt_200"] / ev, 2),
            "pos_gt_400_pct": round(100 * totals["pos_gt_400"] / ev, 2),
            "pos_gt_600_pct": round(100 * totals["pos_gt_600"] / ev, 2),
            "psqt_safe_300_pct": round(100 * totals["psqt_safe_300"] / ev, 2),
            "psqt_safe_500_pct": round(100 * totals["psqt_safe_500"] / ev, 2),
            "psqt_safe_800_pct": round(100 * totals["psqt_safe_800"] / ev, 2),
            "psqt_safe_1200_pct": round(100 * totals["psqt_safe_1200"] / ev, 2),
        },
        "search_stats": {
            "calls_total": sum(totals[k] for k in ("calls_qsearch", "calls_d1_2", "calls_d3_5", "calls_d6_8", "calls_d9_12", "calls_d13p")),
            "calls_qsearch_pct": round(100 * totals["calls_qsearch"] / sum(totals[k] for k in ("calls_qsearch", "calls_d1_2", "calls_d3_5", "calls_d6_8", "calls_d9_12", "calls_d13p")), 2),
            "calls_d6plus_pct": round(100 * (totals["calls_d6_8"] + totals["calls_d9_12"] + totals["calls_d13p"]) / sum(totals[k] for k in ("calls_qsearch", "calls_d1_2", "calls_d3_5", "calls_d6_8", "calls_d9_12", "calls_d13p")), 2),
            "calls_d6plus_per_pos": round((totals["calls_d6_8"] + totals["calls_d9_12"] + totals["calls_d13p"]) / len(cases), 1),
            "cutoff_m1_pct": round(100 * totals["cutoffs_m1"] / cuts, 2),
            "cutoff_m2_pct": round(100 * totals["cutoffs_m2"] / cuts, 2),
            "cutoff_m3_4_pct": round(100 * totals["cutoffs_m3_4"] / cuts, 2),
            "cutoff_m5p_pct": round(100 * totals["cutoffs_m5p"] / cuts, 2),
            "by_depth_cut_wasted_pct": {
                name: round(100 * totals[f"dcutw{i}"] / max(1, totals[f"dloop{i}"]), 2)
                for i, name in enumerate(("d1_2", "d3_5", "d6_8", "d9p"))
            },
            "by_depth_all_node_pct": {
                name: round(100 * totals[f"dall{i}"] / max(1, totals[f"dloop{i}"]), 2)
                for i, name in enumerate(("d1_2", "d3_5", "d6_8", "d9p"))
            },
            "lmr_fail_high_rate_pct": round(100 * totals["lmr_fh"] / max(1, totals["lmr_calls"]), 2),
            "lmr_wasted_of_total_nodes_pct": round(100 * totals["lmr_wnodes"] / totals["nodes_reported"], 2),
            "lmr_research_of_total_nodes_pct": round(100 * totals["lmr_resnodes"] / totals["nodes_reported"], 2),
        }
    }
    OUT.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    if "--build" in sys.argv or not AUDIT_BIN.exists():
        build()
    run_audit()
