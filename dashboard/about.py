"""Collapsible footer: executive summary, research questions and data-preparation notes."""
from dash import html

from . import data
from .paychecks import period_note

RESEARCH_QUESTIONS = [
    'How did shelter inflation compare with hourly wage growth over ten years?',
    'How did real purchasing power and labor-market tightness change before, during and after COVID?',
    'Which consumer price categories grew faster than wages?',
    'How do wages vary geographically and how does Metro Detroit shelter inflation compare with local wages and '
    'national shelter inflation?',
    'How accurately can county-industry weekly wages be predicted from location and employment characteristics?',
]

CLEANING_STEPS = [
    'Parse monthly dates and numeric values; check duplicate metric/month keys.',
    'Reshape time series to monthly wide format and retain missing observations, including October 2025 CPI; '
    'no interpolation.',
    'Rebase price and wage series to December 2015 = 100 and deflate nominal wages using overall CPI.',
    'Read FIPS as strings to preserve leading zeros; exclude statewide (XX000), county-unknown (XX999) and '
    'territory (PR, VI) codes, and document the jobs this removes against official BLS totals.',
    'Restrict QCEW to annual 2024 private-sector records and selected industries; exclude missing or nonpositive '
    'employment, establishments, payroll and wages.',
    'Retain detailed cross-industry SOC occupations only; convert suppressed or nonnumeric OEWS values to missing '
    'rather than zero.',
    'Match regional and national occupations by SOC code; compare annual median wages separately from QCEW weekly '
    'averages.',
    'Engineer workers per establishment; split modeling data by county and exclude payroll to avoid target leakage.',
]


def _executive_summary():
    growth = data.growth
    fastest = data.price_comparison.iloc[-1]
    biggest_gap = data.industry_gaps.iloc[0]
    return html.Div([
        html.H2('Executive summary'),
        html.P(f'Over ten years, hourly wages rose {growth.Wages:.2f}% and overall CPI rose '
               f'{growth["Overall CPI"]:.2f}%; real hourly wages changed {data.real_wage_growth:+.2f}%. '
               f'Shelter outpaced wages by {growth.Shelter - growth.Wages:.2f} percentage points.'),
        html.P(f'Fastest-growing selected price category: {fastest["Category"]} ({fastest["Growth (%)"]:.2f}%). '
               f'Largest county wage gap: {biggest_gap.industry}, ${biggest_gap.gap:,.2f} per week between the '
               'weighted wage and county median.'),
        html.P('Real wage changes by period: ' + period_note()),
        html.P('National CPI is not a local cost-of-living measure; these descriptive comparisons do not establish '
               'causal effects.'),
    ])


def _expansion_note():
    window = data.prices_and_wages
    missing = ', '.join(f'{col}: {window[col].isna().sum()}' for col in window.columns)
    return (f'Expanded BLS time series: {len(data.monthly_long):,} rows, including medical care, electricity and '
            'motor vehicle insurance retrieved by fetch_bls_data_expanded.py. Missing months in the comparison '
            f'period: {missing}. No imputation.')


def layout():
    questions = html.Div([
        html.H2('Research questions'),
        html.Ol([html.Li(q) for q in RESEARCH_QUESTIONS]),
        html.P('Primary lens: inflation versus paychecks. National price changes provide context for regional and '
               'occupational wage differences; they are not local cost-of-living estimates.'),
    ])
    cleaning = html.Div([
        html.H2('Data preparation and limitations'),
        html.Ol([html.Li(step) for step in CLEANING_STEPS]),
        html.P('The regional OEWS file contains nonmetropolitan areas, not Detroit metro. County suppression and '
               'selected-industry coverage limit comparisons. OEWS annual medians, QCEW weekly averages and '
               'national hourly earnings are different measures.'),
    ])
    return html.Details([
        html.Summary('Research questions, findings and data preparation'),
        _executive_summary(),
        questions,
        html.P(_expansion_note()),
        cleaning,
    ])
