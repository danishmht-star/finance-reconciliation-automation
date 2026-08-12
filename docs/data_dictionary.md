# Data Dictionary

## Source: bank_transactions.xlsx (209 rows)
| Column | Type | Notes |
|---|---|---|
| Txn_ID | text | Bank transaction ID. `BNK40xxx` normal, `BNK49xxx` unmatched-population, `-DUP` suffix on duplicates |
| Date | text | Mixed: `YYYY-MM-DD` (200) and `MM/DD/YYYY` (9) |
| Payee | text | Vendor name, or `EMP-#####` for payroll |
| Category | text | 9 nulls |
| Amount_USD | float | 124.95 – 41,537.86, all positive |
| Reference | text | Join key. 10 rows carry trailing whitespace |

## Source: ledger_entries.xlsx (209 rows)
| Column | Type | Notes |
|---|---|---|
| Entry_ID | text | GL entry ID. `GL50xxx` normal, `GL59xxx` unmatched-population, `-DUP` on duplicates |
| Date | text | Mixed: `YYYY-MM-DD` (201) and `DD-Mon-YYYY` (8) |
| Vendor_Category | text | No nulls |
| Amount_USD | float | Same range as bank |
| Reference | text | Join key. 9 rows lowercase |
| Notes | empty | 100% null — dropped in cleaning |

## Output: recon_classified
| Column | Notes |
|---|---|
| reference | Normalised join key |
| bank_id / ledger_id | Null indicates a missing counterpart |
| bank_amount / ledger_amount | Cleaned numeric |
| amount_diff | bank − ledger, rounded to 2dp |
| date_diff_days | ledger − bank, in days |
| exception_type | Matched, Missing in Bank, Missing in Ledger, Amount Mismatch, Date Mismatch, Duplicate Reference, Category Mismatch, Needs Review - Uncategorised |
| priority | High / Medium / Low / None |

## Matching rules
- Key: `Reference`, trimmed + uppercased + internal spaces removed
- Amount tolerance: 0.01 USD
- Date tolerance: 0 days
- Classification is first-match-wins; duplicates tested first
