import numpy as np
import pandas as pd
from src.load_profiles import Config, Profiles, DEVICES, DT
from src.direct_control import Contract, direct_control


def fixture():
    c=Config(households=2,days=1,operational_limit_kva=5.,conversion_factor=1.)
    T=192
    power={k:np.zeros((2,T)) for k in DEVICES}
    power['base'][:]=1.
    power['ev'][:,0]=3.
    jobs=pd.DataFrame([(0,0,4,.75,3.,0),(1,0,4,.75,3.,0)],
        columns=['household','arrival','departure','energy_kwh','max_kw','preferred_start'])
    houses=pd.DataFrame({'hp_kw':[0.,0.],'refrigerator_kw':[0.,0.]})
    cycles=pd.DataFrame(columns=['household','device','scheduled_start'])
    return Profiles(c,pd.date_range('2025-01-06',periods=T,freq='15min'),
                    power,houses,jobs,cycles,np.zeros(T))


def test_direct_control_energy_recovery():
    p=fixture()
    r=direct_control(p,np.ones(len(p.time))*.2,Contract(2.,1,1))
    q=r.profiles
    assert r.full_overload_before_kvah>0
    assert r.full_overload_after_kvah<1e-6
    assert not r.interventions.empty
    assert r.interventions.reduction_kw.max()<=2.+1e-6
    assert (r.interventions.groupby('household').size()<=1).all()
    np.testing.assert_allclose(q.power['ev'].sum(axis=1),p.power['ev'].sum(axis=1),atol=1e-7)
    assert (q.power['ev'][:,4:]==0).all()
    assert q.power['ev'].max()<=3.+1e-6
    np.testing.assert_array_equal(q.power['base'],p.power['base'])


def test_zero_contract_preserves_schedule():
    p=fixture()
    r=direct_control(p,np.ones(len(p.time))*.2,Contract(0.,0,1))
    assert r.interventions.empty
    np.testing.assert_allclose(r.profiles.net,p.net,atol=1e-7)
    assert np.isclose(r.full_overload_before_kvah,r.full_overload_after_kvah)


def test_no_overload_preserves_schedule():
    p=fixture()
    p.power['ev'][:,0]=0
    p.power['ev'][:,1:4]=1
    r=direct_control(p,np.ones(len(p.time))*.2)
    assert r.interventions.empty
    assert r.full_overload_after_kvah==0
    np.testing.assert_allclose(r.profiles.net,p.net,atol=1e-7)
