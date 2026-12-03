from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Dash, dcc, html, Input, Output, dash_table
DATA = Path(__file__).resolve().parent / 'data'

raw = pd.read_csv(DATA / 'bls_timeseries_expanded.csv')
raw["date"] = pd.to_datetime(raw["date"], format="mixed", errors="raise")
raw["value"] = pd.to_numeric(raw["value"], errors="coerce")
raw = raw.sort_values(["date", "metric"])
assert not raw.duplicated(["date", "metric"]).any(), "Duplicate metric/month keys"

w = raw.pivot(index="date", columns="metric", values="value").asfreq("MS")
metrics = {"Avg_Hourly_Earnings_Private":"Wages", "CPI_All_Items":"Overall CPI", "CPI_Shelter":"Shelter", "CPI_Food":"Food", "CPI_Energy":"Energy", "CPI_Medical_Care":"Medical care", "CPI_Electricity":"Electricity", "CPI_Motor_Vehicle_Insurance":"Motor vehicle insurance"}
full = w[list(metrics)].rename(columns=metrics)
a = full.loc["2015-12-01":"2025-12-01"].copy()
assert a.iloc[[0,-1]].notna().all().all() and (a.iloc[0] > 0).all()
indexed = a.div(a.iloc[0]).mul(100)
real = a.Wages * a["Overall CPI"].iloc[0] / a["Overall CPI"]
yoy = full.pct_change(12, fill_method=None).mul(100).loc[a.index]
# Missing observations remain NaN; no interpolation or forward filling.
g = (a.iloc[-1] / a.iloc[0] - 1) * 100
price_comparison = g.drop('Wages').rename('Growth (%)').rename_axis('Category').reset_index()
price_comparison['Difference vs wages (pp)'] = price_comparison['Growth (%)'] - g.Wages
price_comparison = price_comparison.sort_values('Growth (%)')
pricefig = px.bar(price_comparison, x='Growth (%)', y='Category', orientation='h', title='Consumer prices versus wage growth | Dec 2015–Dec 2025', hover_data=['Difference vs wages (pp)'])
pricefig.add_vline(x=g.Wages, line_dash='dash', annotation_text=f'Wages: {g.Wages:.2f}%')
missing_months = ', '.join(f'{c}: {a[c].isna().sum()}' for c in a.columns)
expansion_note = f'Expanded BLS time series: {len(raw):,} rows, including medical care, electricity and motor vehicle insurance retrieved by fetch_bls_data_expanded.py. Missing months in the comparison period: {missing_months}. No imputation.' 

# Compare within-period endpoints; periods are descriptive, not causal.
period_rows = []
for label, start, end in [('Pre-COVID','2015-12','2019-12'),('COVID onset','2019-12','2020-12'),('Recovery / inflation surge','2020-12','2023-12'),('Recent period','2023-12','2025-12')]:
    segment = a.loc[start:end, ['Wages','Overall CPI']].dropna()
    changes = (segment.iloc[-1]/segment.iloc[0]-1)*100
    purchasing = ((1+changes.Wages/100)/(1+changes['Overall CPI']/100)-1)*100
    period_rows.append([label,segment.index[0].strftime('%Y-%m'),segment.index[-1].strftime('%Y-%m'),changes.Wages,changes['Overall CPI'],purchasing])
