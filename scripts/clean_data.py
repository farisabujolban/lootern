#!/usr/bin/env python3
import argparse
import ast
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

GAME_FIELDS = ['appid','name','release_date','price','required_age','windows','mac','linux','dlc_count','estimated_owners','average_playtime_forever','median_playtime_forever','peak_ccu']
REVIEW_FIELDS = ['appid','positive','negative','num_reviews_total','pct_pos_total']
PLAYER_FIELDS = ['appid','month_year','avg_players','peak_players']
LOOKUPS = ('developer','publisher','genre','tag')
COLLECTION_COLS = {'developer':'developers','publisher':'publishers','genre':'genres','tag':'tags'}
EXPECTED_CATALOG = {'appid','name','release_date','price','required_age','windows','mac','linux','dlc_count','estimated_owners','average_playtime_forever','median_playtime_forever','peak_ccu','positive','negative','num_reviews_total','pct_pos_total','developers','publishers','genres','tags'}
EXPECTED_MONTHLY = {'Month_Year','Avg_players','Peak_Players','URL','Date'}
URL_RE = re.compile(r'^/app/(\d+)/?$')

class DataError(ValueError):
    pass

def require(condition, message):
    if not condition: raise DataError(message)

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def number(raw, field, ctx, integer=False, minimum=0, maximum=None):
    raw = (raw or '').strip()
    if not raw: return ''
    try: n=Decimal(raw)
    except InvalidOperation: raise DataError(f'{ctx}: invalid {field}: {raw!r}')
    require(n.is_finite(),f'{ctx}: nonfinite {field}')
    if integer: require(n==n.to_integral_value(),f'{ctx}: noninteger {field}: {raw!r}')
    if minimum is not None: require(n>=minimum,f'{ctx}: negative {field}: {raw!r}')
    if maximum is not None: require(n<=maximum,f'{ctx}: {field} exceeds {maximum}: {raw!r}')
    if integer: return str(int(n))
    return format(n,'f')

def bool_value(raw, ctx, field):
    raw=(raw or '').strip().lower()
    if raw=='':return ''
    require(raw in ('true','false'),f'{ctx}: invalid {field} boolean: {raw!r}')
    return raw

def iso_date(raw, ctx):
    raw=(raw or '').strip()
    if not raw:return ''
    try:return date.fromisoformat(raw).isoformat()
    except ValueError:raise DataError(f'{ctx}: invalid ISO release_date: {raw!r}')

def parse_collection(raw, field, ctx):
    if not (raw or '').strip():return []
    try:value=ast.literal_eval(raw)
    except (SyntaxError,ValueError,TypeError,RecursionError) as e:raise DataError(f'{ctx}: invalid {field} literal: {e}')
    if field=='tags':
        require(isinstance(value,(dict,list)),f'{ctx}: tags must be dict or empty list')
        if isinstance(value,list):require(len(value)==0,f'{ctx}: unexpected nonempty tags list')
        names=value.keys() if isinstance(value,dict) else []
    else:
        require(isinstance(value,list),f'{ctx}: {field} must be a list')
        names=value
    cleaned=set()
    for name in names:
        require(isinstance(name,str),f'{ctx}: nonstring {field} name')
        if name.strip():cleaned.add(name.strip())
    return sorted(cleaned)

def write_csv(path,fields,rows):
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader();w.writerows(rows)

