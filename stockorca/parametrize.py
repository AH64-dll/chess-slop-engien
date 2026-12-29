"""Replace literals in search.cpp/movepick.cpp/evaluate.cpp by named parameters.
usage: parametrize.py SRC_DIR [TUNED [GEARS]]
Without TUNED every constant keeps Stockfish's value. GEARS is a list of further constant sets
for larger trees: {"from": tree size in nodes, "stock": how far the tuned constants go back to
Stockfish's, in percent, "values": {the ones that do not follow that}}.
Built with -DORCA_TUNE the constants are UCI options instead. They set the gear that the
option Gear names, and the others keep the values given here."""
import sys, re, json
d=sys.argv[1]; P=[]
def sub(f, edits):
    s=open(f'{d}/{f}').read()
    for old,new in edits:
        assert s.count(old)==1,(f,s.count(old),old)
        def r(m):
            n,v=m.group(1),int(m.group(2)); P.append((n,v)); return n
        s=s.replace(old, re.sub(r'\{(\w+)=(-?\d+)\}', r, new))
    open(f'{d}/{f}','w').write(s)
A=[]
def e(ctx, *vals):
    """ctx with <name=val> marks -> (old,new)"""
    old=re.sub(r'<\w+=(-?\d+)>', r'\1', ctx); new=re.sub(r'<(\w+)=(-?\d+)>', r'{\1=\2}', ctx); A.append((old,new))