periods = pd.DataFrame(period_rows,columns=['Period','Start','End','Wage growth (%)','CPI growth (%)','Real wage growth (%)'])
periodfig = px.bar(periods,x='Period',y=['Wage growth (%)','CPI growth (%)','Real wage growth (%)'],barmode='group',title='Purchasing power across economic periods',labels={'value':'Cumulative change (%)','variable':'Measure'},hover_data=['Start','End'])
jolts = w.loc[a.index,['JOLTS_Job_Openings_k','JOLTS_Hires_k','JOLTS_Quits_k','JOLTS_Layoffs_Discharges_k']].rename(columns={'JOLTS_Job_Openings_k':'Openings','JOLTS_Hires_k':'Hires','JOLTS_Quits_k':'Quits','JOLTS_Layoffs_Discharges_k':'Layoffs and discharges'})
joltsfig = px.line(jolts,title='Labor-market activity | Dec 2015–Dec 2025',labels={'value':'Thousands of jobs or events','date':'Month','variable':'Series'})
ratio = jolts.Quits.div(jolts['Layoffs and discharges'].where(jolts['Layoffs and discharges']>0)).rename('Quits per layoff or discharge')
ratiofig = px.line(ratio,title='Quits-to-layoffs ratio',labels={'value':'Ratio','date':'Month'})
ratiofig.add_hline(y=1,line_dash='dash')
period_note = '; '.join(f"{r['Period']}: {r['Real wage growth (%)']:+.2f}%" for _,r in periods.iterrows())
ratio_valid = ratio.dropna()
ratio_note = f'Peak ratio: {ratio_valid.max():.2f} in {ratio_valid.idxmax():%B %Y}; latest available: {ratio_valid.iloc[-1]:.2f} in {ratio_valid.index[-1]:%B %Y}. A higher ratio can indicate stronger worker confidence, but does not establish causation.'
raw = pd.read_csv(DATA / 'bls_qcew_county.csv', dtype={'area_fips':str,'industry_code':str,'own_code':str})
states = set('01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56'.split())
df = raw.loc[raw.area_fips.str.fullmatch(r'\d{5}',na=False) & raw.area_fips.str[:2].isin(states) & ~raw.area_fips.str.endswith(('000','999'),na=False) & raw.year.eq(2024) & raw.qtr.eq('A') & raw.own_code.eq('5') & raw.industry_label.ne('Total_All_Industries')].copy()
keys=['area_fips','industry_code','year','qtr','own_code']
assert not df.duplicated(keys).any(), 'Investigate duplicate county-industry keys'
cols=['annual_avg_emplvl','annual_avg_estabs','total_annual_wages','annual_avg_wkly_wage']
for c in cols: df[c]=pd.to_numeric(df[c],errors='coerce')
print('Eligible rows before positive-value filter:',len(df))
df=df.loc[df[cols].gt(0).all(axis=1)].copy()
df['state_fips']=df.area_fips.str[:2]
df['workers_per_estab']=df.annual_avg_emplvl/df.annual_avg_estabs
df['industry']=df.industry_label.str.replace('_',' ',regex=False)
print('Clean rows:',len(df), '| Counties:',df.area_fips.nunique())
summary=df.groupby('industry').agg(counties=('area_fips','nunique'),county_median=('annual_avg_wkly_wage','median'),employment=('annual_avg_emplvl','sum'),payroll=('total_annual_wages','sum'),county_mean=('annual_avg_wkly_wage','mean')).reset_index()
summary['weighted_weekly']=summary.payroll/(52*summary.employment)
summary['gap']=summary.weighted_weekly-summary.county_median
summary['gap_pct']=100*summary.gap/summary.county_median
summary=summary.sort_values('gap',ascending=False)

national = pd.read_csv(DATA / 'bls_oews_national.csv', dtype={'occ_code':str})
regional = pd.read_csv(DATA / 'bls_oews_msa.csv', dtype={'occ_code':str})
def clean(frame):
    out = frame.loc[frame.o_group.eq('detailed') & frame.i_group.eq('cross-industry')].copy()
    for col in ['a_median','tot_emp']:
        out[col] = pd.to_numeric(out[col], errors='coerce')
        out.loc[out[col]<=0,col] = float('nan')
    return out
nat = clean(national)
reg = clean(regional)
assert not nat.occ_code.duplicated().any()
assert not reg.duplicated(['area','occ_code']).any()

mi = reg.loc[reg.prim_state.eq('MI')].merge(nat[['occ_code','a_median']].rename(columns={'a_median':'national_median'}),on='occ_code',validate='many_to_one').dropna(subset=['a_median','national_median'])
mi['gap_pct'] = 100*(mi.a_median/mi.national_median-1)

from sklearn.model_selection import GroupShuffleSplit
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler, FunctionTransformer
from sklearn.pipeline import Pipeline
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
cat = ['state_fips','industry']
num = ['annual_avg_emplvl','workers_per_estab']
features = cat + num
X = df[features]
y = df.annual_avg_wkly_wage
split = GroupShuffleSplit(n_splits=1,test_size=0.2,random_state=42)
train,test = next(split.split(X,y,groups=df.area_fips))
X_train,X_test = X.iloc[train],X.iloc[test]
y_train,y_test = y.iloc[train],y.iloc[test]
assert not set(df.area_fips.iloc[train]) & set(df.area_fips.iloc[test])
print(f'Train: {len(train):,} | Test: {len(test):,}')
def preprocessing():
    return ColumnTransformer([('category',OneHotEncoder(handle_unknown='ignore'),cat),('numeric',Pipeline([('log',FunctionTransformer(np.log1p)),('scale',StandardScaler())]),num)])
models = {'Ridge Regression': Ridge(alpha=10,solver='lsqr'), 'Random Forest': RandomForestRegressor(n_estimators=120,min_samples_leaf=5,max_features=0.8,random_state=42,n_jobs=-1)}
fitted, predictions, results = {}, {}, []
for name, estimator in models.items():
    pipe = Pipeline([('prep',preprocessing()),('model',estimator)])
    pipe.fit(X_train,y_train)
    pred = pipe.predict(X_test)
    fitted[name], predictions[name] = pipe,pred
    results.append({'Model':name,'MAE':mean_absolute_error(y_test,pred),'RMSE':np.sqrt(mean_squared_error(y_test,pred)),'R²':r2_score(y_test,pred)})
