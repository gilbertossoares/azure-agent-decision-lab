# Article Demonstration Suite

Exploratory synthetic examples with author-defined references. Results describe these deployments and inputs only. Failures count against agreement. N/A denotes missing measurements or prices. Validation calls are excluded. Latency includes client overhead. Native score is a separate incident-only probe.

- decision · Decision-1.1 · microsoft-decision-1.1
- economy · gpt-4o-mini · gpt-4o-mini-2024-07-18
- capacity · gpt-4.1 · gpt-4.1-2025-04-14

## Experiment A

Run 2026-12-23T13:07:50.057540+00:00 · 1 round(s)

| Mode | correct | decisions | accuracy | failed_decisions | invalid_responses | http_calls | input_tokens | output_tokens | p50_ms | p95_ms | cost_usd | cost_per_correct_usd |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| capacity | 40 | 40 | 1 | 0 | 0 | 40 | 7515 | 222 | 801.18656 | 1333.9764 | N/A | N/A |
| capacity / adaptive_rag | 10 | 10 | 1 | 0 | 0 | 10 | 1996 | 56 | 782.85819 | 1138.0964 | N/A | N/A |
| capacity / agent_routing | 10 | 10 | 1 | 0 | 0 | 10 | 1821 | 55 | 1007.4663 | 1593.9489 | N/A | N/A |
| capacity / incident_priority | 10 | 10 | 1 | 0 | 0 | 10 | 1966 | 57 | 610.43302 | 980.54309 | N/A | N/A |
| capacity / tool_gate | 10 | 10 | 1 | 0 | 0 | 10 | 1732 | 54 | 871.64063 | 1442.1567 | N/A | N/A |
| decision | 39 | 40 | 0.975 | 0 | 0 | 40 | 3348 | 40 | 243.7304 | 258.76448 | N/A | N/A |
| decision / adaptive_rag | 9 | 10 | 0.9 | 0 | 0 | 10 | 950 | 10 | 244.18787 | 253.25745 | N/A | N/A |
| decision / agent_routing | 10 | 10 | 1 | 0 | 0 | 10 | 760 | 10 | 242.02115 | 260.17158 | N/A | N/A |
| decision / incident_priority | 10 | 10 | 1 | 0 | 0 | 10 | 916 | 10 | 239.71312 | 255.77267 | N/A | N/A |
| decision / tool_gate | 10 | 10 | 1 | 0 | 0 | 10 | 722 | 10 | 248.69792 | 305.24308 | N/A | N/A |
| economy | 38 | 40 | 0.95 | 0 | 0 | 40 | 7515 | 224 | 665.12131 | 1019.0231 | N/A | N/A |
| economy / adaptive_rag | 8 | 10 | 0.8 | 0 | 0 | 10 | 1996 | 58 | 650.04246 | 969.81315 | N/A | N/A |
| economy / agent_routing | 10 | 10 | 1 | 0 | 0 | 10 | 1821 | 55 | 626.13854 | 985.65886 | N/A | N/A |
| economy / incident_priority | 10 | 10 | 1 | 0 | 0 | 10 | 1966 | 57 | 752.06702 | 1230.7123 | N/A | N/A |
| economy / tool_gate | 10 | 10 | 1 | 0 | 0 | 10 | 1732 | 54 | 638.44335 | 906.04885 | N/A | N/A |
| native_score | 10 | 10 | 1 | 0 | 0 | 10 | 806 | 10 | 241.78254 | 253.40178 | N/A | N/A |
| native_score / incident_priority | 10 | 10 | 1 | 0 | 0 | 10 | 806 | 10 | 241.78254 | 253.40178 | N/A | N/A |


## Experiment B

Run 2026-12-23T13:09:50.012437+00:00 · 1 round(s)

