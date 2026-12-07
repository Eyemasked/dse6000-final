"""Cost of Living tab: which consumer prices rose fastest, and how does that compare with wages?"""
import plotly.express as px
import plotly.graph_objects as go
from dash import html

from . import data
from .style import cards, chart, table

INDEX_LABELS = {'value': 'Index (Dec 2015 = 100)', 'date': 'Month', 'variable': 'Category'}


def necessities_line():
    return px.line(data.indexed.drop(columns='Wages'), title='The changing cost of everyday necessities',
                   labels=INDEX_LABELS)


def price_vs_wage_bars():
    fig = px.bar(data.price_comparison, x='Growth (%)', y='Category', orientation='h',
                 title='Consumer prices versus wage growth | Dec 2015–Dec 2025',
                 hover_data=['Difference vs wages (pp)'])
    wage_growth = data.growth.Wages
    fig.add_vline(x=wage_growth, line_dash='dash', annotation_text=f'Wages: {wage_growth:.2f}%')
    return fig


def cpi_calendar_heatmap():
    """Year x month grid of year-over-year CPI change; months ordered 1..12, not alphabetically."""
    change = data.yoy['Overall CPI'].rename('change').reset_index()
    change['year'] = change.date.dt.year
    change['month'] = change.date.dt.month
    grid = change.pivot(index='year', columns='month', values='change').reindex(columns=range(1, 13))
    fig = go.Figure(go.Heatmap(z=grid.values, x=list(grid.columns), y=list(grid.index),
                               colorbar={'title': 'YoY %'}, colorscale='Cividis'))
    fig.update_layout(title='Calendar heatmap: annual CPI change', xaxis_title='Month', yaxis_title='Year')
    return fig


def yoy_small_multiples():
    """One panel per series, so volatile energy prices don't flatten everything else."""
    long = data.yoy.reset_index().melt(id_vars='date')
    return px.line(long, x='date', y='value', facet_row='metric', height=1300,
                   title='Year-over-year changes by series', labels={'value': 'Change (%)', 'date': 'Month'})


def layout():
    growth = data.growth
    return [
        html.H2('What is getting more expensive?'),
        html.P('December 2015 – December 2025'),
        cards([(name, f'{growth[name]:.2f}%') for name in ['Food', 'Shelter', 'Energy']]),
        chart(necessities_line(), 'National CPI tracks price change, not house purchase prices.'),
        chart(price_vs_wage_bars(),
              'Categories above the dashed wage-growth line increased faster than hourly earnings. '
              'These national CPI categories overlap and are not additive.'),
        table(data.price_comparison),
        chart(cpi_calendar_heatmap(),
              'The calendar exposes changing inflation pressure; October 2025 CPI is missing.'),
        chart(yoy_small_multiples(), 'Separate panels reveal the much greater volatility of energy prices.'),
    ]
