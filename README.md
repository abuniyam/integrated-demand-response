# Integrated Demand Response for Distribution Network Congestion Management

**Stage 3 — Market-based congestion management**

A reproducible Python demonstration of hierarchical demand response, inspired by [Haque et al., IEEE Transactions on Smart Grid (2019)](https://doi.org/10.1109/TSG.2017.2751743).

The project investigates how independent household cost minimization, congestion-responsive prices and contractual direct load control interact under a shared network constraint. Independent household scheduling and iterative congestion-responsive tariffs are implemented; contractual direct control is planned.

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

Open `notebooks/01_synthetic_load_profiles.ipynb`, `notebooks/02_household_optimization.ipynb` and `notebooks/03_market_control.ipynb` and select Run All to regenerate figures and summary CSV files in `results/`.

```python
from src.load_profiles import Config, generate_profiles
profiles = generate_profiles(Config(seed=42))
aggregate = profiles.aggregate()
```

## Data interface

- `power`: device arrays shaped (households, intervals), in kW; PV is negative.
- `net`: signed sum of device arrays.
- `time`: interval-start timestamps in illustrative timezone-free model time.
- `ev_sessions`: household, arrival, exclusive departure, energy in kWh, charger power and preferred start.
- `cycles`: household, appliance, preferred/earliest/latest start (latest inclusive), and ordered cycle powers. Stage 2 preserves chronological order and prevents overlapping same-device jobs.
- `households`: ownership, effective powers and minimum savings fractions.
- `aggregate()` and `energy_summary()`: evaluation horizon only by default.

## Household scheduling

A common synthetic hourly tariff drives independent household decisions. EV energy allocation and block-based thermal proxies solve bounded linear allocation exactly by filling the cheapest intervals. Washing machines and dishwashers use dynamic programming over discrete start times with chronological non-overlap. Household/device minimum savings thresholds are applied to full-horizon costs; devices not meeting their threshold retain baseline schedules. Heat pump and fridge flexibility preserves energy in disjoint two-hour and one-hour blocks, respectively, and does not model temperature or compressor switching constraints. No feeder limit is enforced in this stage. Costs use the same tariff for both cases and assume symmetric export valuation. Network metrics exclude the scheduling buffer; energy and cost metrics include it.

## Market coordination

The aggregator updates a shared tariff using signed loading pressure above a 65 kVA target, a blend of instantaneous and nine-interval smoothed signals, a diminishing step starting at EUR 0.05/kWh, and a positive tariff floor of EUR 0.04/kWh. Each update preserves the full-horizon mean tariff. Households reoptimize independently from their original preferences. Up to 20 updates are evaluated; the selected schedule minimizes observed full-horizon integrated overload, breaking ties by peak loading and common-reference cost. This heuristic does not guarantee convergence, welfare optimality or revenue neutrality. The full-horizon selection includes the buffer to discourage shifting congestion outside the evaluation week.

## Baseline and independent price response

Default seed 42, as executed locally:

| Metric | Uncontrolled | Price optimized |
|---|---:|---:|
| Net energy (full horizon, kWh) | 6732.53 | 6732.53 |
| Net energy cost (full horizon, EUR) | 1374.02 | 1121.48 |
| Peak loading (kVA) | 97.95 | 223.30 |
| Congestion duration (h) | 11.75 | 12.75 |
| Integrated overload (kVAh) | 88.22 | 746.58 |

The example demonstrates synchronization under common price signals; it is an illustrative stress case, not measured network behavior.

## Limitations and validation

The network proxy does not model power flow, voltage, phase imbalance, losses or reactive-power diversity. The 75 kVA threshold is an illustrative operational limit rather than a physical nameplate rating. Heat pump and refrigerator traces are simplified proxies, not thermal comfort models. The final buffer day permits overnight jobs; no pre-horizon jobs are initialized.

Tests check reproducibility, dimensions, signs, aggregation, EV energy and power limits, fixed appliance cycles, and zero technology penetration. The single illustrative draw is not population-level validation. Results are simulated, not measured.

## Roadmap

1. Synthetic load generator and baseline metrics (complete).
2. Household-level cost minimization (complete).
3. Congestion-responsive tariff adjustment and household reoptimization (current).
4. Contractual direct control and appliance rescheduling.
5. Comparative assessment of congestion, cost and energy delivery.

## Research foundation

Haque et al., “Integrating Direct and Indirect Load Control for Congestion Management in LV Networks,” *IEEE Transactions on Smart Grid*, vol. 10, no. 1, pp. 741–751, 2019. [DOI](https://doi.org/10.1109/TSG.2017.2751743).

This is a new illustrative implementation, not a numerical reproduction of the published study. No public code license has been selected.
