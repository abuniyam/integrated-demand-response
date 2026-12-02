import numpy as np
from src.load_profiles import Config, DT, generate_profiles


def test_reproducibility_and_balance():
    a,b = generate_profiles(),generate_profiles()
    assert a.net.shape == (55,768)
    for k in a.power:
        np.testing.assert_array_equal(a.power[k],b.power[k])
        assert np.isfinite(a.power[k]).all()
        assert (a.power[k] <= 0).all() if k=='pv' else (a.power[k]>=0).all()
    np.testing.assert_allclose(a.aggregate().net,a.net[:,:672].sum(axis=0))
    assert len(a.aggregate())==672


def test_ev_sessions():
    a=generate_profiles()
    p=np.zeros_like(a.power['ev'])
    for r in a.ev_sessions.itertuples():
        q=a.power['ev'][r.household,r.arrival:r.departure]
        assert 0<=r.arrival<r.departure<=len(a.time)
        assert np.max(q)<=r.max_kw+1e-10
        assert np.isclose(q.sum()*DT,r.energy_kwh)
        p[r.household,r.arrival:r.departure]+=q
    np.testing.assert_allclose(p,a.power['ev'])


def test_cycles():
    a=generate_profiles()
    for k in ['washing_machine','dishwasher']:
        p=np.zeros_like(a.power[k])
        for r in a.cycles[a.cycles.device==k].itertuples():
            assert 0<=r.earliest_start<=r.preferred_start<=r.latest_start
            assert r.latest_start+len(r.cycle_kw)<=len(a.time)
            p[r.household,r.preferred_start:r.preferred_start+len(r.cycle_kw)]+=r.cycle_kw
        np.testing.assert_allclose(p,a.power[k])


def test_zero_penetration():
    a=generate_profiles(Config(households=3,days=2,ev_penetration=0,pv_penetration=0,hp_penetration=0))
    assert a.ev_sessions.empty
    for k in ['ev','pv','heat_pump']: assert not a.power[k].any()
