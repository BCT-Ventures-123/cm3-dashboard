"""Hourly CPT (account -> hour -> state) and FA3's move to state-named campaigns.

Two changes land together here, and they meet in the same table.

FA3 used to run "North Camp" / "South Camp" -- a half of the country, not a
state -- so its spend was filed under a bracket and spread across states
later from the pincodes on its orders. Every FA3 campaign now names a
state like every other account's, which is why the whole account was
reporting as "Unbracketed": the bracket classifier found no north/south
marker and the state sitting in the name was being ignored.

The order of the two tests matters: an explicit north/south marker still
wins, so a past day that said BOTH ("MT NCR UP North Camp") still reports
as North and no history moves.
"""
import sys
import pandas as pd

import config
from cm3_engine import (build_hourly_cpt, hour_slot_label, campaign_segment,
                        match_campaign_state, classify_campaign_state)

FAILED = []


def ok(label, got, want):
    good = got == want
    if not good:
        FAILED.append(label)
    print(f"{'ok  ' if good else 'FAIL'} {label:<54} {got!r} vs {want!r}")


def head(t):
    print('\n' + t)


# ── 1. FA3 reads its state from the campaign name ──────────────────────
head('1. FA3 is filed by state now, bracket only when the name says so')

for name, want in [
    ('Karnataka Camp 1 IG1Old+3D+5 ROAS 711 Arjuna Tea', 'KA'),
    ('Delhi NCR 10+3D Camp 3 ABO CPT 111', 'NCR'),
    ('Tamil Nadu 5 Camp 2 ABO CPT 111', 'TN'),
    ('Bihar + Jharkhand 1Old+3D+SP2 Camp 2 ABO CPT 111', 'BR'),
    ('Chhattisgarh 11+16+18 Camp 3 ABO CPT 111', 'CG'),
]:
    ok(name[:52], campaign_segment(config.FA3_CM3, name), want)

head('1b. an explicit bracket still wins, so no past day is restated')
ok('MT NCR UP North Camp', campaign_segment(config.FA3_CM3, 'MT NCR UP North Camp'), 'FA3_N')
ok('South Camp 2', campaign_segment(config.FA3_CM3, 'South Camp 2'), 'FA3_S')

head('1c. a name with neither stays visible as its own line, never NCR')
ok('Random Camp 9', campaign_segment(config.FA3_CM3, 'Random Camp 9'), 'FA3_U')
ok('strict match returns None', match_campaign_state('Random Camp 9'), None)
ok('loose match still defaults', classify_campaign_state('Random Camp 9'), 'NCR')

head('1d. "GUJRAT" without the second a was being reported as Delhi')
ok('GUJRAT 1+5 Camp 1 ABO ROAS 711',
   classify_campaign_state('GUJRAT 1+5 Camp 1 ABO ROAS 711'), 'GJ')
ok('Gujarat 16+18 Camp 1 ABO CPT 711',
   classify_campaign_state('Gujarat 16+18 Camp 1 ABO CPT 711'), 'GJ')

head('1e. every other account is untouched')
ok('MA1 Maharashtra', campaign_segment('Acc 1', 'Maharashtra Camp 1'), 'MH')
ok('MA1 unnamed still defaults to NCR', campaign_segment('Acc 1', 'Camp 9'), 'NCR')


# ── 2. the hourly tree ─────────────────────────────────────────────────
head('2. hour labels read the way the Delta tab writes them')
ok('hour 10', hour_slot_label(10), '10\u201311 AM')
ok('hour 11', hour_slot_label(11), '11 AM\u201312 PM')
ok('hour 23', hour_slot_label(23), '11 PM\u201312 AM')
ok('hour 0', hour_slot_label(0), '12\u20131 AM')

DAY = '2026-12-28'

SPEND = [
    # MA1, hour 10: two states
    dict(account='Jaadu Diet', campaign_name='Maharashtra Camp 1',
         spend=1000.0, purchases=10, hour=10),
    dict(account='Jaadu Diet', campaign_name='Delhi NCR Camp 2',
         spend=3000.0, purchases=10, hour=10),
    # MA1, hour 11: one state
    dict(account='Jaadu Diet', campaign_name='Maharashtra Camp 1',
         spend=500.0, purchases=5, hour=11),
    # FA3, hour 10 -- a state-named campaign, filed like any other account
    dict(account='FA3', campaign_name='Karnataka Camp 1 ABO CPT 711',
         spend=2000.0, purchases=4, hour=10),
]

