"""Wages by Place & Job tab (module name kept from its earlier "Where We Work" title).

Sections:
    County wages        violin, histogram and state scatter for one industry (dropdown callback),
                        plus an industry treemap and a state map
    Task 3              typical county vs. typical worker, verified against official BLS totals
    Occupational wages  top medians, widest pay ranges, employment vs. pay, Michigan gaps
    Wage predictor      model comparison and a live prediction form (Task 5)
"""
import plotly.express as px
import plotly.graph_objects as go
from dash import Input, Output, callback, dcc, html

import qcew_weighted_wages as qcew

from . import data
from .model import train_and_compare

from .style import BLUE, MUTED, ORANGE, PANEL_BG, YELLOW, chart, row, subtabs, table

models = train_and_compare(data.county_wages)

WEEKLY_WAGE = {'annual_avg_wkly_wage': 'Weekly wage ($)'}


# ---------------------------------------------------------------------------
# County wages
# ---------------------------------------------------------------------------

def industry_treemap():
    fig = px.treemap(data.industry_gaps, path=['industry'], values='employment', color='weighted_weekly',
                      color_continuous_scale='Cividis', title='Employment by industry | eligible county records, 2024',
                      labels={'employment': 'Jobs', 'weighted_weekly': 'USD/week'})
    fig.update_traces(root_color=PANEL_BG)
    return fig


def state_wage_map():
    fig = px.choropleth(data.state_wages, locations='State', locationmode='USA-states', scope='usa',
                         color='Weekly wage', color_continuous_scale='Cividis',
                         title='Weighted weekly wages by state | selected industries, 2024',
                         labels={'Weekly wage': 'USD/week'}, hover_data={'employment': True})
    fig.update_geos(bgcolor=PANEL_BG, lakecolor=PANEL_BG, showlakes=False)
    return fig


def wage_axis_range(counties, gaps):
    """Wage-axis range: from just below the lowest county to the 99th percentile (or the weighted wage,
    if higher) plus 10%, so a handful of extreme small counties don't squash the chart."""
    wages = counties.annual_avg_wkly_wage
    return [wages.min() * 0.9, max(wages.quantile(0.99), gaps.weighted_weekly) * 1.1]


def county_violin(counties, industry, gaps, axis_range):
    """County wage distribution with the typical-county and typical-worker values marked."""
    fig = px.violin(counties, x='annual_avg_wkly_wage', box=True, points='outliers',
                    title=f'{industry}: county wage distribution', labels=WEEKLY_WAGE)
    fig.update_xaxes(range=axis_range)
    fig.add_vline(x=gaps.weighted_weekly, line_dash='dash', line_color=BLUE)
    fig.add_vline(x=gaps.county_median, line_dash='dot', line_color=ORANGE)
    # Weighted is always above the median here, so the labels point away from each other.
    fig.add_annotation(x=gaps.weighted_weekly, y=1, yref='paper', text='Weighted (typical worker)',
                       showarrow=False, xanchor='left', yanchor='bottom', font={'color': BLUE})
    fig.add_annotation(x=gaps.county_median, y=1, yref='paper', text='Median (typical county)',
                       showarrow=False, xanchor='right', yanchor='bottom', font={'color': ORANGE})
    fig.update_layout(margin={'t': 90})
    return fig


def county_histogram(counties, axis_range):
    fig = px.histogram(counties, x='annual_avg_wkly_wage', title='How many counties pay each wage level',
                       labels=WEEKLY_WAGE)
    start, end = axis_range
    fig.update_traces(xbins={'start': start, 'end': end, 'size': (end - start) / 40})
    fig.update_xaxes(range=axis_range)
    fig.update_yaxes(title='Counties')
    return fig


def state_gap_scatter(states, industry):
    """Each state's county median vs. its weighted average, against a y = x line."""
    values = states[['unweighted_median', 'weighted_avg']]
    low, high = values.min().min() * 0.95, values.max().max() * 1.05
    fig = px.scatter(states, x='unweighted_median', y='weighted_avg', size='employment', size_max=34, text='state',
                     hover_data={'counties': True, 'employment': ':,', 'gap': ':,.0f'},
                     title=f'{industry}: state county-median vs. weighted wage',
                     labels={'unweighted_median': 'Unweighted county median ($/week)',
                             'weighted_avg': 'Employment-weighted average ($/week)',
                             'employment': 'Jobs', 'counties': 'Counties', 'gap': 'Gap ($/week)'})
    fig.update_traces(textposition='middle center', textfont={'size': 9, 'color': '#172533'},
                      marker={'color': BLUE, 'opacity': 0.85})
    fig.add_trace(go.Scatter(x=[low, high], y=[low, high], mode='lines', line={'dash': 'dash', 'color': MUTED},
                             name='y = x (no gap)', hoverinfo='skip'))
    fig.update_xaxes(range=[low, high])
    fig.update_yaxes(range=[low, high])
    return fig


