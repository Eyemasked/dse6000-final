"""Budget Planner tab ("Kitchen Table"): what do price changes mean for my monthly expenses?

Two modes:
    history  apply the actual national CPI change between two months to a fixed basket
    future   apply the user's own % change assumptions (a what-if, not a forecast)

Expense proxies don't overlap. Food uses broad food CPI. Gasoline is scenario-only
until its own CPI series is fetched.
"""
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Input, Output, callback, dash_table, dcc, html

from . import data
from .style import (BLUE, BORDER, DARK_INPUT, HEADER_BG, INPUT_BG, MUTED, PANEL_BG, TEXT, VERMILLION, cards,
                    chart)

# (expense shown to the user, CPI column in data.prices_and_wages or None, default $/month, default % change)
EXPENSES = [
    ('Shelter', 'Shelter', 1500, 5),
    ('Food (broad CPI)', 'Food', 600, 3),
    ('Electricity', 'Electricity', 150, 4),
    ('Gasoline', None, 200, 6),
    ('Motor vehicle insurance', 'Motor vehicle insurance', 175, 8),
]
EXPENSE_NAMES = [name for name, *_ in EXPENSES]


def _two_lines(label):
    """'Motor vehicle insurance' -> 'Motor vehicle<br>insurance', so axis labels don't collide."""
    words = label.split()
    half = (len(words) + 1) // 2
    return ' '.join(words[:half]) + '<br>' + ' '.join(words[half:]) if len(words) > 1 else label


MONTH_OPTIONS = [{'label': month.strftime('%b %Y'), 'value': month.strftime('%Y-%m-%d')}
                 for month in data.prices_and_wages.index]


def layout():
    expense_table = dash_table.DataTable(
        id='budget-input',
        columns=[{'name': 'Expense', 'id': 'expense', 'editable': False},
                 {'name': 'Monthly dollars', 'id': 'amount', 'type': 'numeric', 'editable': True},
                 {'name': 'Future change (%)', 'id': 'rate', 'type': 'numeric', 'editable': True}],
        data=[{'expense': name, 'amount': amount, 'rate': rate} for name, _, amount, rate in EXPENSES],
        editable=True,
        style_cell={'backgroundColor': PANEL_BG, 'color': TEXT, 'padding': '10px', 'fontFamily': 'Arial',
                    'border': f'1px solid {BORDER}'},
        style_header={'backgroundColor': HEADER_BG, 'color': TEXT, 'fontWeight': 'bold'},
        # Editable columns look like input boxes: darker, with a blue edge.
        style_data_conditional=[{'if': {'column_id': col}, 'backgroundColor': INPUT_BG,
                                 'borderLeft': '3px solid #56B4E9'} for col in ['amount', 'rate']],
        style_table={'overflowX': 'auto'},
    )
    return html.Div([
        html.H2('What does this mean for my monthly expenses?'),
        html.P('Enter an example or your own amounts. Historical mode estimates a fixed basket using national CPI; '
               'future mode uses your assumptions, not a forecast.'),
        html.Label('Optional monthly take-home income ($)'),
        dcc.Input(id='budget-income', type='number', min=0, step=0.01, value=4500, debounce=True, style=DARK_INPUT),
        dcc.RadioItems(id='budget-mode',
                       options=[{'label': 'Historical comparison', 'value': 'history'},
                                {'label': 'Future what-if', 'value': 'future'}],
                       value='future', inline=True, labelStyle={'color': TEXT, 'marginRight': '20px'}),
        html.Div([
            html.Label('From month'),
            dcc.Dropdown(MONTH_OPTIONS, '2015-12-01', id='budget-start', clearable=False, style=DARK_INPUT),
            html.Label('To month'),
            dcc.Dropdown(MONTH_OPTIONS, '2025-12-01', id='budget-end', clearable=False, style=DARK_INPUT),
        ], style={'maxWidth': '500px'}),
        html.P('Historical mode: what your basket at From-month prices would cost at To-month prices. '
               'Dates apply only to historical mode. Gasoline is scenario-only until a separate BLS series is added. '
               'Set gasoline to zero for historical comparisons. Food uses broad food CPI, not grocery-only CPI.'),
        expense_table,
        html.Div(id='budget-output'),
    ])