metrics = pd.DataFrame(results).sort_values('RMSE').reset_index(drop=True)

winner = metrics.loc[0,'Model']
print(f'Selected model: {winner} (lowest held-out RMSE). This test comparison is not an independent final validation after selection.')

app = Dash(__name__)
server = app.server
app.title = 'The Kitchen Table'
px.defaults.template = 'plotly_dark'
px.defaults.color_discrete_sequence = px.colors.qualitative.Safe

def chart(fig, insight, source="U.S. Bureau of Labor Statistics"):
    fig.update_layout(template='plotly_dark', paper_bgcolor='#30343b', plot_bgcolor='#30343b', font_color='#f0f3f7', margin=dict(l=65,r=30,t=65,b=65), legend=dict(orientation='h',y=-0.22))
    return html.Div([dcc.Graph(figure=fig),html.Small('Source: '+source),html.P(insight)],style={'background':'#30343b','padding':'16px','marginBottom':'16px','borderRadius':'10px'})
def table(frame):
    return dash_table.DataTable(data=frame.round(2).to_dict('records'),columns=[{'name':str(c),'id':str(c)} for c in frame],style_table={'overflowX':'auto'},style_cell={'textAlign':'left','padding':'8px','backgroundColor':'#30343b','color':'#f0f3f7','whiteSpace':'normal','height':'auto'},style_header={'backgroundColor':'#203547','fontWeight':'bold'},page_size=15)
ranked=nat.dropna(subset=['a_median']).sort_values('a_median')
for c in ['a_pct10','a_pct90']:
    ranked[c]=pd.to_numeric(ranked[c],errors='coerce')
