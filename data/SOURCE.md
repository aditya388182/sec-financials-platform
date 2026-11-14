# Data source

All data comes from SEC EDGAR (`data.sec.gov`, `www.sec.gov`): company submissions and XBRL companyfacts.
SEC EDGAR data is a work of the US government and is not subject to copyright in the United States.
`data/fixtures/` holds the five probe companies' rows (AAPL, MSFT, WMT, META, TSN) cut from a real run on
2026-11-14 (`make fixture`); see `fixture_manifest.json` for row counts. This project is not affiliated with the SEC.
