# Integrated Demand Response for Distribution Network Congestion Management

A reproducible Python implementation of an integrated demand response framework, inspired by [Haque et al., IEEE Transactions on Smart Grid (2019)](https://doi.org/10.1109/TSG.2017.2751743). The project demonstrates stochastic residential demand modelling, independent household scheduling, congestion-responsive market coordination and contract-limited mixed-integer optimization.

**Key result:** In the default synthetic electrification stress scenario, integrated control eliminates overload across the complete scheduling horizon, recovers all 310.50 kWh of deferred energy and reduces reference electricity cost by 11.8% compared with uncontrolled demand.

![Comparison of peak loading and integrated overload in four simulated scenarios](docs/scenario_comparison.svg)

## Results

Default seed 42, as executed locally:

| Metric | Uncontrolled | Price optimized | Market adjusted | Integrated DR |
|---|---:|---:|---:|---:|
| Net energy (full horizon, kWh) | 6732.53 | 6732.53 | 6732.53 | 6732.53 |
| Net energy cost (full horizon, EUR) | 1374.02 | 1121.48 | 1230.31 | **1212.38** |
| Peak loading (kVA) | 97.95 | 223.30 | 134.26 | **75.00** |
| Overloaded intervals | 47 | 51 | 42 | **0** |
| Congestion duration (h) | 11.75 | 12.75 | 10.50 | **0.00** |
| Integrated overload (kVAh) | 88.22 | 746.58 | 266.53 | **0.00** |

The common price signal synchronizes flexible loads and increases the peak. Market coordination reduces overload severity by 64.3% relative to independent price scheduling, but leaves residual congestion. Direct control eliminates that residual overload, including during the scheduling buffer (full-horizon overload: 292.45 to 0 kVAh).

The final schedule involves 321 household-interval interventions across 51 households. The observed maximum net reduction is 4 kW per household, the maximum daily intervention duration is 105 minutes (limit: 120), and the maximum consecutive intervention duration is 30 minutes (limit: 60). Deferred and recovered energy are both 310.50 kWh. The HiGHS solver returned a feasible incumbent at the 60-second time limit with a reported relative MIP gap of 5.78%; optimality was not established. Solver-dependent results can vary.

Costs are evaluated using the original common tariff, with symmetric export valuation and no compensation for direct control. Energy and costs cover the full horizon including the buffer; tabulated network metrics cover seven evaluation days. The result is a single illustrative simulation, not measured network behavior or a general guarantee of congestion elimination.

## Computational workflow

1. **Synthetic demand:** stochastic appliance-level profiles and explicit flexibility metadata.
2. **Household scheduling:** continuous energy allocation and discrete appliance-cycle scheduling under a shared dynamic tariff.
3. **Market coordination:** iterative tariff adjustments based on observed congestion, retaining the best evaluated schedule.
4. **Direct control:** sparse MILP for contractual net power reduction and energy recovery within device constraints.

## Baseline experiment

- 55 households, seven days, 15-minute resolution, plus one scheduling buffer day.
- Seven categories: base load, electric vehicles, rooftop PV, heat pumps, washing machines, refrigerators and dishwashers.
- Stochastic appliance-level profiles, EV availability and energy requirements, fixed-cycle start windows and heterogeneous minimum-savings thresholds.
- High technology penetration represents an illustrative winter electrification stress scenario, not a population forecast.
- Seed 42; 75 kVA operational limit; apparent-power proxy S = |P| / 0.93.

No original MATLAB code, historical household records or price data are distributed.

## Run locally

Python 3.10+ recommended. From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
jupyter lab
```

Open `notebooks/01_synthetic_load_profiles.ipynb`, `notebooks/02_household_optimization.ipynb`, `notebooks/03_market_control.ipynb` and `notebooks/04_integrated_control.ipynb` and select Run All to regenerate figures and summary CSV files in `results/`.

```python
from src.load_profiles import Config, generate_profiles
profiles = generate_profiles(Config(seed=42))
aggregate = profiles.aggregate()
```

For a complete end-to-end demonstration, run [Notebook 04](notebooks/04_integrated_control.ipynb) directly; it recomputes all four scenarios. The earlier notebooks explain each component separately.

| Notebook | Focus |
|---|---|
| [01](notebooks/01_synthetic_load_profiles.ipynb) | Synthetic profiles and baseline loading |
| [02](notebooks/02_household_optimization.ipynb) | Independent household price optimization |
| [03](notebooks/03_market_control.ipynb) | Iterative tariff coordination |
| [04](notebooks/04_integrated_control.ipynb) | Contract-limited direct control and comparative results |

## Household scheduling

A common synthetic hourly tariff drives independent household decisions. EV energy allocation and block-based thermal proxies solve bounded linear allocation exactly by filling the cheapest intervals. Washing machines and dishwashers use dynamic programming over discrete start times with chronological non-overlap. Household/device minimum savings thresholds are applied to full-horizon costs; devices not meeting their threshold retain baseline schedules. Heat pump and fridge flexibility preserves energy in disjoint two-hour and one-hour blocks, respectively, and does not model temperature or compressor switching constraints. No feeder limit is enforced in this stage. Costs use the same tariff for both cases and assume symmetric export valuation. Network metrics exclude the scheduling buffer; energy and cost metrics include it.

## Market coordination

The aggregator updates a shared tariff using signed loading pressure above a 65 kVA target, a blend of instantaneous and nine-interval smoothed signals, a diminishing step starting at EUR 0.05/kWh, and a positive tariff floor of EUR 0.04/kWh. Each update preserves the full-horizon mean tariff. Households reoptimize independently from their original preferences. Up to 20 updates are evaluated; the selected schedule minimizes observed full-horizon integrated overload, breaking ties by peak loading and common-reference cost. This heuristic does not guarantee convergence, welfare optimality or revenue neutrality. The full-horizon selection includes the buffer to discourage shifting congestion outside the evaluation week.

## Direct control

A centralized sparse MILP uses SciPy/HiGHS to reschedule EV and thermal proxy consumption while leaving base demand, PV and wet appliance cycles fixed. Reductions are allowed only at originally overloaded import intervals. The default illustrative contract allows 4 kW net household reduction, eight quarter-hour activations per day and four consecutive activations. Energy is recovered within each EV session or thermal block. Both network directions and the full horizon are constrained with overload slack. A weighted objective strongly penalizes overload, then interventions and reference energy cost; it is not lexicographic. A 60-second solver limit and 2% relative MIP gap are requested; solver status and gap are reported, and a feasible time-limited incumbent may be used. The market schedule is retained if no acceptable non-worsening solution is found. This is a centralized approximation of graceful degradation, not the original hierarchical device-selection algorithm. No compensation, comfort or switching wear model is included.

## Limitations and validation

The network proxy does not model power flow, voltage, phase imbalance, losses or reactive-power diversity. The 75 kVA threshold is an illustrative operational limit rather than a physical nameplate rating. Heat pump and refrigerator traces are simplified proxies, not thermal comfort models. The final buffer day permits overnight jobs; no pre-horizon jobs are initialized.

Automated tests cover synthetic profile consistency, household scheduling, tariff normalization and market candidate selection, and direct-control energy recovery and contract constraints. The uploaded local result summaries and intervention records were checked for energy balance, zero residual overload, and compliance with reported contract limits. Raw device schedules were not independently inspected. The single illustrative draw is not population-level validation. Results are simulated, not measured.

## Research foundation

Haque et al., “Integrating Direct and Indirect Load Control for Congestion Management in LV Networks,” *IEEE Transactions on Smart Grid*, vol. 10, no. 1, pp. 741–751, 2019. [DOI](https://doi.org/10.1109/TSG.2017.2751743).

This is a new illustrative implementation, not a numerical reproduction of the published study. No public code license has been selected.
