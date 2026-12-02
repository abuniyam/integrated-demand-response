"""Independent synthetic winter residential profiles (kW, 15-minute intervals).

PV is negative. All timestamps are interval starts in a timezone-free model week.
No external data files are read. The final day is a scheduling buffer.
"""
from dataclasses import dataclass
import numpy as np
import pandas as pd

DT = 0.25
STEPS = 96
DEVICES = ('base', 'ev', 'pv', 'heat_pump', 'washing_machine', 'refrigerator', 'dishwasher')

@dataclass(frozen=True)
class Config:
    households: int = 55
    days: int = 7
    seed: int = 42
    ev_penetration: float = 1.0
    pv_penetration: float = 1.0
    hp_penetration: float = 1.0
    operational_limit_kva: float = 75.0
    conversion_factor: float = 0.93

@dataclass
class Profiles:
    config: Config
    time: pd.DatetimeIndex
    power: dict[str, np.ndarray]
    households: pd.DataFrame
    ev_sessions: pd.DataFrame
    cycles: pd.DataFrame
    temperature: np.ndarray

    @property
    def n_eval(self):
        return self.config.days * STEPS

    @property
    def net(self):
        return sum(self.power.values())

    def aggregate(self, evaluation_only=True):
        n = self.n_eval if evaluation_only else len(self.time)
        df = pd.DataFrame({k: v[:, :n].sum(axis=0) for k, v in self.power.items()}, index=self.time[:n])
        df['net'] = df.sum(axis=1)
        df['loading_kva'] = df['net'].abs() / self.config.conversion_factor
        return df

    def energy_summary(self):
        return pd.Series({k: v[:, :self.n_eval].sum() * DT / (self.config.days * self.config.households)
                          for k, v in self.power.items()}, name='kWh/household/day')


def _bell(h, center, width):
    return np.exp(-0.5 * ((h - center) / width)**2)


def _uncontrolled_charge(p, start, end, energy, limit):
    """Charge as soon as possible; final interval may be fractional."""
    remaining = energy
    for t in range(start, end):
        x = min(limit, remaining / DT)
        p[t] += x
        remaining -= x * DT
        if remaining <= 1e-10:
            break
    if remaining > 1e-8:
        raise ValueError('Infeasible EV session')