e("reductions[G][i] = int(<rLog=2872> / 128.0 * logs[i]);")
e("if (((ORCA_TINY && <kPly4=0> < 8)")
e("m.is_ok()\n          ? <cvCont=8761>")
e("return <cvPawn=15341> * pcv + <cvMinor=10569> * micv + <cvNonPawn=12906> * (wnpcv")
e("delta     = <aspDelta=5> + threadIdx % 8 + std::abs(rootMoves[pvIdx].meanSquaredScore) / <aspDiv=10193>;")
e("optimism[us]  = <optNum=114> * avg / (std::abs(avg) + <optDen=85>);")
e("delta += <aspGrow=47> * delta / 128;")
A.append(("ORCA_TINY ? shrink(mainHistory[c][i], 729) : mainHistory[c][i] * 729 / 1024;","ORCA_TINY ? shrink(mainHistory[c][i], {mhDecay=729}) : mainHistory[c][i] * 729 / 1024;"))
e("(ss - 1)->staticEval > <hindsight=166>)\n        depth--;")
e("std::min(<ttBonusMul=112> * depth, <ttBonusMax=695>));")
e("-int((ss - 1)->staticEval + ss->staticEval), -189, 194) + <edOff=60>;")
e("<< evalDiff * <edMain=11>;")
e("<< evalDiff * <edPawn=13>;")
e("eval < alpha - <razor=482> * depth * depth)")
e("std::min(<futBase=45> + depth * <futSlope=4>, <futCap=85>);")
e("futilityMult -= <futNoTT=20> * !ss->ttHit;")
e("(<futImp=2789> * improving + <futOppW=335> * opponentWorsening)")
# The two weights of a blend must add up to 1024: tuned separately, they shift every
# returned score, which costs about 100 Elo and misleads the tuner about everything else.
A.append(("return (661 * beta + 363 * eval) / 1024;", "return ((1024 - futBlendE) * beta + {futBlendE=363} * eval) / 1024;"))
e("beta - <nmpDepth=13> * depth - <nmpImp=47> * improving + <nmpBase=365> &&")
e("depth) / 384 + std::max((ss->staticEval - beta) / <nmpEvalDiv=256>, 0);")
e("probCutBeta = beta + <pcBase=241> - <pcImp=64> * improving;")
e("probCutBeta = beta + <spcBase=428>;")
e("r += <lmrTtPv=929>;")
e("(moveCount + 1) * (32 - <lmpImp=16> * improving) > <lmpBase=48> + <lmpDep=16> * depth * depth")
e("ss->staticEval + <capFutB=234> + <capFutM=247> * lmrDepth")
e("PieceValue[capturedPiece] + <capFutH=134> * captHist / 1024;")
e("int margin = <capSee=177> * depth + captHist * <capSeeH=34> / 1024;")
e("if (history < -<chPrune=4136> * depth)")
e("history += <mhPrune=69> * mainHistory[us][move.hist()] / 32;")
e("ss->staticEval + <pfMul=119> * lmrDepth + <pfAlpha=90> * (ss->staticEval > alpha) + <pfBase=164>;")
e("pos.see_ge(move, -<qSee=23> * lmrDepth * lmrDepth)")
e("ttData.value - (<seBase=59> + <seTtPv=66> * (ss->ttPv && !PvNode)) * depth / 63;")
e("int doubleMargin = <seDbl=-2> + <seDblPv=204> * PvNode - <seDblQ=152> * !ttCapture")
e("int tripleMargin = <seTrp=70> + <seTrpPv=279> * PvNode - <seTrpQ=188> * !ttCapture + <seTrpTt=81> * ss->ttPv")
e("r -= <rPv=3023> + PvNode * <rPvNode=1004> + (ttData.value > alpha) * <rTtVal=885>\n               + (ttData.depth >= depth) * (<rTtDep=816> + cutNode * <rTtDepCut=940>);")
e("r += <rBase=697>;")
e("r -= moveCount * <rMc=65>;")
e("r -= std::abs(correctionValue) / <rCorr=26310>;")
e("r += <rCut=4026> + <rCutNoTt=933> * !ttData.move;")
e("if (ttCapture)\n            r += <rTtCap=1079>;")
e("r += <rCo1=264> + <rCo2=1095> * ((ss + 1)->cutoffCnt > 2) + <rCoAll=1138> * allNode;")
e("else if (move == ttData.move)\n            r -= <rTtMove=2179>;")
e("ss->statScore = <ssCap=873> * int(PieceValue")
e("(<ssMain=2252> * mainHistory[us][move.hist()] + <ssC0=1126> * (*contHist[0])[movedPiece][move.to_sq()]\n               + <ssC1=1093> *")
e("r -= ss->statScore * <rStat=439> / 4096;")
e("r += r * <rAll=276> / (256 * depth + <rAllD=268>);")
e("value > bestValue + <deeper=53>;")
e("value < bestValue + <shallower=8>;")
e("move.to_sq(), <postLmr=1334>);")
e("if (!ttData.move)\n                r += <rFdNoTt=1127>;")
e("newDepth - (r > <rFd1=5234>) - (r > <rFd2=5487> && newDepth > 2)")
e("bonusScale = <fbBase=-241>;")
e("std::min(<fbDep=59> * depth, <fbDepMax=420>);")
e("std::min(<fbB1=150> * depth - 85, <fbB2=1337>)")
e("scaledBonus * <fbCont=263> / 16384")
e("scaledBonus * <fbMain=215> / 32768")
e("scaledBonus * <fbPawn=324> / 8192")
e("[type_of(capturedPiece)] << <fbCapt=892>;")
e("(bestMove ? <chB1=12> : <chB2=18>) / 128")
A.append(("bestValue = (441 * bestValue + 583 * beta) / 1024;", "bestValue = ({spE=441} * bestValue + (1024 - spE) * beta) / 1024;"))
e("futilityBase = ss->staticEval + <qsFut=306>;")
e("if (moveCount > <qsMc=2>)")
e("pos.see_ge(move, -<qsSee=74>)")
e("- delta * <rDelta=577> / rootDelta + !i * reductionScale * <rImp=197> / 512 + <rRed=982>;")
e("std::min(<bnMul=133> * depth - 81, <bnMax=1487>) + <bnTt=364> * (bestMove == ttMove)")
e("std::min(<mlMul=968> * depth - 235, <mlMax=2244>);")
e("bestMove, bonus * <uqB=899> / 1024);")
e("malus * <uqM=1159> / 1024;")
e("actualMalus * <uqDec=921> / 1024;")
e("<< bonus * <ucB=1427> / 1024;")
e("<< -malus * <ucM=1489> / 1024;")
e("bonus * <lpB=712> / 1024;")
e("move.to_sq(), bonus * <qcB=750> / 1024);")
e("(bonus > -4 ? <phB=1104> : <phM=459>) / 1024;")
# structural knobs, neutral by default
e("if (<kLow=0> && rootPos.game_ply()")
e("shrink(lowPlyHistory[p][i] - 102, <kLowDec=512>)")
e("if (<kWarm=99> < 64 && multiPV == 1"); 
A.append(("ttData.depth > 99 + 1 &&","ttData.depth > kWarm + 1 &&")); A.append(("ttData.depth - 99 - 1;","ttData.depth - kWarm - 1;"))
e("r += <kRoot=0> + <kRootEnd=0> * budgetUsed / 1024;")
e("            r += kRoot + kRootEnd * budgetUsed / 1024;\n        r += <kEnd=0> * budgetUsed / 1024;")
e("!allNode && depth >= <kIir=6> && !ttData.move)  // iir")
e("Depth R = (<kNmpR=2688> + <kNmpD=128> * depth) / 384 +")
e("!excludedMove && depth >= <kSe=6> + ss->ttPv")
e("if (depth >= <kPc=3> && !is_decisive(beta)")
e("(cutNode == (ttData.value >= beta) || depth > <kTtc=4>))")
e("if (depth > <kArMin=3> /*ar*/ && depth < 12 && !is_decisive(value))\n                    depth = std::max(depth - <kAr=3>, 1);")
e("if (priorReduction >= <kHs1=3> && !opponentWorsening)")
e("!ss->inCheck && depth >= <kPolD=2>)  // policy")
e("if (<kSoft=4096> <= 2048 && saveEnergy")
A.append(("const int th = (100 - saveEnergy) * 10 + 4096 + 0 * !stable - 0 * stable - 0 * far / 256","const int th = (100 - saveEnergy) * 10 + kSoft + {kSoftCh=0} * !stable - {kSoftSt=0} * stable - {kSoftFar=0} * far / 256"))
e("- <kSoftEf=0> * (effort - 700) / 256 - <kSoftDp=0> * (rootDepth - 9) - <kSoftNx=0> * (used - softUsed) / 1024")
e("mp.gap() > <kGapP=1000000> + <kGapPd=0> * depth)")
e("history * <kLd=1024> / (1024 * lmrDivisor[dIndex])")
e("ttData.depth >= depth - <kSeTt=3> /*se*/")
e("singularDepth = newDepth * <kSdM=512> / 1024;")
e("extension = -(<kNegX=3> + 0);")
e("r += <rAe=48> * std::clamp(alpha - eval, -64, 96) / 16;")
e("r -= <kRchk=0> * givesCheck + <kRrec=0> * (move.to_sq() == prevSq)\n           + <kRpp=0> * (type_of")
e(">= RANK_6)\n           + <kRimp=0> * std::clamp(")
e("MinWeight      = <kAvMin=12>;"); e("MaxWeight      = <kAvMax=24>;")
e("nonPawnWeight = <cuNp=186>;"); e("minor << bonus * <cuMin=150> / 128;")
e("[pc][to] << bonus * <cuC2=130> / 128;"); e("[pc][to] << bonus * <cuC4=70> / 128;")
e("(ss - 1)->statScore / <fbStat=98>;"); e("bonusScale += <fbMc=186> * ((ss"); e("bonusScale += <fbEv1=142> * (!ss"); e("bonusScale += <fbEv2=159> * (!(ss")
e("pos.piece_on(prevSq), prevSq, -<ttPen=2210>);")
e("+ <kSoftWi=0> * std::min(windows, 6) + <kSoftVo=0> * change / 32;")
e("softLimit = th + <kSoftIn=2048>;  // inside")
e("history += head.score(type_of(movedPiece), move) * <kPolH=0> / 256;")
e("r += std::min(mp.gap(), 65536) * <kGap=0> / 4096;")
sub('search.cpp',A); A=[]
e("+ <mpMvv=7> * int(PieceValue[capturedPiece]);")
e("m.value = <mpMain=2> * (*mainHistory)[us][m.hist()];")
e("m.value += <mpPawn=2> * sharedHistory->pawn_entry(pos)[pc][to];")
e("pos.see_ge(m, -75)) * <mpChk=16384>;")
e("int v = <mpThr=20> * (bool(threat")
e("m.value += <mpLow=8> * (*lowPlyHistory)")
e("goodQuietThreshold = -<mpGq=14000>;")
e("endCur, -<mpSort=3560> * depth);")
A=[(o,n.replace('constexpr int goodQ','const int goodQ')) for o,n in A]
# move-picker weights get x8 resolution
s=open(f'{d}/movepick.cpp').read()
s=s.replace("constexpr int goodQuietThreshold","const int goodQuietThreshold")
s=s.replace("+ 7 * int(PieceValue[capturedPiece]);","+ 56 * int(PieceValue[capturedPiece]) / 8;")
s=s.replace("m.value = 2 * (*mainHistory)[us][m.hist()];","m.value = 16 * (*mainHistory)[us][m.hist()] / 8;")
s=s.replace("m.value += 2 * sharedHistory->pawn_entry(pos)[pc][to];","m.value += 16 * sharedHistory->pawn_entry(pos)[pc][to] / 8;")
for i in (0,1,2,3,5):
    s=s.replace(f"m.value += (*continuationHistory[{i}])[pc][to];",f"m.value += 32 * (*continuationHistory[{i}])[pc][to] / 32;")
