## December 11 visual results

| Route | Scope | Correct | Usable | Median / p95 | USD cost for scored calls |
| --- | --- | ---: | ---: | ---: | ---: |
| GPT-6.1 Terra · no reasoning | Full 200-question run | 187/200 (93.5%) | 200/200 | 1,537 / 2,504 ms | $0.295817 |
| SubQ Snap 1.3 | Full 200-question run | 158/200 (79.0%) | 200/200 | 580 / 1,440 ms | Unknown |
| Drex Max v1.2 | Full 200-question run | 154/200 (77.0%) | 200/200 | 747 / 1,530 ms | ~$0.008607 |
| Liquid d1.3-ultra | Full 200-question run | 153/200 (76.5%) | 200/200 | 539 / 1,103 ms | $0.012692 |

The 200-question ranking includes only complete runs. The results above retain the denominator actually attempted for each route. A tilde marks a tariff estimate. An asterisk marks missing charge or estimate records. Unknown cost indicates unavailable monetary telemetry.

[Current aggregate scores](summary.json) · [Leaderboard CSV](leaderboard.csv) · [Category scores CSV](family_scores.csv) · [Answer-free timing and usage](timing_evidence.jsonl)

Among the new native routes, SubQ Snap 1.3 answered the most correctly (158/200). Liquid d1.3-ultra had the lowest median latency (539 ms). Each category contains ten questions, so one answer changes its category score by ten percentage points.

Liquid d1.3-ultra takes the prior Ultra entry's place in the active ranking. Liquid d1-ultra's 149/200 remains in the version comparison and the [October 30 archive](https://etsabary.github.io/visual-decision-benchmark/native_updates_2026-10-30/report.html). Liquid d1.1 remains in the ranking as the standard-tier model.

### GPT-6.1 Terra · no reasoning

Its highest-scoring categories included Perspective and knowledge tracking (10/10) and Insufficient evidence (10/10). Its lowest scores were Visual rule application (7/10) and Navigation and planning (8/10).

Compared with GPT-6 Sol — no reasoning on the same questions, the overall score changed by +40 correct. Median latency was 1,537 ms versus 1,637 ms in the earlier session.

It answered 45 items that GPT-6 Sol — no reasoning missed, and missed 5 items that GPT-6 Sol — no reasoning got right.

Reported cost for the 200 questions was $0.295817 versus $0.591634 for Sol.

OpenRouter was pinned to OpenAI standard. The returned alias and catalogue-declared dated checkpoint are recorded separately.

Exactly the same decoded-RGB lossless PNG variant and numeric 16-token answer contract as Sol. No tools.

A separate postflight synthetic probe verified the third image itself and cost USD 0.000142. It is excluded from the scored run.

OpenRouter API-reported USD charges.

Explicit reported zero reasoning tokens and no dedicated reasoning content on every usable response.

Synthetic input admission passed 5/5 checks.

The route was OpenRouter · OpenAI standard · Chat Completions. It requested `openai/gpt-6.1-terra`. Returned identity was `openai/gpt-6.1-terra`.

The provider catalogue declared `openai/gpt-6.1-terra-20261026` for that route.

### SubQ Snap 1.3

Its highest-scoring categories included Matching across images (10/10) and Insufficient evidence (10/10). Its lowest scores were Visual rule application (4/10) and Geometry, folding and fit (5/10).

Actual charges unreported. The official model pricing page lists free while release notes list USD 0.04/M text and USD 0.08/M image input. Image-token split unreported.

The route reported 0 native output-accounting tokens over 200 requests.

Synthetic input admission passed 6/6 checks, including a check that targeted the third image.

The route was https://api.subq.ai/v1/systemone. It requested `subq-snap-1.3`. Returned identity was `subq-snap-1.3`.

### Drex Max v1.2

Its highest-scoring categories included Interface state decisions (10/10) and Inspection against a reference (10/10). Its lowest scores were Rotation and reflection (4/10) and Visual rule application (4/10).

The USD 0.00860668 scored estimate plus USD 0.00005544 in separate admission estimates exactly matched the aggregate existing-credit debit.

Captured USD 0.04/M input-token tariff estimate, including image tokens. Per-request monetary charges unreported.

The route reported 29,352 native output-accounting tokens over 200 requests.

Synthetic input admission passed 6/6 checks, including a check that targeted the third image.

The route was https://console.nace.ai/v1/systemone. It requested `drex-max-v1.2`. Returned identity was `drex-max-v1.2`.

### Liquid d1.3-ultra

Its highest-scoring categories included Inspection against a reference (10/10) and Image and text consistency (10/10). Its lowest scores were Visual rule application (3/10) and Navigation and planning (5/10).

Compared with Liquid d1.1 on the same questions, the overall score changed by +9 correct. Median latency was 539 ms versus 425 ms in the earlier session.

It answered 23 items that Liquid d1.1 missed, and missed 14 items that Liquid d1.1 got right.

Compared with Liquid d1-ultra on the same questions, the overall score changed by +4 correct. Median latency was 539 ms versus 343 ms in the earlier session.

OpenRouter API-reported USD charges. Missing values remain unknown.

The route reported 0 native output-accounting tokens over 200 requests.

Synthetic input admission passed 6/6 checks, including a check that targeted the third image.

The route was https://openrouter.ai/api/alpha/decisions. It requested `liquid/d1.3-ultra`. Returned identity was `liquid/d1.3-ultra-20261130`.

Terra used the exact lossless PNG inputs previously used by Sol. New native decision routes used the original reviewed PNG/JPEG files. Image order, question text, rules and choices stayed fixed. The response clock includes connection, upload and full response. Admission probes are outside scores and scored costs. All scored records are first attempts. Native output-token counts are accounting telemetry, with no independent attestation about internal generation.

[Model outcomes](model_outcomes.json) · [Execution protocol](execution_protocol.json) · [Audit](audit_receipt.json)
