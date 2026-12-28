"""Milk Tea moved from being a campaign to being an ad set.

MT used to be run as its own campaigns ("MT Delhi Camp 1"), so reading
the campaign name was enough to tell Arjuna Tea from Milk Tea. It is now
run as ad sets inside ordinary state-named campaigns -- "MT KAVACH Hindi
Series 1" inside "Delhi Main 5 Camp 2 ABO ROAS 711" -- and on 2026-12-28
there was not one MT-named campaign left in any of the nine accounts.

So the MT tab reported zero while MT was spending, and every rupee of it
was filed under Arjuna Tea. Measured that day: MA1 Rs 3,947, MA4 Rs 5,190,
FA2 Rs 1,890, all of it in the wrong table.

What has to hold now:
  * the ad set decides the product, the campaign still decides the state
  * one campaign can hold both an AT and an MT ad set, and both appear
  * an old MT CAMPAIGN still reads as MT, so no past day is restated
  * nothing is counted twice across the two
"""
import sys
import pandas as pd

from cm3_engine import (resolve_kind, build_adset_kinds, build_campaign_dict,
                        build_tables, process_orders, build_delta_tables)

FAILED = []


def ok(label, got, want):
    good = got == want
    if not good:
        FAILED.append(label)
    print(f"{'ok  ' if good else 'FAIL'} {label:<52} {got!r} vs {want!r}")


def head(t):
    print('\n' + t)


# ── 1. the resolver ────────────────────────────────────────────────────
head('1. the ad set decides, the campaign is the fallback')
REAL = [
    ('MT KAVACH Hindi Series 1', 'Delhi Main 5 Camp 2 ABO ROAS 711', 'milk'),
    ('MT BALANCE HIN Series 2', 'Delhi NCR 10+3D Camp 3 ABO CPT 111', 'milk'),
    ('MT HEART ENG Series 1', 'Delhi UP 3D Camp 4 ABO CPT 111', 'milk'),
    ('MT SWAP Hindi Series 2', 'Delhi HR 1Old Camp 1 ABO CPT 711', 'milk'),
    ('AT Swap HINDI series 3', 'Delhi  HR Camp 2 IG5 CPT', 'core'),
    ('AT CYCLE Hindi Series 1', 'Delhi NCR Camp 2 IG11+16+18 ROAS 711', 'core'),
]
for adset, camp, want in REAL:
    ok(f'{adset[:30]}', resolve_kind(adset, camp), want)

head('1b. an old MT campaign still reads as MT, so history does not move')
ok('MT campaign, unmarked ad set', resolve_kind('Series 1', 'MT Delhi Camp 1'), 'milk')
ok('MT campaign, no ad set at all', resolve_kind('', 'MT Delhi Camp 1'), 'milk')
ok('AT campaign, unmarked ad set', resolve_kind('Set 2', 'AT Delhi Camp 1'), 'core')

head('1c. an unmarked campaign with an unmarked ad set is still core')
ok('neither says anything', resolve_kind('Set 2', 'Delhi NCR Camp 3'), 'core')


# ── 2. one campaign, both products ─────────────────────────────────────
head('2. a state-named campaign holding both an AT and an MT ad set')
SPEND = [
    {'account': 'Jaadu Diet', 'campaign_id': '120252789944410015', 'adset_id': '120253030047660015',
     'campaign_name': 'Delhi NCR Camp 2 ROAS 711',
     'adset_name': 'AT CYCLE Hindi Series 1', 'spend': 8000.0},
    {'account': 'Jaadu Diet', 'campaign_id': '120252789944410015', 'adset_id': '120253030050960015',
     'campaign_name': 'Delhi NCR Camp 2 ROAS 711',
     'adset_name': 'MT BALANCE HIN Series 2', 'spend': 2000.0},
    {'account': 'Jaadu Diet', 'campaign_id': '120252333182270015', 'adset_id': '120258257665870768',
     'campaign_name': 'Maharashtra Camp 1 CPT 711',
     'adset_name': 'MT KAVACH Marathi Series 1', 'spend': 1000.0},
]
camps = build_campaign_dict(SPEND, '2026-12-28')
by_kind = {}
for cid, acc, state, kind, spend, _, name in camps:
    by_kind.setdefault(kind, []).append((cid, state, spend))

ok('both kinds are present', sorted(by_kind), ['core', 'milk'])
ok('AT spend', sum(s for _, _, s in by_kind['core']), 8000.0)
ok('MT spend', sum(s for _, _, s in by_kind['milk']), 3000.0)
ok('nothing lost or duplicated',
   sum(c[4] for c in camps), sum(r['spend'] for r in SPEND))

head('2b. the campaign still decides the state, not the ad set')
ok('the MT ad set in the Delhi campaign is Delhi',
   [st for cid, _, st, k, _, _, _ in camps if cid == '120252789944410015' and k == 'milk'], ['NCR'])
ok('the MT ad set in the Maharashtra campaign is MH',
   [st for cid, _, st, k, _, _, _ in camps if cid == '120252333182270015' and k == 'milk'], ['MH'])

head('2c. the same campaign appears once per kind, not once overall')
ok('c1 has two rows', sum(1 for c in camps if c[0] == '120252789944410015'), 2)


