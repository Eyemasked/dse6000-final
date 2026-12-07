"""Cost of Living tab: which consumer prices rose fastest, and how does that compare with wages?"""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import html

from . import data
from .style import MUTED, cards, chart

TEXT_ON_DARK = '#ffffff'
INDEX_LABELS = {'value': 'Index (Dec 2015 = 100)', 'date': 'Month', 'variable': 'Category'}
MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def necessities_line():
    return px.line(data.indexed.drop(columns='Wages'), title='The changing cost of everyday necessities',
                   labels=INDEX_LABELS)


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
        chart(necessities_line(), 'National CPI tracks price change, not house purchase prices.'),
        chart(price_vs_wage_bars(),
              'Bars reaching past the dashed wage-growth line increased faster than hourly earnings. '
              'These national CPI categories overlap and are not additive.'),
        chart(cpi_calendar_heatmap(),
              'The calendar exposes changing inflation pressure; October 2025 CPI is missing.'),
        chart(yoy_small_multiples(), 'Separate panels reveal the much greater volatility of energy prices.'),
    ]
