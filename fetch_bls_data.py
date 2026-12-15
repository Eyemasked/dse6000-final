"""Download every BLS dataset the dashboard and analysis scripts use.

Run once after cloning (the CSVs are gitignored):
    python fetch_bls_data.py                 # writes data/
    python fetch_bls_data.py --output-dir X  # writes somewhere else
Optional: set BLS_API_KEY for higher API limits; never put credentials in this file.

Writes, after downloading and validating everything:
    bls_timeseries_expanded.csv       national CPI categories, wages, JOLTS (2015-2025)
    bls_qcew_county.csv               2024 annual county employment and wages by industry
    bls_oews_national.csv             May 2024 national occupational wages
    bls_oews_msa.csv                  May 2024 metropolitan-area occupational wages
    bls_metro_detroit_comparison.csv  Metro Detroit vs. U.S. shelter and wages
    bls_qcew_official_benchmarks.csv  official US000/statewide QCEW rows for Task 3
    bls_download_receipt.json         retrieval time, row counts and checksums

New BLS downloads may differ from earlier CSVs because of revisions. Missing
months remain missing: nothing is interpolated or filled.
"""
import argparse
import hashlib
import io
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from qcew_weighted_wages import STATE_ABBR

BLS_API_V1 = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_API_V2 = "https://api.bls.gov/publicAPI/v2/timeseries/data/"

# BLS bot-protection rejects default `python-requests/...` and `curl/...` User-Agent
# headers with HTTP 403 / HTML block pages on bulk downloads (QCEW/OEWS) and API calls;
# an explicit non-default User-Agent identifying the project avoids automated blocks.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; StudentResearchProject/1.0; +https://www.bls.gov)"
}

FATAL_API_PATTERNS = [
    r"Series does not exist",
    r"Invalid Series",
    r"daily threshold",
    r"provided by the User is invalid",
]

MONTHLY_PERIOD_RE = re.compile(r"M(0[1-9]|1[0-2])")

# ==============================================================================
# 1. TIME SERIES: CPI, CES, Unemployment, and JOLTS (via BLS Public Data API)
# ==============================================================================
SERIES_MAP = {
    # CPI-U (Seasonally Adjusted)
    "CUSR0000SA0": "CPI_All_Items",
    "CUSR0000SA0L1E": "CPI_Core_Ex_Food_Energy",
    "CUSR0000SAF1": "CPI_Food",
    "CUSR0000SAH1": "CPI_Shelter",
    "CUSR0000SA0E": "CPI_Energy",
    # CES & Labor Force (Seasonally Adjusted)
    "CES0000000001": "Total_Nonfarm_Payrolls_k",
    "CES0500000003": "Avg_Hourly_Earnings_Private",
    "LNS14000000": "Unemployment_Rate_Pct",
    # JOLTS (Total Nonfarm, Seasonally Adjusted, Thousands)
    "JTS000000000000000JOL": "JOLTS_Job_Openings_k",
    "JTS000000000000000HIL": "JOLTS_Hires_k",
    "JTS000000000000000QUL": "JOLTS_Quits_k",
    "JTS000000000000000LDL": "JOLTS_Layoffs_Discharges_k",
}

QCEW_INDUSTRIES = {
    "10": "Total_All_Industries",
    "31_33": "Manufacturing",
    "44_45": "Retail_Trade",
    "51": "Information_Tech_Media",
    "62": "Healthcare_Social_Assistance",
    "72": "Accommodation_Food_Services",
}


class BLSFeedError(RuntimeError):
    """Raised when a BLS endpoint returns an invalid status, response, or series ID."""


