"""Colors, shared styles and the small helpers every tab uses to show a chart, table or card."""
import plotly.express as px
from dash import dash_table, dcc, html

# Dark theme.
PAGE_BG = '#24272c'
PANEL_BG = '#30343b'
HEADER_BG = '#203547'
TEXT = '#f0f3f7'
MUTED = '#8a96a3'
INPUT_TEXT = '#172b3a'   # dark text, used on light-blue selected tabs
INPUT_BG = '#1b1e23'
BORDER = '#4a525c'

# Okabe-Ito colorblind-safe colors used for hand-built charts.
BLUE = '#56B4E9'
ORANGE = '#E69F00'
YELLOW = '#F0E442'
DARK_BLUE = '#0072B2'
VERMILLION = '#D55E00'

SOURCE = 'U.S. Bureau of Labor Statistics'

# Okabe-Ito colorblind-safe palette, ordered for a dark background (plotly's "Safe" palette
# includes a navy that disappears on dark panels).
SERIES_COLORS = [BLUE, ORANGE, '#009E73', YELLOW, '#CC79A7', VERMILLION, DARK_BLUE, '#BBBBBB']

# Set before any figure is created, so every Plotly Express chart uses them.
px.defaults.template = 'plotly_dark'
px.defaults.color_discrete_sequence = SERIES_COLORS

PANEL = {'background': PANEL_BG, 'padding': '16px', 'marginBottom': '16px', 'borderRadius': '10px'}
DARK_INPUT = {'color': TEXT, 'backgroundColor': INPUT_BG}


def chart(fig, insight, source=SOURCE):
    """A themed graph with its source line and a written insight underneath.

    A figure may ask for a taller top margin (e.g. for labels above the plot); it is kept.
    """
    top = max(65, fig.layout.margin.t or 0)
    fig.update_layout(template='plotly_dark', paper_bgcolor=PANEL_BG, plot_bgcolor=PANEL_BG, font_color=TEXT,
                      margin=dict(l=65, r=30, t=top, b=65),
                      legend=dict(orientation='h', y=-0.22, title_text=''))
    graph = dcc.Graph(figure=fig, config={'displaylogo': False})
    return html.Div([graph, html.Small('Source: ' + source), html.P(insight)], style=PANEL)


def row(*items):
    """Place charts side by side; they stack again on narrow screens."""
    return html.Div(list(items), style={'display': 'grid', 'gap': '16px',
                                        'gridTemplateColumns': 'repeat(auto-fit, minmax(460px, 1fr))'})


def subtabs(sections):
    """Second-level tabs inside a main tab, given as (label, children) pairs.

    Only the open sub-tab is drawn, so each view stays short and switches quickly.
    """
    shared = {'padding': '8px 14px', 'borderRadius': '18px', 'border': '1px solid #4a525c', 'lineHeight': '20px'}
    return dcc.Tabs([dcc.Tab(label=label, children=children,
                             style={**shared, 'backgroundColor': PAGE_BG, 'color': TEXT},
                             selected_style={**shared, 'backgroundColor': BLUE, 'color': INPUT_TEXT,
                                             'fontWeight': 'bold', 'border': f'1px solid {BLUE}'})
                     for label, children in sections],
                    style={'gap': '6px', 'margin': '8px 0 16px', 'flexWrap': 'wrap', 'height': 'auto'})


def table(frame):
    """A themed, paged DataTable; numbers are rounded to 2 decimals."""
    return dash_table.DataTable(
        data=frame.round(2).to_dict('records'),
        columns=[{'name': str(c), 'id': str(c)} for c in frame],
        style_table={'overflowX': 'auto'},
        style_cell={'textAlign': 'left', 'padding': '8px', 'backgroundColor': PANEL_BG, 'color': TEXT,
                    'whiteSpace': 'normal', 'height': 'auto', 'fontFamily': 'Arial', 'fontSize': '13px',
                    'minWidth': '70px'},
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
                   selected_style={**shared, 'backgroundColor': HEADER_BG, 'color': TEXT,
                                   'border': f'1px solid {BLUE}', 'fontWeight': 'bold',
                                   'boxShadow': f'inset 0 -3px 0 {BLUE}'})


# Page CSS: dark mode for the whole page, including Dash 4's own dropdown, input and
# slider elements, which are white by default.
INDEX_STRING = """<!DOCTYPE html>
<html>
<head>
{%metas%}<title>{%title%}</title>{%favicon%}{%css%}
<style>
/* Dark mode everywhere: tells the browser to draw scrollbars and native widgets dark too. */
:root { color-scheme: dark; }
body { margin: 0; background: #24272c; color: #f0f3f7; }
a { color: #56B4E9; }

/* Dash 4 dropdowns: the closed box, the open menu, its search field and options. */
.dash-dropdown, .dash-dropdown-content, .dash-input, input.dash-range-slider-input,
input.dash-slider-input, .dash-slider-container input {
  background: #1b1e23 !important; color: #f0f3f7 !important; border: 1px solid #4a525c !important;
}
.dash-dropdown *, .dash-dropdown-content *, .dash-input * { color: #f0f3f7 !important; }
.dash-dropdown-search, .dash-dropdown-content input {
  background: #24272c !important; color: #f0f3f7 !important; border: 1px solid #4a525c !important;
}
.dash-options-list-option:hover, .dash-options-list-option[aria-selected="true"],
.dash-options-list-option[data-highlighted] { background: #30343b !important; }
.dash-dropdown-value-item { background: transparent !important; }
.dash-input-element { background: transparent !important; color: #f0f3f7 !important; }
.dash-input-stepper { background: transparent !important; border: none !important; }
.dash-dropdown:focus-within, .dash-input:focus-within { outline: 2px solid #56B4E9; outline-offset: 1px; }

/* Sliders. */
.dash-slider-mark { color: #c9d1d9 !important; }
.dash-slider-track { background: #4a525c !important; }
.dash-slider-range, .dash-slider-thumb { background: #56B4E9 !important; }
#metro-min-jobs input { display: none; }  /* its value is a position on the scale, not a job count */

/* Editable budget table cells. */
#budget-input input { background: #1b1e23 !important; color: #f0f3f7 !important; }

label { display: block; margin: 12px 0 4px; }
.form-grid { display: grid; gap: 4px 16px; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); }
button { cursor: pointer; }
details summary { color: #f0f3f7; }
</style>
</head>
<body>
{%app_entry%}
<footer>{%config%}{%scripts%}{%renderer%}</footer>
</body>
</html>"""
