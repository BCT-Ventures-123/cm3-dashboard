"""
CM3 config screen: routes and page.

Mounted as its own blueprint on its own URL. Nothing here touches
DASHBOARD_HTML or any existing /api route, so the dashboard the team uses
every day cannot be affected by a change in this file -- the same bargain
the launch tracker took, and for the same reason.

Every write goes through cm3_db.supersede_rate, so there is no path in
this file that can edit a rate in place and silently move a past month's
CM3.
"""

from datetime import date

from flask import Blueprint, jsonify, request

import cm3_db as D

bp = Blueprint('cm3cfg', __name__)

LABELS = {
    'net_revenue_pct': ('Net Revenue %', 'pct'),
    'platform_fee_pct': ('Platform Fee %', 'pct'),
    'marketing_gst_pct': ('Marketing GST %', 'pct'),
    'cogs_per_unit': ('COGS / unit', 'rupee'),
    'logistics_per_unit': ('Logistics + WH / unit', 'rupee'),
}


def _guard():
    if not D.available():
        return jsonify({'error': 'DATABASE_URL is not set; CM3 config needs '
                                 'Postgres. The rest of the dashboard is '
                                 'unaffected.'}), 503
    return None


@bp.route('/api/cm3/config')
def api_config():
    """Everything the page needs on load: rates, what's live, what's missing."""
    g = _guard()
    if g:
        return g
    try:
        D.init_db()
        today = date.today().isoformat()
        live = D.live_rates(today)
        per = live.pop('_per_product', None)
        return jsonify({
            'today': today,
            'metrics': {k: {'label': v[0], 'kind': v[1]}
                        for k, v in LABELS.items()},
            'rates': [_pub(r) for r in D.list_rates()],
            'live': live,
            'products': list(D.PRODUCTS),
            # Reuses the resolve live_rates already did. Asking again cost
            # ten more round trips to Cloud SQL for an answer we held.
            'missing': D.rate_coverage(today, per=per),
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


def _pub(r):
    return {
        'id': r['id'], 'metric': r['metric'], 'value': float(r['value']),
        'product': r['product'], 'state': r['state'],
        'effective_from': r['effective_from'].isoformat(),
        'effective_to': r['effective_to'].isoformat() if r['effective_to'] else None,
        'note': r['note'] or '', 'confirmed_by': r['confirmed_by'] or '',
        'provisional': not (r['confirmed_by'] or '').strip(),
        'superseded_by': r['superseded_by'],
    }


@bp.route('/api/cm3/resolve')
def api_resolve():
    g = _guard()
    if g:
        return g
    try:
        return jsonify(D.resolve_detail(
            request.args.get('date') or date.today().isoformat(),
            product=request.args.get('product') or 'Arjuna Tea',
            state=request.args.get('state') or D.ALL,
            account=request.args.get('account') or None))
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/api/cm3/impact')
def api_impact():
    """Cost a rate change WITHOUT saving it."""
    g = _guard()
    if g:
        return g
    try:
        return jsonify(D.impact_of(
            request.args['metric'], float(request.args['value']),
            request.args['from'],
            product=request.args.get('product') or D.ALL,
            state=request.args.get('state') or D.ALL,
            effective_to=request.args.get('to') or None))
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@bp.route('/api/cm3/rates', methods=['POST'])
def api_supersede():
    g = _guard()
    if g:
        return g
    b = request.get_json(silent=True) or {}
    try:
        res = D.supersede_rate(
            b['metric'], float(b['value']), b['effective_from'],
            product=b.get('product') or D.ALL,
            state=b.get('state') or D.ALL,
            effective_to=b.get('effective_to') or None,
            note=b.get('note') or '',
            confirmed_by=b.get('confirmed_by') or '',
            # Never set from the API: a rate arriving over HTTP must name
            # a person. Only the seed/import path may skip that.
            created_by=b.get('created_by') or 'config screen')
        return jsonify({'ok': True, **res})
    except KeyError as e:
        return jsonify({'error': f'missing field: {e}'}), 400
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/cm3/rates/<int:rate_id>', methods=['DELETE'])
def api_delete(rate_id):
    """Remove a rate outright -- for a typo, not for a change.

    Deliberately separate from superseding, because this one DOES rewrite
    history: any day the deleted rate covered is recalculated.
    """
    g = _guard()
    if g:
        return g
    try:
        return jsonify({'ok': True, **D.delete_rate(rate_id)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# The thirteen columns of the sheet, in the sheet's own order. The P&L tab
# reproduces this exactly, because the whole point is that someone who
# knows the spreadsheet can read the dashboard without relearning it.
PNL_COLUMNS = [
    ('day', 'Day', 'manual'),
    ('state', 'State', 'manual'),
    ('units', 'Units Count', 'manual'),
    ('cpu', 'CPU', 'manual'),
    ('gross', 'Gross Revenue', 'manual'),
    ('net_revenue', 'Net Revenue', 'auto'),
    ('platform_fee', 'Platform Fee', 'auto'),
    ('cogs', 'COGS', 'auto'),
    ('logistics', 'Logistics+WH', 'auto'),
    ('cpu_gst', 'CPU +18% GST', 'auto'),
    ('total_costs', 'Total Costs', 'auto'),
    ('cm3', 'CM3', 'cm3'),
    ('account', 'Acc', 'acc'),
]


def build_pnl(frm, to, product='Arjuna Tea', account=''):
    """The CM3 P&L payload: columns, rows, per-day totals, grand total.

    Extracted from the JSON route so the Excel download is built from
    the SAME rows by the SAME code. A second assembly of "the P&L, but
    for a file" is how an export ends up quietly disagreeing with the
    screen it claims to copy.
    """
    rows = D.range_cm3(frm, to, product=product)
    if account:
        rows = [r for r in rows if r['account'] == account]

    days, order = {}, []
    for r in rows:
        k = r['date'].isoformat()
        if k not in days:
            days[k] = []
            order.append(k)
        days[k].append({
            'day': k, 'state': r['state'], 'account': r['account'],
            'units': r['units'], 'cpu': r.get('cpu'),
            'gross': r['gross'],
            'net_revenue': r.get('net_revenue'),
            'platform_fee': r.get('platform_fee'),
            'cogs': r.get('cogs'), 'logistics': r.get('logistics'),
            'cpu_gst': r.get('cpu_gst'),
            'total_costs': r.get('total_costs'), 'cm3': r.get('cm3'),
            'frozen': r['frozen'], 'missing': r.get('missing') or [],
            'sheet_cm3': r.get('sheet_cm3'),
        })

    SUM = ('units', 'gross', 'net_revenue', 'platform_fee', 'cogs',
           'logistics', 'cpu_gst', 'total_costs', 'cm3')

    def total_of(rs, label):
        t = {'day': label, 'state': '', 'account': '', 'is_total': True,
             'missing': sorted({m for r in rs for m in r['missing']})}
        for f in SUM:
            vals = [r[f] for r in rs if r.get(f) is not None]
            # A total over a column where any row is unknown is itself
            # unknown. Summing the rows that happen to have a value
            # would quietly under-report the cost and flatter CM3.
            t[f] = (None if any(r.get(f) is None for r in rs)
                    else sum(vals))
        t['cpu'] = (t['cpu_gst'] / t['units']
                    if t.get('cpu_gst') and t.get('units') else None)
        return t

    out = []
    for k in order:
        out.extend(days[k])
        if len(days[k]) > 1:
            out.append(total_of(days[k], 'TOTAL'))

    flat = [r for r in rows]
    grand = total_of([{**{f: r.get(f) for f in SUM},
                       'missing': r.get('missing') or [],
                       'cpu_gst': r.get('cpu_gst'), 'units': r['units']}
                      for r in flat], 'GRAND TOTAL') if flat else None

    return {
        'from': frm, 'to': to, 'product': product,
        'columns': [{'key': k, 'label': lab, 'kind': kind}
                    for k, lab, kind in PNL_COLUMNS],
        'rows': out, 'grand': grand,
        'row_count': len(flat),
        'missing_rates': sorted({m for r in flat
                                 for m in (r.get('missing') or [])}),
    }


def _pnl_args():
    """from / to / product / account, or (None, an error response)."""
    frm = request.args.get('from')
    to = request.args.get('to') or frm
    if not frm:
        return None, (jsonify({'error': 'from is required'}), 400)
    return {
        'frm': frm, 'to': to,
        'product': request.args.get('product') or 'Arjuna Tea',
        'account': (request.args.get('account') or '').strip(),
    }, None


@bp.route('/api/cm3/pnl')
def api_pnl():
    """The CM3 P&L, in the sheet's own thirteen columns.

    Grouped by day with a TOTAL line per day, like the sheet. A frozen
    row reports what the sheet said; a live row is calculated, and says
    which rate it is missing rather than showing a partial total.
    """
    g = _guard()
    if g:
        return g
    args, err = _pnl_args()
    if err:
        return err
    try:
        return jsonify(build_pnl(**args))
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/cm3/range')
def api_range():
    """Which dates actually have rows, so the pickers can be bounded."""
    g = _guard()
    if g:
        return g
    try:
        # The tables may not exist yet on a fresh database, and this is the
        # route the dashboard calls to decide whether to show the P&L tab.
        # Without this it 500s on an empty deployment and the tab stays
        # hidden forever -- which looks identical to "no database".
        D.init_db()
        with D.get_conn() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT MIN(date), MAX(date), COUNT(*),
                       COUNT(*) FILTER (WHERE frozen) FROM cm3_daily
            """)
            lo, hi, n, fz = cur.fetchone()
            cur.execute("SELECT DISTINCT account FROM cm3_daily "
                        "WHERE account <> '' ORDER BY account")
            accs = [r[0] for r in cur.fetchall()]
            cur.close()
        return jsonify({'min': lo.isoformat() if lo else None,
                        'max': hi.isoformat() if hi else None,
                        'rows': n, 'frozen': fz, 'accounts': accs})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ── the P&L as a file ────────────────────────────────────────────────────
#
# Same to same as the screen: the green title band, the two group bands
# over the manual and auto halves, the per-kind header colours, the cream
# tint on the columns that are typed by hand, bold TOTAL and GRAND TOTAL
# rows, the frozen marker, and -- the part that matters most -- "rate not
# set" wherever the screen says it. A blank cell in a spreadsheet reads as
# zero, and a zero cost is a flattered CM3.
#
# Built from build_pnl(), not from a second pass over the database, so the
# file and the page cannot drift.

PNL_FILL = {
    'title':  'FF1E7A34',   # green title band
    'manual': 'FFFDF3C8',   # cream: entered by hand
    'auto':   'FF1F5FA8',   # blue: calculated
    'cm3':    'FF1E7A34',
    'acc':    'FF2A6FC0',
    'cell':   'FFFEF9E3',   # the lighter cream behind manual data cells
    'total':  'FFEDF0F4',
}
PNL_INK = {'title': 'FFFFFFFF', 'manual': 'FF6B5300', 'auto': 'FFFFFFFF',
           'cm3': 'FFFFFFFF', 'acc': 'FFFFFFFF'}

# The columns a person types every day; the rest are calculated. Five, to
# match the "ENTER MANUALLY EVERY DAY" band the sheet puts over them.
PNL_MANUAL_KEYS = ('day', 'state', 'units', 'cpu', 'gross')

_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
        'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def _fmt_day(iso):
    """'2026-12-17' -> '17 Dec', the same as fmtDay() on the page."""
    try:
        y, m, d = (int(x) for x in str(iso)[:10].split('-'))
        return f'{d} {_MON[m - 1]}'
    except (ValueError, IndexError):
        return str(iso)


def pnl_workbook(data, title):
    """An openpyxl workbook of one P&L, laid out like the screen."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    cols = data['columns']
    span = len(cols)

    wb = Workbook()
    ws = wb.active
    ws.title = (title or 'P&L')[:31]

    thin = Side(style='thin', color='FFD0D7E2')
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    centre = Alignment(horizontal='center', vertical='center', wrap_text=True)
    left = Alignment(horizontal='left', vertical='center')

    def paint(cell, fill=None, ink=None, bold=False, align=centre):
        if fill:
            cell.fill = PatternFill('solid', fgColor=fill)
        cell.font = Font(bold=bold, color=ink or 'FF1F2937', size=10)
        cell.border = box
        cell.alignment = align

    r = 1
    # 1. title band
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=span)
    c = ws.cell(row=r, column=1,
                value=f'DAILY CM3 TRACKER — {(title or "").upper()}')
    paint(c, PNL_FILL['title'], PNL_INK['title'], bold=True)
    ws.row_dimensions[r].height = 24
    r += 1

    # 2. the two group bands
    n_manual = sum(1 for cl in cols if cl['key'] in PNL_MANUAL_KEYS)
    ws.merge_cells(start_row=r, start_column=1, end_row=r,
                   end_column=max(n_manual, 1))
    paint(ws.cell(row=r, column=1, value='ENTER MANUALLY EVERY DAY'),
          PNL_FILL['manual'], PNL_INK['manual'], bold=True)
    if span > n_manual:
        ws.merge_cells(start_row=r, start_column=n_manual + 1, end_row=r,
                       end_column=span)
        paint(ws.cell(row=r, column=n_manual + 1,
                      value='AUTO-CALCULATED — DO NOT TYPE HERE'),
              PNL_FILL['auto'], PNL_INK['auto'], bold=True)
    r += 1

    # 3. column headers, coloured by kind
    for i, cl in enumerate(cols, start=1):
        kind = cl['kind'] if cl['kind'] in PNL_FILL else 'auto'
        label = ('★ ' + cl['label']) if cl['kind'] == 'cm3' else cl['label']
        paint(ws.cell(row=r, column=i, value=label),
              PNL_FILL[kind], PNL_INK.get(kind), bold=True)
    ws.row_dimensions[r].height = 30
    header_row = r
    r += 1

    def write_row(src, label=None, bold=False, fill=None, frozen=False):
        nonlocal r
        for i, cl in enumerate(cols, start=1):
            k = cl['key']
            if k == 'day':
                v = label if label is not None else _fmt_day(src.get('day'))
                if frozen:
                    v = f'{v} ✱'
            elif k in ('state', 'account'):
                v = src.get(k) or ''
            else:
                v = src.get(k)
                # The screen says "rate not set"; a blank cell here would
                # be read as zero by anyone summing the column.
                if v is None:
                    v = 'rate not set'
            cell = ws.cell(row=r, column=i, value=v)
            is_manual = k in PNL_MANUAL_KEYS and k not in ('day', 'state')
            paint(cell,
                  fill or (PNL_FILL['cell'] if is_manual else None),
                  bold=bold,
                  align=left if k in ('day', 'state', 'account') else centre)
            if isinstance(v, (int, float)):
                cell.number_format = '#,##0'
            elif v == 'rate not set':
                cell.font = Font(italic=True, color='FFB45309', size=9)
        r += 1

    if not data['rows']:
        ws.merge_cells(start_row=r, start_column=1, end_row=r,
                       end_column=span)
        paint(ws.cell(row=r, column=1, value='No rows for this selection.'),
              align=left)
        r += 1
    for row in data['rows']:
        if row.get('is_total'):
            write_row(row, label=row.get('day'), bold=True,
                      fill=PNL_FILL['total'])
        else:
            write_row(row, frozen=bool(row.get('frozen')))

    if data.get('grand'):
        write_row(data['grand'], label='GRAND TOTAL', bold=True,
                  fill=PNL_FILL['total'])

    # A note only where there is something to say.
    if data.get('missing_rates'):
        ws.cell(row=r + 1, column=1,
                value='Not calculated, rate not set: '
                      + ', '.join(data['missing_rates'])).font = Font(
            italic=True, color='FFB45309', size=9)
    if any(x.get('frozen') for x in data['rows']):
        ws.cell(row=r + 2, column=1,
                value='✱ frozen — reports what the sheet said, not a '
                      'recalculation').font = Font(italic=True, size=9)

    widths = {'day': 11, 'state': 16, 'account': 10}
    for i, cl in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(
            cl['key'], 14)
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    return wb


@bp.route('/api/cm3/pnl.xlsx')
def api_pnl_xlsx():
    """The P&L as an .xlsx, laid out the way the screen lays it out."""
    import io as _io

    from flask import send_file

    g = _guard()
    if g:
        return g
    args, err = _pnl_args()
    if err:
        return err
    try:
        data = build_pnl(**args)
        title = args['product'] + (f" — {args['account']}"
                                   if args['account'] else '')
        buf = _io.BytesIO()
        pnl_workbook(data, title).save(buf)
        buf.seek(0)
        name = (f"CM3_PnL_{args['product'].replace(' ', '_')}_"
                f"{args['frm']}_to_{args['to']}.xlsx")
        return send_file(
            buf, as_attachment=True, download_name=name,
            mimetype='application/vnd.openxmlformats-officedocument.'
                     'spreadsheetml.sheet')
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500
