-- Apply as the project database administrator before enabling country collection.
-- Daily aggregates only: no IP address, user identifier, page, or referral.
CREATE TABLE IF NOT EXISTS oof_analytics.daily_country_counts (
  day date NOT NULL,
  country text NOT NULL CHECK (country ~ '^[A-Z]{2}$' AND country NOT IN ('XX', 'T1')),
  count bigint NOT NULL CHECK (count >= 0),
  PRIMARY KEY (day, country)
);
ALTER TABLE oof_analytics.daily_country_counts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON oof_analytics.daily_country_counts FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON oof_analytics.daily_country_counts TO oof_analytics_writer;
DROP POLICY IF EXISTS oof_country_writer ON oof_analytics.daily_country_counts;
CREATE POLICY oof_country_writer ON oof_analytics.daily_country_counts
  FOR ALL TO oof_analytics_writer USING (true) WITH CHECK (true);

-- pg_cron executes this narrowly scoped deletion daily. Inspect existing jobs
-- first and do not enable collection until the schedule has been verified.
SELECT cron.schedule('oof-analytics-country-retention', '22 3 * * *',
  $$DELETE FROM oof_analytics.daily_country_counts WHERE day < CURRENT_DATE - INTERVAL '90 days'$$);