def generate_profiles(config=Config()):
    """Generate a reproducible winter stress case and future scheduling metadata.

    EV session windows and appliance cycle windows are half-open [start, end).
    All job energy is represented in the full horizon. No sessions are initialized
    before the first day; no new EV/cycle jobs start on the buffer day.
    HP/fridge profiles are proxies, not thermal simulations.
    """
    c = config
    if c.households < 1 or c.days < 1 or not 0 < c.conversion_factor <= 1 or c.operational_limit_kva <= 0:
        raise ValueError('Invalid configuration')
    if any(not 0 <= x <= 1 for x in (c.ev_penetration, c.pv_penetration, c.hp_penetration)):
        raise ValueError('Penetration must be in [0, 1]')
    rng = np.random.default_rng(c.seed)
    H, D = c.households, c.days + 1
    T = D * STEPS
    time = pd.date_range('2025-01-06', periods=T, freq='15min')  # illustrative winter Monday
    h = np.arange(STEPS)*DT
    p = {k: np.zeros((H,T)) for k in DEVICES}
    ev_own = rng.random(H) < c.ev_penetration
    pv_own = rng.random(H) < c.pv_penetration
    hp_own = rng.random(H) < c.hp_penetration
    scale = np.clip(rng.lognormal(0, .28, H), .5, 1.8)
    ev_cap = rng.choice([3.7, 5.0], H, p=[.75,.25])
    pv_cap = rng.uniform(.65,1.35,H)  # effective winter clear-sky peak, not nameplate
    hp_cap = rng.uniform(1.0,2.5,H)
    fridge_cap = rng.uniform(.15,.30,H)
    willingness = rng.uniform(0,.1,(H,5))
    households = pd.DataFrame(dict(household=np.arange(H), ev=ev_own, pv=pv_own, heat_pump=hp_own,
                                   ev_kw=np.where(ev_own,ev_cap,0), pv_winter_peak_kw=np.where(pv_own,pv_cap,0),
                                   hp_kw=np.where(hp_own,hp_cap,0), refrigerator_kw=fridge_cap))
    for i,k in enumerate(('ev','heat_pump','washing_machine','refrigerator','dishwasher')):
        households[f'min_saving_{k}'] = willingness[:,i]
    temperature = np.empty(T)
    cloud = rng.uniform(.25,.55,D)
    day_temp = rng.normal(3.5,2,D)
    for d in range(D):
        s = slice(d*STEPS,(d+1)*STEPS)
        temperature[s] = day_temp[d] + 2.2*np.cos(2*np.pi*(h-15)/24)
    ev_jobs, jobs = [], []
    wm_cycle = np.array([.10,1.90,.35,.15,.25,.10]) # .7125 kWh
    dw_cycle = np.array([.12,.85,.85,.15,.70,.65,.15,.13]) # .90 kWh
    for i in range(H):
        morning = rng.normal(7.5,.7); evening = rng.normal(18.5,.85)
        phase = rng.integers(0,8)
        hp_state = bool(rng.integers(0,2))
        for d in range(D):
            o = d*STEPS; s = slice(o,o+STEPS)
            weekend = d%7 >= 5
            # Smooth daily activity + short random demand bursts; no copied profiles.
            shape = .080 + .20*_bell(h,morning+.75*weekend,1.45) + .36*_bell(h,evening,2.1) + .08*_bell(h,12.5,2.2)
            base = scale[i]*shape*rng.uniform(.85,1.15)*rng.lognormal(0,.22,STEPS)
            for _ in range(rng.poisson(5)):
                t = int(np.clip(rng.normal(72,16),0,95)); length = int(rng.integers(1,5))
                base[t:min(t+length,STEPS)] += rng.uniform(.25,1.15)
            base *= .78
            p['base'][i,s] = base
            if pv_own[i]:
                daylight = np.maximum(0,np.sin(np.pi*(h-8.25)/8.0)); daylight[(h<8.25)|(h>16.25)] = 0
                variability = np.interp(h,np.arange(0,25,2),rng.uniform(.8,1.2,13))
                p['pv'][i,s] = -pv_cap[i]*cloud[d]*daylight*variability
            if hp_own[i]:
                # Transition probabilities yield stationary on fraction q.
                duty = np.clip(.093+.010*(5-temperature[s])+.022*_bell(h,7,2)+.025*_bell(h,19,2),.045,.35)
                for j,q in enumerate(duty):
                    hp_state = rng.random() < (1-.52*(1-q) if hp_state else .52*q)
                    p['heat_pump'][i,o+j] = hp_cap[i] if hp_state else 0
            for j in range(STEPS):
                p['refrigerator'][i,o+j] = fridge_cap[i] if (o+j+phase)%8 < 3 else 0
            if d >= c.days:
                continue
            if ev_own[i] and rng.random() < .47:
                a = o+int(np.clip(np.round(rng.normal(16.0,3.8)/DT),40,91))
                b = o+STEPS+int(np.clip(np.round(rng.normal(7.4,.8)/DT),24,40))
                e = min(float(np.clip(rng.lognormal(np.log(6.7),.46),2,17)),(b-a)*DT*ev_cap[i])
                preferred = min(a+int(rng.integers(0,13)), b-int(np.ceil(e/(DT*ev_cap[i]))))
                _uncontrolled_charge(p['ev'][i],preferred,b,e,ev_cap[i])
                ev_jobs.append((i,a,b,e,ev_cap[i],preferred))
            for device,cycle,prob,center,early,late in (
                ('washing_machine',wm_cycle,.36,11.5,16,16),
                ('dishwasher',dw_cycle,.65,19.5,4,32)):
                if rng.random() >= prob: continue
                start = o+int(np.clip(np.round(rng.normal(center,3.0 if device=='washing_machine' else 3.2)/DT),24,91))
                earliest = max(o,start-early)
                latest = min(start+late,T-len(cycle))
                p[device][i,start:start+len(cycle)] += cycle
                jobs.append((i,device,start,earliest,latest,tuple(cycle)))
    ev_sessions = pd.DataFrame(ev_jobs,columns=['household','arrival','departure','energy_kwh','max_kw','preferred_start'])
    cycles = pd.DataFrame(jobs,columns=['household','device','preferred_start','earliest_start','latest_start','cycle_kw'])
    return Profiles(c,time,p,households,ev_sessions,cycles,temperature)
