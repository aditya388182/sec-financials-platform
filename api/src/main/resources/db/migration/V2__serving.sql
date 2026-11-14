-- Serving tables (SPEC 7.1). Owned by Flyway; filled only by the publisher, which builds serving.<t>__new
-- (LIKE serving.<t> INCLUDING ALL), copies rows, verifies them, and swaps in one transaction. A schema change
-- always starts here. Every index matches an API query (SPEC 9); index names are restored after each swap.
CREATE SCHEMA IF NOT EXISTS serving;

CREATE TABLE serving.companies (
    cik               integer      PRIMARY KEY,
    ticker            text,
    name              text         NOT NULL,
    exchange          text,
    sic               text,
    sic_description   text,
    sic2              text,
    fiscal_year_end   text,
    first_period_end  date,
    last_period_end   date,
    last_filed        date,
    values_count      integer      NOT NULL,
    coverage_pct      numeric(6,2) NOT NULL
);
-- GET /companies/{ticker}
CREATE INDEX companies_lower_ticker_idx ON serving.companies (lower(ticker));
-- GET /companies?q= prefix search on name
CREATE INDEX companies_lower_name_idx ON serving.companies (lower(name) text_pattern_ops);
-- prefix search on ticker
CREATE INDEX companies_lower_ticker_prefix_idx ON serving.companies (lower(ticker) text_pattern_ops);
-- keyset pagination on (name, cik)
CREATE INDEX companies_name_cik_idx ON serving.companies (name, cik);

CREATE TABLE serving.company_names (
    company_sk  text     PRIMARY KEY,
    cik         integer  NOT NULL,
    name        text     NOT NULL,
    valid_from  date     NOT NULL,
    valid_to    date,
    is_current  boolean  NOT NULL,
    source      text     NOT NULL
);
-- profile: names of one company in order
CREATE INDEX company_names_cik_from_idx ON serving.company_names (cik, valid_from);

CREATE TABLE serving.metrics (
    metric       text     PRIMARY KEY,
    label        text     NOT NULL,
    unit         text     NOT NULL,
    period_type  text     NOT NULL,
    additive     boolean  NOT NULL,
    description  text     NOT NULL,
    sort_order   integer  NOT NULL
);

CREATE TABLE serving.financials (
    cik                    integer        NOT NULL,
    metric                 text           NOT NULL,
    period_type            text           NOT NULL CHECK (period_type IN ('quarter', 'annual')),
    fiscal_year            integer        NOT NULL,
    fiscal_year_end_date   date,
    fiscal_quarter         integer,
    fiscal_label           text           NOT NULL,
    period_start           date,
    period_end             date           NOT NULL,
    value                  numeric(38,6),
    accn                   text           NOT NULL,
    form                   text           NOT NULL,
    filed                  date           NOT NULL,
    tag_used               text           NOT NULL,
    derived                boolean        NOT NULL,
    derivation             text           NOT NULL,
    restated               boolean        NOT NULL,
    first_reported_value   numeric(38,6),
    first_filed            date           NOT NULL,
    version_count          integer        NOT NULL,
    PRIMARY KEY (cik, period_type, metric, period_end)
);
-- GET /companies/{t}/financials and /compare use the primary key (cik, period_type, metric, period_end range).

CREATE TABLE serving.financials_history (
    cik                  integer        NOT NULL,
    metric               text           NOT NULL,
    period_type          text           NOT NULL,
    fiscal_year          integer        NOT NULL,
    fiscal_year_end_date date,
    fiscal_quarter       integer,
    fiscal_label         text           NOT NULL,
    period_start         date,
    period_end           date           NOT NULL,
    reported_period_end  date           NOT NULL,
    value                numeric(38,6),
    accn                 text           NOT NULL,
    form                 text           NOT NULL,
    filed                date           NOT NULL,
    tag_used             text           NOT NULL,
    derived              boolean        NOT NULL,
    derivation           text           NOT NULL,
    PRIMARY KEY (cik, period_type, metric, period_end, accn)
);
-- as_of queries: latest version filed on or before D per (metric, period_end)
CREATE INDEX financials_history_asof_idx ON serving.financials_history (cik, period_type, metric, period_end, filed DESC);

CREATE TABLE serving.company_quarterly (
    cik                        integer        NOT NULL,
    fiscal_year                integer        NOT NULL,
    fiscal_quarter             integer        NOT NULL,
    fiscal_label               text           NOT NULL,
    period_end                 date           NOT NULL,
    calendar_year              integer        NOT NULL,
    calendar_quarter           integer        NOT NULL,
    sic2                       text,
    revenue                    numeric(38,6),
    cost_of_revenue            numeric(38,6),
    gross_profit               numeric(38,6),
    operating_income           numeric(38,6),
    net_income                 numeric(38,6),
    eps_diluted                numeric(38,6),
    total_assets               numeric(38,6),
    total_liabilities          numeric(38,6),
    stockholders_equity        numeric(38,6),
    liabilities_and_equity     numeric(38,6),
    cash                       numeric(38,6),
    operating_cash_flow        numeric(38,6),
    gross_margin               numeric(18,6),
    operating_margin           numeric(18,6),
    net_margin                 numeric(18,6),
    revenue_yoy                numeric(18,6),
    revenue_qoq                numeric(18,6),
    revenue_rank_in_sic2       integer,
    companies_in_sic2_quarter  integer,
    PRIMARY KEY (cik, period_end)
);

CREATE TABLE serving.latest_annual (
    cik          integer        NOT NULL,
    metric       text           NOT NULL,
    fiscal_year  integer        NOT NULL,
    fiscal_label text           NOT NULL,
    period_end   date           NOT NULL,
    value        numeric(38,6)  NOT NULL,
    derived      boolean        NOT NULL,
    accn         text           NOT NULL,
    filed        date           NOT NULL,
    ticker       text,
    name         text           NOT NULL,
    sic2         text,
    PRIMARY KEY (cik, metric)
);
-- GET /screener: keyset on (value desc, cik) within a metric, optional sic2 filter
CREATE INDEX latest_annual_screener_idx ON serving.latest_annual (metric, value DESC, cik);
CREATE INDEX latest_annual_screener_sic2_idx ON serving.latest_annual (metric, sic2, value DESC, cik);

CREATE TABLE serving.coverage (
    cik                integer       NOT NULL,
    ticker             text,
    name               text          NOT NULL,
    metric             text          NOT NULL,
    quarters_present   integer       NOT NULL,
    quarters_expected  integer       NOT NULL,
    coverage_pct       numeric(6,2)  NOT NULL,
    derived_quarters   integer       NOT NULL,
    distinct_tags      integer       NOT NULL,
    tag_switched       boolean       NOT NULL,
    tags_used          text,
    window_start_idx   integer       NOT NULL,
    window_end_idx     integer       NOT NULL,
    PRIMARY KEY (cik, metric)
);
-- GET /coverage aggregates by metric
CREATE INDEX coverage_metric_idx ON serving.coverage (metric);

CREATE TABLE serving.publish_log (
    publish_id       bigserial    PRIMARY KEY,
    run_id           text         NOT NULL,
    published_at     timestamptz  NOT NULL DEFAULT now(),
    row_counts       jsonb        NOT NULL,
    checksums        jsonb        NOT NULL,
    dbt_summary      jsonb,
    coverage_summary jsonb,
    warehouse_target text         NOT NULL,
    git_commit       text
);
-- the API reads max(publish_id) every 30 s (primary key index)
