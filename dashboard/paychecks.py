"""Paychecks tab: are wages keeping up with prices, nationally and in Metro Detroit?"""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Input, Output, callback, dcc, html

from . import data
from .style import BLUE, MUTED, VERMILLION, cards, chart, row, subtabs, table

INDEX_LABELS = {'value': 'Index (Dec 2015 = 100)', 'date': 'Month', 'variable': 'Series'}


def period_note():
    """e.g. 'Pre-COVID: +2.10%; COVID onset: +3.50%; ...'"""
    return '; '.join(f"{row['Period']}: {row['Real wage growth (%)']:+.2f}%"
                     for _, row in data.periods.iterrows())


# --- National charts --------------------------------------------------------

def price_and_wage_index_line():
    """Wages against overall prices and shelter (all CPI categories are on the Cost of Living tab)."""
    return px.line(data.indexed[['Wages', 'Overall CPI', 'Shelter']],
                   title='Wages vs. overall prices and shelter | Dec 2015–Dec 2025', labels=INDEX_LABELS)


def nominal_vs_real_line():
    frame = pd.DataFrame({'Nominal': data.prices_and_wages.Wages, 'Real': data.real_wages})
    return px.line(frame, title='Nominal and real hourly wages',
                   labels={'value': 'Hourly wage ($; real in Dec 2015 dollars)', 'date': 'Month',
                           'variable': 'Series'})


def period_bars():
    return px.bar(data.periods, x='Period', y=['Wage growth (%)', 'CPI growth (%)', 'Real wage growth (%)'],
                  barmode='group', title='Purchasing power across economic periods',
                  labels={'value': 'Cumulative change (%)', 'variable': 'Measure'}, hover_data=['Start', 'End'])


def wage_vs_shelter_waterfall():
    growth = data.growth
    fig = go.Figure(go.Waterfall(
        x=['Nominal<br>wage growth', 'Shelter price growth<br>(subtract)', 'Wage minus<br>shelter growth'],
        # 'relative' from zero (not 'absolute'): Plotly paints absolute bars with the totals color.
        measure=['relative', 'relative', 'total'],
        y=[growth.Wages, -growth.Shelter, 0],
        connector={'line': {'color': MUTED}},
        increasing={'marker': {'color': BLUE}},
        decreasing={'marker': {'color': VERMILLION}},
        # Blue if wages outgrew shelter prices, vermillion if they fell behind.
        totals={'marker': {'color': BLUE if growth.Wages >= growth.Shelter else VERMILLION}},
    ))
    fig.update_layout(title='Wage growth versus shelter inflation | Dec 2015–Dec 2025',
                      yaxis_title='Percentage points (growth-rate difference)', showlegend=False)
    return fig


def jolts_line(series):
    fig = px.line(data.jolts[series], title='Labor-market activity | Dec 2015–Dec 2025',
                  labels={'value': 'Thousands of jobs or events', 'date': 'Month', 'variable': 'Series'})
    fig.update_traces(connectgaps=False)
    return fig


@callback(Output('jolts-chart', 'children'), Input('jolts-series', 'value'))
def update_jolts(series):
    if not series:
        return html.P('Pick at least one series.')
    series = [name for name in data.jolts.columns if name in series]   # stable color order
    peaks = '; '.join(f'{name} peaked at {data.jolts[name].max():,.0f}k in {data.jolts[name].idxmax():%b %Y}'
                      for name in series)
    return chart(jolts_line(series), f'{peaks}. Openings are a stock; hires, quits and layoffs are monthly flows. '
                                     'Missing observations remain gaps.')


def quits_to_layoffs_line():
    fig = px.line(data.quits_to_layoffs, title='Quits per layoff or discharge',
                  labels={'value': 'Ratio', 'date': 'Month'})
    fig.add_hline(y=1, line_dash='dash')
    fig.update_layout(showlegend=False)
    return fig


def quits_to_layoffs_note():
    ratio = data.quits_to_layoffs.dropna()
    return (f'Peak ratio: {ratio.max():.2f} in {ratio.idxmax():%B %Y}; '
            f'latest available: {ratio.iloc[-1]:.2f} in {ratio.index[-1]:%B %Y}. '
            'A higher ratio can indicate stronger worker confidence, but does not establish causation.')


# --- Metro Detroit section ---------------------------------------------------

