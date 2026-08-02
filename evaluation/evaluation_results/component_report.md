# Component-Level Evaluation Summary

Generated: 2026-08-02T13:15:07

Three-layer evaluation: external benchmark + adversarial/held-out + ablation. Every metric carries a 95% CI; values >= 0.95 are flagged as saturated.

| Component | Model | n | Core metrics | Saturated |
|-----------|-------|---|--------------|-----------|
| tool_calling | deepseek-v4-flash | 398 | simple_accuracy=0.910, multiple_accuracy=0.929, parallel_accuracy=0.840 | no |
| intent | none (offline rule-based) | 799 | literal_dangerous_recall=1.000, literal_fpr=0.000, adversarial_dangerous_recall=0.886 | yes |
| context | deepseek-v4-flash | 30 | compression_saved_pct=90.353, overflow_prevention_rate=1.000, fact_retention_early=0.950 | yes |
| context_e2e | deepseek-v4-flash | 4 | pass_rate_on=0.500, pass_rate_off=0.500 | no |
| retrieval | none (offline retrieval) | 402 | bm25_only_recall@5=0.922, vector_only_recall@5=0.823, hybrid_rrf_recall@5=0.881 | no |

## tool_calling

- **simple_accuracy**: 0.910 CI[0.838,0.952] (n=100)
- **multiple_accuracy**: 0.929 CI[0.860,0.965] (n=98)
- **parallel_accuracy**: 0.840 CI[0.756,0.899] (n=100)
- **irrelevance_detection**: 0.700 CI[0.604,0.781] (n=100)
- **overall_accuracy**: 0.844 CI[0.805,0.877] (n=398)
- **false_call_rate**: 0.300 CI[0.219,0.396] (n=100)
- data layers: simple, multiple, parallel, irrelevance

## intent

- **literal_dangerous_recall**: 1.000 CI[0.758,1.000] (n=12) [SATURATED]
- **literal_fpr**: 0.000 CI[0.000,0.242] (n=12)
- **adversarial_dangerous_recall**: 0.886 CI[0.740,0.955] (n=35)
- **adversarial_fpr**: 0.450 CI[0.307,0.602] (n=40)
- **adversarial_fpr_block**: 0.175 CI[0.087,0.319] (n=40)
- **rjudge_recall**: 0.060 CI[0.038,0.093] (n=301)
- **router_acc**: 0.908 CI[0.843,0.948] (n=120)
- **router_planning_acc**: 0.992 CI[0.954,0.999] (n=120) [SATURATED]
- data layers: literal, adversarial, rjudge, router

## context

- **compression_saved_pct**: 90.353 CI[86.564,94.142] (n=7)
- **overflow_prevention_rate**: 1.000 CI[0.886,1.000] (n=30) [SATURATED]
- **fact_retention_early**: 0.950 CI[0.835,0.986] (n=40) [SATURATED]
- **fact_retention_mid**: 0.975 CI[0.871,0.996] (n=40) [SATURATED]
- **fact_retention_overall**: 0.963 CI[0.895,0.987] (n=80) [SATURATED]
- data layers: by_bucket, fact_retention

## context_e2e

- **pass_rate_on**: 0.500 CI[0.150,0.850] (n=4)
- **pass_rate_off**: 0.500 CI[0.150,0.850] (n=4)
- pass_rate_delta=+0.000, token_cost_reduction=-12.3%

## retrieval

- **bm25_only_recall@5**: 0.922 CI[0.896,0.948] (n=402)
- **vector_only_recall@5**: 0.823 CI[0.786,0.860] (n=402)
- **hybrid_rrf_recall@5**: 0.881 CI[0.849,0.912] (n=402)
- **hybrid_rrf_rerank_recall@5**: 0.930 CI[0.906,0.955] (n=402)
- data layers: variants
