"""Contract-limited direct control with energy recovery (sparse MILP).

This is a centralized approximation to graceful degradation, not a replication
of the original two-stage appliance selection/rescheduling algorithm.
"""
from dataclasses import dataclass
from collections import defaultdict
import numpy as np
import pandas as pd
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import coo_matrix
from .load_profiles import DT, STEPS, Profiles

DEVICES = ('ev', 'heat_pump', 'refrigerator')
TOL = 1e-6


@dataclass(frozen=True)
class Contract:
    nonfirm_kw: float = 4.0
    max_intervals_per_day: int = 8
    max_consecutive: int = 4


@dataclass
class DirectResult:
    profiles: Profiles
    interventions: pd.DataFrame
    status: str
    mip_gap: float
    full_overload_before_kvah: float
    full_overload_after_kvah: float


def _groups(p):
    """Energy-conserving groups: EV sessions and disjoint thermal proxy blocks."""
    for r in p.ev_sessions.itertuples():
        yield int(r.household), 'ev', int(r.arrival), int(r.departure), float(r.max_kw)
    for i in range(p.config.households):
        for k, block, col in [('heat_pump', 8, 'hp_kw'), ('refrigerator', 4, 'refrigerator_kw')]:
            cap = float(p.households.loc[i, col])
            if cap <= 0:
                continue
            for a in range(0, len(p.time), block):
                yield i, k, a, min(a+block, len(p.time)), cap


