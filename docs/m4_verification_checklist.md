# M4 Scheme Verification Checklist

Audit checklist for flipping `"verification_status"` from `"unverified"` to `"verified"` across all 10 West Bengal and Central welfare scheme rule JSONs.

> **2026 Policy Alerts:** Review **Lakshmir Bhandar → Annapurna Yojana** (effective 1 June 2026) and **Ayushman Bharat PM-JAY WB rollout** (implemented August 2026) before marking those two rules as `verified`.

---

## West Bengal State Schemes

- [ ] **Kanyashree Prakalpa** (`kanyashree_prakalpa`)
  - **Eligibility:** WB resident girl, unmarried, enrolled in Class VIII+ / equivalent; K1 annual scholarship ages **13–18**; K2 one-time grant (**₹25,000**) ages **18–19**; family annual income **≤ ₹1,20,000**.
  - **Exclusions / Edge Cases:** Income limit waived for specially-abled (≥40%), JJ Act home residents, or girls who lost both parents; bank account in applicant's own name required.
  - **Source:** `myscheme.gov.in` (`wbkanyashree`)

- [ ] **Rupashree Prakalpa** (`rupashree_prakalpa`)
  - **Eligibility:** One-time **₹25,000** marriage grant; WB resident; bride **≥ 18**, groom **≥ 21**; bride's family annual income **≤ ₹1.5 lakh**.
  - **Exclusions / Edge Cases:** First marriage only; apply at least 30 days before marriage; groom's income certificate not required.
  - **Source:** Rupashree WB Official Portal

- [ ] **Yuvasree Prakalpa** (`yuvasree_prakalpa`)
  - **Eligibility:** **₹1,500/month** unemployment aid; WB resident; unemployed; enrolled in Employment Bank; **Class 8 pass+**; age **18–45** (as of April 1).
  - **Exclusions / Edge Cases:** Only one member per family; cannot have availed another government self-employment financial assistance or loan.
  - **Source:** `employmentbankwb.gov.in` / `myscheme.gov.in`

- [ ] **Lakshmir Bhandar / Annapurna Yojana** (`lakshmir_bhandar`)
  - **2026 Update:** Replaced by **Annapurna Yojana** (**₹3,000/month** DBT from **1 June 2026**); existing eligible Lakshmir Bhandar beneficiaries are migrated automatically.
  - **Eligibility:** WB resident women aged **25–60** with an Aadhaar-linked bank account in their own name.
  - **Exclusions / Edge Cases:** Excludes income-tax payers, permanent government employees, and regular government pensioners. Confirm whether M4 should rename or alias `lakshmir_bhandar` to `annapurna_yojana`.
  - **Source:** `myscheme.gov.in/schemes/aywb` / `socialsecurity.wb.gov.in`

---

## Central Government Schemes

- [ ] **PM-KISAN** (`pm_kisan`)
  - **Eligibility:** Landholding farmer families; **eKYC mandatory**.
  - **Exclusions / Edge Cases:** Withheld/excluded if land acquired after **01-02-2019** or if more than one family member receives benefits.
  - **Source:** `pmkisan.gov.in`

- [ ] **Ayushman Bharat PM-JAY** (`ayushman_bharat_pmjay`)
  - **2026 WB Update:** Implemented in West Bengal from **August 16, 2026** (**₹5 lakh/family/year** cashless cover), integrating with the **Swasthya Sathi** database (eligible SECC/priority households receive PM-JAY; others continue under MMSBY). Also covers senior citizens **70+** (Ayushman Vay Vandana Card).
  - **Exclusions / Edge Cases:** Verify Swasthya Sathi convergence rules in the rule JSON.
  - **Source:** `beneficiary.nha.gov.in`

- [ ] **Atal Pension Yojana (APY)** (`atal_pension_yojana`)
  - **Eligibility:** Bank account holders aged **18–40**; guaranteed monthly pension ₹1,000–₹5,000 after age 60.
  - **Exclusions / Edge Cases:** **Income-tax payers are excluded**; entry strictly blocked above age 40.
  - **Source:** `pib.gov.in` (Ministry of Finance)

- [ ] **PMJJBY** (`pmjjby`)
  - **Eligibility:** Life insurance cover for participating bank account holders.
  - **Exclusions / Edge Cases:** Verify current age window, annual premium, and lien period against latest Jan Suraksha circular.
  - **Source:** `pib.gov.in` (Ministry of Finance)

- [ ] **PMSBY** (`pmsby`)
  - **Eligibility:** Accident insurance cover for participating bank account holders.
  - **Exclusions / Edge Cases:** Verify current age window and annual premium against latest Jan Suraksha circular.
  - **Source:** `pib.gov.in` (Ministry of Finance)

- [ ] **Sukanya Samriddhi Yojana** (`sukanya_samriddhi_yojana`)
  - **Eligibility:** Girl child savings scheme (account opened by parent/guardian).
  - **Exclusions / Edge Cases:** Confirm age cutoff (under 10), max two accounts per family (with twin/triplet exception), and current interest rate.
  - **Source:** `myscheme.gov.in` (verify via India Post / RBI circular)