def _money(value):
    """-789.82 -> '-$789.82' (not '$-789.82')."""
    return f'{"-" if value < 0 else ""}${abs(value):,.2f}'


def _signed_money(value):
    """789.82 -> '+$789.82', -789.82 -> '-$789.82'."""
    return ('+' if value >= 0 else '') + _money(value)


def _parse_inputs(rows, mode, income):
    """Return (amounts, rates) as arrays, or raise ValueError/TypeError/KeyError on bad input."""
    amounts = np.array([float(row['amount']) for row in rows])
    rates = np.array([float(row['rate']) for row in rows]) if mode == 'future' else np.zeros(len(rows))
    if not np.isfinite(amounts).all() or (amounts < 0).any() or not np.isfinite(rates).all() or (rates < -100).any():
        raise ValueError()
    if income is not None and (not np.isfinite(income) or income < 0):
        raise ValueError()
    return amounts, rates


@callback(Output('budget-output', 'children'), Input('budget-input', 'data'), Input('budget-mode', 'value'),
          Input('budget-start', 'value'), Input('budget-end', 'value'), Input('budget-income', 'value'))
def budget(rows, mode, start, end, income):
    try:
        amounts, rates = _parse_inputs(rows, mode, income)
    except (ValueError, TypeError, KeyError):
        return html.P('Enter valid nonnegative expenses and income; future changes must be at least -100%.')

    if mode == 'history':
        # Replace each rate with the actual CPI change between the two chosen months.
        for i, (name, cpi_column, *_) in enumerate(EXPENSES):
            if amounts[i] == 0:
                continue
            if cpi_column is None:
                return html.P('Historical gasoline CPI is unavailable. Set gasoline to zero or choose future mode.')
            before = data.prices_and_wages.loc[pd.Timestamp(start), cpi_column]
            after = data.prices_and_wages.loc[pd.Timestamp(end), cpi_column]
            if not np.isfinite([before, after]).all() or min(before, after) <= 0:
                return html.P(f'Historical CPI unavailable for {name} at a selected month. Choose different dates.')
            rates[i] = 100 * (after / before - 1)

    adjusted = amounts * (1 + rates / 100)
    change = adjusted - amounts
    headline = [('Reference expenses', _money(amounts.sum())),
                ('Adjusted expenses', _money(adjusted.sum())),
                ('Monthly difference', _signed_money(change.sum()))]
    if income is not None:
        headline.append(('Income remaining after selected expenses', _money(income - adjusted.sum())))

    before_after = px.bar(pd.DataFrame({'Expense': EXPENSE_NAMES, 'Reference': amounts, 'Adjusted': adjusted}),
                          x='Expense', y=['Reference', 'Adjusted'], barmode='group',
                          title='Monthly expenses before and after',
                          labels={'value': 'Dollars/month', 'variable': 'Basket'})
    # Higher costs are bad news (vermillion), lower costs good news (blue); the total follows its sign.
    contributions = go.Figure(go.Waterfall(x=EXPENSE_NAMES + ['Total difference'],
                                           measure=['relative'] * len(change) + ['total'], y=list(change) + [0],
                                           connector={'line': {'color': MUTED}},
                                           increasing={'marker': {'color': VERMILLION}},
                                           decreasing={'marker': {'color': BLUE}},
                                           totals={'marker': {'color': VERMILLION if change.sum() > 0 else BLUE}}))
    contributions.update_layout(title='Contribution to monthly expense change', yaxis_title='Dollars/month')
    for fig, names in [(before_after, EXPENSE_NAMES), (contributions, EXPENSE_NAMES + ['Total difference'])]:
        fig.update_xaxes(tickvals=names, ticktext=[_two_lines(name) for name in names], title_text=None)

    if mode == 'history':
        note, source = 'Fixed-basket estimate using national BLS CPI; not actual spending.', 'User inputs and BLS CPI'
    else:
        note, source = 'User-entered hypothetical changes; not a BLS forecast.', 'User inputs'
    return html.Div([
        cards(headline),
        chart(before_after, note, source),
        chart(contributions, note, source),
        html.P('Income is held constant. Selected expenses are not a complete household budget.'),
    ])