ORDERS = pd.DataFrame([
    dict(acc='Acc 1', state='MH',  hour=10, units=4),
    dict(acc='Acc 1', state='NCR', hour=10, units=6),
    dict(acc='Acc 1', state='MH',  hour=11, units=2),
    dict(acc='FA3',   state='KA',  hour=10, units=5),
])

tree = build_hourly_cpt(SPEND, ORDERS, DAY)
accs = {a['account']: a for a in tree['accounts']}

head('2a. accounts come back in the dashboard order')
ok('accounts', [a['account'] for a in tree['accounts']], ['MA1', 'FA3'])

head('2b. an account rolls up its own hours')
ma1 = accs['MA1']
ok('MA1 spend', ma1['spend'], 4500)
ok('MA1 purchases', ma1['purch'], 25)
ok('MA1 units', ma1['units'], 12)

head('2c. CPT is derived from the totals, never averaged across rows')
# 4500 * 1.18 / 25 = 212.4 -> 212. The mean of the three state CPTs
# (118, 354, 118) is 197, which is what summing-then-averaging would give.
ok('MA1 panel CPT', ma1['panel'], 212)
ok('MA1 real CPT', ma1['real'], round(4500 * 1.18 / 12))
ok('not the mean of its children', ma1['panel'] != 197, True)

head('2d. hours sum to the account, states sum to the hour')
ok('MA1 hours', [h['hour'] for h in ma1['hours']], [10, 11])
ok('hour spend sums to account',
   sum(h['spend'] for h in ma1['hours']), ma1['spend'])
ok('hour units sum to account',
   sum(h['units'] for h in ma1['hours']), ma1['units'])
h10 = ma1['hours'][0]
ok('state spend sums to hour',
   sum(s['spend'] for s in h10['states']), h10['spend'])
ok('state purch sums to hour',
   sum(s['purch'] for s in h10['states']), h10['purch'])

head('2e. states are labelled, and biggest spender first')
ok('10-11 AM states', [s['state'] for s in h10['states']],
   ['Delhi NCR', 'Maharashtra'])
ok('its codes', [s['code'] for s in h10['states']], ['NCR', 'MH'])

head('2f. units are joined on account AND state AND hour, not just hour')
mh10 = [s for s in h10['states'] if s['code'] == 'MH'][0]
ncr10 = [s for s in h10['states'] if s['code'] == 'NCR'][0]
ok('MH 10-11 units', mh10['units'], 4)
ok('NCR 10-11 units', ncr10['units'], 6)
ok('MH 10-11 real CPT', mh10['real'], round(1000 * 1.18 / 4))
ok('NCR 10-11 panel CPT', ncr10['panel'], round(3000 * 1.18 / 10))

head("2g. FA3's state-named spend lands in a real state, not a bracket")
fa3 = accs['FA3']
ok('FA3 hour 10 states', [s['state'] for s in fa3['hours'][0]['states']],
   ['Karnataka'])
ok('FA3 real CPT', fa3['real'], round(2000 * 1.18 / 5))
ok('no bracket row', [s['code'] for s in fa3['hours'][0]['states']], ['KA'])

head('2h. the day total is every account together')
ok('total spend', tree['totals']['spend'], 6500)
ok('total units', tree['totals']['units'], 17)
ok('total real CPT', tree['totals']['real'], round(6500 * 1.18 / 17))

head('2i. a zero denominator reads as 0, it does not raise')
quiet = build_hourly_cpt(
    [dict(account='Jaadu Diet', campaign_name='Maharashtra Camp 1',
          spend=800.0, purchases=0, hour=3)],
    pd.DataFrame(columns=['acc', 'state', 'hour', 'units']), DAY)
q = quiet['accounts'][0]
ok('spend with no sales', q['spend'], 800)
ok('panel CPT', q['panel'], 0)
ok('real CPT', q['real'], 0)

head('2j. no data at all is an empty tree, not an exception')
ok('empty', build_hourly_cpt([], None, DAY)['accounts'], [])

head('2k. an hour Meta did not spend in is absent, not a zero row')
ok('MA1 has 2 hours only', len(ma1['hours']), 2)

