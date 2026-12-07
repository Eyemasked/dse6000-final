"""Overview tab: introduction, research questions, key findings, a guide to the tabs, and data preparation."""
from dash import html

from . import data
from .paychecks import period_note
from .style import PANEL, cards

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
    'Use annual wage columns, not hourly: occupations without a standard 2,080-hour year (e.g. teachers, pilots) '
    'have no hourly figures. Top-coded wages (very high earners above the BLS reporting ceiling) are blank, so '
    'pay-range charts only rank occupations with published 10th and 90th percentiles.',
    'Small-area outliers: a tiny metro with a few hundred workers in a rare job can show a location quotient above '
    '100, and a few small counties have extreme weekly wages. The metro scatter applies an adjustable employment '
    'floor and the county charts clip the axis at the 99th percentile, stating how many points are off-scale.',
    'Fix the OEWS download to read the metropolitan-area workbook (393 MSAs) instead of the nonmetropolitan one '
    'that the starter script picked by default.',
]


TAB_GUIDE = [
    ('Cost of Living', 'which consumer prices rose fastest, month by month and year over year'),
    ('Paychecks', 'nominal vs. real wages, purchasing power by period, the jobs market, and Metro Detroit'),
    ('Wages by Place & Job', 'county wages by industry, typical county vs. typical worker (Task 3), occupations, '
                      'and the wage predictor (Task 5)'),
    ('Budget Planner', 'what historical or hypothetical price changes mean for a monthly budget'),
]


def _executive_summary():
    growth = data.growth
    fastest = data.price_comparison.iloc[-1]
    biggest_gap = data.industry_gaps.iloc[0]
    return html.Div([
        html.H2('Key findings'),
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
    growth = data.growth
    intro = html.Div([
        html.P('Over the last ten years, did American paychecks keep up with the cost of living? This dashboard '
               'combines four Bureau of Labor Statistics datasets: monthly consumer prices, wages and job '
               'turnover (2015–2025); 2024 county wages by industry (QCEW); and 2024 occupational wages (OEWS).'),
        html.P('Primary lens: inflation versus paychecks. National price changes provide context for regional and '
               'occupational wage differences; they are not local cost-of-living estimates.'),
    ])
    headline = cards([('Hourly wage growth, Dec 2015–Dec 2025', f'{growth.Wages:.2f}%'),
                      ('Overall inflation (CPI)', f'{growth["Overall CPI"]:.2f}%'),
                      ('Real wage growth', f'{data.real_wage_growth:+.2f}%'),
                      ('Shelter minus wage growth', f'{growth.Shelter - growth.Wages:+.2f} pp')])
    guide = html.Div([
        html.H2('How to use this dashboard'),
        html.Ul([html.Li([html.B(name), ': ', text]) for name, text in TAB_GUIDE]),
    ])
    questions = html.Div([html.H2('Research questions'), html.Ol([html.Li(q) for q in RESEARCH_QUESTIONS])])
    cleaning = html.Div([
        html.H2('Data preparation and limitations'),
        html.Ol([html.Li(step) for step in CLEANING_STEPS]),
        html.P('County suppression and selected-industry coverage limit county comparisons. OEWS annual medians, '
               'QCEW weekly averages and '
               'national hourly earnings are different measures.'),
        html.P(_expansion_note()),
    ])
    return [
        html.H2('Introduction'),
        intro,
        headline,
        html.Div(questions, style=PANEL),
        html.Div(_executive_summary(), style=PANEL),
        html.Div(guide, style=PANEL),
        html.Details([html.Summary(f'Data preparation and limitations ({len(CLEANING_STEPS)} steps)',
                                   style={'cursor': 'pointer'}),
                      cleaning], style=PANEL),
    ]