# ── 3. orders follow the ad set that brought them ──────────────────────
head('3. an order is bucketed by its ad set, read from utm_term')
ak = build_adset_kinds(SPEND)
ok('ad set map', ak, {'120253030047660015': 'core',
                      '120253030050960015': 'milk',
                      '120258257665870768': 'milk'})


def o(name, cid, adset, item='Jaadu Diet Arjuna Heart Tea', zip_='110001'):
    na = f'utm_campaign:{cid} utm_medium:paid'
    if adset:
        na += f' utm_term:{adset} utm_content:9{adset}'
    return {'Name': name, 'Lineitem name': item, 'Lineitem quantity': 1,
            'Lineitem price': 999.0, 'Total': 999.0,
            'Created at': '2026-12-28 14:30:00 +0530',
            'Note Attributes': na, 'Shipping Zip': zip_,
            'Shipping Name': 'x', 'Source': 'web', 'Store': 'main',
            'Financial Status': 'paid'}


orders = [
    o('#1', '120252789944410015', '120253030047660015'),   # AT ad set
    o('#2', '120252789944410015', '120253030050960015'),   # MT ad set, SAME campaign
    o('#3', '120252333182270015', '120258257665870768'),   # MT ad set
    o('#4', '120252789944410015', None),   # no ad set -> falls back to the campaign name
]
df = process_orders(orders, camps, '2026-12-28', ak)
got = dict(zip(df.Name, df.kind))
ok('AT ad set order', got.get('#1'), 'core')
ok('MT ad set order, same campaign', got.get('#2'), 'milk')
ok('MT ad set order', got.get('#3'), 'milk')
ok('no ad set falls back to the campaign', got.get('#4'), 'core')

head('3b. the ad set wins over the product in the cart')
# An Arjuna Tea product bought through an MT ad set counts as MT: the ad
# that paid for the order decides the bucket, so MT's spend and MT's
# orders stay in the same table and its CPT means something.
ok('#2 bought an Arjuna product', 'Arjuna' in orders[1]['Lineitem name'], True)
ok('and still counts as MT', got.get('#2'), 'milk')

head('3c. an order with no UTMs at all keeps its product kind')
plain = [{'Name': '#5', 'Lineitem name': 'Black Leaf Tea Pack of 2',
          'Lineitem quantity': 1, 'Lineitem price': 500.0, 'Total': 500.0,
          'Created at': '2026-12-28 14:30:00 +0530', 'Note Attributes': '',
          'Shipping Zip': '110001', 'Shipping Name': 'x', 'Source': 'web',
          'Store': 'main', 'Financial Status': 'paid'}]
d2 = process_orders(plain, camps, '2026-12-28', ak)
ok('product decides when nothing else can', d2.iloc[0]['product_kind'], 'milk')


# ── 4. the MT table is no longer empty ─────────────────────────────────
head('4. MT reaches the MT table and AT is not overstated by it')
t = build_tables(df, df.copy(), SPEND, camps, '2026-12-28', '2026-12-27')
at, mt = t['at']['matrix'], t['mt']['matrix']
ok('MT has rows', len(mt['rows']) > 0, True)
ok('MT spend', round(mt['totals']['s']), 3000)
ok('AT spend', round(at['totals']['s']), 8000)
ok('AT no longer carries MT money',
   round(at['totals']['s'] + mt['totals']['s']),
   round(sum(r['spend'] for r in SPEND)))
ok('MT units', mt['totals']['u'], 2)
ok('AT units', at['totals']['u'], 2)


# ── 5. the hourly path splits the same way ─────────────────────────────
head('5. Delta takes the kind the fetch resolved, not the campaign name')
hourly = [
    {'account': 'Jaadu Diet', 'campaign_id': '120252789944410015', 'hour': 14,
     'campaign_name': 'Delhi NCR Camp 2 ROAS 711', 'kind': 'core', 'spend': 800.0},
    {'account': 'Jaadu Diet', 'campaign_id': '120252789944410015', 'hour': 14,
     'campaign_name': 'Delhi NCR Camp 2 ROAS 711', 'kind': 'milk', 'spend': 200.0},
]
slots = build_delta_tables(df, hourly, camps, '2026-12-28')
ok('a slot was built', len(slots), 1)
s = slots[0]
mt_s = round(s['mt_matrix']['totals']['s']) if 'mt_matrix' in s else None
ok('the MT half of the hour is not zero',
   any(round(v['totals']['s']) == 200 for k, v in s.items()
       if isinstance(v, dict) and 'totals' in v), True)

head('5b. without a resolved kind it still falls back to the campaign name')
legacy = [{'account': 'Jaadu Diet', 'campaign_id': '120252789944410015', 'hour': 14,
           'campaign_name': 'MT Delhi Camp 9', 'spend': 500.0}]
slots2 = build_delta_tables(df, legacy, camps, '2026-12-28')
ok('legacy rows still classify', len(slots2) > 0, True)


print()
if FAILED:
    print(f"FAILED ({len(FAILED)}):")
    for f in FAILED:
        print('  -', f)
    sys.exit(1)
print('MT is read from the ad set, and nothing else moved')
