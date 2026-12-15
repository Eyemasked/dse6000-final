"""Cost of Living tab: which consumer prices rose fastest, and how does that compare with wages?"""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Input, Output, callback, dcc, html

from . import data
from .style import MUTED, cards, chart

TEXT_ON_DARK = '#ffffff'
INDEX_LABELS = {'value': 'Index (Dec 2015 = 100)', 'date': 'Month', 'variable': 'Category'}
MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


SERIES_CHOICES = list(data.prices_and_wages.columns)          # Wages + 7 CPI categories
DEFAULT_SERIES = ['Wages', 'Overall CPI', 'Shelter', 'Food', 'Energy']
FIRST_YEAR, LAST_YEAR = data.prices_and_wages.index[0].year, data.prices_and_wages.index[-1].year


def rebased_window(columns, first_year, last_year):
    """Selected series for the chosen years, each rebased to 100 at its first available month in the window."""
    window = data.prices_and_wages.loc[str(first_year):str(last_year), columns]
    first_valid = window.apply(lambda col: col.dropna().iloc[0] if col.notna().any() else float('nan'))
    return window.div(first_valid).mul(100)


def necessities_line(columns, first_year, last_year):
    rebased = rebased_window(columns, first_year, last_year)
    start, end = rebased.index[0], rebased.index[-1]
    fig = px.line(rebased, title=f'Prices and wages, {start:%b %Y}–{end:%b %Y}',
                  labels={**INDEX_LABELS, 'value': f'Index ({start:%b %Y} = 100)'})
    fig.update_traces(connectgaps=False)
    fig.add_hline(y=100, line_dash='dot', line_color=MUTED)
    return fig, rebased


@callback(Output('necessities-chart', 'children'), Input('necessities-series', 'value'),
          Input('necessities-years', 'value'))
def update_necessities(columns, years):
    if not columns:
        return html.P('Pick at least one series.')
    columns = [c for c in SERIES_CHOICES if c in columns]   # keep a stable color order
    fig, rebased = necessities_line(columns, *years)
    change = (rebased.ffill().iloc[-1] - 100).round(1).sort_values()
    if len(change) == 1:
        insight = f'Over this window {change.index[0]} changed {change.iloc[0]:+.1f}%.'
    elif change.iloc[-1] == change.iloc[0]:
        insight = f'Over this window every selected series changed {change.iloc[0]:+.1f}%.'
    else:
        insight = (f'Over this window {change.index[-1]} rose most ({change.iloc[-1]:+.1f}%) and '
                   f'{change.index[0]} least ({change.iloc[0]:+.1f}%).')
    if 'Wages' in change and len(change) > 1:
        prices = change.drop('Wages')
        faster, slower = prices[prices > change.Wages].index, prices[prices < change.Wages].index
        verdict = (f'{", ".join(faster)} outpaced them' if len(faster) else
                   'no selected price outpaced them' if len(slower) == len(prices) else
                   'the selected prices roughly kept pace with them')
        insight += f' Wages rose {change.Wages:+.1f}%; {verdict}.'
    insight += (' Each line is rebased to 100 at the start of the window, so lines show % change over the '
                'selected years; missing months (e.g. Oct 2025) are left as gaps.')
    return chart(fig, insight)


def necessities_controls():
    return html.Div([
        html.Div([html.Label('Series to compare'),
                  dcc.Dropdown(SERIES_CHOICES, DEFAULT_SERIES, id='necessities-series', multi=True)]),
        html.Div([html.Label('Years (the chart is rebased to 100 at the start)'),
                  dcc.RangeSlider(FIRST_YEAR, LAST_YEAR, step=1, value=[FIRST_YEAR, LAST_YEAR],
                                  id='necessities-years',
                                  # 'drag' sends every change; the default 'mouseup' relies on Radix's
                                  # release-time commit, which sometimes drops a drag and leaves the chart stale.
                                  updatemode='drag',
                                  marks={year: str(year) for year in range(FIRST_YEAR, LAST_YEAR + 1)})]),
    ], className='form-grid')


