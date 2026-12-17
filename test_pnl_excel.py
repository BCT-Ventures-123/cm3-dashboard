"""The downloaded P&L must be the same table, not a near-enough copy.

"Same to same format" is the whole requirement, so this pins the things
that would quietly differ: the thirteen columns in order, the two group
bands over the manual and auto halves, the per-day TOTAL lines, the grand
total, the frozen marker, and -- the one that actually costs money --
"rate not set" where a rate is missing. A blank cell in a spreadsheet
reads as zero, and a zero cost flatters CM3.
"""

import io
import sys

from openpyxl import load_workbook

import cm3_routes as R

FAILS = []


def ok(label, got, want):
    good = got == want
    print(f"{'ok  ' if good else 'FAIL'} {label:<52} {got!r} vs {want!r}")
    if not good:
        FAILS.append(label)


def truthy(label, cond, note=''):
    print(f"{'ok  ' if cond else 'FAIL'} {label:<52} {note}")
    if not cond:
        FAILS.append(label)


COLS = [{'key': k, 'label': lab, 'kind': kind} for k, lab, kind in R.PNL_COLUMNS]
DATA = {
    'columns': COLS,
    'rows': [
        {'day': '2026-12-17', 'state': 'Madhya Pradesh', 'account': 'MA1',
         'units': 10, 'cpu': 155, 'gross': 6330, 'net_revenue': 6000,
         'platform_fee': 330, 'cogs': 1550, 'logistics': None,
         'cpu_gst': 1829, 'total_costs': None, 'cm3': None, 'frozen': False,
         'missing': ['logistics_per_unit']},
        {'day': '2026-12-17', 'state': 'Chhattisgarh', 'account': 'FA1',
         'units': 10, 'cpu': 150, 'gross': 6032, 'net_revenue': 5700,
         'platform_fee': 332, 'cogs': 1550, 'logistics': None,
         'cpu_gst': 1770, 'total_costs': None, 'cm3': None, 'frozen': False,
         'missing': ['logistics_per_unit']},
        {'day': 'TOTAL', 'state': '', 'account': '', 'units': 20, 'cpu': 152,
         'gross': 12362, 'net_revenue': 11700, 'platform_fee': 662,
         'cogs': 3100, 'logistics': None, 'cpu_gst': 3599,
         'total_costs': None, 'cm3': None, 'is_total': True,
         'missing': ['logistics_per_unit']},
        {'day': '2026-11-30', 'state': 'Bihar', 'account': 'MA2', 'units': 5,
         'cpu': 140, 'gross': 3000, 'net_revenue': 2850, 'platform_fee': 150,
         'cogs': 775, 'logistics': 250, 'cpu_gst': 826, 'total_costs': 2001,
         'cm3': 849, 'frozen': True, 'missing': []},
    ],
    'grand': {'day': 'GRAND TOTAL', 'units': 25, 'cpu': 150, 'gross': 15362,
              'net_revenue': 14550, 'platform_fee': 812, 'cogs': 3875,
              'logistics': None, 'cpu_gst': 4425, 'total_costs': None,
              'cm3': None, 'missing': ['logistics_per_unit']},
    'missing_rates': ['logistics_per_unit'],
}


def sheet(data=DATA, title='Arjuna Tea'):
    buf = io.BytesIO()
    R.pnl_workbook(data, title).save(buf)
    buf.seek(0)
    return load_workbook(buf).active


ws = sheet()

print('-- 1. the sheet is the sheet')
ok('tab name is the product', ws.title, 'Arjuna Tea')
ok('thirteen columns', len(R.PNL_COLUMNS), 13)
ok('title band text', ws.cell(1, 1).value,
   'DAILY CM3 TRACKER — ARJUNA TEA')
ok('title band is green', ws.cell(1, 1).fill.fgColor.rgb, 'FF1E7A34')
ok('title spans every column', 'A1:M1',
   next(str(m) for m in ws.merged_cells.ranges if str(m).startswith('A1')))

print()
print('-- 2. the two group bands, over the right halves')
ok('manual band', ws.cell(2, 1).value, 'ENTER MANUALLY EVERY DAY')
ok('manual band covers 5 columns', 'A2:E2',
   next(str(m) for m in ws.merged_cells.ranges if str(m) == 'A2:E2'))