def metro_detroit_section():
    metro = data.load_metro_detroit()
    if metro is None:
        return html.Div(children=[html.P(
            'Run `python fetch_bls_data.py` to create data/bls_metro_detroit_comparison.csv, '
            'then restart the dashboard.')])

    indexed = metro.div(metro.iloc[0]).mul(100)
    growth = indexed.iloc[-1] - 100
    # Shelter index divided by wage index: above 100 means shelter grew faster than wages.
    shelter_vs_wages = pd.DataFrame({area: 100 * indexed[f'{area} shelter'] / indexed[f'{area} wages']
                                     for area in ['Detroit', 'US']})
    period_growth = (pd.DataFrame({label: (metro.loc[pd.Timestamp(end)] / metro.loc[pd.Timestamp(start)] - 1) * 100
                                   for label, start, end in data.ECONOMIC_PERIODS})
                     .T.rename_axis('Period').reset_index())
    coverage = pd.DataFrame({'Series': metro.columns,
                             'BLS series ID': [data.METRO_SERIES[name] for name in metro.columns],
                             'Valid months': metro.count().values,
                             'Missing months': metro.isna().sum().values})

    index_line = px.line(indexed, title='Metro Detroit and U.S. shelter and wage growth', labels=INDEX_LABELS)
    index_line.update_traces(connectgaps=False)
    growth_bars = px.bar(growth.rename('Growth (%)').rename_axis('Series').reset_index(), x='Series',
                         y='Growth (%)', color='Series', title='Ten-year cumulative growth')
    growth_bars.update_layout(showlegend=False, xaxis_title=None)
    relative_line = px.line(shelter_vs_wages, title='Shelter growth relative to hourly wage growth',
                            labels=INDEX_LABELS)
    relative_line.update_traces(connectgaps=False)
    relative_line.add_hline(y=100, line_dash='dash')
    period_bars_ = px.bar(period_growth, x='Period', y=list(data.METRO_SERIES), barmode='group',
                          title='Shelter and wage growth by period',
                          labels={'value': 'Cumulative change (%)', 'variable': 'Series'})

    return html.Div(children=[
        html.H2('Have Metro Detroit shelter prices outpaced local wages and national shelter prices?'),
        html.P(f'December 2015–December 2025: Detroit shelter rose {growth["Detroit shelter"]:.2f}% versus '
               f'local wages {growth["Detroit wages"]:.2f}% and U.S. shelter {growth["US shelter"]:.2f}%. '
               f'The local shelter–wage gap was {growth["Detroit shelter"] - growth["Detroit wages"]:.2f} '
               'percentage points.'),
        chart(index_line, 'All four series use a common baseline; missing months remain gaps.'),
        row(chart(growth_bars, 'Compare the four cumulative growth rates; differences are percentage points.'),
            chart(period_bars_, 'Periods have unequal lengths; changes are cumulative, not annualized.')),
        chart(relative_line,
              f'The relative index ended at {shelter_vs_wages.Detroit.iloc[-1]:.2f} in Detroit and '
              f'{shelter_vs_wages.US.iloc[-1]:.2f} nationally. Above 100 indicates shelter prices grew faster '
              'than wages, not an actual household rent burden.'),
        html.H3('Data coverage and limitations'),
        table(coverage),
        html.P('Source: BLS public API, not seasonally adjusted. Monthly dates are aligned, nonpositive values '
               'treated as missing, and no missing values imputed. Shelter CPI measures price changes rather '
               'than household expenditures or house purchase prices. Average private-sector hourly earnings '
               'can change with workforce composition. Fresh BLS downloads may differ from the earlier '
               'national dashboard due to revisions. These comparisons are descriptive, not causal.'),
    ])


def wages_vs_prices_section():
    growth = data.growth
    shelter_gap = growth.Shelter - growth.Wages
    return [
        cards([('Hourly wage growth', f'{growth.Wages:.2f}%'),
               ('Overall inflation', f'{growth["Overall CPI"]:.2f}%'),
               ('Real wage growth', f'{data.real_wage_growth:+.2f}%')]),
        chart(price_and_wage_index_line(),
              f'Shelter rose {growth.Shelter:.2f}% versus wages {growth.Wages:.2f}%, a {shelter_gap:.2f} '
              'percentage-point gap. Missing observations are not filled.'),
        chart(nominal_vs_real_line(),
              f'Real wages increased {data.real_wage_growth:.2f}% over ten years; '
              'inflation eroded much of nominal growth.'),
        row(chart(period_bars(), period_note() + '. Periods have different lengths; changes are cumulative, '
                  'not annualized. Adjacent periods share boundary months; hover for exact dates.'),
            chart(wage_vs_shelter_waterfall(),
                  f'Wage growth minus shelter inflation equals {growth.Wages - growth.Shelter:.2f} percentage '
                  'points. This is a growth-rate difference, not an inflation-adjusted wage calculation.')),
    ]


def jobs_market_section():
    return [
        html.Label('Series to show'),
        dcc.Checklist(list(data.jolts.columns), list(data.jolts.columns), id='jolts-series', inline=True,
                      labelStyle={'marginRight': '18px'}),
        dcc.Loading(html.Div(id='jolts-chart')),
        chart(quits_to_layoffs_line(), quits_to_layoffs_note()),
    ]


def layout():
    return [
        html.H2('Are earnings keeping up?'),
        subtabs([
            ('Wages vs. prices', wages_vs_prices_section()),
            ('Jobs market', jobs_market_section()),
            ('Metro Detroit', [metro_detroit_section()]),
        ]),
    ]