open(f'{d}/movepick.cpp','w').write(s)
A=[]
e("+ <mpMvv=56> * int(PieceValue[capturedPiece]) / 8;")
e("m.value = <mpMain=16> * (*mainHistory)[us][m.hist()] / 8;")
e("m.value += <mpPawn=16> * sharedHistory->pawn_entry(pos)[pc][to] / 8;")
for i in (0,1,2,3,5): e(f"m.value += <mpC{i}=32> * (*continuationHistory[{i}])")
e("pos.see_ge(m, -75)) * <mpChk=16384>;")
e("int v = <mpThr=20> * (bool(threat")
e("m.value += <mpLow=8> * (*lowPlyHistory)")
e("goodQuietThreshold = -<mpGq=14000>;")
e("pos.see_ge(*cur, -cur->value / <mpCapSee=18>)")
e("limit = -<mpSort=3560> * depth;")
e("m.value += pol[it - 1 - cur] * (<kPolW=1024> + <kPolDp=0> * std::min(depth, 12)) / 256;  // kPolW")
e("m.value += <kKill1=0> * (m == killers[0]) + <kKill2=0> * (m == killers[1]);")
e("m.value += <kRecap=0> * (to == last);  // recapture")
A.append(("(!ORCA_TINY || 0 >= 8)  // ply4","(!ORCA_TINY || kPly4 >= 8)  // ply4"))
sub('movepick.cpp',A); A=[]
e("nnueComplexity) / <evOptC=476>;")
e("nnueComplexity) / <evCplx=18236>;")
e("i64(material) + optimism * i64(<evOpt=7675>)) / <evDiv=91000>;")
e("rule50_count() / <evR50=199>;")
sub('evaluate.cpp',A)
KR=dict(kPly4=(0,16),kSoftWi=(-512,512),kSoftVo=(-1024,2048),kSoftIn=(0,2048),lmpImp=(0,24),lmpDep=(1,64),kArMin=(1,10),kGapP=(0,1000000),kGapPd=(-50000,200000),kLd=(0,4096),kSeTt=(1,6),kSdM=(128,900),kNegX=(0,5),rAe=(-200,400),kRchk=(-3000,3000),kRrec=(-3000,3000),kRpp=(-3000,3000),kRimp=(-2000,2000),kAvMin=(1,16),kAvMax=(17,32),fbStat=(30,400),kPolDp=(-400,400),kKill1=(-20000,80000),kKill2=(-20000,80000),kRecap=(-8000,16000),kSoft=(0,4096),kSoftCh=(-1024,2048),kSoftSt=(-512,512),kSoftFar=(-512,512),kSoftEf=(-1024,1024),kSoftDp=(-512,512),kSoftNx=(-2048,2048),kLow=(0,1),kLowDec=(0,1023),kWarm=(-4,99),kRoot=(-3000,3000),kRootEnd=(-3000,5000),kEnd=(-3000,3000),kIir=(2,12),kNmpR=(1500,4500),kNmpD=(0,384),kSe=(3,12),kPc=(1,10),kTtc=(0,10),kAr=(0,4),kHs1=(1,6),kPolD=(1,99),kPolW=(0,6000),kPolH=(-1000,3000),kGap=(-1000,1000))
assert len({n for n,_ in P})==len(P)
TUNE_GEARS = """
// The options hold the constants of gear `Gear`; the other gears keep the compiled ones
TUNE(SetRange(0, TOP), Gear);
FROM
unsigned long long next = ~0ull;
static int gear = 0, set[N], *const from[] = {LIST}, *const at[] = {AT};
static void use(int g) {
    for (int i = 0; i < N; ++i) *at[i] = g == Gear ? set[i] : fixed[g][i];
    gear = g; next = g + 1 < GEARS_ ? (unsigned long long) *from[g] : ~0ull;
}
bool shift(unsigned long long n) {
    if (n < next) return false;
    use(gear + 1); return true;
}
bool reset() {  // before a search
    for (int i = 0; i < N; ++i) set[i] = *at[i];
    use(0); return Gear != 0;
}
bool park() {  // after it: the options show their own values again
    const bool moved = gear != Gear;
    for (int i = 0; i < N; ++i) *at[i] = set[i];
    return moved;
}
"""
over=json.load(open(sys.argv[2])) if len(sys.argv)>2 else {}
gears=json.load(open(sys.argv[3])) if len(sys.argv)>3 else []
sets=[dict(P)|{n:v for n,v in over.items() if n in dict(P)}]+[{n:over.get(n,v)+round((v-over.get(n,v))*g['stock']/100) for n,v in P}|g['values'] for g in gears]
assert all(set(g['values'])<=set(dict(P)) for g in gears),'unknown constants in the gears'
nodes=[g['from'] for g in gears]; assert nodes==sorted(nodes); many=len(sets); assert many<=5
# Read once per search or per iteration, outside the functions that exist once per gear
START=re.compile('kSoft|mhDecay|kLow|kWarm'); ROOT=('aspDelta','aspDiv','aspGrow','optNum','optDen')
with open(f'{d}/orca_params.h','w') as f:
    f.write("// Generated by parametrize.py: Stock Orca search parameters\n#ifndef ORCA_PARAMS_H_INCLUDED\n#define ORCA_PARAMS_H_INCLUDED\n#ifdef ORCA_TUNE\n#define ORCA_GEARS 1\nnamespace Stockfish {\nconstexpr unsigned long long GEAR_NODES[1] = {0};\n")
    for n,v in P: f.write(f"extern int {n};\n")
    f.write("namespace Gears {\nextern unsigned long long next;\nbool shift(unsigned long long);\nbool reset();\nbool park();\n}\n#define ORCA_K(n) n\n#define ORCA_ROOT(n) n\n#define ORCA_START(n) n\n")
    f.write(f"#else\n#define ORCA_GEARS {many}\nnamespace Stockfish {{\nconstexpr unsigned long long GEAR_NODES[{many}] = {{{', '.join(map(str,nodes+[0]))}}};  // where each is left\ntemplate<int G> struct K;\n")
    for g,c in enumerate(sets):
        f.write(f"template<> struct K<{g}> {{\n")
        for n,v in P: f.write(f"static constexpr int {n} = {c[n]};{'  // was %d'%v if c[n]!=v else ''}\n")
        f.write("};\n")
    for n in ROOT: f.write(f"constexpr int {n}_[] = {{{', '.join(f'K<{g}>::{n}' for g in range(many))}}};\n")
    f.write("#define ORCA_K(n) K<G>::n\n#define ORCA_ROOT(n) n##_[threads.gear.load(std::memory_order_relaxed)]\n#define ORCA_START(n) K<0>::n\n")
    f.write("#endif\n}\n#endif\n")
