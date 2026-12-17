"""Madhya Pradesh and Chhattisgarh are states, not parts of other states.

Both used to be folded away: Chhattisgarh inside the BR bucket, Madhya
Pradesh redirected to MH. A folded state reports plausible numbers under
the wrong name, so this checks the un-folding is complete AND that no
campaign that already resolved somewhere now resolves somewhere else --
"mp_wb" and "mp_br" are real campaign-name fragments and a careless
\\bmp\\b would have stolen them.
"""

import sys

import config as C
from cm3_engine import classify_campaign_state
from cm3_import import norm_state

FAILS = []


def ok(label, got, want):
    good = got == want
    print(f"{'ok  ' if good else 'FAIL'} {label:<50} {got!r} vs {want!r}")
    if not good:
        FAILS.append(label)


print('-- 1. both states exist end to end')
ok('MP label', C.STATE_LABELS.get('MP'), 'Madhya Pradesh')
ok('CG label', C.STATE_LABELS.get('CG'), 'Chhattisgarh')
ok('MP reverse lookup', C.STATE_ABBR.get('Madhya Pradesh'), 'MP')
ok('CG reverse lookup', C.STATE_ABBR.get('Chhattisgarh'), 'CG')
ok('MP in display order', 'MP' in C.STATE_ORDER, True)
ok('CG in display order', 'CG' in C.STATE_ORDER, True)

print()
print('-- 2. they are no longer folded into a neighbour')
ok('Chhattisgarh out of the BR bucket',
   'CHHATTISGARH' in C.STATE_GROUPS['BR'], False)
ok('Bihar bucket is Bihar and Jharkhand',
   C.STATE_GROUPS['BR'], ['BIHAR', 'JHARKHAND'])
ok('Madhya Pradesh no longer redirects',
   'MADHYA PRADESH' in C.REDIR_STATES, False)
ok('MP has its own bucket', C.STATE_GROUPS.get('MP'), ['MADHYA PRADESH'])
ok('CG has its own bucket', C.STATE_GROUPS.get('CG'), ['CHHATTISGARH'])

print()
print('-- 3. no real state lands in two buckets')
seen, dupes = {}, []
for g, sts in C.STATE_GROUPS.items():
    for st in sts:
        if st in seen:
            dupes.append((st, seen[st], g))
        seen[st] = g
for st in C.REDIR_STATES:
    if st in seen:
        dupes.append((st, seen[st], 'REDIR_STATES'))
ok('every state has exactly one bucket', dupes, [])

print()
print('-- 4. campaign names route to the new states')
for name, want in [
    ('MP Camp Intent CPT 34-64', 'MP'),
    ('Madhya Pradesh ABO', 'MP'),
    ('Indore broad targeting', 'MP'),
    ('Bhopal AT retarget', 'MP'),
    ('CG Camp 1', 'CG'),
    ('Chhattisgarh intent', 'CG'),
    ('Chattisgarh misspelt', 'CG'),
    ('Raipur ABO', 'CG'),
]:
    ok(f'{name!r}', classify_campaign_state(name), want)

print()
print('-- 5. nothing that already resolved has moved')
# These are the collisions worth fearing. mp_wb / mp_br are existing
# fragments; an explicit state must still beat the language fallback.
for name, want in [
    ('MP_WB_Darjeeling', 'WB'),
    ('mp_br_patna', 'BR'),
    ('AT Hindi broad', 'NCR'),
    ('Eng creative test', 'NCR'),
    ('Bihar 17 ABO Intent', 'BR'),
    ('JH Jharkhand camp', 'BR'),
    ('Rajasthan jaipur', 'RJ'),
    ('Maharashtra mumbai marathi', 'MH'),
    ('Delhi NCR diwali sale', 'NCR'),
    ('UP lucknow bhojpuri', 'UP'),
    ('Kerala malayalam', 'KL'),
    ('TN tamil', 'TN'),
    ('APTS hyderabad', 'APTS'),
    ('bengalore kannada', 'KA'),
    ('West Bengal kolkata bengali', 'WB'),
]:
    ok(f'{name!r} unchanged', classify_campaign_state(name), want)