@callback(Output('county-charts', 'children'), Input('county-industry', 'value'))
def county_charts(industry):
    counties = data.county_wages[data.county_wages.industry.eq(industry)]
    gaps = data.industry_gaps[data.industry_gaps.industry.eq(industry)].iloc[0]
    states = data.state_gaps[data.state_gaps.industry.eq(industry)]
    states_above = (states.weighted_avg > states.unweighted_median).sum()
    axis_range = wage_axis_range(counties, gaps)
    off_scale = counties.loc[counties.annual_avg_wkly_wage > axis_range[1], 'annual_avg_wkly_wage']
    off_scale_note = (f' {len(off_scale)} small-county outliers (up to ${off_scale.max():,.0f}/week) are beyond the '
                      'right edge so they do not squash the chart.' if len(off_scale) else '')
    return [
        row(chart(county_violin(counties, industry, gaps, axis_range),
                  f'Weighted weekly wage ${gaps.weighted_weekly:,.2f} (blue dashed) vs. county median '
                  f'${gaps.county_median:,.2f} (orange dotted). The right tail is high-wage counties that employ '
                  'a large share of workers.' + off_scale_note),
            chart(county_histogram(counties, axis_range),
                  'Most counties cluster near the median; the few large, high-paying counties sit in the thin '
                  'right tail.')),
        chart(state_gap_scatter(states, industry),
              "Each bubble is a state. Points above the dashed line mean the state's workers earn more than its "
              f'typical county, because the bigger counties pay more. {states_above} of {len(states)} states are '
              f'above the line for {industry}.'),
    ]


# ---------------------------------------------------------------------------
# Task 3: typical county vs. typical worker
# ---------------------------------------------------------------------------

INDUSTRY_GAP_COLUMNS = {
    'industry': 'Industry', 'counties': 'Counties', 'county_median': 'County median $/wk',
    'county_mean': 'County mean $/wk', 'weighted_weekly': 'Weighted $/wk', 'gap': 'Gap $', 'gap_pct': 'Gap %',
    'top5pct_county_job_share': 'Jobs in largest 5% of counties (%)',
    'counties_for_half_of_jobs': 'Counties holding half the jobs',
    'jobs_above_county_median_pct': 'Jobs in above-median-wage counties (%)',
}
NATIONAL_CHECK_COLUMNS = {
    'industry': 'Industry', 'calculated_weekly': 'County-sum estimate $/wk', 'official_weekly': 'BLS US000 $/wk',
    'difference': 'Difference $', 'difference_pct': 'Difference %', 'employment_coverage_pct': 'Jobs covered (%)',
    'excluded_jobs': 'Jobs not in county file', 'excluded_jobs_weekly_wage': 'Their implied $/wk',
    'unknown_county_jobs': '…in "county unknown" (XX999)',
    'suppressed_other_jobs': '…in suppressed counties / other', 'suppressed_counties': 'Suppressed counties',
}


def industry_gap_dumbbell():
    """For each industry: county median (orange) to weighted average (blue), with the county mean."""
    gaps = data.industry_gaps.sort_values('gap')
    fig = go.Figure()
    for _, row in gaps.iterrows():
        fig.add_trace(go.Scatter(x=[row.county_median, row.weighted_weekly], y=[row.industry] * 2, mode='lines',
                                 line={'color': MUTED, 'width': 3}, showlegend=False, hoverinfo='skip'))
    fig.add_trace(go.Scatter(x=gaps.county_median, y=gaps.industry, mode='markers',
                             name='Typical county (unweighted median)', marker={'size': 13, 'color': ORANGE},
                             customdata=gaps.counties,
                             hovertemplate='%{y}<br>County median: $%{x:,.0f}/week<br>%{customdata:,} counties'
                                           '<extra></extra>'))
    fig.add_trace(go.Scatter(x=gaps.county_mean, y=gaps.industry, mode='markers', name='Unweighted county mean',
                             marker={'size': 9, 'color': YELLOW, 'symbol': 'diamond'},
                             hovertemplate='%{y}<br>County mean: $%{x:,.0f}/week<extra></extra>'))
    fig.add_trace(go.Scatter(x=gaps.weighted_weekly, y=gaps.industry, mode='markers',
                             name='Typical worker (employment-weighted)', marker={'size': 13, 'color': BLUE},
                             customdata=gaps.gap_pct,
                             hovertemplate='%{y}<br>Weighted: $%{x:,.0f}/week<br>Gap: %{customdata:+.0f}% vs county '
                                           'median<extra></extra>'))
    fig.update_layout(title='Typical county vs. typical worker | private sector, 2024',
                      xaxis_title='Average weekly wage ($)', yaxis_title=None, height=420)
    return fig


