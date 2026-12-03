import itertools
from types import SimpleNamespace
import numpy as np
from src.load_profiles import Config, DT, generate_profiles
from src.household_optimization import allocate_energy, schedule_cycles, synthetic_tariff, optimize_households, FLEXIBLE


def test_exact_continuous_schedule():
    p=allocate_energy([.3,.1,.2],1.25,2)
    np.testing.assert_allclose(p,[1,2,2])
    assert np.isclose(p.sum()*DT,1.25)


def test_cycle_schedule_against_enumeration():
    price=np.array([.3,.3,.1,.1,.2,.3,.4])
    jobs=[SimpleNamespace(earliest_start=0,latest_start=3,cycle_kw=[1,2]),
          SimpleNamespace(earliest_start=2,latest_start=5,cycle_kw=[2,1])]
    def cost(a,b): return price[a:a+2]@[1,2]+price[b:b+2]@[2,1]
    starts=schedule_cycles(jobs,price)
    assert starts[0]+2<=starts[1]
    assert np.isclose(cost(*starts),min(cost(a,b) for a,b in itertools.product(range(4),range(2,6)) if a+2<=b))


def test_household_feasibility_and_cost():
    p=generate_profiles(Config(households=10,days=3))
    tariff=synthetic_tariff(p)
    r=optimize_households(p,tariff)
    q=r.profiles
    for k in p.power:
        np.testing.assert_allclose(p.power[k].sum(axis=1),q.power[k].sum(axis=1),atol=1e-8)
        if k not in FLEXIBLE: np.testing.assert_array_equal(p.power[k],q.power[k])
    assert (r.decisions.actual_cost_eur<=r.decisions.baseline_cost_eur+1e-9).all()
    assert r.decisions.accepted.any()
    for row in q.ev_sessions.itertuples():
        x=q.power['ev'][row.household,row.arrival:row.departure]
        assert np.isclose(x.sum()*DT,row.energy_kwh)
        assert x.max()<=row.max_kw+1e-9
    for (i,k),rows in q.cycles.groupby(['household','device']):
        reconstructed=np.zeros(len(q.time))
        last_end=0
        for row in rows.sort_values('preferred_start').itertuples():
            t=int(row.scheduled_start)
            assert row.earliest_start<=t<=row.latest_start and t>=last_end
            last_end=t+len(row.cycle_kw)
            reconstructed[t:last_end]=row.cycle_kw
        np.testing.assert_allclose(reconstructed,q.power[k][i])
    for k,block,col in [('heat_pump',8,'hp_kw'),('refrigerator',4,'refrigerator_kw')]:
        np.testing.assert_allclose(p.power[k].reshape(10,-1,block).sum(axis=2),q.power[k].reshape(10,-1,block).sum(axis=2),atol=1e-9)
        assert (q.power[k]<=p.households[col].to_numpy()[:,None]+1e-9).all()


def test_threshold_and_flat_tariff():
    p=generate_profiles(Config(households=5,days=2))
    r=optimize_households(p,np.ones(len(p.time))*.2)
    assert not r.decisions.accepted.any()
    for k in p.power: np.testing.assert_array_equal(p.power[k],r.profiles.power[k])
