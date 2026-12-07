"""Colors, shared styles and the small helpers every tab uses to show a chart, table or card."""
import plotly.express as px
from dash import dash_table, dcc, html

# Dark theme.
PAGE_BG = '#24272c'
PANEL_BG = '#30343b'
HEADER_BG = '#203547'
TEXT = '#f0f3f7'
MUTED = '#8a96a3'
INPUT_TEXT = '#172b3a'

# Okabe-Ito colorblind-safe colors used for hand-built charts.
BLUE = '#56B4E9'
ORANGE = '#E69F00'
YELLOW = '#F0E442'
DARK_BLUE = '#0072B2'
VERMILLION = '#D55E00'

SOURCE = 'U.S. Bureau of Labor Statistics'

# Set before any figure is created, so every Plotly Express chart gets the
# colorblind-safe palette.
px.defaults.template = 'plotly_dark'
px.defaults.color_discrete_sequence = px.colors.qualitative.Safe

PANEL = {'background': PANEL_BG, 'padding': '16px', 'marginBottom': '16px', 'borderRadius': '10px'}
WHITE_INPUT = {'color': INPUT_TEXT, 'backgroundColor': '#ffffff'}


def chart(fig, insight, source=SOURCE):
    """A themed graph with its source line and a written insight underneath."""
    fig.update_layout(template='plotly_dark', paper_bgcolor=PANEL_BG, plot_bgcolor=PANEL_BG, font_color=TEXT,
                      margin=dict(l=65, r=30, t=65, b=65), legend=dict(orientation='h', y=-0.22))
    return html.Div([dcc.Graph(figure=fig), html.Small('Source: ' + source), html.P(insight)], style=PANEL)


def table(frame):
    """A themed, paged DataTable; numbers are rounded to 2 decimals."""
    return dash_table.DataTable(
        data=frame.round(2).to_dict('records'),
        columns=[{'name': str(c), 'id': str(c)} for c in frame],
        style_table={'overflowX': 'auto'},
        style_cell={'textAlign': 'left', 'padding': '8px', 'backgroundColor': PANEL_BG, 'color': TEXT,
                    'whiteSpace': 'normal', 'height': 'auto'},
        style_header={'backgroundColor': HEADER_BG, 'fontWeight': 'bold'},
        page_size=15,
    )


def cards(items):
    """A row of headline numbers, given as (label, value) pairs."""
    card_style = {'background': PANEL_BG, 'padding': '18px', 'borderRadius': '12px', 'flex': '1 1 160px'}
    return html.Div([html.Div([html.Small(label), html.H2(value, style={'margin': '8px 0'})], style=card_style)
                     for label, value in items],
                    style={'display': 'flex', 'flexWrap': 'wrap', 'gap': '12px', 'margin': '16px 0'})


def tab(label, children):
    """A pill-shaped tab."""
    shared = {'borderRadius': '24px', 'padding': '12px'}
    return dcc.Tab(label=label, children=children,
                   style={**shared, 'backgroundColor': PANEL_BG, 'color': TEXT, 'border': '1px solid #66717d'},
                   selected_style={**shared, 'backgroundColor': '#e9eef4', 'color': HEADER_BG,
                                   'border': '1px solid #e9eef4', 'fontWeight': 'bold'})


# Page CSS: makes dropdowns and inputs readable on the dark background.
INDEX_STRING = """<!DOCTYPE html>
<html>
<head>
{%metas%}<title>{%title%}</title>{%favicon%}{%css%}
<style>
body { margin: 0; background: #24272c; }
.Select, .Select-control, .Select-menu-outer, .Select-value-label { color: #172533 !important; }
input { color: #172533; background: #fff; padding: 8px; margin: 8px; }
button { padding: 10px; border-radius: 6px; cursor: pointer; }
#budget-income input, #budget-input input { color: #172b3a !important; background: #fff !important; }
#budget-start, #budget-end { color: #172b3a !important; }
label { margin: 8px; }
</style>
</head>
<body>
{%app_entry%}
<footer>{%config%}{%scripts%}{%renderer%}</footer>
</body>
</html>"""