def industry_gap_insight():
    top = data.industry_gaps.iloc[0]                            # largest $ gap
    low = data.industry_gaps.sort_values('gap_pct').iloc[0]     # smallest % gap
    return (f'{top.industry} has the largest gap: the typical worker earns ${top.weighted_weekly:,.0f}/week, '
            f'{top.gap_pct:.0f}% above the typical county (${top.county_median:,.0f}). '
            f'Just {top.counties_for_half_of_jobs} of its {top.counties:,} counties hold half its jobs, and the '
            f'largest 5% of counties hold {top.top5pct_county_job_share:.0f}% of them. Those big counties are also '
            'the high-wage ones, so weighting by employment pulls the average far above the median county. '
            f'{low.industry} has the smallest gap ({low.gap_pct:.0f}%): its jobs are spread across many counties, '
            'so most counties look like the typical worker. '
            "Every industry's weighted average sits above its county median, so in every sector larger counties "
            'pay more.')


def state_check_scatter(states):
    fig = px.scatter(states, x='employment_coverage_pct', y='difference', color='industry', hover_name='state',
                     size='annual_avg_emplvl', size_max=28,
                     hover_data={'calculated_weekly': ':,.0f', 'official_weekly': ':,.0f',
                                 'suppressed_counties': True, 'unknown_county_jobs': ':,',
                                 'annual_avg_emplvl': ':,', 'industry': False},
                     title='Statewide check: county-sum estimate vs. official BLS state figure',
                     labels={'employment_coverage_pct': 'Share of official state jobs present in county file (%)',
                             'difference': 'County-sum estimate − official ($/week)', 'industry': 'Industry',
                             'annual_avg_emplvl': 'Official jobs'})
    fig.add_hline(y=0, line_dash='dash', line_color=MUTED)
    return fig


def verification_section():
    """Compare the county-summed weighted wages with BLS's published US000 and statewide rows."""
    national = data.bench_national.sort_values('difference_pct')
    top_industry = data.industry_gaps.iloc[0].industry
    top = national.set_index('industry').loc[top_industry]
    states = data.bench_state.copy()
    states['abs_diff'] = states.difference.abs()
    worst = states.sort_values('abs_diff', ascending=False).iloc[0]
    share_within_1 = (states.abs_diff <= 1).mean() * 100

    national_note = (
        f'Nationally, the county-summed weighted wages are within {national.difference_pct.abs().max():.1f}% of '
        "BLS's published US000 private-sector figures. They differ at all because the county file only covers "
        f'{national.employment_coverage_pct.min():.0f}–{national.employment_coverage_pct.max():.0f}% of official '
        'jobs. Two kinds of jobs are missing: (1) counties BLS suppresses for confidentiality (disclosure_code '
        '"N"), and (2) "statewide, county unknown" XX999 jobs, which the 000/999 filter removes. '
        f'In {top_industry}, {top.unknown_county_jobs:,.0f} of the {top.excluded_jobs:,.0f} missing jobs are '
        f'XX999 jobs, and the missing jobs average ${top.excluded_jobs_weekly_wage:,.0f}/week. They are mostly '
        'high-paid remote or multi-site positions.')
    state_note = (
        f'Across {len(states)} state-industry pairs, {share_within_1:.0f}% match the official state row to within '
        f'$1/week (median gap ${states.abs_diff.median():.2f}). The large misses are on the left, where coverage '
        f'is low. The largest is {worst.industry} in {worst.state}: only {worst.employment_coverage_pct:.0f}% of '
        f"the state's jobs are in the county file ({worst.suppressed_counties} of its counties are suppressed), "
        f'so the county-sum estimate is off by ${worst.difference:+,.0f}/week. '
        'The gaps come from which jobs are included, not from the formula.')

    return [
        html.H4('Verification against official BLS totals'),
        table(national[list(NATIONAL_CHECK_COLUMNS)].rename(columns=NATIONAL_CHECK_COLUMNS)),
        html.P(national_note),
        chart(state_check_scatter(states), state_note,
              'U.S. Bureau of Labor Statistics, QCEW 2024 annual averages (county file and published US000/XX000 '
              'rows)'),
    ]