ranges=ranked.dropna(subset=['a_pct10','a_pct90']).copy()
ranges['spread']=ranges.a_pct90-ranges.a_pct10
ranges=ranges.nlargest(12,'spread').sort_values('spread')
rangefig=go.Figure(go.Bar(y=ranges.occ_title,x=ranges.spread,base=ranges.a_pct10,orientation='h',customdata=ranges.a_pct90,hovertemplate='%{y}: $%{base:,.0f} to $%{customdata:,.0f}<extra></extra>'))
rangefig.update_layout(title='Widest published occupational pay ranges',xaxis_title='Annual pay ($), 10th–90th percentile',height=650)
heat=yoy['Overall CPI'].rename('change').reset_index(); heat['year']=heat.date.dt.year; heat['month']=heat.date.dt.month
heat=heat.pivot(index='year',columns='month',values='change').reindex(columns=range(1,13))
heatfig=go.Figure(go.Heatmap(z=heat.values,x=list(heat.columns),y=list(heat.index),colorbar={'title':'YoY %'},colorscale='Cividis'))
heatfig.update_layout(title='Calendar heatmap: annual CPI change',xaxis_title='Month',yaxis_title='Year')
actual=pd.DataFrame({'Actual':y_test.to_numpy(),'Predicted':predictions[winner],'Industry':X_test.industry.to_numpy()})
industries=sorted(df.industry.unique()); state_options=sorted(df.state_fips.unique())
# Additional chart types for the rubric.
state_codes = dict(zip("01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56".split(), "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()))
state_summary = df.groupby('state_fips').agg(payroll=('total_annual_wages','sum'),employment=('annual_avg_emplvl','sum')).reset_index()
state_summary['State'] = state_summary.state_fips.map(state_codes)
state_summary['Weekly wage'] = state_summary.payroll / (52 * state_summary.employment)
mapfig = px.choropleth(state_summary, locations='State', locationmode='USA-states', scope='usa', color='Weekly wage', color_continuous_scale='Cividis', title='Weighted weekly wages by state | selected industries, 2024', labels={'Weekly wage':'USD/week'}, hover_data={'employment':True})
treefig = px.treemap(summary, path=['industry'], values='employment', color='weighted_weekly', color_continuous_scale='Cividis', title='Employment by industry | eligible county records, 2024', labels={'employment':'Jobs','weighted_weekly':'USD/week'})
waterfig = go.Figure(go.Waterfall(x=['Nominal wage growth','Shelter price growth (subtract)','Wage minus shelter growth'], measure=['absolute','relative','total'], y=[g.Wages,-g.Shelter,0], connector={'line':{'color':'#777'}}, increasing={'marker':{'color':'#0072B2'}}, decreasing={'marker':{'color':'#D55E00'}}, totals={'marker':{'color':'#555555'}}))
waterfig.update_layout(title='Wage growth versus shelter inflation | Dec 2015–Dec 2025', yaxis_title='Percentage points (growth-rate difference)', showlegend=False)
questions = html.Div([html.H2('Research questions'),html.Ol([html.Li(q) for q in ['How did shelter inflation compare with hourly wage growth over ten years?', 'How did real purchasing power and labor-market tightness change before, during and after COVID?', 'Which consumer price categories grew faster than wages?', 'How do wages vary geographically and how does Metro Detroit shelter inflation compare with local wages and national shelter inflation?', 'How accurately can county-industry weekly wages be predicted from location and employment characteristics?']]),html.P('Primary lens: inflation versus paychecks. National price changes provide context for regional and occupational wage differences; they are not local cost-of-living estimates.')])
cleaning = html.Div([html.H2('Data preparation and limitations'),html.Ol([html.Li(q) for q in ['Parse monthly dates and numeric values; check duplicate metric/month keys.', 'Reshape time series to monthly wide format and retain missing observations, including October 2025 CPI; no interpolation.', 'Rebase price and wage series to December 2015 = 100 and deflate nominal wages using overall CPI.', 'Read FIPS as strings to preserve leading zeros; exclude aggregate, non-state and unknown county codes.', 'Restrict QCEW to annual 2024 private-sector records and selected industries; exclude missing or nonpositive employment, establishments, payroll and wages.', 'Retain detailed cross-industry SOC occupations only; convert suppressed or nonnumeric OEWS values to missing rather than zero.', 'Match regional and national occupations by SOC code; compare annual median wages separately from QCEW weekly averages.', 'Engineer workers per establishment; split modeling data by county and exclude payroll to avoid target leakage.']]),html.P('The regional OEWS file contains nonmetropolitan areas, not Detroit metro. County suppression and selected-industry coverage limit comparisons. OEWS annual medians, QCEW weekly averages and national hourly earnings are different measures.')])

executive = html.Div([html.H2('Executive summary'),html.P(f'Over ten years, hourly wages rose {g.Wages:.2f}% and overall CPI rose {g["Overall CPI"]:.2f}%; real hourly wages changed {(real.iloc[-1]/real.iloc[0]-1)*100:+.2f}%. Shelter outpaced wages by {g.Shelter-g.Wages:.2f} percentage points.'),html.P(f'Fastest-growing selected price category: {price_comparison.iloc[-1]["Category"]} ({price_comparison.iloc[-1]["Growth (%)"]:.2f}%). Largest county wage gap: {summary.iloc[0].industry}, ${summary.iloc[0].gap:,.2f} per week between the weighted wage and county median.'),html.P('Real wage changes by period: '+period_note),html.P('National CPI is not a local cost-of-living measure; these descriptive comparisons do not establish causal effects.')])
def metro_tab():
    path = DATA / 'bls_metro_detroit_comparison.csv'
    if not path.exists():
        return html.Div(children=[html.P('Run Metro_Detroit_Shelter_vs_Wages.ipynb to create data/bls_metro_detroit_comparison.csv, then restart the dashboard.')])
    metro = pd.read_csv(path)
    metro['date'] = pd.to_datetime(metro['date'], errors='raise')
    metro['value'] = pd.to_numeric(metro['value'], errors='coerce')
    expected = {'Detroit shelter':'CUURS23BSAH1','Detroit wages':'SMU26198200500000003','US shelter':'CUUR0000SAH1','US wages':'CEU0500000003'}
    if set(zip(metro.metric,metro.series_id)) != set(expected.items()) or metro.duplicated(['date','metric']).any():
        raise ValueError('Unexpected Metro Detroit series or duplicate observations')
    dates = pd.date_range('2015-12-01','2025-12-01',freq='MS',name='date')
    mw = metro.pivot(index='date',columns='metric',values='value').reindex(dates)[list(expected)]
    mw = mw.where(mw > 0)
    if not mw.iloc[[0,-1]].notna().all().all():
        raise ValueError('Metro Detroit comparison endpoints missing')
    ix = mw.div(mw.iloc[0]).mul(100)
    growth = ix.iloc[-1]-100
    ratio = pd.DataFrame({area:100*ix[f'{area} shelter']/ix[f'{area} wages'] for area in ['Detroit','US']})
    periods = [('Pre-COVID','2015-12-01','2019-12-01'),('COVID onset','2019-12-01','2020-12-01'),('Recovery / inflation surge','2020-12-01','2023-12-01'),('Recent period','2023-12-01','2025-12-01')]
    pg = pd.DataFrame({label:(mw.loc[end]/mw.loc[start]-1)*100 for label,start,end in periods}).T.rename_axis('Period').reset_index()
    quality = pd.DataFrame({'Series':mw.columns,'BLS series ID':[expected[k] for k in mw.columns],'Valid months':mw.count().values,'Missing months':mw.isna().sum().values})
    labels={'value':'Index (Dec 2015 = 100)','date':'Month','variable':'Series'}
    line = px.line(ix,title='Metro Detroit and U.S. shelter and wage growth',labels=labels)
    line.update_traces(connectgaps=False)
    relative = px.line(ratio,title='Shelter growth relative to hourly wage growth',labels=labels)
    relative.update_traces(connectgaps=False)
    relative.add_hline(y=100,line_dash='dash')
    return html.Div(children=[html.H2('Have Metro Detroit shelter prices outpaced local wages and national shelter prices?'),html.P(f'December 2015–December 2025: Detroit shelter rose {growth["Detroit shelter"]:.2f}% versus local wages {growth["Detroit wages"]:.2f}% and U.S. shelter {growth["US shelter"]:.2f}%. The local shelter–wage gap was {growth["Detroit shelter"]-growth["Detroit wages"]:.2f} percentage points.'),chart(line,'All four series use a common baseline; missing months remain gaps.'),chart(px.bar(growth.rename('Growth (%)').rename_axis('Series').reset_index(),x='Series',y='Growth (%)',color='Series',title='Ten-year cumulative growth'),'Compare the four cumulative growth rates; differences are percentage points.'),chart(relative,f'The relative index ended at {ratio.Detroit.iloc[-1]:.2f} in Detroit and {ratio.US.iloc[-1]:.2f} nationally. Above 100 indicates shelter prices grew faster than wages, not an actual household rent burden.'),chart(px.bar(pg,x='Period',y=list(expected),barmode='group',title='Shelter and wage growth by period',labels={'value':'Cumulative change (%)','variable':'Series'}),'Periods have unequal lengths; changes are cumulative, not annualized.'),html.H3('Data coverage and limitations'),table(quality),html.P('Source: BLS public API, not seasonally adjusted. Monthly dates are aligned, nonpositive values treated as missing, and no missing values imputed. Shelter CPI measures price changes rather than household expenditures or house purchase prices. Average private-sector hourly earnings can change with workforce composition. Fresh BLS downloads may differ from the earlier national dashboard due to revisions. These comparisons are descriptive, not causal.')])


# Kitchen Table prototype: use existing non-overlapping expense proxies.
# Broad food CPI is explicitly labelled; gasoline is scenario-only until its own series is acquired.
expense_names = ['Shelter', 'Food (broad CPI)', 'Electricity', 'Gasoline', 'Motor vehicle insurance']
expense_series = ['Shelter', 'Food', 'Electricity', None, 'Motor vehicle insurance']
month_options = [{'label': d.strftime('%b %Y'), 'value': d.strftime('%Y-%m-%d')} for d in a.index]
card_style = {'background':'#30343b','padding':'18px','borderRadius':'12px','flex':'1 1 160px'}
def cards(items):
    return html.Div([html.Div([html.Small(k),html.H2(v,style={'margin':'8px 0'})],style=card_style) for k,v in items],style={'display':'flex','flexWrap':'wrap','gap':'12px','margin':'16px 0'})
def tab(label, children):
    return dcc.Tab(label=label,children=children,style={'backgroundColor':'#30343b','color':'#f0f3f7','border':'1px solid #66717d','borderRadius':'24px','padding':'12px'},selected_style={'backgroundColor':'#e9eef4','color':'#203547','border':'1px solid #e9eef4','borderRadius':'24px','padding':'12px','fontWeight':'bold'})
def budget_layout():
    return html.Div([html.H2('What does this mean for my monthly expenses?'),html.P('Enter an example or your own amounts. Historical mode estimates a fixed basket using national CPI; future mode uses your assumptions, not a forecast.'),
        html.Label('Optional monthly take-home income ($)'),dcc.Input(id='budget-income',type='number',min=0,step=0.01,value=4500,debounce=True,style={'color':'#172b3a','backgroundColor':'#ffffff'}),
        dcc.RadioItems(id='budget-mode',options=[{'label':'Historical comparison','value':'history'},{'label':'Future what-if','value':'future'}],value='future',inline=True,labelStyle={'color':'#f0f3f7','marginRight':'20px'}),
        html.Div([html.Label('Reference month'),dcc.Dropdown(month_options,'2025-12-01',id='budget-start',clearable=False,style={'color':'#172b3a','backgroundColor':'#ffffff'}),html.Label('Comparison month'),dcc.Dropdown(month_options,'2015-12-01',id='budget-end',clearable=False,style={'color':'#172b3a','backgroundColor':'#ffffff'})],style={'maxWidth':'500px'}),
        html.P('Dates apply only to historical mode. Gasoline is scenario-only until a separate BLS series is added. Set gasoline to zero for historical comparisons. Food uses broad food CPI, not grocery-only CPI.'),
        dash_table.DataTable(id='budget-input',columns=[{'name':'Expense','id':'expense','editable':False},{'name':'Monthly dollars','id':'amount','type':'numeric','editable':True},{'name':'Future change (%)','id':'rate','type':'numeric','editable':True}],data=[{'expense':n,'amount':v,'rate':r} for n,v,r in zip(expense_names,[1500,600,150,200,175],[5,3,4,6,8])],editable=True,style_cell={'backgroundColor':'#30343b','color':'white','padding':'10px'},style_header={'backgroundColor':'#203547','color':'white'},style_data_conditional=[{'if':{'column_id':c},'backgroundColor':'#ffffff','color':'#172b3a'} for c in ['amount','rate']],style_table={'overflowX':'auto'}),html.Div(id='budget-output')])
@app.callback(Output('budget-output','children'),Input('budget-input','data'),Input('budget-mode','value'),Input('budget-start','value'),Input('budget-end','value'),Input('budget-income','value'))
def budget(rows,mode,start,end,income):
    try:
        amounts=np.array([float(r['amount']) for r in rows]); rates=np.array([float(r['rate']) for r in rows]) if mode=='future' else np.zeros(len(rows))
        if not np.isfinite(amounts).all() or (amounts<0).any() or not np.isfinite(rates).all() or (rates<-100).any(): raise ValueError()
        if income is not None and (not np.isfinite(income) or income<0): raise ValueError()
    except (ValueError,TypeError,KeyError): return html.P('Enter valid nonnegative expenses and income; future changes must be at least -100%.')
    if mode=='history':
        for i,col in enumerate(expense_series):
            if amounts[i]==0: continue
            if col is None: return html.P('Historical gasoline CPI is unavailable. Set gasoline to zero or choose future mode.')
            x,y=a.loc[pd.Timestamp(start),col],a.loc[pd.Timestamp(end),col]
            if not np.isfinite([x,y]).all() or min(x,y)<=0: return html.P(f'Historical CPI unavailable for {expense_names[i]} at a selected month. Choose different dates.')
            rates[i]=100*(y/x-1)
    adjusted=amounts*(1+rates/100); diff=adjusted-amounts
    items=[('Reference expenses',f'${amounts.sum():,.2f}'),('Adjusted expenses',f'${adjusted.sum():,.2f}'),('Monthly difference',f'${diff.sum():+,.2f}')]
    if income is not None: items.append(('Income remaining after selected expenses',f'${income-adjusted.sum():,.2f}'))
    f=px.bar(pd.DataFrame({'Expense':expense_names,'Reference':amounts,'Adjusted':adjusted}),x='Expense',y=['Reference','Adjusted'],barmode='group',title='Monthly expenses before and after',labels={'value':'Dollars/month','variable':'Basket'})
    wf=go.Figure(go.Waterfall(x=expense_names+['Total difference'],measure=['relative']*len(diff)+['total'],y=list(diff)+[0])); wf.update_layout(title='Contribution to monthly expense change',yaxis_title='Dollars/month')
    note='Fixed-basket estimate using national BLS CPI; not actual spending.' if mode=='history' else 'User-entered hypothetical changes; not a BLS forecast.'
    return html.Div([cards(items),chart(f,note,"User inputs and BLS CPI" if mode=="history" else "User inputs"),chart(wf,note,"User inputs and BLS CPI" if mode=="history" else "User inputs"),html.P('Income is held constant. Selected expenses are not a complete household budget.')])

app.index_string = """<!DOCTYPE html><html><head>{%metas%}<title>{%title%}</title>{%favicon%}{%css%}<style>body{margin:0;background:#24272c} .Select,.Select-control,.Select-menu-outer,.Select-value-label{color:#172533!important} input{color:#172533;background:#fff;padding:8px;margin:8px} button{padding:10px;border-radius:6px;cursor:pointer} #budget-income input,#budget-input input{color:#172b3a!important;background:#fff!important} #budget-start,#budget-end{color:#172b3a!important} label{margin:8px} </style></head><body>{%app_entry%}<footer>{%config%}{%scripts%}{%renderer%}</footer></body></html>"""


app.layout=html.Div([
 html.Div([html.H1('THE KITCHEN TABLE',style={'margin':'0'}),html.H3('Are Our Paychecks Keeping Up?',style={'margin':'8px 0'}),html.P('U.S. Labor Market Data Story | BLS data')],style={'background':'#203547','padding':'24px','borderRadius':'12px'}),
 dcc.Tabs([
 tab('Cost of Living',[html.H2('What is getting more expensive?'),html.P('December 2015 – December 2025'),cards([(k,f'{g[k]:.2f}%') for k in ['Food','Shelter','Energy']]),chart(px.line(indexed.drop(columns='Wages'),title='The changing cost of everyday necessities',labels={'value':'Index (Dec 2015 = 100)','date':'Month','variable':'Category'}),'National CPI tracks price change, not house purchase prices.'),
 chart(pricefig, 'Categories above the dashed wage-growth line increased faster than hourly earnings. These national CPI categories overlap and are not additive.'),
 table(price_comparison),
 chart(heatfig,'The calendar exposes changing inflation pressure; October 2025 CPI is missing.'),
 chart(px.line(yoy.reset_index().melt(id_vars='date'),x='date',y='value',facet_row='metric',height=1300,title='Year-over-year changes by series',labels={'value':'Change (%)','date':'Month'}),'Separate panels reveal the much greater volatility of energy prices.') ]),
 tab('Paychecks',[html.H2('Are earnings keeping up?'),cards([('Hourly wage growth',f'{g.Wages:.2f}%'),('Overall inflation',f'{g["Overall CPI"]:.2f}%'),('Real wage growth',f'{(real.iloc[-1]/real.iloc[0]-1)*100:+.2f}%')]),
 chart(px.line(indexed, title='Price and wage growth | Dec 2015–Dec 2025',labels={'value':'Index (Dec 2015 = 100)','date':'Month','variable':'Series'}),f'Shelter rose {g.Shelter:.2f}% versus wages {g.Wages:.2f}%, a {g.Shelter-g.Wages:.2f} percentage-point gap. Missing observations are not filled.'),
 chart(px.line(pd.DataFrame({'Nominal':a.Wages,'Real':real}),title='Nominal and real hourly wages',labels={'value':'Hourly wage ($; real in Dec 2015 dollars)','date':'Month','variable':'Series'}),f'Real wages increased {(real.iloc[-1]/real.iloc[0]-1)*100:.2f}% over ten years; inflation eroded much of nominal growth.'),
 chart(periodfig,period_note+'. Periods have different lengths; changes are cumulative, not annualized. Adjacent periods share boundary months.'),
 table(periods),
 chart(waterfig,f'Wage growth minus shelter inflation equals {g.Wages-g.Shelter:.2f} percentage points. This is a growth-rate difference, not an inflation-adjusted wage calculation.'),
 chart(joltsfig,'Openings are a stock; hires, quits and layoffs are monthly flows. Missing observations remain gaps.'),
 chart(ratiofig,ratio_note), metro_tab()]),
 tab('Where We Work',[html.H2('Whose paycheck is the average?'),html.H3('County wages'),
html.Label('Industry'),dcc.Dropdown(industries,industries[0],id='county-industry',clearable=False),html.Div(id='county-charts'),chart(treefig,'Rectangle size represents employment in the selected industries; color represents weighted weekly wages.'),chart(mapfig,'State values pool eligible county records across the selected industries. Industry mix and missing records affect comparisons; these are not official all-industry state averages.'),table(summary[['industry','county_median','weighted_weekly','gap']]),html.P('Weighted wages use total payroll divided by 52 times employment. Suppressed and excluded county records can explain differences from official national totals.'),html.H4('Official benchmark comparison'),html.Button('Retrieve official BLS benchmarks',id='benchmark-button'),dcc.Loading(html.Div(id='benchmark-output')),html.H3('Occupational wages'),chart(px.bar(ranked.tail(15),x='a_median',y='occ_title',orientation='h',height=650,title='Highest published national median wages',labels={'a_median':'Annual median wage ($)','occ_title':'Occupation'}),'Ranks use published detailed occupation medians; suppressed values are excluded.'),chart(rangefig,'The 10th–90th percentile spread measures pay dispersion, not guaranteed career progression.'),chart(px.scatter(nat.dropna(subset=['tot_emp','a_median']),x='tot_emp',y='a_median',log_x=True,hover_name='occ_title',title='Employment and occupational wages',labels={'tot_emp':'Jobs (log scale)','a_median':'Annual median wage ($)'}),'Large occupations are not necessarily the highest paying.'),chart(px.box(mi,x='gap_pct',y='area_title',title='Michigan nonmetropolitan wage gaps',labels={'gap_pct':'Difference from national median (%)','area_title':'Area'}),'Compare matched occupations, not different mixes of jobs. The regional file contains nonmetropolitan areas, not Detroit metro.'),html.H3('Wage predictor'),html.P(f'{len(df):,} records; {len(train):,} training and {len(test):,} test records. County-group holdout; payroll excluded.'),table(metrics),chart(px.scatter(actual,x='Actual',y='Predicted',color='Industry',title='Held-out actual vs predicted wages',labels={'Actual':'Actual ($/week)','Predicted':'Predicted ($/week)'}),f'{winner} has the lowest held-out RMSE. Model selection uses this holdout, not a separate final validation.'),html.Label('State FIPS (26 = Michigan)'),dcc.Dropdown(state_options,'26',id='state',clearable=False),html.Label('Industry'),dcc.Dropdown(industries,industries[0],id='industry',clearable=False),html.Label('Employment (jobs)'),dcc.Input(id='employment',type='number',min=1,value=1000),html.Label('Workers per establishment'),dcc.Input(id='workers',type='number',min=0.01,value=20),html.H3(id='prediction'),html.P('Estimates are county-industry averages, not individual salaries. Out-of-range inputs may be unreliable.') ]),
 tab('Budget Planner',[budget_layout()])],style={'gap':'8px','marginTop':'16px','flexWrap':'wrap'}),
 html.Details([html.Summary('Research questions, findings and data preparation'),executive,questions,html.P(expansion_note),cleaning])],style={'maxWidth':'1200px','margin':'auto','padding':'24px','fontFamily':'Arial','background':'#24272c','color':'#f0f3f7','minHeight':'100vh'})

@app.callback(Output('county-charts','children'),Input('county-industry','value'))
def county_charts(industry):
    sub=df[df.industry.eq(industry)]
    r=summary[summary.industry.eq(industry)].iloc[0]
    v=px.violin(sub,x='annual_avg_wkly_wage',box=True,points='outliers',title=f'{industry}: county wage distribution',labels={'annual_avg_wkly_wage':'Weekly wage ($)'})
    v.add_vline(x=r.weighted_weekly,line_dash='dash')
    h=px.histogram(sub,x='annual_avg_wkly_wage',nbins=40,title='County wage frequency',labels={'annual_avg_wkly_wage':'Weekly wage ($)'})
    f=go.Figure(go.Scatter(x=[r.county_median,r.weighted_weekly],y=['Typical county','Weighted worker average'],mode='markers+lines',marker={'size':13})); f.update_layout(title='County median versus weighted wage',xaxis_title='Weekly wage ($)')
    return [chart(v,f'Weighted weekly wage ${r.weighted_weekly:,.2f} versus county median ${r.county_median:,.2f}.'),chart(h,'The histogram shows how frequently different county wage levels occur.'),chart(f,'The gap reflects differences in employment size and county pay.')]
@app.callback(Output('prediction','children'),Input('state','value'),Input('industry','value'),Input('employment','value'),Input('workers','value'))
def predict(state,industry,employment,workers):
    if not state or not industry or employment is None or workers is None or employment<=0 or workers<=0 or workers>employment: return 'Enter valid positive values; workers per establishment cannot exceed employment.'
    x=pd.DataFrame([[state,industry,employment,workers]],columns=features)
    value=fitted[winner].predict(x)[0]
    return f'Estimated weekly wage: ${value:,.2f} | Annual equivalent: ${value*52:,.2f}'
@app.callback(Output('benchmark-output','children'),Input('benchmark-button','n_clicks'),prevent_initial_call=True)
def benchmark(n):
    import requests
    from io import StringIO
    rows=[]
    for industry,group in df.groupby('industry'):
        url=f"https://data.bls.gov/cew/data/api/2024/a/industry/{group.industry_code.iloc[0].replace('-', '_')}.csv"
        local=summary.loc[summary.industry.eq(industry),'weighted_weekly'].iloc[0]
        try:
            response=requests.get(url,timeout=15,headers={'User-Agent':'Mozilla/5.0'}); response.raise_for_status()
            official=pd.read_csv(StringIO(response.text),dtype={'area_fips':str,'own_code':str,'agglvl_code':str})
            row=official.loc[official.area_fips.eq('US000') & official.own_code.eq('5') & official.agglvl_code.eq('14')]
            if len(row)!=1: raise ValueError('Expected one national row')
            wage=float(row.annual_avg_wkly_wage.iloc[0]); rows.append([industry,local,wage,local-wage,'Official value retrieved',url])
        except Exception as exc: rows.append([industry,local,None,None,str(exc),url])
    return table(pd.DataFrame(rows,columns=['Industry','Calculated $/week','Official $/week','Difference $','Status','Source']))
if __name__ == '__main__':
    app.run(debug=False,host='127.0.0.1',port=8057)
