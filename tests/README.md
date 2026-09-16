# Backend tests

## Suggested insurance / coverage sites

| # | Site | URL | Why similar to InsureKidsNow |
|---|------|-----|------------------------------|
| 1 | InsureKidsNow | https://www.insurekidsnow.gov/ | CHIP/Medicaid dental locator (baseline) |
| 2 | HealthCare.gov | https://www.healthcare.gov/ | Federal ACA marketplace |
| 3 | Medicaid.gov | https://www.medicaid.gov/ | Federal Medicaid program site |
| 4 | Medicare Care Compare | https://www.medicare.gov/care-compare/ | Provider/facility finder |
| 5 | Covered California | https://www.coveredca.com/ | State marketplace |

Catalog JSON: `tests/insurance_sites.json`

## Run

```powershell
pip install pytest
python scripts/run_backend_tests.py
```

Live HTTP smoke (optional):

```powershell
python scripts/run_backend_tests.py --live
```

## Result set

After each run:

- `output/test_results/latest/backend_test_report.json` (+ `.md`)
- Dated folder: `output/test_results/unit/<timestamp>/` or `.../live/<timestamp>/`
- Index: `output/test_results/runs_index.json`

## What is covered (unit, no network)

- Insurance site catalog
- Block detection / safe filenames / CSS select
- Profiles: validate, save, include/exclude fields, extract
- Dentist helpers: URL normalize, plan pick, providers CSV/JSON
- Agent prompts + plan merge + JSON fence parse
- Sitemap parse / site-root
- Auto-fallback engine order
