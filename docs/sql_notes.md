# SQL Notes — reconcile.sql

## Q1. Why does Duplicate Reference come before Amount Mismatch in the CASE?

If the same reference shows up twice, the join might pair the bank row with the wrong ledger row. So the amount difference it will be calculating would be meaningless. So, I flagged the duplicates first before the comparison runs, so once the key isn't unique, nothing downstream can be trusted.

## Q2. Why does the join stage need a UNION ALL?

SQLite doesn't have a FULL OUTER JOIN, and the LEFT JOIN only works from bank to ledger ,so a ledger row with no matching bank reference would just disappear, it'd never show up in the output at all. The UNION ALL pulls those ledger only rows back in, so they can actually get flagged as Missing in Bank instead of silently dropping.

## Q3. Why add issue_class on top of exception_type?

exception_type tells you what's wrong in the code duplicate, missing, amount mismatch — but it treats a missing category the same as an actual money difference. issue_class splits those apart, so a missing GL category counts as a data quality issue rather than a cash difference, and the headline break rate only reflects real money problems.
