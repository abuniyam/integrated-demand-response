import numpy as np
from src.load_profiles import Config, generate_profiles
from src.household_optimization import synthetic_tariff
from src.market_control import coordinate_market, normalize_tariff


def test_mean_preserving_tariff_floor():
    raw=np.array([-.3,.2,.3,.7])
    p=normalize_tariff(raw,.2,.04)
    assert p.min()>=.04
    assert np.isclose(p.mean(),.2,atol=1e-12)


def test_market_selection_and_energy():
    base=generate_profiles(Config(households=8,days=2,operational_limit_kva=15))
    price=synthetic_tariff(base)
    r=coordinate_market(base,price,target_kva=13,max_iterations=3)
    h=r.history
    assert h.selected.sum()==1
    assert r.selected_iteration==int(h.loc[h.selected,'iteration'].iloc[0])
    assert np.isclose(h.loc[h.selected,'full_horizon_overload_kvah'].iloc[0],h.full_horizon_overload_kvah.min())
    assert np.allclose(h.mean_tariff,price.mean())
    assert (h.min_tariff>=.04-1e-12).all()
    for k in base.power:
        np.testing.assert_allclose(base.power[k].sum(axis=1),r.selected.profiles.power[k].sum(axis=1),atol=1e-8)


def test_zero_iterations():
    base=generate_profiles(Config(households=3,days=1))
    price=synthetic_tariff(base)
    r=coordinate_market(base,price,max_iterations=0)
    assert r.selected_iteration==0 and len(r.history)==1
    np.testing.assert_array_equal(r.selected.price,price)
