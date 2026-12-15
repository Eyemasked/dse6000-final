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
from dash import Input, Output, State, callback, dash_table, dcc, html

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
CPI_COLUMNS = {name: column for name, column, *_ in EXPENSES if column is not None}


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
        style_cell_conditional=[{'if': {'column_id': 'expense'}, 'textAlign': 'left'}],
        style_data_conditional=[{'if': {'column_id': col}, 'backgroundColor': INPUT_BG,
                                 'borderLeft': '3px solid #56B4E9'} for col in ['amount', 'rate']],
        css=[{'selector': '.show-hide', 'rule': 'display: none'}],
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
               'Dates apply only to historical mode. Food uses broad food CPI, not grocery-only CPI.'),
        dcc.Store(id='gasoline-input'),
        expense_table,
        html.P('Historical gasoline CPI is unavailable so excluded from historical comparison.',
               id='gasoline-note', hidden=True),
        html.Div(id='budget-output'),
    ])


@callback(Output('budget-input', 'data'), Output('budget-input', 'hidden_columns'),
          Output('gasoline-note', 'hidden'), Output('gasoline-input', 'data'),
          Input('budget-mode', 'value'), State('budget-input', 'data'), State('gasoline-input', 'data'))
def expense_visibility(mode, rows, saved_gasoline):
    # Remove the entire row so the table doesn't reserve space for hidden cells.
    by_name = {row['expense']: row for row in rows}
    gasoline = by_name.get('Gasoline', saved_gasoline)
    if mode == 'history':
        return [by_name[name] for name in CPI_COLUMNS], ['rate'], False, gasoline
    by_name['Gasoline'] = gasoline
    return [by_name[name] for name, *_ in EXPENSES], [], True, gasoline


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
        if mode == 'history':
            rows = [row for row in rows if row['expense'] in CPI_COLUMNS]
        names = [row['expense'] for row in rows]
        amounts, rates = _parse_inputs(rows, mode, income)
    except (ValueError, TypeError, KeyError):
        return html.P('Enter valid nonnegative expenses and income; future changes must be at least -100%.')

    if mode == 'history':
        # Replace each rate with the actual CPI change between the two chosen months.
        for i, name in enumerate(names):
            if amounts[i] == 0:
                continue
            cpi_column = CPI_COLUMNS[name]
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

    before_after = px.bar(pd.DataFrame({'Expense': names, 'Reference': amounts, 'Adjusted': adjusted}),
                          x='Expense', y=['Reference', 'Adjusted'], barmode='group',
                          title='Monthly expenses before and after',
                          labels={'value': 'Dollars/month', 'variable': 'Basket'})
    # Higher costs are bad news (vermillion), lower costs good news (blue); the total follows its sign.
    contributions = go.Figure(go.Waterfall(x=names + ['Total difference'],
                                           measure=['relative'] * len(change) + ['total'], y=list(change) + [0],
                                           connector={'line': {'color': MUTED}},
                                           increasing={'marker': {'color': VERMILLION}},
                                           decreasing={'marker': {'color': BLUE}},
                                           totals={'marker': {'color': VERMILLION if change.sum() > 0 else BLUE}}))
    contributions.update_layout(title='Contribution to monthly expense change', yaxis_title='Dollars/month')
    for fig, labels in [(before_after, names), (contributions, names + ['Total difference'])]:
        fig.update_xaxes(tickvals=labels, ticktext=[_two_lines(name) for name in labels], title_text=None)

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
