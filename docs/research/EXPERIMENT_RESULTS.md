# Controlled synthetic comparisons — recorded results

Protocol `d6892a007e2c91a747a67043d186d787f0542aee24ae2afbdadf3f2eababfd1a`: 540/540 runs completed; 0 failed. Ten seeds per policy/scenario. Total wall time 22.182 s, including 4.133 s of aggregation. Python 3.15.2, Darwin arm64. A separate bounded scaling measurement ran concurrently; wall times are exploratory, with uncontrolled scheduling.

All observations are simulated numerical assessment outcomes. These results do not show generated-code quality, neural training, student improvement, novelty or superiority to coding models.

## Forecast and calibration comparison

| Scenario | Policy | Brier mean | Log loss mean | Reference MAE mean | 95% interval coverage | Abstention |
|---|---|---:|---:|---:|---:|---:|
| contaminated | beta_naive_v1 | 0.2576 | 0.7096 | 0.1275 | 0.7667 | 0.1333 |
| contaminated | beta_uncapped_v1 | 0.2576 | 0.7096 | 0.1275 | 0.7667 | 0.1333 |
| contaminated | empirical_add_one_v1 | 0.2639 | 0.7245 | 0.1279 | 0.7667 | 0.1333 |
| contaminated | grid_difficulty_v1 | 0.2576 | 0.7096 | 0.1275 | 0.7667 | 0.1333 |
| contaminated | grid_discount_v1 | 0.2463 | 0.6854 | 0.1260 | 1.0000 | 0.4667 |
| contaminated | grid_noise_v1 | 0.2462 | 0.6851 | 0.1265 | 0.9667 | 0.4667 |
| correlated_repeats | beta_naive_v1 | 0.2415 | 0.6765 | 0.0808 | 1.0000 | 1.0000 |
| correlated_repeats | beta_uncapped_v1 | 0.2617 | 0.7396 | 0.1092 | 0.9000 | 0.3000 |
| correlated_repeats | empirical_add_one_v1 | 0.2460 | 0.6883 | 0.0800 | 1.0000 | 1.0000 |
| correlated_repeats | grid_difficulty_v1 | 0.2415 | 0.6765 | 0.0808 | 1.0000 | 1.0000 |
| correlated_repeats | grid_discount_v1 | 0.2417 | 0.6767 | 0.0818 | 1.0000 | 1.0000 |
| correlated_repeats | grid_noise_v1 | 0.2415 | 0.6765 | 0.0808 | 1.0000 | 1.0000 |
| drift | beta_naive_v1 | 0.2586 | 0.7135 | 0.2086 | 0.5667 | 0.1333 |
| drift | beta_uncapped_v1 | 0.2586 | 0.7135 | 0.2086 | 0.5667 | 0.1333 |
| drift | empirical_add_one_v1 | 0.2642 | 0.7289 | 0.2100 | 0.5667 | 0.1333 |
| drift | grid_difficulty_v1 | 0.2586 | 0.7135 | 0.2086 | 0.5667 | 0.1333 |
| drift | grid_discount_v1 | 0.2564 | 0.7085 | 0.1952 | 0.6000 | 0.1333 |
| drift | grid_noise_v1 | 0.2586 | 0.7135 | 0.2086 | 0.5667 | 0.1333 |
| heterogeneous_difficulty | beta_naive_v1 | 0.2021 | 0.5942 | 0.2269 | 0.3333 | 0.5667 |
| heterogeneous_difficulty | beta_uncapped_v1 | 0.2021 | 0.5942 | 0.2269 | 0.3333 | 0.5667 |
| heterogeneous_difficulty | empirical_add_one_v1 | 0.2017 | 0.5957 | 0.2397 | 0.3333 | 0.5667 |
| heterogeneous_difficulty | grid_difficulty_v1 | 0.1935 | 0.5798 | 0.0690 | 0.9667 | 0.3667 |
| heterogeneous_difficulty | grid_discount_v1 | 0.1934 | 0.5797 | 0.0692 | 0.9667 | 0.3667 |
| heterogeneous_difficulty | grid_noise_v1 | 0.1935 | 0.5798 | 0.0690 | 0.9667 | 0.3667 |
| imbalanced | beta_naive_v1 | 0.1920 | 0.5725 | 0.0993 | 0.9667 | 0.7000 |
| imbalanced | beta_uncapped_v1 | 0.1920 | 0.5725 | 0.0993 | 0.9667 | 0.7000 |
| imbalanced | empirical_add_one_v1 | 0.1926 | 0.5761 | 0.1039 | 0.9667 | 0.8000 |
| imbalanced | grid_difficulty_v1 | 0.1920 | 0.5725 | 0.0993 | 0.9333 | 0.6333 |
| imbalanced | grid_discount_v1 | 0.1922 | 0.5726 | 0.1007 | 0.9667 | 0.7333 |
| imbalanced | grid_noise_v1 | 0.1920 | 0.5725 | 0.0993 | 0.9333 | 0.6333 |
| stationary | beta_naive_v1 | 0.2362 | 0.6655 | 0.0678 | 0.9667 | 0.3000 |
| stationary | beta_uncapped_v1 | 0.2362 | 0.6655 | 0.0678 | 0.9667 | 0.3000 |
| stationary | empirical_add_one_v1 | 0.2398 | 0.6754 | 0.0667 | 0.9667 | 0.3000 |
| stationary | grid_difficulty_v1 | 0.2362 | 0.6655 | 0.0678 | 0.9667 | 0.3000 |
| stationary | grid_discount_v1 | 0.2360 | 0.6651 | 0.0702 | 0.9667 | 0.3000 |
| stationary | grid_noise_v1 | 0.2362 | 0.6655 | 0.0678 | 0.9667 | 0.3000 |
| wrong_difficulty | beta_naive_v1 | 0.2145 | 0.6204 | 0.2217 | 0.3667 | 0.4000 |
| wrong_difficulty | beta_uncapped_v1 | 0.2145 | 0.6204 | 0.2217 | 0.3667 | 0.4000 |
| wrong_difficulty | empirical_add_one_v1 | 0.2155 | 0.6253 | 0.2309 | 0.3667 | 0.4000 |
| wrong_difficulty | grid_difficulty_v1 | 0.2417 | 0.6795 | 0.3522 | 0.3000 | 0.5333 |
| wrong_difficulty | grid_discount_v1 | 0.2429 | 0.6819 | 0.3482 | 0.3000 | 0.5667 |
| wrong_difficulty | grid_noise_v1 | 0.2417 | 0.6795 | 0.3522 | 0.3000 | 0.5333 |