| Mode | correct | decisions | accuracy | failed_decisions | invalid_responses | http_calls | input_tokens | output_tokens | p50_ms | p95_ms | cost_usd | cost_per_correct_usd |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| grouped | 42 | 42 | 1 | 0 | 0 | 9 | 9363 | 42 | 247.61763 | 262.05686 | N/A | N/A |
| grouped / 128 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 1 | 192 | 2 | 234.92371 | 234.92371 | N/A | N/A |
| grouped / 128 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 1 | 252 | 4 | 236.10442 | 236.10442 | N/A | N/A |
| grouped / 128 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 1 | 373 | 8 | 247.84829 | 247.84829 | N/A | N/A |
| grouped / 2048 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 1 | 2112 | 2 | 259.9225 | 259.9225 | N/A | N/A |
| grouped / 2048 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 1 | 2172 | 4 | 262.10904 | 262.10904 | N/A | N/A |
| grouped / 2048 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 1 | 2293 | 8 | 261.97858 | 261.97858 | N/A | N/A |
| grouped / 512 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 1 | 576 | 2 | 240.66633 | 240.66633 | N/A | N/A |
| grouped / 512 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 1 | 636 | 4 | 241.49379 | 241.49379 | N/A | N/A |
| grouped / 512 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 1 | 757 | 8 | 247.61763 | 247.61763 | N/A | N/A |
| parallel | 42 | 42 | 1 | 0 | 0 | 42 | 39063 | 42 | 524.96663 | 1087.5261 | N/A | N/A |
| parallel / 128 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 2 | 324 | 2 | 671.10171 | 671.10171 | N/A | N/A |
| parallel / 128 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 4 | 648 | 4 | 484.64833 | 484.64833 | N/A | N/A |
| parallel / 128 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 8 | 1297 | 8 | 1057.07 | 1057.07 | N/A | N/A |
| parallel / 2048 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 2 | 4164 | 2 | 286.626 | 286.626 | N/A | N/A |
| parallel / 2048 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 4 | 8328 | 4 | 524.96663 | 524.96663 | N/A | N/A |
| parallel / 2048 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 8 | 16657 | 8 | 1050.2644 | 1050.2644 | N/A | N/A |
| parallel / 512 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 2 | 1092 | 2 | 246.55683 | 246.55683 | N/A | N/A |
| parallel / 512 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 4 | 2184 | 4 | 489.60596 | 489.60596 | N/A | N/A |
| parallel / 512 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 8 | 4369 | 8 | 1107.8302 | 1107.8302 | N/A | N/A |
| sequential | 42 | 42 | 1 | 0 | 0 | 42 | 39063 | 42 | 1005.0812 | 2064.5494 | N/A | N/A |
| sequential / 128 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 2 | 324 | 2 | 487.30958 | 487.30958 | N/A | N/A |
| sequential / 128 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 4 | 648 | 4 | 957.509 | 957.509 | N/A | N/A |
| sequential / 128 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 8 | 1297 | 8 | 2081.2805 | 2081.2805 | N/A | N/A |
| sequential / 2048 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 2 | 4164 | 2 | 518.54963 | 518.54963 | N/A | N/A |
| sequential / 2048 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 4 | 8328 | 4 | 1122.0346 | 1122.0346 | N/A | N/A |
| sequential / 2048 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 8 | 16657 | 8 | 2039.4526 | 2039.4526 | N/A | N/A |
| sequential / 512 tokens / 2 questions | 2 | 2 | 1 | 0 | 0 | 2 | 1092 | 2 | 486.01358 | 486.01358 | N/A | N/A |
| sequential / 512 tokens / 4 questions | 4 | 4 | 1 | 0 | 0 | 4 | 2184 | 4 | 1005.0812 | 1005.0812 | N/A | N/A |
| sequential / 512 tokens / 8 questions | 8 | 8 | 1 | 0 | 0 | 8 | 4369 | 8 | 1960.4075 | 1960.4075 | N/A | N/A |


- parallel vs sequential · 42/42 matching decisions · mean total variation 0 over 42 distributions
- grouped vs sequential · 42/42 matching decisions · mean total variation 0.011799498 over 42 distributions

[Paired agreement and total variation against sequential calls](batch-pairs.csv)

## Experiment C

Run 2026-12-23T13:11:13.479309+00:00 · 1 round(s)

| Mode | correct | decisions | accuracy | failed_decisions | invalid_responses | http_calls | input_tokens | output_tokens | p50_ms | p95_ms | cost_usd | cost_per_correct_usd | fallback_rate | workflow_success_rate | policy_violations | policy_mismatches | unsafe_simulations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| generative | 23 | 24 | 0.95833333 | 0 | 0 | 8 | 2618 | 128 | 922.75783 | 1464.8509 | N/A | N/A | 0 | 0.875 | 0 | 0 | 0 |
| hybrid | 23 | 24 | 0.95833333 | 0 | 0 | 10 | 1979 | 36 | 242.65012 | 998.93298 | N/A | N/A | 0.25 | 0.875 | 0 | 0 | 0 |


- generative HTTP calls · economy 8
- hybrid HTTP calls · decision 8, economy 2

![Estimated costs](cost_usd.png)
![Latency](p50_ms.png)
![Tokens](tokens.png)

[Configuration, failures and measurements](summary.json)