def price_vs_wage_bars():
    fig = px.bar(data.price_comparison, x='Growth (%)', y='Category', orientation='h',
                 title='Consumer prices versus wage growth | Dec 2015–Dec 2025',
                 hover_data=['Difference vs wages (pp)'])
    wage_growth = data.growth.Wages
    fig.add_vline(x=wage_growth, line_dash='dash')
    # Label sits above the plot area so it never covers a bar.
    fig.add_annotation(x=wage_growth, y=1, yref='paper', yanchor='bottom', showarrow=False,
                       text=f'Wages: {wage_growth:.2f}%')
    fig.update_layout(margin={'t': 80}, yaxis_title=None)
    return fig


def cpi_calendar_heatmap():
    """Year x month grid of year-over-year CPI change; months ordered 1..12, not alphabetically."""
    change = data.yoy['Overall CPI'].rename('change').reset_index()
    change['year'] = change.date.dt.year
    change['month'] = change.date.dt.month
    grid = change.pivot(index='year', columns='month', values='change').reindex(columns=range(1, 13))
    grid = grid.dropna(how='all')   # 2015 has only Dec, whose YoY needs Dec 2014 data
    fig = go.Figure(go.Heatmap(z=grid.values, x=MONTH_NAMES, y=list(grid.index), colorbar={'title': 'YoY %'},
                               colorscale='Cividis', hovertemplate='%{x} %{y}: %{z:.1f}%<extra></extra>'))
    # Mark the months BLS did not publish (e.g. Oct 2025, during the 2025 lapse in appropriations).
    for (year, month), value in grid.stack(future_stack=True).items():
        month_start = pd.Timestamp(year=year, month=month, day=1)
        if pd.isna(value) and change.date.min() <= month_start <= change.date.max():
            fig.add_annotation(x=MONTH_NAMES[month - 1], y=year, text='no data', showarrow=False,
                               font={'size': 10, 'color': TEXT_ON_DARK})
    fig.update_layout(title='Calendar heatmap: year-over-year change in overall CPI', xaxis_title='Month',
                      yaxis_title='Year')
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False, dtick=1)
    return fig


def yoy_small_multiples():
    """One panel per series, each with its own y-axis, so volatile energy doesn't flatten the rest."""
    long = data.yoy.reset_index().melt(id_vars='date')
    fig = px.line(long, x='date', y='value', facet_col='metric', facet_col_wrap=2, height=820,
                  facet_row_spacing=0.09, facet_col_spacing=0.07,
                  title='Year-over-year change (%) by series · each panel has its own scale',
                  labels={'value': '', 'date': ''})
    fig.for_each_annotation(lambda a: a.update(text=a.text.split('=')[-1]))   # "metric=Food" -> "Food"
    fig.update_yaxes(matches=None, showticklabels=True, zeroline=True, zerolinecolor=MUTED)
    fig.update_xaxes(showticklabels=True)
    fig.update_layout(showlegend=False)
    return fig


def layout():
    growth = data.growth
    return [
        html.H2('What is getting more expensive?'),
        html.P('December 2015 – December 2025'),
        cards([(name, f'{growth[name]:.2f}%') for name in ['Food', 'Shelter', 'Energy']]),
        necessities_controls(),
        dcc.Loading(html.Div(id='necessities-chart')),
        chart(price_vs_wage_bars(),
              'Bars reaching past the dashed wage-growth line increased faster than hourly earnings. '
              'These national CPI categories overlap and are not additive.'),
        chart(cpi_calendar_heatmap(),
              'The calendar exposes changing inflation pressure; October 2025 CPI is missing.'),
        chart(yoy_small_multiples(), 'Separate panels reveal the much greater volatility of energy prices.'),
    ]