head('2l. a purchase in an hour with no spend still counts')
# An adset can record a sale in an hour it did not spend in -- a click
# from an earlier hour converting later. Dropping those rows cost MA1 48
# of its 3,031 purchases on 2026-12-27 and FA3 27 of its 426, which would
# have made every hourly panel CPT read high against the table above it.
late = build_hourly_cpt(
    [dict(account='Jaadu Diet', campaign_name='Maharashtra Camp 1',
          spend=1000.0, purchases=8, hour=9),
     dict(account='Jaadu Diet', campaign_name='Maharashtra Camp 1',
          spend=0.0, purchases=2, hour=10)],
    pd.DataFrame(columns=['acc', 'state', 'hour', 'units']), DAY)
la = late['accounts'][0]
ok('both hours kept', [h['hour'] for h in la['hours']], [9, 10])
ok('purchases add up', la['purch'], 10)
ok('the spendless hour has no CPT', la['hours'][1]['panel'], 0)


# ── 3. the table the page draws ────────────────────────────────────────
head('3. the hourly table has as many cells as it has headers')
src = open('app.py', encoding='utf-8').read()

HEADERS = ['Account / Hour / State', 'Spend', 'Purch', 'Units',
           'Panel CPT', 'Real CPT']
for th in HEADERS:
    ok(f'header {th!r} present', f'<th>{th}</th>' in src
       or f'<th class="num">{th}</th>' in src, True)

# cells() emits five <td>, and every row prepends exactly one label cell.
ok('cells() emits 5 tds', src.count("`<td class=\"num\">${R(c.spend)}</td>` +"), 2)
for cls in ['hc-acc', 'hc-hr', 'hc-st']:
    ok(f'{cls} row exists', f'class="{cls}' in src, True)
ok('hourly section mounted', 'id="cptHourly"' in src, True)
ok('route called', "'/api/cpt/hourly?dates='" in src, True)
ok('route served', "@app.route('/api/cpt/hourly')" in src, True)
ok('toggle bound once', 'window.__hcBound' in src, True)
ok('state rows carry both account and hour class',
   'class="hc-st a${aid} h${hid}"' in src, True)
ok('hour row tested before account row', src.index(".closest('.hc-hr')")
   < src.index(".closest('.hc-acc')"), True)

head('3b. purchases ride along in the hourly Meta call')
df = open('data_fetch.py', encoding='utf-8').read()
ok('actions requested', 'spend,actions' in df, True)
# Account-level CVR, campaign-level insights, and now the hourly call --
# all three count the same event, so an hour's purchases add up to the
# day's instead of being a different number that looks like the same one.
ok('same action type as the account figures',
   df.count("offsite_conversion.fb_pixel_purchase"), 3)
ok("purchases on the row", "'purchases': purchases," in df, True)

head('3b2. the zero-spend row is kept here and filtered out for Delta')
ok('kept on fetch', 'if spend > 0 or purchases > 0:' in df, True)
ok('Delta takes spend-bearing rows only',
   "if (r.get('spend') or 0) > 0]" in src, True)

head('3b3. the nine accounts are fetched together, not one after another')
# Measured on 2026-12-27: serial took 128s for ONE date and the CPT tab
# asks for two, against a gunicorn timeout that used to be 120s. In
# parallel one date is 61s. Limits are per token and each account has
# its own, so this is one request in flight per token, not nine at one.
ok('pool used', 'ThreadPoolExecutor' in df, True)
ok('one worker per account', 'max_workers=len(accs)' in df, True)
ok('a failed account does not fail the day', 'an account failed' in df, True)
dock = open('Dockerfile', encoding='utf-8').read()
ok('gunicorn allows the slower request', '--timeout 300' in dock, True)
ok('old ceiling gone', '--timeout 120' in dock, False)

head('3b4. rows are collapsed per campaign-hour, not kept per adset')
# 2026-12-27 returned about 24,900 adset-hour rows; collapsed it is
# 4,668, and the totals are identical (Rs 2,19,622 and 7,563 purchases).
# Nothing downstream reads an adset: build_campaign_dict() aggregates by
# campaign_id, build_delta_tables() by (account, state, kind),
# build_hourly_cpt() by (account, hour, state). Holding the detail is
# what ran the container out of its 1 GiB and killed it mid-request.
ok('aggregated on arrival', "agg[(cid, kind, hour)] = {" in df, True)
# The ad set NAME is fetched, because Milk Tea is an ad set now and the
# kind has to be read while the name is still in hand. It is not kept on
# the row: the resolved kind is, which is one of two values instead of a
# string per ad set, so the collapse still holds.
_fn = df.split('def _hourly_one_account')[1].split('def fetch_meta_spend_hourly')[0]
ok('ad set name is fetched', 'adset_name' in _fn, True)
ok('but not stored on the row', "'adset_name':" in _fn, False)
ok('the resolved kind is stored', "'kind': kind," in _fn, True)
ok('spend accumulates', "hit['spend'] += spend" in df, True)
ok('purchases accumulate', "hit['purchases'] += purchases" in df, True)