def create_session() -> requests.Session:
    """Create a requests Session with BLS-compatible headers and transient retry handling."""
    session = requests.Session()
    session.headers.update(HEADERS)
    retry = Retry(
        total=3,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def parse_value(raw) -> float | None:
    """Parse a numeric BLS observation; treat suppression dashes/blanks as None."""
    if raw is None:
        return None
    text = str(raw).strip()
    if text in ("", "-", "–", "—"):
        return None
    return float(text.replace(",", ""))


def fetch_bls_timeseries(
    series_map: dict[str, str],
    start_year: int,
    end_year: int,
    api_key: str | None = None,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Fetch monthly BLS time series observations for ``series_map`` across
    ``[start_year, end_year]``."""
    if start_year > end_year:
        raise ValueError(f"start_year ({start_year}) must be <= end_year ({end_year})")

    series_ids = list(series_map.keys())
    bad_ids = [sid for sid in series_ids if sid != sid.upper()]
    if bad_ids:
        raise BLSFeedError(f"Invalid series IDs (expected uppercase): {bad_ids}")

    key = api_key if api_key is not None else os.getenv("BLS_API_KEY")
    url = BLS_API_V2 if key else BLS_API_V1
    max_series = 50 if key else 25
    max_span = 20 if key else 10  # v1 caps each request at 10 years & 25 series

    own_session = session is None
    sess = session or create_session()
    rows = []
    seen = set()
    try:
        for i in range(0, len(series_ids), max_series):
            id_chunk = series_ids[i : i + max_series]
            for chunk_start in range(start_year, end_year + 1, max_span):
                chunk_end = min(chunk_start + max_span - 1, end_year)
                payload = {
                    "seriesid": id_chunk,
                    "startyear": str(chunk_start),
                    "endyear": str(chunk_end),
                }
                if key:
                    payload["registrationkey"] = key  # BLS v2 requires lowercase key name

                resp = sess.post(
                    url,
                    data=json.dumps(payload),
                    # BLS v1/v2 API requires JSON Content-Type; include HEADERS so
                    # User-Agent is sent on POST too.
                    headers={"Content-Type": "application/json", **HEADERS},
                    timeout=60,
                )
                content_type = resp.headers.get("Content-Type", "")
                if resp.status_code != 200 or "json" not in content_type.lower():
                    raise BLSFeedError(
                        f"HTTP {resp.status_code} from BLS API: {resp.text[:200]!r}"
                    )

                data = resp.json()
                msgs = data.get("message") or []
                if data.get("status") != "REQUEST_SUCCEEDED" or any(
                    re.search(pattern, msg, re.IGNORECASE)
                    for msg in msgs
                    for pattern in FATAL_API_PATTERNS
                ):
                    raise BLSFeedError(f"{data.get('status')}: {msgs}")

                for series in (data.get("Results") or {}).get("series", []):
                    sid = series["seriesID"]
                    seen.add(sid)
                    for item in series.get("data", []):
                        period = item.get("period", "")
                        if not MONTHLY_PERIOD_RE.fullmatch(period):
                            continue  # Keep monthly observations M01..M12, drop M13 annual averages
                        footnotes = "; ".join(
                            f.get("text", "").strip()
                            for f in item.get("footnotes", [])
                            if f and f.get("text")
                        )
                        rows.append(
                            {
                                "series_id": sid,
                                "metric": series_map[sid],
                                "year": int(item["year"]),
                                "month": int(period[1:]),
                                "date": f"{item['year']}-{period[1:]}-01",
                                "value": parse_value(item.get("value")),
                                "footnotes": footnotes,
                            }
                        )
    finally:
        if own_session:
            sess.close()

    missing = sorted(set(series_ids) - seen)
    if missing:
        print(f"  Warning: no series returned for {missing}")

    columns = ["series_id", "metric", "year", "month", "date", "value", "footnotes"]
    df = pd.DataFrame(rows, columns=columns)
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values(["metric", "date"]).reset_index(drop=True)


# ==============================================================================
# 2. QCEW: County-Level Employment & Weekly Wages by Industry (CSV Slice API)
# ==============================================================================
def fetch_qcew_counties(
    year: int,
    quarter: str,
    industries: dict[str, str],
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """
    Fetch county-level QCEW data for the requested year, quarter ('1'-'4' or 'a'),
    and industries.

    agglvl_code 70 = County, Total Covered (own_code 0)
    agglvl_code 74 = County, NAICS 2-digit Sector (own_code 5 = Private)
    """
    own_session = session is None
    sess = session or create_session()
    frames = []
    try:
        for code, label in industries.items():
            url = f"https://data.bls.gov/cew/data/api/{year}/{quarter}/industry/{code}.csv"
            print(f"  Downloading QCEW {year} Q{quarter} - {label}...")
            resp = sess.get(url, headers=HEADERS, timeout=60)
            content_type = resp.headers.get("Content-Type", "")
            if resp.status_code != 200 or "html" in content_type.lower():
                raise BLSFeedError(
                    f"HTTP {resp.status_code} fetching QCEW {code}: {resp.text[:200]!r}"
                )

            df = pd.read_csv(
                io.StringIO(resp.text),
                dtype={"area_fips": str, "industry_code": str},
                low_memory=False,
            )
            # Keep county-level rows only (drop US/state/MSA aggregates & suppressed rows)
            if code == "10":
                mask = (df["agglvl_code"] == 70) & (df["own_code"] == 0)
            else:
                mask = (df["agglvl_code"] == 74) & (df["own_code"] == 5)
            df = df[mask & (df["disclosure_code"].fillna("") != "N")].copy()
            df["industry_label"] = label
            frames.append(df)
    finally:
        if own_session:
            sess.close()

    if not frames:
        return pd.DataFrame()

    combined = pd.concat(frames, ignore_index=True)
    keep_cols = [
        "area_fips",
        "own_code",
        "industry_code",
        "industry_label",
        "agglvl_code",
        "year",
        "qtr",
        "annual_avg_estabs",
        "annual_avg_emplvl",
        "total_annual_wages",
        "annual_avg_wkly_wage",
        "avg_annual_pay",
        "qtrly_estabs",
        "month1_emplvl",
        "month2_emplvl",
        "month3_emplvl",
        "total_qtrly_wages",
        "avg_wkly_wage",
    ]
    available = [c for c in keep_cols if c in combined.columns]
    return combined[available]


# ==============================================================================
# 3. OEWS: Occupation Wages & Percentiles (Metro Areas & National)
# ==============================================================================
def fetch_oews_zip(
    two_digit_year: str,
    geo_suffix: str,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """
    Fetch and parse an OEWS Excel archive for ``two_digit_year`` (e.g. '24') and
    ``geo_suffix`` ('ma', 'st', 'nat').
    """
    url = f"https://www.bls.gov/oes/special-requests/oesm{two_digit_year}{geo_suffix}.zip"
    print(f"  Downloading {url}...")

    own_session = session is None
    sess = session or create_session()
    try:
        resp = sess.get(url, headers=HEADERS, timeout=120)
        if resp.status_code != 200:
            raise BLSFeedError(f"HTTP {resp.status_code} fetching OEWS {url}")
    finally:
        if own_session:
            sess.close()

    try:
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            # Archives can hold several workbooks: oesm24ma.zip has BOS_ (nonmetropolitan areas),
            # MSA_ (metropolitan areas) and file_descriptions. Pick the one for this geography
            # by name; taking the first listed silently returned nonmetropolitan data.
            xlsx_files = [
                name for name in zf.namelist()
                if name.lower().endswith(".xlsx") and "file_descriptions" not in name.lower()
            ]
            prefix = {"ma": "msa_"}.get(geo_suffix)
            if prefix:
                xlsx_files = [n for n in xlsx_files if n.rsplit("/", 1)[-1].lower().startswith(prefix)]
            if len(xlsx_files) != 1:
                raise BLSFeedError(
                    f"Expected one data workbook inside {url}, found: {xlsx_files or zf.namelist()}"
                )
            with zf.open(xlsx_files[0]) as f:
                df = pd.read_excel(f, engine="openpyxl", dtype={"AREA": str, "area": str})
    except zipfile.BadZipFile as exc:
        raise BLSFeedError(f"Invalid zip archive returned from {url}") from exc

    df.columns = [c.strip().lower() for c in df.columns]

    # Convert BLS suppression symbols ('*', '#', '**') to NaN in numeric columns
    numeric_cols = [
        "tot_emp",
        "emp_prse",
        "jobs_1000",
        "loc_quotient",
        "h_mean",
        "a_mean",
        "mean_prse",
        "h_pct10",
        "h_pct25",
        "h_median",
        "h_pct75",
        "h_pct90",
        "a_pct10",
        "a_pct25",
        "a_median",
        "a_pct75",
        "a_pct90",
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


# ==============================================================================
# 4. QCEW official benchmarks: published US000 and statewide rows (Task 3)
# ==============================================================================
def fetch_official_benchmarks(industry_codes, year: int = 2024, session=None) -> pd.DataFrame:
    """Download BLS's published US000 and statewide private-sector rows for each industry.

    Also counts suppressed (disclosure_code "N") county rows per state, which explain why
    county sums fall short of the official totals.
    """
    sess = session or create_session()
    frames = []
    try:
        for code in sorted(set(industry_codes)):
            api_code = code.replace('-', '_')
            url = f'https://data.bls.gov/cew/data/api/{year}/a/industry/{api_code}.csv'
            resp = sess.get(url, timeout=60, headers=HEADERS)
            if resp.status_code != 200 or 'html' in resp.headers.get('Content-Type', '').lower():
                raise BLSFeedError(f'HTTP {resp.status_code} fetching {url}')
            o = pd.read_csv(io.StringIO(resp.text), dtype={'area_fips': str, 'own_code': str, 'disclosure_code': str})
            private = o.own_code.eq('5')
            national = o.loc[private & o.agglvl_code.eq(14) & o.area_fips.eq('US000')].assign(level='national')
            state = o.loc[private & o.agglvl_code.eq(54) & o.area_fips.str[:2].isin(STATE_ABBR)].assign(level='state')
            if len(national) != 1:
                raise ValueError(f'{url}: expected exactly one US000 private row, found {len(national)}')
            county_level = o.loc[private & o.agglvl_code.eq(74) & o.area_fips.str[:2].isin(STATE_ABBR)]
            counties = county_level.loc[~county_level.area_fips.str.endswith(('000', '999'))]
            # XX999 = "statewide, county unknown": real jobs (often remote or multi-site
            # employers) that are in the state/US totals but cannot be placed in a county.
            unknown = county_level.loc[county_level.area_fips.str.endswith('999')
                                       & county_level.disclosure_code.fillna('').ne('N')]
            suppressed = counties.disclosure_code.eq('N')
            st_key = counties.area_fips.str[:2]
            per_state = pd.DataFrame({
                'suppressed_counties': suppressed.groupby(st_key).sum(),
                'published_county_rows': suppressed.groupby(st_key).size()})
            unk = unknown.groupby(unknown.area_fips.str[:2])[['annual_avg_emplvl', 'total_annual_wages']].sum()
            per_state['unknown_county_jobs'] = unk.annual_avg_emplvl
            per_state['unknown_county_payroll'] = unk.total_annual_wages
            per_state = per_state.fillna(0)
            state = state.join(per_state, on=state.area_fips.str[:2])
            national = national.assign(**per_state.sum().to_dict())
            part = pd.concat([national, state])
            part['industry_code'] = code
            part['source_url'] = url
            frames.append(part)
    finally:
        if session is None:
            sess.close()
    cols = ['industry_code', 'level', 'area_fips', 'disclosure_code', 'annual_avg_emplvl', 'total_annual_wages',
            'annual_avg_wkly_wage', 'suppressed_counties', 'published_county_rows', 'unknown_county_jobs',
            'unknown_county_payroll', 'source_url']
    out = pd.concat(frames, ignore_index=True)[cols]
    for col in ['suppressed_counties', 'published_county_rows', 'unknown_county_jobs', 'unknown_county_payroll']:
        out[col] = out[col].fillna(0).astype('int64')
    out['year'] = year
    return out


# ==============================================================================
# 5. Build data/: download, validate, then replace the CSVs
# ==============================================================================
ROOT = Path(__file__).resolve().parent
EXTRA_SERIES = {
    'CUSR0000SAM': 'CPI_Medical_Care',
    'CUSR0000SEHF01': 'CPI_Electricity',
    'CUSR0000SETE': 'CPI_Motor_Vehicle_Insurance',
}
METRO_SERIES = {
    'CUURS23BSAH1': 'Detroit shelter',
    'SMU26198200500000003': 'Detroit wages',
    'CUUR0000SAH1': 'US shelter',
    'CEU0500000003': 'US wages',
}
# These national series are used by version 7's charts.
REQUIRED_METRICS = {
    'Avg_Hourly_Earnings_Private', 'CPI_All_Items', 'CPI_Shelter',
    'CPI_Food', 'CPI_Energy', 'CPI_Medical_Care', 'CPI_Electricity',
    'CPI_Motor_Vehicle_Insurance', 'JOLTS_Job_Openings_k', 'JOLTS_Hires_k',
    'JOLTS_Quits_k', 'JOLTS_Layoffs_Discharges_k',
}
PRICE_AND_WAGE_METRICS = {
    'Avg_Hourly_Earnings_Private', 'CPI_All_Items', 'CPI_Shelter',
    'CPI_Food', 'CPI_Energy', 'CPI_Medical_Care', 'CPI_Electricity',
    'CPI_Motor_Vehicle_Insurance',
}


def require_columns(frame, columns, label):
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ValueError(f'{label}: missing columns {sorted(missing)}')
    if frame.empty:
        raise ValueError(f'{label}: returned no rows')


def validate_timeseries(frame, series_map, label, endpoint_metrics):
    require_columns(frame, ['series_id', 'metric', 'date', 'value'], label)
    frame = frame.copy()
    frame['date'] = pd.to_datetime(frame['date'], errors='raise')
    frame['value'] = pd.to_numeric(frame['value'], errors='coerce')
    if frame.duplicated(['date', 'metric']).any():
        raise ValueError(f'{label}: duplicate metric/month keys')
    actual = set(zip(frame['series_id'], frame['metric']))
    if actual != set(series_map.items()):
        raise ValueError(f'{label}: missing or unexpected series/metric mappings')
    if not frame['date'].dt.day.eq(1).all():
        raise ValueError(f'{label}: observations are not monthly start dates')
    for metric in series_map.values():
        rows = frame.loc[frame['metric'].eq(metric)]
        if not rows['value'].notna().any():
            raise ValueError(f'{label}: {metric} has no numeric observations')
    for metric in endpoint_metrics:
        rows = frame.loc[frame['metric'].eq(metric)].set_index('date')['value']
        for date in (pd.Timestamp('2015-12-01'), pd.Timestamp('2025-12-01')):
            if date not in rows.index or pd.isna(rows.loc[date]) or rows.loc[date] <= 0:
                raise ValueError(f'{label}: {metric} missing a positive endpoint at {date.date()}')
    return frame.sort_values(['metric', 'date']).reset_index(drop=True)


def validate_qcew(frame):
    columns = ['area_fips', 'industry_code', 'industry_label', 'own_code',
               'year', 'qtr', 'annual_avg_emplvl', 'annual_avg_estabs',
               'total_annual_wages', 'annual_avg_wkly_wage']
    require_columns(frame, columns, 'QCEW')
    frame = frame.copy()
    frame['area_fips'] = frame['area_fips'].astype(str).str.zfill(5)
    frame['industry_code'] = frame['industry_code'].astype(str)
    frame['qtr'] = frame['qtr'].astype(str).str.upper()
    if not pd.to_numeric(frame['year'], errors='coerce').eq(2024).all() or not frame['qtr'].eq('A').all():
        raise ValueError('QCEW: expected annual 2024 observations only')
    keys = ['area_fips', 'industry_code', 'year', 'qtr', 'own_code']
    if frame.duplicated(keys).any():
        raise ValueError('QCEW: duplicate county/industry/year/ownership keys')
    missing = set(QCEW_INDUSTRIES.values()) - set(frame['industry_label'])
    if missing:
        raise ValueError(f'QCEW: industries missing: {sorted(missing)}')
    return frame


def validate_oews(frame, regional):
    columns = ['occ_code', 'occ_title', 'o_group', 'i_group', 'a_median',
               'tot_emp', 'a_pct10', 'a_pct90']
    if regional:
        columns += ['area', 'prim_state']
    label = 'OEWS regional' if regional else 'OEWS national'
    require_columns(frame, columns, label)
    # Match the dashboard's analytical subset; suppressed wages remain missing.
    detail = frame.loc[frame['o_group'].eq('detailed') & frame['i_group'].eq('cross-industry')]
    if detail.empty:
        raise ValueError(f'{label}: no detailed cross-industry occupations')
    keys = ['area', 'occ_code'] if regional else ['occ_code']
    if detail.duplicated(keys).any():
        raise ValueError(f'{label}: duplicate analytical occupation keys')
    if not pd.to_numeric(detail['a_median'], errors='coerce').gt(0).any():
        raise ValueError(f'{label}: no usable annual median wages')
    if regional and not detail['prim_state'].eq('MI').any():
        raise ValueError(f'{label}: no Michigan observations for the dashboard')
    # area_type 4 = metropolitan statistical area; 6 = nonmetropolitan area (wrong workbook).
    if regional and not pd.to_numeric(frame['area_type'], errors='coerce').eq(4).all():
        raise ValueError(f'{label}: expected metropolitan areas only (area_type 4)')
    return frame


def build(output_dir):
    """Download and validate everything before replacing any dashboard CSV."""
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    all_series = {**SERIES_MAP, **EXTRA_SERIES}
    if not REQUIRED_METRICS.issubset(set(all_series.values())):
        raise ValueError('SERIES_MAP + EXTRA_SERIES lack required dashboard series')
    receipt = {'retrieved_at_utc': datetime.now(timezone.utc).isoformat(),
               'timeseries_years': [2015, 2025], 'qcew_year': 2024,
               'oews_release': 'May 2024', 'files': []}
    # fetch_oews_zip picks the metropolitan (MSA_) workbook from the 'ma' archive;
    # validate_oews checks that. Metro Detroit shelter/wage series come from the API.
    with tempfile.TemporaryDirectory(prefix='.bls-staging-', dir=output_dir) as staging:
        staging = Path(staging)
        with create_session() as session:
            print('1/6 Fetching expanded national monthly series (2015-2025)...', flush=True)
            national = validate_timeseries(
                fetch_bls_timeseries(all_series, 2015, 2025, session=session),
                all_series, 'Expanded time series', PRICE_AND_WAGE_METRICS)
            national.to_csv(staging / 'bls_timeseries_expanded.csv', index=False, date_format='%Y-%m-%d')
            print('2/6 Fetching annual 2024 county employment and wages...', flush=True)
            county = validate_qcew(fetch_qcew_counties(2024, 'a', QCEW_INDUSTRIES, session=session))
            county.to_csv(staging / 'bls_qcew_county.csv', index=False)
            print('3/6 Fetching May 2024 national occupational wages...', flush=True)
            occupations = validate_oews(fetch_oews_zip('24', 'nat', session=session), regional=False)
            occupations.to_csv(staging / 'bls_oews_national.csv', index=False)
            print('4/6 Fetching May 2024 regional occupational wages...', flush=True)
            regional = validate_oews(fetch_oews_zip('24', 'ma', session=session), regional=True)
            regional.to_csv(staging / 'bls_oews_msa.csv', index=False)
            print('5/6 Fetching Metro Detroit and U.S. comparison series...', flush=True)
            metro = validate_timeseries(
                fetch_bls_timeseries(METRO_SERIES, 2015, 2025, session=session),
                METRO_SERIES, 'Metro comparison', set(METRO_SERIES.values()))
            metro.to_csv(staging / 'bls_metro_detroit_comparison.csv', index=False, date_format='%Y-%m-%d')
            print('6/6 Fetching official QCEW US000/statewide benchmarks for Task 3...', flush=True)
            sectors = county.loc[county['industry_label'].ne('Total_All_Industries'), 'industry_code'].unique()
            benchmarks = fetch_official_benchmarks(sectors, 2024, session=session)
            benchmarks.to_csv(staging / 'bls_qcew_official_benchmarks.csv', index=False)
        frames = {
            'bls_timeseries_expanded.csv': national, 'bls_qcew_county.csv': county,
            'bls_oews_national.csv': occupations, 'bls_oews_msa.csv': regional,
            'bls_metro_detroit_comparison.csv': metro,
            'bls_qcew_official_benchmarks.csv': benchmarks,
        }
        for name, frame in frames.items():
            path = staging / name
            receipt['files'].append({'name': name, 'rows': len(frame),
                                     'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        (staging / 'bls_download_receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        # All downloads passed validation. Each file replacement is atomic;
        # replacing the complete set is not a multi-file transaction.
        for name in [*frames, 'bls_download_receipt.json']:
            os.replace(staging / name, output_dir / name)
        for item in receipt['files']:
            print(f"Saved {item['name']}: {item['rows']:,} rows", flush=True)
    print(f'Complete. Dashboard files are in {output_dir}')
    print('Fresh BLS revisions may differ from previously downloaded results.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'data',
                        help='CSV destination; default is data/ beside this script')
    args = parser.parse_args()
    try:
        build(args.output_dir)
    except Exception as exc:
        parser.exit(1, f'Download failed: {exc}\nCheck connectivity and BLS availability/API limits.\n')


if __name__ == '__main__':
    main()