Primary scores use the same first-independent-group mask across policies. Repeated-attempt scores remain in raw records but are not falsely treated as independent. Brier/log loss evaluate observed response forecasts; reference MAE/coverage evaluate the common simulator-only reference probability. Context-unaware baselines estimate label rates on heterogeneous/noisy tasks, so reference coverage there measures misspecification, not calibration of an identical estimand.

## Assessment comparison

| Scenario | Policy | Noise-only chosen | Mean cost | Reference MAE | Expected information (nats) |
|---|---|---:|---:|---:|---:|
| balanced | information_per_cost_v1 | 0.0000 | 12.0000 | 0.1400 | 1.0235 |
| balanced | largest_uncertainty_v1 | 0.0000 | 12.0000 | 0.1321 | 1.0183 |
| balanced | predictive_entropy_v1 | 0.0000 | 12.0000 | 0.1193 | 0.9633 |
| balanced | random_v1 | 0.0000 | 12.0000 | 0.1085 | 1.0139 |
| cost_tradeoff | information_per_cost_v1 | 0.0000 | 12.0000 | 0.1501 | 0.3998 |
| cost_tradeoff | largest_uncertainty_v1 | 12.0000 | 11.4000 | 0.1244 | 0.2825 |
| cost_tradeoff | predictive_entropy_v1 | 12.0000 | 11.4000 | 0.1378 | 0.2914 |
| cost_tradeoff | random_v1 | 4.6000 | 11.9200 | 0.1208 | 0.3155 |
| noisy_tv | information_per_cost_v1 | 0.0000 | 12.0000 | 0.1117 | 1.0231 |
| noisy_tv | largest_uncertainty_v1 | 12.0000 | 12.0000 | 0.1667 | 0.0000 |
| noisy_tv | predictive_entropy_v1 | 12.0000 | 12.0000 | 0.1667 | 0.0000 |
| noisy_tv | random_v1 | 2.9000 | 12.0000 | 0.1306 | 0.8183 |

## Interpretation and negative outcomes

- Clean stationary data: the exact Beta reference and grid candidate have essentially matching Brier/reference error. Additional machinery is not established as useful here.
- Known heterogeneous difficulties: the anchored grid reduces reference-probability error relative to unconditioned label-rate baselines. This depends on independently supplied difficulty and model assumptions; it is not evidence of novel mathematics.
- Wrong difficulty labels: the grid is substantially worse. Bad anchors can yield confident erroneous profiles. Do not operationally enable difficulty adjustment without calibrated anchors.
- Contamination: grid_noise versus grid_difficulty is a matched-grid/prior/difficulty ablation of the declared observation channel. Reliability is supplied by the simulator, not inferred from surprise.
- Correlated repeats: beta_uncapped is an intentionally misspecified negative control. Shared grouping prevents multiple contributions; effective counts and actual raw attempts are recorded separately.
- Drift: geometric discounting is a generalized filter, not stationary exact Bayes. Per-seed adaptation delays/never-reached outcomes are in raw records. There is no change detector or change-alarm calibration.
- Noisy-TV: information-per-cost chose zero noise-only candidates on all ten seeds. Entropy-only and largest-uncertainty chose twelve each; random selection averaged 2.9. This is a controlled likelihood test, not proof of global optimality.

## What ships

| Context | Operational choice | Reason |
|---|---|---|
| Clean exchangeable verified reference tasks | beta_reference_v1 | Exact integer conjugacy, low cost, interpretable uncertainty |
| Independently anchored difficulty/known contamination | grid_noise_v1, experimental | Numerically validated but sensitive to incorrect metadata/model assumptions |
| Suspected regime change | grid_discount_v1, experimental opt-in | Provisional event-scale discount; no validated alarm/causal model |
| Unknown/noisy/multiskill/incompatible/protected evidence | Abstain or retain audit only | No invented precision, individual attribution or leakage |

## Reproducibility and uncertainty

Raw runs, calibration bins, first-decision observations, per-skill intervals, drift delays, costs and failed-run counts are in `backend/knowledge_base/experiments/results-v1/raw_runs.jsonl`. `summary.json` includes every policy/scenario, seed bootstrap intervals and seed-paired differences. Bootstrap intervals resample ten independent seed runs 1,000 times; they are approximate and are not significance claims. No favorable seed was removed.

The frozen manifest was written before final runs. Development smoke checks used seed 1; final seeds are 1001–1010. No mathematical hyperparameter was adjusted after reading these results. Source hashes are recorded alongside the results. A future tuned revision needs a new manifest and fresh evaluation seeds.

Measured scaling is in `backend/knowledge_base/experiments/scaling-v1.json`. It records three repetitions for 100/300/1000 grid updates and 8/24/64 candidates, plus Python-traced allocation for sixteen states. These are engine measurements on this development machine, not portable hardware constants or neural-model throughput.
