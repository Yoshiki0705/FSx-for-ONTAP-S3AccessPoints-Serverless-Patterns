# OPS3: Tiering Optimizer

🌐 **Language / 言語**: [日本語](README.md) | English

---

## Overview

Analyzes FSx for ONTAP volume tiering policies and recommends optimal
FabricPool configuration (policy + cooling period) with cost savings estimates.

**References**:
- [Volume data tiering (AWS Docs)](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-data-tiering.html)
- [Best practices for enterprise deployments](https://docs.aws.amazon.com/prescriptive-guidance/latest/fsx-ontap-enterprise-deployment/best-practices.html)
- [How a customer reduced storage TCO by 28%](https://aws.amazon.com/blogs/storage/how-a-customer-reduced-storage-tco-by-28-with-amazon-fsx-for-netapp-ontap/)

## Recommendation Logic

| Current Policy | Condition | Recommendation |
|:--------------:|-----------|----------------|
| `none` | — | Change to `auto` (31-day cooling) |
| `snapshot-only` | Capacity Pool > 50 GB | Upgrade to `auto` |
| `auto` | cooling > 14 days & Pool > 100 GB | Reduce cooling to 14 days |
| `all` | — | No recommendation (max tiering) |

> This tool recommends the tiering policy and cooling period; how reads restore cold data to
> SSD is controlled separately by `cloud-retrieval-policy`, covered in
> the [Volume storage capacity](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-storage-capacity.html) page of the FSx for ONTAP user guide, and compared in the Hub's
> [tiering policy comparison](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/tiering-policies.md) (Japanese).

## Cost Estimate

| Tier | Price (ap-northeast-1) |
|------|:----------------------:|
| SSD | ~$0.125/GB/month |
| Capacity Pool | ~$0.021/GB/month |
| **Savings** | **~$0.104/GB/month** |

## Output

### CloudWatch custom metrics (namespace: `FSxOps`)

| Metric | Unit | Meaning |
|--------|:----:|---------|
| `TieringPotentialSavingsUSD` | None | Estimated monthly saving from a policy change |
| `TieringRecommendationCount` | Count | Number of recommendations produced |

### S3 report

Carries a `data_classification` field (default `INTERNAL`, overridable via the
`DATA_CLASSIFICATION` environment variable).

## Success Metrics

| Outcome | Metric | Target | Human Review |
|---------|--------|--------|:------------:|
| Cold data tiered | Share of capacity on the Capacity Pool tier | Trending up | ✅ |
| Cost reduction | Realised share of `TieringPotentialSavingsUSD` | 70% or more of the estimate | ✅ |
| Policy coverage | Volumes still on policy `none` | 0 | ✅ |
| Execution stability | Workflow success rate | > 99% | — |
| Latency impact | Read latency after tiering | Within business requirements | ✅ |

> **What the estimate is**: the saving is calculated from the unit prices supplied
> as template parameters and the current Capacity Pool footprint. It is not an AWS
> billing figure, and the volume actually tiered depends on access patterns and the
> cooling period, so the outcome will differ from the estimate.

## Testing

```bash
python3 -m pytest operations/tiering-optimizer/tests/ -v
```

## Governance Note

Tiering policy changes are reversible, but changing to policy=all moves all user
data to the capacity pool tier, increasing read latency to tens of milliseconds.
Test in non-production before applying to production workloads.

---

<!-- playbook-reading:start -->
## Read before going to production

How the constraints that surface after deploying translate into design decisions is covered in the [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook). The same content in two places means the copy that stops being updated outlives the one that was corrected.

- [Operate](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/05-operate) — where the decisions concentrate for this pattern
- [Performance](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/performance) — read next
- [Build](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — run through before production (every pattern)
<!-- playbook-reading:end -->
