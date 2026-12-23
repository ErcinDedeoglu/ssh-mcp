"""The replay gate's verdict: confirm a loss before rejecting, with keep, reject and inconclusive kept apart.

Rejecting a candidate for any single lost case throws good variants away: when nine runs in ten pass, a harmless
variant replayed twice on four cases misses at least one run more than half the time (1 - 0.9^8 = 0.57). So the rule,
fixed before any result is seen:

- REJECT at once when the harm e-value reaches 1 / ALPHA = 10. Each case contributes the conditional likelihood ratio
  of the candidate's passes given the case's total, under an odds ratio PSI = 0.1 against 1; e-values multiply
  (Ville's inequality keeps the false-reject rate under ALPHA). Two cases lost 2/2 to 0/2 reach it.
- A case the incumbent passes and the candidate does not is LOST. With none lost the candidate is KEPT.
- A lost case is confirmed on fresh runs of the candidate alone: a pass there makes the loss noise, a fail makes it
  stand. Any loss standing: REJECT. A loss not yet confirmed: INCONCLUSIVE (the incumbent stays, the patch is kept,
  and the one confirmation that settles it is named).
- The strict margin (G722): with no loss standing or waiting, the candidate is KEPT only when it passes at least
  MARGIN more cases than the incumbent (a loss confirmed as noise counts as the candidate's pass); fewer is NO GAIN
  (a tie lands nothing; the change may return with more cases). A held-out case the candidate drops (HELD: the hidden
  case ids among the rows) is a REJECT whatever else it gained.

Verdict rows are {case: (verdict, passes, runs)} with verdict "pass" or "fail".
"""
from math import comb

ALPHA = 0.10
PSI = 0.1
COST_RATIO = 1.25
MARGIN = 1


def _lr(b, ki, c, kc, psi=PSI):
    t = b + c
    support = range(max(0, t - ki), min(kc, t) + 1)
    w0 = {x: comb(kc, x) * comb(ki, t - x) for x in support}
    w1 = {x: w0[x] * psi ** x for x in support}
    return (w1[c] / sum(w1.values())) / (w0[c] / sum(w0.values()))


def harm_e(vi, vc):
    e = 1.0
    for case in sorted(set(vi) & set(vc)):
        (_, b, ki), (_, c, kc) = vi[case], vc[case]
        e *= _lr(b, ki, c, kc)
    return e


def decide(vi, vc, confirms=None, held=()):
    confirms = confirms or {}
    shared = sorted(set(vi) & set(vc))
    lost = [c for c in shared if vi[c][0] == "pass" and vc[c][0] != "pass"]
    e = harm_e(vi, vc)
    out = {"lost": lost, "e": round(e, 2), "confirm": [], "reasons": []}
    if e >= 1 / ALPHA:
        out.update(outcome="reject", reasons=[f"harm e-value {e:.1f} >= {1 / ALPHA:g} (lost "
                                              + ", ".join(f"{c} {vc[c][1]}/{vc[c][2]}" for c in lost) + ")"])
        return out
    stands = [c for c in lost if c in confirms and confirms[c][0] == "fail"]
    noise = [c for c in lost if c in confirms and confirms[c][0] == "pass"]
    waiting = [c for c in lost if c not in stands and c not in noise]
    if stands:
        out.update(outcome="reject", reasons=[f"lost {c} twice ({vc[c][1]}/{vc[c][2]}, then {confirms[c][1]}/"
                                              f"{confirms[c][2]} on fresh runs)" for c in stands])
    elif waiting:
        out.update(outcome="inconclusive", confirm=waiting,
                   reasons=[f"lost {c} ({vc[c][1]}/{vc[c][2]} against {vi[c][1]}/{vi[c][2]}), not confirmed yet"
                            for c in waiting])
    else:
        out.update(outcome="keep", reasons=[f"lost {c} at {vc[c][1]}/{vc[c][2]}, noise: {confirms[c][1]}/"
                                            f"{confirms[c][2]} on fresh runs" for c in noise] or ["no case lost"])
        gained = sum(1 for c in shared if vc[c][0] == "pass" or c in noise)
        before = sum(1 for c in shared if vi[c][0] == "pass")
        if gained < before + MARGIN:
            out.update(outcome="no gain", reasons=[f"passes {gained} of {len(shared)} against the incumbent's {before}:"
                                                   f" fewer than {before + MARGIN} (margin {MARGIN})"])
    # A held-out drop rejects; an unconfirmed one stays inconclusive and a loss confirmed as noise is no drop.
    hidden = [c for c in shared if c in set(held)]
    now = {c: confirms[c] if c in noise else vc[c] for c in hidden}
    if out["outcome"] in ("keep", "no gain") and held_out_fell({c: vi[c] for c in hidden}, now):
        out.update(outcome="reject", reasons=["a held-out case fell: " + ", ".join(
            c for c in hidden if vi[c][0] == "pass" and now[c][0] != "pass")])
    return out


def passes(rows):
    return sum(1 for v in rows.values() if v[0] == "pass")


def held_out_fell(hi, hc):
    """True when the candidate passes fewer held-out cases than the incumbent did (on the cases both ran)."""
    shared = set(hi) & set(hc)
    return passes({k: hc[k] for k in shared}) < passes({k: hi[k] for k in shared})


def costlier_same(vi, vc, cost_i, cost_c):
    """True when the candidate scores the same as the incumbent at more than COST_RATIO times its eval cost."""
    return passes(vc) == passes(vi) and cost_i and cost_c and cost_c > COST_RATIO * cost_i