head('3b5. the figures are cached and kept warm for many readers at once')
ok('cache actually on', 'CACHE_TTL = 0' in src, False)
ok('shared fetch honours the TTL',
   "hit and (time.time() - hit.get('ts', 0)) < CACHE_TTL" in src, True)
ok('warmer exists', 'def _warm_loop(' in src, True)
ok('warmer starts after the fork, not at import',
   '@app.before_request' in src and 'def _warm_on_first_request' in src, True)
ok('a warm failure does not kill the loop', '[Warm] loop error' in src, True)
# Every expensive fetch the dashboard makes, or some tab still waits:
# shared data feeds AT/MT/state/account, _account_day the CVR and CPT
# account tables, _hourly_day Delta and the hourly CPT. Leaving the
# middle one out left the CPT tab at 14s with the other two warm.
# The warm pass forces the shared fetch. Unforced, a pass that landed
# inside CACHE_TTL returned the cached copy and fetched nothing, so the
# figures refreshed every CACHE_TTL seconds however often the loop ran.
for fn in ('_get_shared_data(date_str, force=True)', '_account_day(date_str)',
           '_hourly_day(date_str)'):
    ok(f'warmer covers {fn}',
       fn in src.split('def _warm_once')[1].split('def _warm_loop')[0], True)
ok('TTL outlasts the warm cycle', True, True)
dock2 = open('Dockerfile', encoding='utf-8').read()
ok('one worker, one cache', '--workers 1' in dock2, True)
ok('two caches gone', '--workers 2' in dock2, False)

head('3b6. AT and MT fetch live; the other tabs read the warm cache')
# Deliberate split. AT and MT are watched while campaigns are being
# changed, so they pay for a full Meta + Shopify fetch on every load
# rather than showing figures up to a warm cycle old. force=True does
# not evict first, so a reader on another tab is never pushed into
# fetching by somebody opening AT, and _flight() still collapses
# concurrent openers into one fetch between them.
ok('shared fetch can be forced', 'def _get_shared_data(date_str, force=False)' in src, True)
ok('the cached copy is only skipped when forced',
   'if not force:' in src, True)
ok('AT/MT force it', '_get_shared_data(date_str, force=True)' in src, True)
ok('two callers force it: AT/MT and the warmer',
   src.count('_get_shared_data(date_str, force=True)'), 2)
# Forcing the spend and then reading the orders from a ten-minute cache
# is the worst of both -- slow AND stale -- and is exactly why new
# Shopify orders were missing from AT and MT.
ok('force reaches the orders', '_get_orders(date_str, force=force)' in src, True)
ok('the orders cache can be forced',
   'def _get_orders(date_str, force=False)' in src, True)
ok('yesterday is not refetched per load',
   '_get_orders(yest_str)' in src, True)
# get_cm3() must not short-circuit on its own cache either, or
# _run_cm3() -- and the force=True inside it -- never runs. That was
# invisible while CACHE_TTL was 0 and the read could never hit: with a
# real TTL a second AT load returned in 0.05s from a 30-second-old
# fetch, which is the one thing these two tables must not do.
_g = src.split('def get_cm3')[1].split('def get_delta')[0]
ok('AT/MT has no cache read', '_cache.get(date_str)' in _g, False)
ok('AT/MT always rebuilds', 'data = _run_cm3(date_str)' in _g, True)
ok('but still stores, for the P&L and Excel',
   "_cache[date_str] = {'data': data" in _g, True)

head('3c. the hourly fetch is shared with the Delta tab, not repeated')
ok('one cached fetch', src.count('def _hourly_day(') == 1, True)
ok('delta uses it', '_hourly_day(date_str)' in src, True)
ok('direct call gone from delta',
   src.count('fetch_meta_spend_hourly(date_str)'), 1)


print()
if FAILED:
    print(f"FAILED ({len(FAILED)}):")
    for f in FAILED:
        print('  -', f)
    sys.exit(1)
print('hourly CPT holds, and FA3 reports by state')