print()
print('-- 6. the imported baseline speaks the same names')
for raw, want in [
    ('MP', 'Madhya Pradesh'),
    ('MADHYA PRADESH', 'Madhya Pradesh'),
    ('CG', 'Chhattisgarh'),
    ('CHHATTISGARH', 'Chhattisgarh'),
    ('CHATTISGARH', 'Chhattisgarh'),
    ('BIHAR', 'Bihar'),
]:
    ok(f'norm_state({raw!r})', norm_state(raw), want)

print()
print('-- 7. the filter dropdown offers them')
import io
page = io.open('cm3_config_page.py', encoding='utf-8').read()
ok("'Madhya Pradesh' in the STATES array", "'Madhya Pradesh'" in page, True)
ok("'Chhattisgarh' in the STATES array", "'Chhattisgarh'" in page, True)

print()
print('-- 8. real pincodes land in the new buckets (order attribution)')
# This is the half that decides ORDERS. A Shopify order with no UTM takes
# its state from the pincode, so the mapping above is only half the job:
# the real pincode table has to agree. 151,009 rows, loaded from
# pins.json.bz2, no database needed.
from cm3_engine import get_pincode_db
pg = get_pincode_db()
s2g = {st: g for g, sts in C.STATE_GROUPS.items() for st in sts}
for st, g in C.REDIR_STATES.items():
    s2g[st] = g
buckets = pg.assign(b=pg.State.map(s2g))
for state, want in [('MADHYA PRADESH', 'MP'), ('CHHATTISGARH', 'CG'),
                    ('BIHAR', 'BR'), ('JHARKHAND', 'BR'),
                    ('MAHARASHTRA', 'MH')]:
    sub = buckets[buckets.State == state]
    got = sub.b.iloc[0] if len(sub) else 'STATE MISSING'
    ok(f'{state} pincodes -> {want}', got, want)
# Neither new bucket may be empty, or the row would never appear at all.
ok('MP has pincodes', bool((buckets.b == 'MP').sum()), True)
ok('CG has pincodes', bool((buckets.b == 'CG').sum()), True)

print()
print('-- 9. the split starts on its date and does not touch earlier days')
# The states were added on 2026-12-17. cm3_daily is rewritten whenever
# somebody opens a date, and the dashboard recomputes YESTERDAY too for
# its deltas, so an unconditional split would restate 1-16 December the
# moment anyone looked. Earlier days must keep reading as reported.
from cm3_engine import classify_campaign_state, campaign_segment

ok('split date', str(C.STATE_SPLIT_FROM), '2026-12-17')

for day, want_mp, want_cg in [
    ('2026-12-16', 'MH', 'BR'),   # the day before: still folded
    ('2026-12-17', 'MP', 'CG'),   # the day itself: split
    ('2026-12-18', 'MP', 'CG'),   # after: split
    ('2026-11-30', 'MH', 'BR'),   # well before
]:
    ok(f'{day}: MP campaign', classify_campaign_state('MP Camp', day), want_mp)
    ok(f'{day}: CG campaign', classify_campaign_state('CG Camp', day), want_cg)

# No date in hand means current, so the split applies.
ok('no date -> split applies', classify_campaign_state('MP Camp'), 'MP')

# Folding must never disturb a state that was never split.
for day in ('2026-11-01', '2026-12-16', '2026-12-17'):
    ok(f'{day}: Bihar unaffected',
       classify_campaign_state('Bihar 17 ABO', day), 'BR')
    ok(f'{day}: Maharashtra unaffected',
       classify_campaign_state('MH mumbai', day), 'MH')
    ok(f'{day}: NCR unaffected',
       classify_campaign_state('Delhi sale', day), 'NCR')

# campaign_segment threads the day through for non-FA3 accounts.
ok('segment pre-split', campaign_segment('Acc 1', 'Indore camp', '2026-12-16'),
   'MH')
ok('segment post-split', campaign_segment('Acc 1', 'Indore camp', '2026-12-17'),
   'MP')
# FA3 is filed by bracket and must be untouched either way.
ok('FA3 bracket pre-split',
   campaign_segment(C.FA3_CM3, 'North Camp', '2026-12-16'),
   campaign_segment(C.FA3_CM3, 'North Camp', '2026-12-17'))

print()
if FAILS:
    print(f"{len(FAILS)} FAILURE(S): {FAILS}")
    sys.exit(1)
print('Madhya Pradesh and Chhattisgarh are wired through everywhere')
