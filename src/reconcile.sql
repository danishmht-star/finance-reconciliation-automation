-- =====================================================================
-- Reconciliation logic (SQLite)
--
-- Placeholders {amount_tolerance}, {date_tolerance}, {materiality} and
-- {missing_category} are substituted from config.yaml at runtime.
-- Tolerances are never hardcoded in SQL — a reviewer must be able to see
-- them in one place.
-- =====================================================================

DROP TABLE IF EXISTS recon_classified;

CREATE TABLE recon_classified AS
WITH joined AS (
    -- every bank row, matched to ledger where the key exists
    SELECT
        b.reference                          AS reference,
        b.record_id                          AS bank_id,
        l.record_id                          AS ledger_id,
        b.txn_date                           AS bank_date,
        l.txn_date                           AS ledger_date,
        b.amount                             AS bank_amount,
        l.amount                             AS ledger_amount,
        b.counterparty                       AS counterparty,
        b.category                           AS bank_category,
        l.category                           AS gl_category,
        ROUND(COALESCE(b.amount,0) - COALESCE(l.amount,0), 2) AS amount_diff,
        CAST(julianday(l.txn_date) - julianday(b.txn_date) AS INTEGER)
                                             AS date_diff_days,
        b.is_duplicate_ref                   AS bank_dup_flag,
        COALESCE(l.is_duplicate_ref, 0)      AS ledger_dup_flag
    FROM bank_clean b
    LEFT JOIN ledger_clean l ON b.reference = l.reference

    UNION ALL

    -- ledger rows with no bank counterpart
    -- (SQLite has no FULL OUTER JOIN; this UNION emulates it)
    SELECT
        l.reference, NULL, l.record_id, NULL, l.txn_date, NULL, l.amount,
        NULL, NULL, l.category,
        ROUND(0 - l.amount, 2), NULL,
        0, l.is_duplicate_ref
    FROM ledger_clean l
    WHERE l.reference NOT IN (SELECT reference FROM bank_clean)
)
SELECT
    j.*,

    -- first matching rule wins; duplicates tested first because a duplicated
    -- key makes every downstream comparison unreliable
    CASE
        WHEN bank_dup_flag = 1 OR ledger_dup_flag = 1 THEN 'Duplicate Reference'
        WHEN ledger_id IS NULL                        THEN 'Missing in Ledger'
        WHEN bank_id IS NULL                          THEN 'Missing in Bank'
        WHEN ABS(amount_diff) > {amount_tolerance}    THEN 'Amount Mismatch'
        WHEN ABS(COALESCE(date_diff_days,0)) > {date_tolerance}
                                                      THEN 'Date Mismatch'
        WHEN bank_category = '{missing_category}'     THEN 'Needs Review - Uncategorised'
        WHEN bank_category <> gl_category             THEN 'Category Mismatch'
        ELSE 'Matched'
    END AS exception_type,

    CASE
        WHEN bank_dup_flag = 1 OR ledger_dup_flag = 1 THEN 'High'
        WHEN ledger_id IS NULL OR bank_id IS NULL     THEN 'High'
        WHEN ABS(amount_diff) > {materiality}         THEN 'High'
        WHEN ABS(amount_diff) > {amount_tolerance}    THEN 'Medium'
        WHEN ABS(COALESCE(date_diff_days,0)) > {date_tolerance} THEN 'Medium'
        ELSE 'Low'
    END AS priority,

    -- separates true reconciliation breaks from data-quality flags.
    -- Reporting these together inflates the exception rate and misleads.
    CASE
        WHEN bank_category = '{missing_category}'
             AND bank_id IS NOT NULL AND ledger_id IS NOT NULL
             AND ABS(amount_diff) <= {amount_tolerance}
             AND ABS(COALESCE(date_diff_days,0)) <= {date_tolerance}
        THEN 'Data Quality'
        WHEN bank_id IS NULL OR ledger_id IS NULL
             OR ABS(amount_diff) > {amount_tolerance}
             OR ABS(COALESCE(date_diff_days,0)) > {date_tolerance}
             OR bank_dup_flag = 1 OR ledger_dup_flag = 1
        THEN 'Reconciliation Break'
        ELSE 'Clean'
    END AS issue_class
FROM joined j;


DROP VIEW IF EXISTS v_exception_summary;
CREATE VIEW v_exception_summary AS
SELECT
    exception_type,
    issue_class,
    priority,
    COUNT(*)                                     AS item_count,
    ROUND(100.0 * COUNT(*) /
          (SELECT COUNT(*) FROM recon_classified), 2) AS pct_of_total,
    ROUND(SUM(ABS(COALESCE(amount_diff,0))), 2)  AS value_at_risk
FROM recon_classified
WHERE exception_type <> 'Matched'
GROUP BY exception_type, issue_class, priority
ORDER BY CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,
         value_at_risk DESC;


DROP VIEW IF EXISTS v_recon_headline;
CREATE VIEW v_recon_headline AS
SELECT
    COUNT(*)                                                     AS total_items,
    SUM(exception_type =  'Matched')                             AS matched_items,
    SUM(exception_type <> 'Matched')                             AS exception_items,
    SUM(issue_class = 'Reconciliation Break')                    AS recon_breaks,
    SUM(issue_class = 'Data Quality')                            AS data_quality_items,
    ROUND(100.0 * SUM(exception_type <> 'Matched') / COUNT(*), 2)
                                                                 AS exception_rate_pct,
    ROUND(100.0 * SUM(issue_class = 'Reconciliation Break') / COUNT(*), 2)
                                                                 AS break_rate_pct,
    ROUND(SUM(CASE WHEN issue_class = 'Reconciliation Break'
              THEN ABS(COALESCE(amount_diff,0)) ELSE 0 END), 2)  AS total_value_at_risk
FROM recon_classified;
