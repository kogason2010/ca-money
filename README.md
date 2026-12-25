# Where California's money goes

**Live site:** https://kogason2010.github.io/ca-money/

An interactive look at public spending in California, built from official open data and refreshed automatically every month.

- **State spending.** A Sankey diagram follows state money from fund groups (General Fund, special funds, federal funds…) to agencies and departments. Click any band to zoom in: an agency shows its departments and what they spent the money on, and a department shows its funding and spending types. Every view can be shown as a table, and every zoom level has its own shareable link. A column chart under the diagram shows the same fund, agency or department in every fiscal year, as spent or adjusted for inflation, and as a table. The headline says how the year compares with the last when the two are comparable. A search box finds any fund, agency or department, and any year can be downloaded as a CSV file.
- **Analytical chemistry.** What state departments pay analytical instrument makers, column and standards suppliers, lab distributors and contract labs, broken down by company and by the expense category recorded by the paying department, with the departments that bought it and every vendor name counted.
- **Cities and counties.** Pick a city or county to see its day-to-day spending per resident on police, fire, streets, parks, libraries and other services. You can compare it with the same county, the nearest cities, or places of similar size, on a map and in ranked charts, and follow it against its comparison group year by year. Every year can be downloaded as a CSV file.

## Data sources

| What | Source | Published by |
| --- | --- | --- |
| State expenditures | [Open FI$Cal monthly spending transaction files](https://open.fiscal.ca.gov/download-expenditures.html) | California Department of FI$Cal |
| Payments to lab companies | [Open FI$Cal monthly vendor transaction files](https://open.fiscal.ca.gov/monthly_vendor_transaction.html) | California Department of FI$Cal |
| Full department names | [eBudget department index](https://ebudget.ca.gov/budget/e/2026-27/DepartmentIndex) | California Department of Finance |
| Inflation | [California CPI-U, fiscal-year averages](https://dof.ca.gov/Forecasting/Economics/economic-indicators/inflation/) | California Department of Finance |
| City spending | [City Financial Transactions Report, Expenditures](https://bythenumbers.sco.ca.gov/) (dataset `ju3w-4gxp`) | California State Controller's Office |
| County spending | [County Financial Transactions Report, Expenditures](https://bythenumbers.sco.ca.gov/) (dataset `uctr-c2j8`) | California State Controller's Office |
| City locations | City boundary layer (centroids) | California Department of Tax and Fee Administration |
| County shapes | [us-atlas](https://github.com/topojson/us-atlas) (U.S. Census Bureau cartographic boundaries) | |

### What the numbers mean

- **Coverage.** Open FI$Cal covers about 79% of state budgetary expenditures (151 departments, 188 business units). Some large departments, including Caltrans, the DMV and the Department of Corrections and Rehabilitation, aren't in it. It is published with a lag of at least 60 days, and adjustments can still be posted to a month after it ends. Earlier fiscal years include fewer departments because departments joined FI$Cal over time. The site flags those years.
- **How state totals are computed.**
  - **All files are read.** The pipeline reads every monthly file Open FI$Cal has posted. It finds them by name, because the published download list can lag behind: in November 2026 it stopped at May 2026, while June to August 2026 were already posted.
  - **Each transaction counts in its own year.** Transactions go to the fiscal year and period recorded on them, not to the file they came in, because a monthly file can contain a few transactions from another fiscal year.
  - **Exact sums.** Amounts are added exactly and stored in cents.
  - **Reconciliation.** These totals were checked against Open FI$Cal's own report (see "Reconciliation" below).
- **State amounts are net.** Refunds, reversals and negative entries such as internal cost recovery reduce the totals, and labels show net amounts. The Sankey can't draw a negative band, so where a fund's net amount for a department is negative it's left out of the drawing, and the amount left out is shown under the chart. In agency and department views, spending types with a net negative amount appear as a grey "Negative entries" band flowing in, drawn at their exact total.
- **Department names.** Open FI$Cal cuts names to 30 characters ("State Dept Hlth Care Services"). [`scripts/department_names.py`](scripts/department_names.py) takes full names from the Department of Finance's eBudget department index, matched on the same four-digit business-unit code, and writes them in reading order ("State Department of Health Care Services"). 149 of the 188 Open FI$Cal business units match. The rest (mostly individual CSU campuses, the state special schools and joint-powers building authorities, which the index doesn't list separately) keep the Open FI$Cal name. Departments renamed recently (`RENAMED`) keep their Open FI$Cal name so older years aren't labeled with a name they didn't have, and a few better known by their short name (`KEEP`, such as First 5 California) keep it too. Tooltips show the other name, and the CSV download has both.
- **Over time.** The fiscal-year charts add up the same transactions for each year, in dollars of the day (not adjusted for inflation). Years that aren't complete, or that have under 75% as many departments as the latest complete year, are drawn lighter. On the city and county page, the comparison group is worked out again for each year from the places that reported that year.
- **Inflation.** [`scripts/cpi.py`](scripts/cpi.py) reads the Department of Finance's California CPI-U fiscal-year averages (a population-weighted average of the BLS indexes for Los Angeles, Riverside, San Diego and San Francisco). Adjusted amounts are in dollars of the latest fiscal year in that file. Its forecast rows are never used, so years after that are left out of the adjusted view until their index is published.
- **Change from the previous year.** On the state page, a year is compared with the one before only when both are complete and departments holding more than 1% of either year's amount appear in both. Otherwise the change would mostly measure departments joining Open FI$Cal, so the site says it isn't compared. On the city and county page, the headline compares day-to-day spending per resident.
- **Analytical chemistry.** [`scripts/lab_pipeline.py`](scripts/lab_pipeline.py) streams Open FI$Cal's vendor files (123 monthly files and about 27 million accounting lines in the December 2026 snapshot) and keeps payments to the companies in [`scripts/lab_companies.py`](scripts/lab_companies.py).
  - **Matching.** Vendor names are matched with anchored, reviewed patterns, written from a survey of all 123,917 vendor names. For example, `^WATERS (TECHNOLOGIES|CORP)` excludes "WATERSHED …" and "THE ALICE WATERS INSTITUTE", and `^METTLER[- ]TOLEDO` excludes "METTLER COUNTY WATER DISTRICT". Clinical diagnostics, life-science, vehicle-emissions and laboratory-software businesses are left out on purpose, and so are engineering and building-inspection firms with lab-like names. `EXCLUDED` gives the reason for each, and the site lists them with what the state paid. Each company's page lists every vendor name counted for it.
  - **Expense category.** This comes from the account code: 5362… and 5360550 capital equipment, 5368… minor equipment, 5390100 and other goods accounts, maintenance and repair, 5340… and other service accounts, 5440000 program payments, 5346… software, and everything else as "other". `ACCOUNT_TYPES` in `lab_pipeline.py` lists the accounts whose family or name would mislead, such as software (5362510, 5368930 and 5346340, per the [Department of Finance account listing](https://dof.ca.gov/media/docs/accounting/fiscal-resources-for-accounting/GLAccountBalanceReconciliation-CIST_ABOR.pdf#page=9)). The category says how the department booked a payment, not what it bought. A lab year is marked complete when all 12 monthly vendor files are present, including months without a matched payment.
  - **Shimadzu payees.** The analytical series requires a Scientific Instruments payee. [Shimadzu's directory](https://www.shimadzu.com/links/location.html) lists [Shimadzu Precision Instruments](https://spi-inc.com/corporate-information) as a separate affiliate. The FY 2025–26 payment group for `SHIMADZU PRCSN INSTRUMENTS INC` is excluded. FI$Cal identifies the payee and account, so the specific item purchased remains unknown.
  - **[Product line comparison](https://kogason2010.github.io/ca-money/compare.html).** Two makers side by side by technique: the models each names on its own pages, and the models California campus and local records name. [`product-lines.json`](data/lab/product-lines.json) records the source of each model and what each source leaves out. The monthly source check looks for every model.
  - **[Company profiles](https://kogason2010.github.io/ca-money/company.html).** One page brings together a company's state payments, campus listings, local purchases, 2012–15 state order lines and revenue, alone or beside a second company. The link keeps the companies and period, and the CSV has every record. [`company-names.json`](data/lab/company-names.json) joins the names the sources use. Older brands such as HP and Micromass stay separate from their successors in every count. A unit test fails when a source has a name that isn't joined.
  - **Company disclosures.** The [analytical chemistry market research page](https://kogason2010.github.io/ca-money/chemistry-market.html) uses [linked issuer and campus sources](data/lab/market-research.json). Annual values are in millions of the issuer's currency, ordered prior year then current year. A table uses its segment subtotal unless marked `basis: "company"`. Mix change is the difference between the current and prior shares in percentage points. Thermo Fisher's product mix uses all segment revenue, while the company comparison uses external sales. Shimadzu's key models combine LC, MS and GC. Its regional table covers selected markets, with India shown separately.
  - **[California instrument map](https://kogason2010.github.io/ca-money/chemistry-market.html#facilities).** The December 2026 sample contains 237 model listings from 40 named facilities at 25 campuses in 18 counties. Each cell counts distinct campus and lab combinations. The map and county list keep statewide context when a county is selected. The supplier matrix, model table and CSV narrow to that county. Counties outside the sample have unknown coverage. University inventories differ in scope and date, so these counts cannot establish units sold, current installations or market share.
    - [Purchase evidence and location review](data/lab/instrument-evidence.md) identifies 21 campus listings with explicit purchase evidence. Three other listings combine purchases and upgrades. The fifth model field holds the optional evidence type, acquisition years and note. Use `null` in the fourth slot when the facility URL applies. An installation date alone cannot establish a purchase year.
    - Use the facility’s equipment page for each row, with a fourth field for a model-specific source. Preserve older brands such as HP and Micromass. The directory groups Dionex under Thermo Fisher. Several instances of one model may share a listing. Standalone MS entries do not imply a paired LC.
    - For LC-MS, record the named components in an object keyed by `LC` and `MS`. Omit an unknown supplier. Use a list for LC components with different brands, as in [UCSF’s pumps and autosampler](https://hairlab.ucsf.edu/tour-our-lab). Either brand matches the vendor filter, while the LC × MS view groups them in one row. The CSV keeps one row per listing and leaves unnamed components blank. Select a model to check its source.
    - The map uses the repository’s county boundaries and bundled D3 and TopoJSON. The tables and CSV work independently if boundaries are unavailable.
  - **Local instrument procurement.** The [local agency explorer](https://kogason2010.github.io/ca-money/local-procurement.html) compares suppliers by lab, buyer, technique or document stage. The 23 records cover five agencies from July 2013 through October 2026. Four systems appear on purchase orders, one in a signed agreement, twelve in awards and five in approvals. [Filter to explicit delivery addresses](https://kogason2010.github.io/ca-money/local-procurement.html?destination=1) to see the five systems on orders and agreements with shipping instructions. Select a count to inspect the decisions, or export the filtered records and source links as CSV. These selected documents cannot establish delivery, payments, statewide market share or a complete installed base. Keep them separate from state payment and historical order totals.
    - Each entry in `data/lab/local-procurement.json` represents one supplier per action or order. Use the action, signature or order date and link to the agency record. Distinguish final decisions from supporting proposals. A coupled system counts once. Service on existing instruments and standalone accessories add zero systems. The named supplier can differ from component manufacturers.
    - Use the ship-to or delivery clause first, followed by a named laboratory in a decision or supporting staff report. Link the city to an agency source. Leave `site` null for buyer-only evidence. Include one `systemModels` entry per system only where the controlling document names the model. A model selection narrows counts but keeps the full record amount.
    - Store the published amount in integer US cents, including any tax, service or shipping in the package. Use `null` if the decision omits a price. Mark limits with `ceiling`. When a priced schedule has a separate agreement limit, preserve both the subtotal and `capCents`. Where available, itemized lines reconcile to the subtotal. Do not add a ceiling to the price or assign a bundled amount to individual instruments.
  - **Source checks.** Each month [`scripts/check_sources.py`](scripts/check_sources.py) opens every page and document cited for the market, campus and local records and looks for the maker and model, the revenue figure, or the supplier and amount. Results go to `data/lab/source-check.json` and appear beside the records. Sites that refuse automated requests are read separately, with the date in [`source-reviews.json`](data/lab/source-reviews.json). Nothing is removed automatically: a "missing" result means a person should look.
  - **Instrument families.** Open FI$Cal payment files do not identify instrument models. The [instrument procurement explorer](https://kogason2010.github.io/ca-money/instrument-orders.html) uses a separate [California DGS historical purchase-order extract](https://data.ca.gov/@california-department-of-general-services/purchase-order-data/r/bb82edc5-9c78-44e2-8947-68ece26197c5) for fiscal 2012–13 through 2014–15. Of 344,504 rows, 142 match six selected suppliers, 25 identify one technique, one mentions multiple families and 116 remain unclassified. The single-family lines account for $1,372,002.99 of $51,398,950.90 in reported net amounts. Shares use reported line counts among those suppliers. Parts, service and equipment can all appear. Unpriced lines count towards activity and are excluded from dollar sums. Select a cell for example descriptions and PO numbers. The color scale excludes mixed and unclassified rows.
  - **Reproducing the historical matrix.** Run `python scripts/instrument_orders.py orders.csv data/lab/instrument-orders.json` with the downloaded DGS CSV. The instrument-orders workflow verifies the snapshot against the public source. The second matrix reads the regular annual payment files independently, with filters for expense category and fiscal year. A dash indicates no matching published group. Zero indicates that reported amounts net to zero.
  - **Check.** When the vendor rules change, the lab-payments workflow rebuilds every year from the source files and runs [`scripts/compare_lab_data.py`](scripts/compare_lab_data.py). If the source files are the same, every payee counted before must keep its company and its amount in every year, and the total may change only by the payees added. With unchanged rules, every value must be identical.
  - **Repeated lines.** The build counts matched lines that repeat another line in every column and reports their number and net amount on the site, in all and for each company and year. They stay in the totals, because the files don't show whether they are errors or separate units on one invoice.
  - **Coverage.** The Department of Justice (crime labs) isn't in Open FI$Cal, and none of the counted payments come from UC or CSU.
- **Spending types** are the state's account categories (`account_type_1`). Their descriptions on the site are based on the [State Administrative Manual, section 7670](https://www.dgs.ca.gov/Resources/SAM/TOC/7600/7670).
- **City and county amounts.**
  - **What's counted.** These are governmental-fund current expenditures, meaning day-to-day services. City-run enterprises (water, electric, airports, hospitals…) are left out, and capital outlay and debt service are reported separately.
  - **Source and population.** Figures appear as each local government reported them to the State Controller. Per-resident values use the population estimate in the same report.
  - **Comparison medians** leave out the place being compared.
  - **Years shown.** Only years that use the Controller's current report layout are shown (cities from 2017-18, counties from 2016-17).
  - **San Francisco** is a combined city and county that reports as a city, so its city figures include county services.
  - **Population errors.** Two population swaps in the source are corrected: Mountain View / Mt. Shasta and Imperial / Imperial Beach. Every population is also checked against the Department of Finance's official estimates. Both are described under "City and county checks".
- **Service areas** group the Controller's report lines under the Controller's own section names. The mapping is defined in [`scripts/local_pipeline.py`](scripts/local_pipeline.py) (`CITY_GROUPS`, `COUNTY_GROUPS`), and the site lists the lines behind each total for the selected place.

## How it updates

[`.github/workflows/update-data.yml`](.github/workflows/update-data.yml) runs on the 9th of every month, whenever the pipeline scripts change, and on demand from the Actions tab.

1. **plan.** Runs the offline tests. It then finds every Open FI$Cal monthly file, checking the published list and probing the file names, and compares each file's date and size with the last run. If nothing changed, the state step is skipped. If anything changed, every file is read again, because a file can hold other years' transactions. Choose *full rebuild* on a manual run to force a read.
2. **state.** One job per file-year streams that year's monthly CSV files (up to ~1 GB each) and adds them up by each transaction's own fiscal year, fund group, department and spending type.
3. **publish.** Merges the partial results. If any file-year failed, it keeps the previous state data rather than publish a partial total. It writes `data/state/fy*.json`, refreshes city and county data from the State Controller's API (server-side sums, last 10 years), reads Open FI$Cal's vendor files for the analytical chemistry view when any of them (or the company list) changed, refreshes the department names and the California CPI (all three optional; the saved files are kept if their sites can't be reached) and commits any changes. Files whose only change would be a timestamp aren't rewritten.

Everything is plain Python standard library. There are no dependencies to install.

## Reconciliation

On 26 November 2026, `data/state/` was compared with the *Spending Annual Summary* page of Open FI$Cal's Power BI report ("Explore Expenditures"; fiscal years by begin year, broken down by agency).

| Fiscal year | Open FI$Cal report | This site | Difference |
| --- | ---: | ---: | ---: |
| 2016-17 | $2,123,073,255 | $2,123,073,255 | — |
| 2017-18 | $6,093,308,241 | $6,096,782,501 | +$3,474,260 (0.057%) |
| 2018-19 | $28,924,718,943 | $28,915,535,817 | −$9,183,126 (0.032%) |
| 2019-20 | $315,236,513,033 | $315,228,035,045 | −$8,477,988 (0.003%) |
| 2020-21 | $490,734,741,390 | $490,748,928,244 | +$14,186,854 (0.003%) |
| 2021-22 | $393,631,637,906 | $393,631,637,906 | — |
| 2022-23 | $394,755,361,519 | $394,755,305,169 | −$56,350 (<0.001%) |
| 2023-24 | $441,451,331,437 | $441,451,387,787 | +$56,350 (<0.001%) |
| 2024-25 | $472,370,401,802 | $472,370,401,802 | — |
| 2025-26 | $499,562,795,926 | $499,562,795,926 | — |
| 2026-27 | $60,073,751,295 | $60,073,751,295 | — |

- **Matches.** Five of eleven years match to the dollar, for every agency.
- **The other six.** The report assigns a few period-12 (year-end) entries to the fiscal year of their *accounting date*. This site uses the fiscal year recorded on each transaction (`fiscal_year_begin`), which is also how Open FI$Cal groups its monthly files. A diagnostic run confirmed this explains every difference, down to the dollar. For example, $3,474,260 of 2017-18 Natural Resources entries are dated in fiscal 2018-19, and $22,364,249 of 2020-21 Labor & Workforce Development entries are dated in fiscal 2019-20.
- **Effect on the site.** At the precision the site displays, the two agree.
- **Department level.** On 30 November 2026, the 13 largest Health and Human Services departments were compared year by year with the same report's department rows. 105 of 110 department-years match to the dollar; the other 5 are the same accounting-date entries.

### City and county checks

- **Report lines add up.** For every city (482, in 2023-24 and 2019-20) and every county (57, in 2023-24), the sum of all report lines equals the State Controller's published *total expenditures* exactly. So the data has no subtotal rows that would double-count. Each data run repeats this check for the three most recent years the Controller has published, and the result is stored in `data/local/index.json` (`checks`).
- **One-time payments.** A city can pay off a large bill, such as pension debt, in a single year, and the Controller's report counts it as current spending. When a place's day-to-day total is at least 1.5 times that of the years next to it (52 city-years and one county-year in the December 2026 data), the page says so, names the report line behind most of the difference and marks the year † in the chart. The amounts stay as reported.
- **Different sets of services.** 141 of 483 cities reported no fire spending in 2024–25, usually because a fire district or the county provides it. A median for one service counts only places that report it, and needs at least three. When a third or more of the group differs from the selected place on a service worth 5% or more of its total, the page compares the totals again without that service.
- **What changed most.** The state view lists the departments (or spending types) behind the change from the previous year. It is worked out in cents, so the rows add up to the total.
- **Match with published totals.** The monthly job compares every place's report lines with the total in the Controller's separate per-capita dataset for the three latest years. All cities match. For 2024–25, 36 of 57 counties matched in December 2026, and the job records the largest gap so the page can show it.
- **Population correction.** The State Controller's reports swap Mountain View's and Mt. Shasta's populations in 2017-18 and 2020-21 through 2023-24 (about 3,200 vs 83,000). On those figures Mountain View would show $51,000 to $71,000 per resident; the Controller's own per-capita dataset carries the same error. The pipeline undoes a swap only when two places' per-resident spending is implausible in opposite directions (over 10x and under 1/10 of the statewide median), exchanging the populations makes both plausible, and each corrected population matches that place's figure in an unaffected year. Corrections are listed in each year's file and on the city's page.
- **Check against the Department of Finance.** [`scripts/population_check.py`](scripts/population_check.py) compares every population with the Department of Finance's [E-4 estimates](https://dof.ca.gov/forecasting/demographics/estimates/) (cached in `data/local/dof-population.json`).
  - **Alignment.** It uses January 1 of the year the fiscal year ends, the closest match. From 2020-21 on, 98% of cities and nearly all counties are within 3%.
  - **Swaps.** It undoes swaps the plausibility rule can't see. Two places are swapped back when each is more than 10% off its own estimate and within 3% of the other's.
  - **Imperial and Imperial Beach.** This found a second swap: Imperial and Imperial Beach (about 20,000 and 26,000) in 2018-19, 2020-21 and 2022-23. The Controller's per-capita dataset shows it too: Imperial's population alternates 19,372 → 27,448 → 19,907 → 26,448 → 21,513 → 25,864 → 22,141 for 2017-18 to 2023-24.
  - **Other large differences.** Places more than 10% from the estimate (from 2020-21 on; for example Paradise and, in 2023-24, Oroville) get a note on their page rather than a change.
  - **Years before 2020-21.** These aren't flagged. The Department of Finance has revised them to the 2020 Census, and only 54-59% of cities are within 3% of the revised figures.

City figures were spot-checked against direct queries of the State Controller's API. For example, Pasadena's 2024-25 police spending is $112,027,030 for 140,631 residents, or $797 per resident.

## Checks on pull requests

[`.github/workflows/checks.yml`](.github/workflows/checks.yml) runs on every pull request. It never commits. It runs:

- the pipeline tests;
- the browser checks in `tests/features.py`, against the real data and against synthetic data;
- the click-through script;
- screenshots at desktop and phone sizes, uploaded as an artifact.

## Repository layout

```
index.html, css/, js/       the site (vanilla JS + D3, no build step)
vendor/, fonts/             D3, d3-sankey, topojson-client, Public Sans
data/state/                 one summary per fiscal year + index.json
data/local/                 cities-YYYY-YY.json, counties-YYYY-YY.json + index.json, dof-population.json (cached DOF estimates)
data/geo/                   California counties (TopoJSON) and city points
data/lab/                   analytical chemistry payments, one summary per fiscal year + index.json
data/cpi.json               California CPI by fiscal year
scripts/                    state_pipeline.py, local_pipeline.py, population_check.py, department_names.py, cpi.py, xlsx.py,
                            lab_pipeline.py + lab_companies.py (analytical chemistry)
tests/                      offline tests, synthetic data generator, browser checks and screenshot scripts
```

## Running locally

```sh
python -m http.server 8000          # then open http://localhost:8000
python -m unittest discover tests   # pipeline tests (no network)
python tests/features.py http://localhost:8000/   # browser checks (needs Playwright)
python tests/instrument_orders_browser.py http://localhost:8000/   # analytical chemistry views

# refresh data yourself (needs internet)
python scripts/local_pipeline.py all
# State totals require every file-year. Use the Update data workflow for a rebuild.
python scripts/lab_pipeline.py build --full      # analytical chemistry (about 15 minutes)
python scripts/lab_pipeline.py survey            # every vendor name, to review lab_companies.py
```

Third-party code keeps its own license: D3, d3-sankey, topojson-client and us-atlas (ISC), and Public Sans (SIL Open Font License, see `fonts/`).