with open(f'{d}/orca_params_def.inc','w') as f:
    f.write("#ifdef ORCA_TUNE\n#line 100001\nnamespace Stockfish {\n")
    for n,v in P:
        r=max(abs(v)*2, 8); lo=0 if v>=0 else v-r; hi=v+r
        if n in('evOptC','evCplx','evDiv','evR50','aspDiv','rCorr','nmpEvalDiv','optDen'): lo=max(1,v//4)
        if n in('seDbl','seTrp','fbBase'): lo,hi=v-300,v+300
        if n in KR: lo,hi=KR[n]
        if n=='uqDec' or n=='mhDecay': hi=1023
        f.write(f"int {n} = {v}; TUNE(SetRange({lo}, {hi}), {n});\n")
    f.write("namespace Gears {\n")
    f.write(f"constexpr int N = {len(P)}, GEARS_ = {many};\nstatic const int fixed[GEARS_][N] = {{" + ", ".join("{"+", ".join(str(c[n]) for n,_ in P)+"}" for c in sets) + "};\n")
    f.write("static int Gear = 0;\n"); G=nodes or [2000000000]
    f.write(TUNE_GEARS.replace("TOP", str(max(1, many - 1))).replace("FROM", "\n".join(f"static int GearFrom{i+1} = {n}; TUNE(SetRange(100, 2000000000), GearFrom{i+1});" for i,n in enumerate(G))).replace("LIST", ", ".join(f"&GearFrom{i+1}" for i in range(len(G)))).replace("AT", ", ".join('&'+n for n,_ in P)) + "}\n}\n#endif\n")
# The strengths of the learned tables, in percent, are UCI options in every build
priors=('PriorMain','PriorCapt','PriorCont','PriorCorr','PriorPawn'); s=open(f'{d}/search.cpp').read()
for n in priors: assert s.count(f'{n} = 100')==1,n; s=s.replace(f'{n} = 100',f'{n} = {over.get(n,100)}')
open(f'{d}/search.cpp','w').write(s); known=dict(P)|dict.fromkeys(priors,100)
assert set(over)<=set(known),('unknown constants',set(over)-set(known))
json.dump(known,open(f'{d}/orca_defaults.json','w'),indent=0)
names='|'.join(n for n,_ in P)
def scoped(m):
    n=m.group(0); return f"{'ORCA_START' if START.match(n) else 'ORCA_ROOT' if n in ROOT else 'ORCA_K'}({n})"
for f in('search.cpp','movepick.cpp','evaluate.cpp'):
    s=open(f'{d}/{f}').read(); s='\n'.join(re.sub(rf'\b({names})\b',scoped,l.split('//')[0])+l[len(l.split('//')[0]):] for l in s.split('\n')); i=s.index('#include'); s=s[:i]+'#include "orca_params.h"\n'+s[i:]
    if f=='search.cpp': s=s.replace('namespace Stockfish {','}\n#include "orca_params_def.inc"\nnamespace Stockfish {',1).replace('}\n#include "orca_params_def','#include "orca_params_def',1)
    open(f'{d}/{f}','w').write(s)
print(len(P),'params')