def task3_section():
    parts = [
        html.H3('Task 3 · "Typical county" vs. "typical worker"'),
        html.P('Unweighted: every county gets one vote (median of annual_avg_wkly_wage). Weighted: total payroll ÷ '
               '(52 × total employment), so each worker counts once. Example: 10 workers at $500 and 990 at $1,500 '
               'give a $1,000 county median but a $1,490 weighted average.'),
        chart(industry_gap_dumbbell(), industry_gap_insight()),
        table(data.industry_gaps[list(INDUSTRY_GAP_COLUMNS)].rename(columns=INDUSTRY_GAP_COLUMNS)),
    ]
    if data.bench_national is None:
        parts.append(html.P('Official benchmark file not found. Run `python fetch_bls_data.py` '
                            'and restart the dashboard.'))
    else:
        parts += verification_section()
    return html.Div(parts)


# ---------------------------------------------------------------------------
# Occupational wages
# ---------------------------------------------------------------------------

def top_median_bars():
    return px.bar(data.occupations_ranked.tail(15), x='a_median', y='occ_title', orientation='h', height=650,
                  title='Highest published national median wages',
                  labels={'a_median': 'Annual median wage ($)', 'occ_title': 'Occupation'})


def pay_range_chart():
    """Floating bars from the 10th to the 90th percentile of annual pay."""
    ranges = data.widest_pay_ranges
    fig = go.Figure(go.Bar(y=ranges.occ_title, x=ranges.spread, base=ranges.a_pct10, orientation='h',
                           customdata=ranges.a_pct90, marker_color=BLUE,
                           hovertemplate='%{y}: $%{base:,.0f} to $%{customdata:,.0f}<extra></extra>'))
    fig.update_layout(title='Widest published occupational pay ranges',
                      xaxis_title='Annual pay ($), 10th–90th percentile', height=650)
    return fig


def employment_vs_pay_scatter():
    return px.scatter(data.occupations_national.dropna(subset=['tot_emp', 'a_median']), x='tot_emp', y='a_median',
                      log_x=True, hover_name='occ_title', title='Employment and occupational wages',
                      labels={'tot_emp': 'Jobs (log scale)', 'a_median': 'Annual median wage ($)'})


def michigan_gap_boxes():
    order = data.michigan_gaps.groupby('metro').gap_pct.median().sort_values().index
    fig = px.box(data.michigan_gaps, x='gap_pct', y='metro', category_orders={'metro': list(order)}, height=620,
                 title='Michigan metro areas: occupation pay vs. the national median',
                 labels={'gap_pct': 'Difference from national median for the same occupation (%)', 'metro': ''})
    fig.add_vline(x=0, line_dash='dash', line_color=MUTED)
    return fig


METRO_EMPLOYMENT_FLOORS = [0, 100, 250, 500, 1000, 2500]


def metro_concentration_bubbles(occupation, min_jobs):
    """Is an occupation paid more in metros where it is more concentrated (location quotient > 1)?"""
    rows = data.occupations_regional.loc[data.occupations_regional.occ_title.eq(occupation)].dropna(
        subset=['loc_quotient', 'a_median', 'tot_emp'])
    shown = rows.loc[rows.tot_emp >= min_jobs]
    fig = px.scatter(shown, x='loc_quotient', y='a_median', size='tot_emp', size_max=40, hover_name='metro',
                     hover_data={'tot_emp': ':,', 'loc_quotient': ':.2f', 'a_median': ':$,.0f'},
                     title=f'{occupation}: concentration vs. pay across metro areas',
                     labels={'loc_quotient': 'Location quotient (1 = U.S. average concentration)',
                             'a_median': 'Annual median wage ($)', 'tot_emp': 'Jobs'})
    fig.update_traces(marker={'color': BLUE, 'opacity': 0.7, 'line': {'width': 0.5, 'color': '#ffffff'}})
    fig.add_vline(x=1, line_dash='dash', line_color=MUTED)
    return fig, rows, shown