def read_csv(path,required):
    f=path.open('r',newline='',encoding='utf-8-sig');r=csv.DictReader(f)
    require(r.fieldnames is not None,f'{path}: no CSV header')
    missing=required-set(r.fieldnames)
    require(not missing,f'{path}: missing columns {sorted(missing)}')
    return f,r

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--catalog',type=Path,default=Path('data/games_march2025_cleaned.csv'))
    ap.add_argument('--monthly',type=Path,default=Path('data/Valve_Player_Data.csv'))
    ap.add_argument('--out',type=Path,default=Path('data/cleaned'))
    args=ap.parse_args()
    require(args.catalog.is_file() and args.monthly.is_file(),'Input CSV missing; supply --catalog and --monthly')
    out=args.out.resolve()
    require(out not in (args.catalog.resolve().parent,args.monthly.resolve().parent),'Output directory must differ from raw input directories')
    out.mkdir(parents=True,exist_ok=True)
    games=[];reviews=[];game_ids=set();associations={x:set() for x in LOOKUPS};names={x:set() for x in LOOKUPS}
    counts=Counter();age_unknown=0; missing_release=0; review_unknown=Counter()
    with args.catalog.open('r',newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f)
        require(EXPECTED_CATALOG.issubset(set(r.fieldnames or [])), 'Catalog columns missing')
        for rownum,row in enumerate(r,2):
            ctx=f'catalog row {rownum}'
            require(None not in row,f'{ctx}: unexpected extra CSV columns')
            appid=number(row['appid'],'appid',ctx,integer=True,minimum=1,maximum=2147483647)
            require(appid!='',f'{ctx}: missing appid')
            require(appid not in game_ids,f'{ctx}: duplicate appid {appid}')
            game_ids.add(appid);counts['catalog_rows']+=1
            title=(row['name'] or '').strip();require(bool(title),f'{ctx}: missing name')
            age=number(row['required_age'],'required_age',ctx,integer=True,minimum=-1,maximum=2147483647)
            if age=='-1':age='';age_unknown+=1
            release=iso_date(row['release_date'],ctx)
            if not release:missing_release+=1
            game={'appid':appid,'name':title,'release_date':release,
                  'price':number(row['price'],'price',ctx,minimum=0),
                  'required_age':age,'estimated_owners':(row['estimated_owners'] or '').strip()}
            for x in ('windows','mac','linux'):game[x]=bool_value(row[x],ctx,x)
            for x in ('dlc_count','average_playtime_forever','median_playtime_forever','peak_ccu'):
                game[x]=number(row[x],x,ctx,integer=True,minimum=0,maximum=2147483647)
            games.append(game)
            review={'appid':appid}
            for x in ('positive','negative','num_reviews_total'):
                review[x]=number(row[x],x,ctx,integer=True,minimum=-1 if x=='num_reviews_total' else 0,maximum=9223372036854775807)
                if review[x]=='-1': review[x]='';review_unknown[x]+=1
            review['pct_pos_total']=number(row['pct_pos_total'],'pct_pos_total',ctx,minimum=-1,maximum=100)
            if review['pct_pos_total']=='-1':review['pct_pos_total']='';review_unknown['pct_pos_total']+=1
            reviews.append(review)
            for table,field in COLLECTION_COLS.items():
                for name in parse_collection(row[field],field,ctx):
                    names[table].add(name);associations[table].add((appid,name))
    lookup_rows={};junction_rows={}
    for table in LOOKUPS:
        sorted_names=sorted(names[table]);ids={name:i for i,name in enumerate(sorted_names,1)}
        lookup_rows[table]=[{f'{table}_id':str(ids[name]),'name':name} for name in sorted_names]
        junction_rows[f'game_{table}']=[{'appid':app,f'{table}_id':str(ids[name])} for app,name in sorted(associations[table],key=lambda p:(int(p[0]),p[1]))]
    monthly=[];unmatched=Counter();monthly_ids=set();monthly_seen=set();monthly_total=0;month_mismatches=0
    with args.monthly.open('r',newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f)
        require(EXPECTED_MONTHLY.issubset(set(r.fieldnames or [])), 'Monthly columns missing')
        for rownum,row in enumerate(r,2):
            ctx=f'monthly row {rownum}'
            require(None not in row,f'{ctx}: unexpected extra CSV columns')
            monthly_total+=1
            u=urlparse((row['URL'] or '').strip());m=URL_RE.fullmatch(u.path)
            require(u.netloc.lower() in ('steamcharts.com','www.steamcharts.com') and m is not None,f'{ctx}: invalid SteamCharts URL')
            appid=str(int(m.group(1)));monthly_ids.add(appid)
            raw_date=(row['Date'] or '').strip()
            try:day=date.fromisoformat(raw_date)
            except ValueError:raise DataError(f'{ctx}: invalid Date {raw_date!r}')
            require(day.day==1,f'{ctx}: Date must be first of month')
            try:display_month=datetime.strptime((row['Month_Year'] or '').strip(),'%B %Y')
            except ValueError:raise DataError(f'{ctx}: invalid Month_Year')
            require((day.year,day.month)==(display_month.year,display_month.month),f'{ctx}: Date / Month_Year disagreement')
            month=day.isoformat();key=(appid,month)
            require(key not in monthly_seen,f'{ctx}: duplicate AppID/month {key}')
            monthly_seen.add(key)
            avg=number(row['Avg_players'],'Avg_players',ctx,minimum=0)
            peak=number(row['Peak_Players'],'Peak_Players',ctx,integer=True,minimum=0,maximum=2147483647)
            if appid not in game_ids:unmatched[appid]+=1;continue
            monthly.append({'appid':appid,'month_year':month,'avg_players':avg,'peak_players':peak})
    games.sort(key=lambda r:int(r['appid']));reviews.sort(key=lambda r:int(r['appid']))
    monthly.sort(key=lambda r:(int(r['appid']),r['month_year']))
    write_csv(out/'game.csv',GAME_FIELDS,games)
    write_csv(out/'review.csv',REVIEW_FIELDS,reviews)
    write_csv(out/'player_stats.csv',PLAYER_FIELDS,monthly)
    for table in LOOKUPS:
        write_csv(out/f'{table}.csv',[f'{table}_id','name'],lookup_rows[table])
        write_csv(out/f'game_{table}.csv',['appid',f'{table}_id'],junction_rows[f'game_{table}'])
    counts.update({'games':len(games),'reviews':len(reviews),'monthly_source_rows':monthly_total,
                   'monthly_source_appids':len(monthly_ids),'monthly_matched_rows':len(monthly),
                   'monthly_matched_appids':len(monthly_ids-set(unmatched)),
                   'monthly_excluded_rows':sum(unmatched.values()),'monthly_excluded_appids':len(unmatched),
                   'age_minus_one_to_null':age_unknown,'missing_release_date':missing_release})
    for key,val in review_unknown.items():counts[key+'_minus_one_to_null']=val
    for table in LOOKUPS:
        counts[table+'_rows']=len(lookup_rows[table]);counts['game_'+table+'_rows']=len(junction_rows[f'game_{table}'])
    require(monthly_total==len(monthly)+sum(unmatched.values()),'Monthly row reconciliation failed')
    report={'policy':'Option A: exclude unmatched monthly AppIDs from relational output; preserve original source CSV',
            'source_files':{str(args.catalog):digest(args.catalog),str(args.monthly):digest(args.monthly)},
            'counts':dict(sorted(counts.items())),
            'unmatched_appids':dict(sorted(unmatched.items(),key=lambda p:int(p[0]))),
            'outputs':{p.name:digest(p) for p in sorted(out.glob('*.csv'))},
            'notes':['Counts are cleaned CSV counts, not PostgreSQL loaded counts.',
                     'Price currency and snapshot observation date remain unverified.',
                     'Review percentage is retained from source; not recomputed.',
                     'Lookup IDs are deterministic for these inputs but may change if input name sets change.']}
    (out/'validation_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps(report['counts'],indent=2));print('Output:',out)

if __name__=='__main__':
    try:main()
    except (DataError,OSError,csv.Error) as e:
        raise SystemExit(f'ERROR: {e}')