ok('auto band', ws.cell(2, 6).value,
   'AUTO-CALCULATED — DO NOT TYPE HERE')
ok('auto band covers the rest', 'F2:M2',
   next(str(m) for m in ws.merged_cells.ranges if str(m) == 'F2:M2'))
ok('manual band cream', ws.cell(2, 1).fill.fgColor.rgb, 'FFFDF3C8')
ok('auto band blue', ws.cell(2, 6).fill.fgColor.rgb, 'FF1F5FA8')

print()
print('-- 3. headers, in the screen\'s order and colours')
got = [ws.cell(3, i).value for i in range(1, 14)]
want = [('★ ' + lab) if kind == 'cm3' else lab
        for _k, lab, kind in R.PNL_COLUMNS]
ok('every header, in order', got, want)
ok('CM3 header is green', ws.cell(3, 12).fill.fgColor.rgb, 'FF1E7A34')
ok('manual headers cream', ws.cell(3, 3).fill.fgColor.rgb, 'FFFDF3C8')
ok('header row frozen', ws.freeze_panes, 'A4')

print()
print('-- 4. a missing rate says so, and is never a number')
ok('logistics reads "rate not set"', ws.cell(4, 9).value, 'rate not set')
ok('total_costs reads "rate not set"', ws.cell(4, 11).value, 'rate not set')
ok('cm3 reads "rate not set"', ws.cell(4, 12).value, 'rate not set')
truthy('and is italic, not plain', ws.cell(4, 9).font.italic, 'flagged')
for r in range(4, 9):
    for c in range(3, 13):
        v = ws.cell(r, c).value
        if v == 'rate not set':
            continue
        truthy(f'r{r}c{c} is a real number, not text',
               v is None or isinstance(v, (int, float)), repr(v))

print()
print('-- 5. values and formats survive')
ok('units', ws.cell(4, 3).value, 10)
ok('gross', ws.cell(4, 5).value, 6330)
ok('thousands format', ws.cell(4, 5).number_format, '#,##0')
ok('state text', ws.cell(4, 2).value, 'Madhya Pradesh')
ok('account text', ws.cell(4, 13).value, 'MA1')
ok('day is formatted like the screen', ws.cell(4, 1).value, '17 Dec')

print()
print('-- 6. totals and the frozen marker')
ok('per-day TOTAL line', ws.cell(6, 1).value, 'TOTAL')
truthy('TOTAL is bold', ws.cell(6, 3).font.bold, 'bold')
ok('frozen row marked', ws.cell(7, 1).value, '30 Nov ✱')
ok('frozen row keeps its computed CM3', ws.cell(7, 12).value, 849)
ok('grand total last', ws.cell(8, 1).value, 'GRAND TOTAL')
truthy('grand total is bold', ws.cell(8, 3).font.bold, 'bold')

print()
print('-- 7. the notes appear only when they apply')
tail = [ws.cell(r, 1).value for r in range(9, 13)]
truthy('missing-rate note present',
       any(v and 'rate not set' in str(v) for v in tail), 'present')
truthy('frozen note present',
       any(v and 'frozen' in str(v) for v in tail), 'present')

clean = {**DATA, 'missing_rates': [],
         'rows': [{**DATA['rows'][3], 'frozen': False}], 'grand': None}
ws2 = sheet(clean)
tail2 = [ws2.cell(r, 1).value for r in range(5, 9)]
truthy('no missing-rate note when nothing is missing',
       not any(v and 'rate not set' in str(v) for v in tail2), 'absent')
truthy('no frozen note when nothing is frozen',
       not any(v and 'frozen' in str(v) for v in tail2), 'absent')

print()
print('-- 8. an empty selection still produces a readable file')
empty = {'columns': COLS, 'rows': [], 'grand': None, 'missing_rates': []}
ws3 = sheet(empty)
ok('says so rather than being blank', ws3.cell(4, 1).value,
   'No rows for this selection.')

print()
print('-- 9. the account filter reaches the tab name')
ws4 = sheet(title='Arjuna Tea — MA1')
ok('tab name carries the account', ws4.cell(1, 1).value,
   'DAILY CM3 TRACKER — ARJUNA TEA — MA1')

print()
if FAILS:
    print(f"{len(FAILS)} FAILURE(S): {FAILS}")
    sys.exit(1)
print('the downloaded P&L matches the screen')