@callback(Output('metro-bubbles', 'children'), Input('metro-occupation', 'value'), Input('metro-min-jobs', 'value'))
def metro_bubbles(occupation, floor_index):
    min_jobs = METRO_EMPLOYMENT_FLOORS[floor_index]
    fig, rows, shown = metro_concentration_bubbles(occupation, min_jobs)
    if len(shown) < 3:
        return html.P(f'Fewer than 3 metro areas have at least {min_jobs:,} {occupation} jobs. Lower the floor.')
    corr = shown[['loc_quotient', 'a_median']].corr(method='spearman').iloc[0, 1]
    pattern = ('metros where this job is more concentrated tend to pay more' if corr > 0.1 else
               'metros where this job is more concentrated tend to pay less' if corr < -0.1 else
               'there is no clear link between concentration and pay')
    dropped = rows.loc[rows.tot_emp < min_jobs]
    dropped_note = f' The {min_jobs:,}-job floor hides {len(dropped)} smaller metros.' if len(dropped) else ''
    if len(dropped) and dropped.loc_quotient.max() > shown.loc_quotient.max():
        dropped_note += (f' Their location quotients reach {dropped.loc_quotient.max():.1f}, above anything shown: '
                         'in a tiny metro a few workers can make the ratio spike.')
    return chart(fig, f'{len(shown)} metro areas shown. Rank correlation between concentration and median pay: '
                      f'{corr:+.2f}, so {pattern}.'
                      + dropped_note)


# ---------------------------------------------------------------------------
# Wage predictor (Task 5)
# ---------------------------------------------------------------------------

def actual_vs_predicted_scatter():
    results = models.test_results
    fig = px.scatter(results, x='Actual', y='Predicted', color='Industry', opacity=0.7,
                     title='Held-out test counties: actual vs. predicted weekly wage',
                     labels={'Actual': 'Actual ($/week)', 'Predicted': 'Predicted ($/week)'})
    top = max(results.Actual.max(), results.Predicted.max())
    fig.add_trace(go.Scatter(x=[0, top], y=[0, top], mode='lines', line={'dash': 'dash', 'color': MUTED},
                             name='Perfect prediction', hoverinfo='skip'))
    return fig


def underprediction_note():
    """How the model does on the top 5% highest-paying test counties."""
    results = models.test_results
    top = results.loc[results.Actual >= results.Actual.quantile(0.95)]
    shortfall = (top.Actual - top.Predicted).median()
    return (f'For the top 5% highest-paying test counties it predicts a median ${shortfall:,.0f}/week too low: '
            'rare high-wage counties are hard to learn from size, state and industry alone.')


def model_choice_note():
    best, other = models.metrics.iloc[0], models.metrics.iloc[1]
    cv = 'CV RMSE (training, 5-fold)'
    return (f'Why {best.Model}: it had the lower cross-validated error on the training counties '
            f'(${best[cv]:,.0f} vs. ${other[cv]:,.0f} per week), and the held-out test confirms it '
            f'(R² {best["Test R²"]:.2f} vs. {other["Test R²"]:.2f}). The linear model adds up one effect per '
            'feature and cannot express interactions (for example, workplace size may matter differently in '
            'Information than in Retail); a random forest can learn them. Ridge stays as an interpretable '
            'baseline. The test set '
            'was not used to choose the model, so its scores are an honest estimate for new counties.')


def predictor_section():
    industries = data.industries
    state_options = [{'label': f'{qcew.STATE_ABBR[fips]} ({fips})', 'value': fips}
                     for fips in data.state_fips_options]
    return [
        html.H3('Wage predictor'),
        html.P(f'Target: a county-industry average weekly wage. Features: state, industry, employment and workers '
               f'per establishment (payroll is excluded because the wage is computed from it). '
               f'{len(data.county_wages):,} records; {models.n_train:,} training and {models.n_test:,} test records, '
               'split by county so test counties are unseen places.'),
        table(models.metrics),
        html.P(model_choice_note()),
        chart(actual_vs_predicted_scatter(),
              f'{models.winner} predictions for the held-out test counties; points on the dashed line would be '
              'perfect. ' + underprediction_note()),
        html.H4('Try it: predict a county-industry weekly wage'),
        html.Div([
            html.Div([html.Label('State'),
                      dcc.Dropdown(state_options, '26', id='state', clearable=False)]),
            html.Div([html.Label('Industry'),
                      dcc.Dropdown(industries, industries[0], id='industry', clearable=False)]),
            html.Div([html.Label('Jobs in the county-industry'),
                      dcc.Input(id='employment', type='number', min=1, value=1000)]),
            html.Div([html.Label('Workers per establishment'),
                      dcc.Input(id='workers', type='number', min=0.01, value=20)]),
        ], className='form-grid'),
        html.H3(id='prediction', style={'background': PANEL_BG, 'padding': '16px', 'borderRadius': '10px'}),
        html.P('Estimates are county-industry averages, not individual salaries. Out-of-range inputs may be '
               'unreliable.'),
    ]


