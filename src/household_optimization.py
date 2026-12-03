"""Independent household scheduling with exact device-level optimizers.

Prices are EUR/kWh; power is kW. All optimization spans the full horizon.
The linear tariff values imports and exports symmetrically. No network
constraint is imposed here: synchronized responses can create congestion.
"""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from .load_profiles import DT, STEPS, Profiles

FLEXIBLE = ('ev', 'washing_machine', 'dishwasher', 'heat_pump', 'refrigerator')


def synthetic_tariff(profiles, seed=17):
    """Illustrative dynamic retail tariff with shared hourly price signals."""
    rng = np.random.default_rng(seed)
    n = len(profiles.time) // STEPS
    hour = np.arange(24)
    shape = (.13 + .10*np.exp(-.5*((hour-8)/2.0)**2)
             + .19*np.exp(-.5*((hour-18)/2.5)**2)
             - .055*np.exp(-.5*((hour-3)/1.8)**2)
             - .035*np.exp(-.5*((hour-13)/1.8)**2))
    hourly = np.maximum(.04, shape[None,:] + rng.normal(0,.009,(n,24))
                        + rng.normal(0,.012,(n,1)))
    return np.repeat(hourly.ravel(),4)


def allocate_energy(price, energy_kwh, max_kw):
    """Exact LP solution: fill cheapest intervals until energy is delivered."""
    price = np.asarray(price,dtype=float)
    if max_kw < 0 or energy_kwh < -1e-9 or energy_kwh > len(price)*max_kw*DT+1e-8:
        raise ValueError('Infeasible energy request')
    result = np.zeros(len(price))
    remaining = max(0.,energy_kwh)
    for t in np.argsort(price,kind='stable'):
        if remaining <= 1e-10: break
        result[t] = min(max_kw,remaining/DT)
        remaining -= result[t]*DT
    return result


def schedule_cycles(jobs, price):
    """Exact dynamic program over start times with chronological non-overlap.

    Each job is a fixed power sequence. Enforcing the original order avoids
    exchanging loads intended for different days. Return chosen starts.
    """
    jobs = list(jobs)
    if not jobs: return []
    states = {0:(0.,())}  # previous exclusive end -> cost and path
    for job in jobs:
        cycle = np.asarray(job.cycle_kw)
        next_states = {}
        for start in range(int(job.earliest_start),int(job.latest_start)+1):
            eligible = [v for end,v in states.items() if end <= start]
            if not eligible: continue
            cost,path = min(eligible,key=lambda v:(v[0],v[1]))
            end = start+len(cycle)
            if end > len(price): continue
            candidate = (cost+float(np.dot(price[start:end],cycle)*DT),path+(start,))
            if end not in next_states or candidate < next_states[end]:
                next_states[end]=candidate
        if not next_states: raise ValueError('No feasible ordered cycle schedule')
        states = next_states
    return list(min(states.values())[1])


@dataclass
class SchedulingResult:
    profiles: Profiles
    decisions: pd.DataFrame
    price: np.ndarray


def optimize_households(profiles, price, use_thresholds=True, thermal_flexibility=True):
    """Minimize each household's linear energy cost independently.

    EVs: fixed energy and availability; wet appliances: intact cycles and
    non-overlap; thermal proxies: preserve baseline energy in non-overlapping
    2 h (HP) / 1 h (fridge) blocks. Apply the savings threshold separately to
    each household/device over the full horizon, relative to baseline.
    """
    price = np.asarray(price,dtype=float)
    if price.shape != (len(profiles.time),) or not np.isfinite(price).all() or (price<0).any():
        raise ValueError('Expected finite nonnegative full-horizon tariff')
    power = {k:v.copy() for k,v in profiles.power.items()}
    new_cycles = profiles.cycles.copy()
    new_cycles['scheduled_start'] = new_cycles['preferred_start']
    decisions=[]
    for i in range(profiles.config.households):
        for device in FLEXIBLE:
            baseline=profiles.power[device][i]
            trial=np.zeros_like(baseline)
            jobs=None
            starts=None
            if device=='ev':
                for job in profiles.ev_sessions[profiles.ev_sessions.household==i].itertuples():
                    a,b=int(job.arrival),int(job.departure)
                    trial[a:b] += allocate_energy(price[a:b],job.energy_kwh,job.max_kw)
            elif device in ('washing_machine','dishwasher'):
                rows=profiles.cycles[(profiles.cycles.household==i)&(profiles.cycles.device==device)].sort_values('preferred_start')
                jobs=list(rows.itertuples())
                starts=schedule_cycles(jobs,price)
                for job,start in zip(jobs,starts):
                    cycle=np.asarray(job.cycle_kw)
                    trial[start:start+len(cycle)] += cycle
            elif thermal_flexibility:
                block=8 if device=='heat_pump' else 4
                column='hp_kw' if device=='heat_pump' else 'refrigerator_kw'
                cap=float(profiles.households.loc[i,column])
                for a in range(0,len(price),block):
                    b=min(a+block,len(price))
                    trial[a:b]=allocate_energy(price[a:b],float(baseline[a:b].sum()*DT),cap)
            else:
                trial=baseline.copy()
            old=float(baseline@price*DT)
            best=float(trial@price*DT)
            saving=(old-best)/old if old>1e-10 else 0.
            threshold=float(profiles.households.loc[i,'min_saving_'+device]) if use_thresholds else 0.
            accepted=old-best>1e-9 and saving+1e-12>=threshold
            if accepted:
                power[device][i]=trial
                if jobs is not None:
                    for job,start in zip(jobs,starts):
                        new_cycles.loc[job.Index,'scheduled_start']=start
            decisions.append((i,device,old,best,best if accepted else old,saving,threshold,accepted))
    result=Profiles(profiles.config,profiles.time,power,profiles.households.copy(),
                    profiles.ev_sessions.copy(),new_cycles,profiles.temperature.copy())
    return SchedulingResult(result,pd.DataFrame(decisions,columns=['household','device','baseline_cost_eur',
              'candidate_cost_eur','actual_cost_eur','potential_saving_fraction','threshold','accepted']),price.copy())


def performance(profiles, price):
    """Common-reference costs/energy over full horizon; loading over evaluation week."""
    a=profiles.aggregate()
    excess=(a.loading_kva-profiles.config.operational_limit_kva).clip(lower=0)
    net=profiles.net.sum(axis=0)
    return pd.Series({'Net energy (full horizon, kWh)':float(net.sum()*DT),
                      'Net energy cost (full horizon, EUR)':float(net@price*DT),
                      'Flexible appliance cost (full horizon, EUR)':float(sum(profiles.power[k].sum(axis=0)@price*DT for k in FLEXIBLE)),
                      'Peak loading (kVA)':float(a.loading_kva.max()),
                      'Overloaded intervals':int((excess>1e-8).sum()),
                      'Congestion duration (h)':float((excess>1e-8).sum()*DT),
                      'Integrated overload (kVAh)':float(excess.sum()*DT)})
