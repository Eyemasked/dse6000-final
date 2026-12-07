"""Paycheck vs. Price Tag: Are Paychecks Keeping Up with Prices?  (U.S. Labor Market Data Story, BLS data)

Run:  python inflation_dashboard_v7.py   then open http://127.0.0.1:8057
Data: run `python fetch_dashboard_data.py` first; it fills data/.

Each tab lives in its own module under dashboard/ (see dashboard/__init__.py).
This file only creates the app and puts the tabs together.
"""
from dash import Dash, dcc, html

from dashboard import budget_planner, cost_of_living, overview, paychecks, where_we_work
from dashboard.style import HEADER_BG, INDEX_STRING, PAGE_BG, TEXT, tab

app = Dash(__name__)
server = app.server  # for gunicorn
app.title = 'Paycheck vs. Price Tag'
app.index_string = INDEX_STRING

header = html.Div([
    html.H1('PAYCHECK VS. PRICE TAG', style={'margin': '0'}),
    html.H3('Are Paychecks Keeping Up with Prices?', style={'margin': '8px 0'}),
    html.P('U.S. Labor Market Data Story | BLS data'),
], style={'background': HEADER_BG, 'padding': '24px', 'borderRadius': '12px'})

tabs = dcc.Tabs([
    tab('Overview', overview.layout()),
    tab('Cost of Living', cost_of_living.layout()),
    tab('Paychecks', paychecks.layout()),
    tab('Wages by Place & Job', where_we_work.layout()),
    tab('Budget Planner', [budget_planner.layout()]),
], style={'gap': '8px', 'marginTop': '16px', 'flexWrap': 'wrap'})

app.layout = html.Div([header, tabs],
                      style={'maxWidth': '1200px', 'margin': 'auto', 'padding': '24px', 'fontFamily': 'Arial',
                             'background': PAGE_BG, 'color': TEXT, 'minHeight': '100vh'})

if __name__ == '__main__':
    app.run(debug=False, host='127.0.0.1', port=8057)