@callback(Output('prediction', 'children'), Input('state', 'value'), Input('industry', 'value'),
          Input('employment', 'value'), Input('workers', 'value'))
def predict(state, industry, employment, workers):
    if (not state or not industry or employment is None or workers is None
            or employment <= 0 or workers <= 0 or workers > employment):
        return 'Enter valid positive values; workers per establishment cannot exceed employment.'
    weekly = models.predict(state, industry, employment, workers)
    # Benchmarks: the actual employment-weighted wage for this industry nationally and in this state.
    national = data.industry_gaps.set_index('industry').loc[industry, 'weighted_weekly']
    state_abbr = qcew.STATE_ABBR[state]
    in_state = data.state_gaps.loc[data.state_gaps.industry.eq(industry) & data.state_gaps.state.eq(state_abbr)]
    lines = [f'Estimated weekly wage: ${weekly:,.2f} | Annual equivalent: ${weekly * 52:,.2f}',
             html.Br(), html.Small(f'{industry} benchmarks (actual 2024): U.S. ${national:,.0f}/week '
                                   f'({100 * (weekly / national - 1):+.0f}%)')]
    if len(in_state):
        state_wage = in_state.weighted_avg.iloc[0]
        lines.append(html.Small(f' · {state_abbr} ${state_wage:,.0f}/week ({100 * (weekly / state_wage - 1):+.0f}%)'))
    return lines


# ---------------------------------------------------------------------------

def county_section():
    industries = data.industries
    return [
        html.Label('Industry'),
        dcc.Dropdown(industries, industries[0], id='county-industry', clearable=False, style={'maxWidth': '420px'}),
        html.Div(id='county-charts'),
        row(chart(industry_treemap(),
                  'Rectangle size represents employment in the selected industries; color represents weighted '
                  'weekly wages.'),
            chart(state_wage_map(),
                  'State values pool eligible county records across the selected industries. Industry mix and '
                  'missing records affect comparisons; these are not official all-industry state averages.')),
    ]


def metro_controls():
    default = 'Software Developers' if 'Software Developers' in data.metro_occupation_options else \
        data.metro_occupation_options[0]
    return html.Div([
        html.Div([html.Label('Occupation (published in 100+ metro areas)'),
                  dcc.Dropdown(data.metro_occupation_options, default, id='metro-occupation', clearable=False)]),
        html.Div([html.Label('Only metros with at least this many jobs in the occupation'),
                  dcc.Slider(0, len(METRO_EMPLOYMENT_FLOORS) - 1, step=1, value=3, id='metro-min-jobs',
                             # 'drag' sends every change; the default 'mouseup' relies on Radix's
                             # release-time commit, which sometimes drops a drag and leaves the chart stale.
                             updatemode='drag',
                             marks={i: f'{v:,}' for i, v in enumerate(METRO_EMPLOYMENT_FLOORS)})]),
    ], className='form-grid')


def occupations_section():
    return [
        html.H4('Does concentration pay? Explore one occupation across metro areas'),
        metro_controls(),
        dcc.Loading(html.Div(id='metro-bubbles')),
        chart(top_median_bars(), 'Ranks use published detailed occupation medians; suppressed values are excluded.'),
        chart(pay_range_chart(),
              'The 10th–90th percentile spread measures pay dispersion, not guaranteed career progression.'),
        chart(employment_vs_pay_scatter(), 'Large occupations are not necessarily the highest paying.'),
        chart(michigan_gap_boxes(),
              'Each box is one metro area; each point inside it is one occupation, compared with that same '
              "occupation's national median. Comparing matched occupations avoids differences in job mix."),
    ]


def layout():
    return [
        html.H2('Whose paycheck is the average?'),
        subtabs([
            ('County wages', county_section()),
            ('Typical county vs. typical worker', [task3_section()]),
            ('Occupations', occupations_section()),
            ('Wage predictor', predictor_section()),
        ]),
    ]