def direct_control(market, reference_price, contract=Contract(), time_limit=60.):
    """Resolve residual importing congestion subject to illustrative contracts.

    Decision variables are changes in EV/thermal power and binary household
    interventions. Reductions are allowed only at originally overloaded import
    intervals; recovery is allowed within the same EV session or thermal block.
    Wet appliance cycles, PV and base load remain fixed. The network slack
    includes all intervals (including the buffer) and both power directions.
    A weighted objective strongly penalizes overload, then interventions and
    reference energy cost. A feasible time-limited incumbent is acceptable;
    solver status and gap are returned. The original schedule is a fallback.
    """
    p = market
    H, T = p.net.shape
    c = p.config
    price = np.asarray(reference_price, dtype=float)
    if price.shape != (T,) or not np.isfinite(price).all() or (price<0).any():
        raise ValueError('Expected nonnegative full-horizon reference tariff')
    if (contract.nonfirm_kw < 0 or contract.max_intervals_per_day < 0
            or contract.max_consecutive < 1 or time_limit <= 0):
        raise ValueError('Invalid curtailment contract')
    limit = c.operational_limit_kva*c.conversion_factor
    baseline = p.net.sum(axis=0)
    congested = baseline > limit + TOL

    lower, upper, cost, integrality = [], [], [], []
    row_i, col_i, coefficients, row_lower, row_upper = [], [], [], [], []
    changes = {}
    network = defaultdict(list)
    household = defaultdict(list)
    possible = set()
    binaries = {}

    def variable(lo, hi, obj=0., integer=0):
        j = len(cost)
        lower.append(lo); upper.append(hi); cost.append(obj); integrality.append(integer)
        return j

    def constraint(terms, lo=-np.inf, hi=np.inf):
        r = len(row_lower)
        for j, v in terms:
            row_i.append(r); col_i.append(j); coefficients.append(v)
        row_lower.append(lo); row_upper.append(hi)

    for i, device, a, b, cap in _groups(p):
        x = p.power[device][i, a:b]
        if (x > cap+TOL).any() or (x < -TOL).any():
            raise ValueError('Market schedule violates device power bounds')
        if not np.any(congested[a:b] & (x > TOL)):
            continue
        terms = []
        for t in range(a,b):
            old = float(p.power[device][i,t])
            lo = -max(0.,old) if congested[t] else 0.
            hi = max(0.,cap-old)
            if hi-lo <= 1e-10:
                continue
            key = (i,device,t)
            if key in changes:
                raise ValueError('Overlapping energy groups')
            j = variable(lo,hi,DT*price[t])
            changes[key] = j
            terms.append((j,1.))
            network[t].append((j,1.))
            household[i,t].append((j,1.))
            if lo < -TOL:
                possible.add((i,t))
        constraint(terms,0.,0.)

    # Binary household activation and contracted maximum net reduction.
    for i,t in sorted(possible):
        z = variable(0.,1.,.10,1)
        binaries[i,t] = z
        constraint([(j,-v) for j,v in household[i,t]]+[(z,-contract.nonfirm_kw)],hi=0.)

    # Daily allowance and a rolling cap on consecutive intervention intervals.
    for i in range(H):
        ts = sorted(t for h,t in possible if h==i)
        for day in range((T+STEPS-1)//STEPS):
            terms = [(binaries[i,t],1.) for t in ts if t//STEPS==day]
            if terms:
                constraint(terms,hi=contract.max_intervals_per_day)
        for t in ts:
            terms = [(binaries[i,u],1.) for u in range(t,min(T,t+contract.max_consecutive+1))
                     if (i,u) in binaries]
            if len(terms)>contract.max_consecutive:
                constraint(terms,hi=contract.max_consecutive)

    # Symmetric network constraint, with residual-overload slack in kW.
    # A tiny safety margin avoids counting numerical boundary roundoff.
    effective_limit = max(0.,limit-1e-5)
    for t in range(T):
        slack = variable(0.,np.inf,1000.*DT/c.conversion_factor)
        constraint(network[t]+[(slack,-1.)],hi=effective_limit-baseline[t])
        constraint([(j,-v) for j,v in network[t]]+[(slack,-1.)],hi=effective_limit+baseline[t])

    A = coo_matrix((coefficients,(row_i,col_i)),shape=(len(row_lower),len(cost))).tocsc()
    bounds = Bounds(lower,upper)
    constraints = LinearConstraint(A,row_lower,row_upper)
    sol = milp(np.asarray(cost),integrality=np.asarray(integrality),
               bounds=bounds,constraints=constraints,
               options={'time_limit':float(time_limit),'mip_rel_gap':.02})
    before = float(np.maximum(np.abs(baseline)/c.conversion_factor-c.operational_limit_kva,0).sum()*DT)
    power = {k:v.copy() for k,v in p.power.items()}
    status = str(sol.message)
    gap = getattr(sol,'mip_gap',None)
    gap = float(gap) if gap is not None else float('nan')

    valid = sol.x is not None and sol.status in (0,1)
    if valid:
        x = np.asarray(sol.x)
        ax = A@x
        binary = x[np.asarray(integrality,dtype=bool)]
        valid = (np.isfinite(x).all() and (x>=np.asarray(lower)-TOL).all()
                 and (x<=np.asarray(upper)+TOL).all()
                 and (ax>=np.asarray(row_lower)-TOL).all()
                 and (ax<=np.asarray(row_upper)+TOL).all()
                 and np.allclose(binary,np.rint(binary),atol=TOL,rtol=0))
    if valid:
        for (i,k,t),j in changes.items():
            power[k][i,t] += x[j]
        candidate = sum(power.values()).sum(axis=0)
        after = float(np.maximum(np.abs(candidate)/c.conversion_factor-c.operational_limit_kva,0).sum()*DT)
        if after > before+TOL:
            valid = False
    if not valid:
        power = {k:v.copy() for k,v in p.power.items()}
        status = 'Baseline fallback (no acceptable incumbent): '+status

    q = Profiles(c,p.time,power,p.households.copy(),p.ev_sessions.copy(),p.cycles.copy(),p.temperature.copy())
    reduction = p.net-q.net
    rows = [(i,t,float(reduction[i,t]),float(reduction[i,t]*DT))
            for i,t in zip(*np.where(reduction>TOL))]
    interventions = pd.DataFrame(rows,columns=['household','interval','reduction_kw','deferred_kwh'])
    after = float(np.maximum(np.abs(q.net.sum(axis=0))/c.conversion_factor-c.operational_limit_kva,0).sum()*DT)
    return DirectResult(q,interventions,status,gap,before,after)
