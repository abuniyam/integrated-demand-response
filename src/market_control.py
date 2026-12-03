"""Iterative congestion-responsive tariff coordination (illustrative heuristic)."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from .load_profiles import DT
from .household_optimization import optimize_households, performance, SchedulingResult


@dataclass
class MarketResult:
    selected: SchedulingResult
    initial: SchedulingResult
    history: pd.DataFrame
    selected_iteration: int


def normalize_tariff(raw, mean, floor=.04):
    """Add a common shift and clip at floor, preserving the original mean."""
    raw=np.asarray(raw,dtype=float)
    if raw.ndim!=1 or not len(raw) or not np.isfinite(raw).all() or not 0<=floor<=mean:
        raise ValueError('Invalid tariff normalization inputs')
    lo=floor-raw.max()-abs(mean)
    hi=mean-raw.min()+abs(mean)
    for _ in range(60):
        mid=(lo+hi)/2
        if np.maximum(raw+mid,floor).mean()>mean: hi=mid
        else: lo=mid
    return np.maximum(raw+(lo+hi)/2,floor)


def coordinate_market(base, tariff, max_iterations=20, target_kva=65.,
                      step_eur=.05, smoothing=9, floor=.04):
    """Reoptimize from original preferences at every iteration.

    Increase prices near importing congestion and decrease prices near
    exporting congestion, with smoothing and a mean-preserving tariff floor.
    Keep the evaluated candidate with least full-horizon integrated overload,
    then lowest peak and common-reference cost. This is not a guaranteed
    convergent market equilibrium or a proof of feasibility.
    """
    tariff=np.asarray(tariff,dtype=float)
    c=base.config
    if not 0<target_kva<=c.operational_limit_kva or max_iterations<0 or step_eur<=0:
        raise ValueError('Invalid market parameters')
    if smoothing<1 or smoothing%2!=1 or smoothing>len(tariff):
        raise ValueError('Expected an odd smoothing window within horizon')
    if not 0<=floor<=tariff.min():
        raise ValueError('Tariff floor exceeds initial minimum')
    current=tariff.copy()
    initial=optimize_households(base,current)
    result=initial
    best=initial
    best_score=None
    best_iteration=0
    history=[]
    for k in range(max_iterations+1):
        m=performance(result.profiles,tariff)
        net=result.profiles.net.sum(axis=0)/c.conversion_factor
        loading=np.abs(net)
        full_excess=np.maximum(loading-c.operational_limit_kva,0)
        score=(float(full_excess.sum()*DT),float(loading.max()),
               float(m['Net energy cost (full horizon, EUR)']))
        if best_score is None or score<best_score:
            best_score,best,best_iteration=score,result,k
        history.append(dict(iteration=k,peak_kva=m['Peak loading (kVA)'],
                            congestion_hours=m['Congestion duration (h)'],
                            overload_kvah=m['Integrated overload (kVAh)'],
                            full_horizon_overload_kvah=score[0],
                            full_horizon_peak_kva=score[1],
                            reference_cost_eur=score[2],
                            mean_tariff=current.mean(),min_tariff=current.min(),
                            max_tariff=current.max()))
        if score[0]<=1e-8 or k==max_iterations: break
        # Smooth signed loading pressure; retain half the unsmoothed signal
        # so narrow 15-minute peaks are not lost in the moving average.
        pressure=np.sign(net)*np.maximum(loading-target_kva,0)/target_kva
        if smoothing>1:
            edge=smoothing//2
            smooth=np.convolve(np.pad(pressure,(edge,edge),mode='edge'),
                               np.ones(smoothing)/smoothing,mode='valid')
            pressure=.5*pressure+.5*smooth
        raw=current+(step_eur/np.sqrt(1+k/5))*pressure
        current=normalize_tariff(raw,tariff.mean(),floor)
        result=optimize_households(base,current)
    frame=pd.DataFrame(history)
    frame['selected']=frame.iteration==best_iteration
    return MarketResult(best,initial,frame,best_iteration)
