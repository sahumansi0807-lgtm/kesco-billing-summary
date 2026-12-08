# Kesco Billing Summary - Google Colab script
# Colab mein naya notebook kholo, ye poora code ek cell mein paste karke Run karo.

import os, re, glob, datetime
import pandas as pd

FOLDER_NAME = "01_Daily_Input"   # Drive ka folder
WRITE_BASE = True                # True: updated BASE file bhi folder mein save hogi
WRITE_SHEET = True               # True: dashboard ke liye dashboard_data.csv folder mein save hogi
MI_DATE_OVERRIDE = None          # date haath se rakhni ho to likho, jaise "31-10-2026". None = apne aap
# "As on Date" wale column ki date = pichhle mahine ki aakhri tarikh (apne aap nikalti hai)
MI_DATE = MI_DATE_OVERRIDE or (datetime.date.today().replace(day=1) - datetime.timedelta(days=1)).strftime('%d-%m-%Y')

KEYN = ['scannewmeterserialno', 'newmeterserialno', 'meterserialno', 'meterid',
        'newmeterbadgenumber', 'badgenumber', 'badgenbr', 'badgeno', 'mtrno']
GROUPS = ['WC_TOD', 'LTCT_TOD', 'HTCT_TOD', 'LTCT_NON_TOD', 'HTCT_NON_TOD', 'WC_NON_TOD', 'P3', 'P1']


def norm(s):
    return re.sub(r'[^a-z0-9]', '', str(s).lower())


def stem(path):
    return re.sub(r'[\s\-]+', '_', os.path.splitext(os.path.basename(path))[0].strip().lower())


def list_files(folder, prefix, exact=False):
    out = []
    for p in sorted(glob.glob(os.path.join(folder, '*'))):
        if os.path.splitext(p)[1].lower() not in ('.csv', '.xlsx', '.xls'):
            continue
        s = stem(p)
        if (s == prefix) if exact else s.startswith(prefix):
            out.append(p)
    return out


ENGINE = None
try:
    import python_calamine  # noqa
except ImportError:
    import subprocess, sys
    subprocess.run([sys.executable, '-m', 'pip', '-q', 'install', 'python-calamine'])
try:
    import python_calamine  # noqa
    ENGINE = 'calamine'   # badi .xlsx tez padhne ke liye
except Exception:
    pass


def read_table(path, wanted):
    """Sirf zaroori columns padhta hai (badi file ke liye zaroori)."""
    use = lambda c: norm(c) in wanted
    if path.lower().endswith('.csv'):
        return pd.read_csv(path, dtype=str, usecols=use, low_memory=False, encoding_errors='replace')
    return pd.read_excel(path, dtype=str, usecols=use, engine=ENGINE)


def pick(df, names):
    m = {norm(c): c for c in df.columns}
    for n in names:
        if n in m:
            return m[n]
    return None


def clean(s):
    return s.astype(str).str.strip().str.upper()


def load_keys(paths):
    keys = set()
    for p in paths:
        df = None
        try:
            df = read_table(p, set(KEYN))
        except Exception:
            pass
        col = pick(df, KEYN) if df is not None and df.shape[1] else None
        if col:
            keys |= set(clean(df[col].dropna()))
        else:   # meter column nahi mila: file ke har cell ko scan karta hai
            print('   ! meter number ka column nahi mila, har cell scan kar raha hoon:', os.path.basename(p))
            if p.lower().endswith('.csv'):   # comma wali single-column file
                text = open(p, encoding='utf-8', errors='replace').read()
                keys |= {t.strip().strip('"\'').upper() for t in re.split(r'[,;\t|\r\n]+', text) if t.strip()}
            else:
                raw = pd.read_excel(p, header=None, dtype=str, engine=ENGINE)
                keys |= {str(t).strip().upper() for t in raw.stack() if str(t).strip()}
        print('  ', os.path.basename(p), '->', len(keys), 'keys (total)')
    return keys


def load_billable(paths):
    """BILLABLE file: meter list + Remark column. Remark mein 'Meter PD' ho to meter billable nahi."""
    keys, pdk = set(), set()
    for p in paths:
        df = None
        try:
            df = read_table(p, set(KEYN) | {'remark', 'remarks'})
        except Exception:
            pass
        col = pick(df, KEYN) if df is not None and df.shape[1] else None
        if not col:
            print('   ! BILLABLE mein meter column nahi mila, har cell scan kar raha hoon (Remark nahi padh payenge)')
            keys |= load_keys([p])
            continue
        k = clean(df[col].dropna())
        keys |= set(k)
        rc = pick(df, ['remark', 'remarks'])
        if rc:
            rem = df.loc[k.index, rc].fillna('').astype(str).map(norm)
            pdk |= set(k[rem.str.contains('meterpd')])
        else:
            print('   ! BILLABLE mein Remark column nahi mila')
        print('  ', os.path.basename(p), len(keys), 'meters,', len(pdk), 'Meter PD')
    return keys, pdk


def load_l12(paths):
    parts = []
    for p in paths:
        df = read_table(p, set(KEYN) | {'l1approvalstatus', 'l2approvalstatus'})
        k, a, b = pick(df, KEYN), pick(df, ['l1approvalstatus']), pick(df, ['l2approvalstatus'])
        if not (k and a and b):
            raise ValueError(f'{os.path.basename(p)} mein meter no / L1 / L2 approval status column nahi mila: {list(df.columns)}')
        parts.append(pd.DataFrame({'key': clean(df[k]), 'l1': df[a].str.strip(), 'l2': df[b].str.strip()}))
        print('  ', os.path.basename(p), len(df), 'rows')
    if not parts:
        return pd.DataFrame(columns=['l1', 'l2']).rename_axis('key')
    return pd.concat(parts).drop_duplicates('key', keep='last').set_index('key')


def load_bill(paths):
    if not paths:
        return None
    ser = []
    for p in paths:
        df = read_table(p, {'badgenbr', 'badgenumber', 'badgeno', 'billdate', 'billdt'})
        k, d = pick(df, ['badgenbr', 'badgenumber', 'badgeno']), pick(df, ['billdate', 'billdt'])
        if not (k and d):
            raise ValueError(f'{os.path.basename(p)} mein Badge Number / Bill Date column nahi mila: {list(df.columns)}')
        v = df[d].fillna('').astype(str).str.strip()
        ok = (v != '') & ~v.str.startswith('#') & (v.str.lower() != 'na')
        t = pd.DataFrame({'key': clean(df[k]), 'v': v.where(ok, 'Exception'), 'ok': ok}).sort_values('ok')
        ser.append(t.drop_duplicates('key', keep='last').set_index('key')['v'])
    s = pd.concat(ser)
    s = s.iloc[s.eq('Exception').to_numpy().argsort(kind='stable')]
    return s[~s.index.duplicated()]


def process(df, kind, L, bill):
    """Ek base sheet par lookup lagata hai, df ko update karta hai, flags return karta hai."""
    if kind == 'tod':
        key = pick(df, KEYN)
        cfg = pick(df, ['configurationtype'])
        out = ['l1approval', 'l2approval', 'l3approvalpayload', 'mcostatus', 'initialsync', 'readsendtorms', 'billingstatus']
        grp = df[cfg].astype(str).str.strip().str.upper()
        typ = grp.str.split('_').str[0].str.lower()
        valid = grp.isin(GROUPS)
    else:
        key = pick(df, ['newmeterserialno', 'scannewmeterserialno', 'meterserialno'])
        ph = pick(df, ['newmeterphasetype'])
        out = ['l1approvalstatus', 'l2approvalstatus', 'l3approvalstatus', 'mco', 'initialsync', 'readstatus', 'billstatus']
        p = df[ph].astype(str).str.strip().str[:1]
        grp = p.map({'3': 'P3', '1': 'P1'})
        typ = pd.Series('wc', index=df.index)
        valid = grp.notna()
    ocols = [pick(df, [o]) for o in out]
    k = clean(df[key])
    l1 = pd.Series(None, index=df.index, dtype=object)
    l2 = pd.Series(None, index=df.index, dtype=object)
    for t in ('wc', 'ltct', 'htct'):
        m = typ == t
        l1[m] = k[m].map(L['l12'][t]['l1'])
        l2[m] = k[m].map(L['l12'][t]['l2'])
    l1 = l1.fillna('Pending').replace('', 'Pending')
    l2 = l2.fillna('Pending').replace('', 'Pending')
    d3, dm, ds, dr = k.isin(L['l3']), k.isin(L['mco'] | L['sync']), k.isin(L['sync']), k.isin(L['read'])
    # billable: BILLABLE file + jo meter Read_send mein hain; file na ho to Sync Done + Read_send wale meter
    bl = k.isin(L['billable']) if L['billable'] is not None else (ds | dr)
    if bill is not None:
        b = k.map(bill).fillna('Pending')
        billed, exc = ~b.isin(['Pending', 'Exception']) & bl, (b == 'Exception') & bl
    else:
        b = None
        billed = (df[ocols[6]].fillna('').astype(str).str.strip() != '') & bl
        exc = pd.Series(False, index=df.index)
    vals = [l1, l2, d3.map({True: 'Approved', False: 'Pending'}), dm.map({True: 'Done', False: 'Pending'}),
            ds.map({True: 'Received', False: 'Pending'}), dr.map({True: 'Send', False: 'Pending'})]
    if b is not None:
        vals.append(b)
    for c, v in zip(ocols, vals):
        if c:
            df.loc[valid, c] = v[valid]
    cc = pick(df, ['accountid'] if kind == 'tod' else ['consumernumber', 'consumerno'])
    f = pd.DataFrame({'g': grp, 'key': k, 'cons': df[cc].astype(str).str.strip() if cc else '', 'l1s': l1, 'l2s': l2, 'mi': 1, 'l1': l1.str.lower() == 'approved', 'l2': l2.str.lower() == 'approved',
                      'l3': d3, 'mco': dm, 'sync': ds, 'sent': dr & bl, 'bl': bl, 'billed': billed, 'exc': exc})
    return f[valid]


def summary_rows(f):
    s = f.groupby('g').sum(numeric_only=True).reindex(GROUPS).fillna(0).astype(int)
    cols = ['mi', 'l1', 'l2', 'l3', 'mco', 'sync', 'sent', 'billed', 'exc']

    def line(label, r):
        mi, l1, l2, l3, mco, sy = r['mi'], r['l1'], r['l2'], r['l3'], r['mco'], r['sync']
        return [label, mi, l1, mi - l1, l2, l1 - l2, l3, l2 - l3, mco, l3 - mco, sy, mco - sy, r['sent'], r['billed']]

    tot = lambda *g: s.loc[list(g)].sum()
    t1, t2, t3, t4 = tot('WC_TOD', 'LTCT_TOD', 'HTCT_TOD'), tot('LTCT_NON_TOD', 'HTCT_NON_TOD'), s.loc['WC_NON_TOD'], tot('P3', 'P1')
    g = t1 + t2 + t3 + t4
    rows = [['TOD'], line('WC - TOD', s.loc['WC_TOD']), line('LTCT - TOD', s.loc['LTCT_TOD']), line('HTCT - TOD', s.loc['HTCT_TOD']), line('Grand Total', t1),
            ['NON - TOD'], line('LTCT - Non TOD', s.loc['LTCT_NON_TOD']), line('HTCT - Non TOD', s.loc['HTCT_NON_TOD']), line('Grand Total', t2),
            line('WC - Non TOD', t3), line('Grand Total', t3),
            ['Below 10 KW'], line('WC 3-PH', s.loc['P3']), line('WC 1-PH', s.loc['P1']), line('Grand Total', t4), line('Grand Billed Total', g)]
    extra = {'Total billable consumers': int(g['bl']), 'Read pending': int(g['bl'] - g['sent']), 'Bill exceptions': int(g['exc'])}
    return rows, extra


HEAD = ['Category', 'Total MI', 'L1 Done', 'L1 Pending', 'L2 Done', 'L2 Pending', 'L3 Done', 'L3 Pending',
        'MCO Done', 'MCO Pending', 'Sync Done', 'Sync Pending', 'Billing Sent', 'Billed']


SUM_HEAD = ['Total MI As on Date', 'As on Date', 'L1 DONE', 'L1 PENDING', 'L2 Done', 'L2 PENDING', 'L3 DONE', 'L3 PENDING',
            'MCO Done', 'MCO Pending', 'Initial Sync Done', 'Initial Sync Pending', 'Billing Sent',
            'Billed As per Yesterday', 'Billed']


def build_summary_sheet(ws, rows, extra, as_on):
    """Purani Summary jaisa formatted sheet banata hai (rang, border, merged title)."""
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    thin = Side(style='thin', color='000000')
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill = lambda c: PatternFill('solid', start_color=c, end_color=c)
    ctr = Alignment(horizontal='center', vertical='center', wrap_text=True)
    NC = 15

    def put(r, c, v, bold=False, color='000000', bg=None, size=11):
        cell = ws.cell(row=r, column=c, value=v)
        cell.font = Font(bold=bold, color=color, size=size)
        cell.alignment = Alignment(horizontal='left' if c == 1 else 'center', vertical='center')
        cell.border = box
        if bg:
            cell.fill = fill(bg)
        return cell

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=NC)
    t = ws.cell(row=1, column=1, value=f'Kesco Billing Summary As on {as_on}')
    t.font = Font(bold=True, size=18)
    t.alignment = ctr
    ws.row_dimensions[1].height = 34
    for c, h in enumerate(SUM_HEAD, 1):
        v = f'As on Date\n{MI_DATE}' if c == 2 else h
        cell = put(2, c, v, bold=True, bg='F2F2F2')
        cell.alignment = ctr
    ws.row_dimensions[2].height = 48
    r = 3
    for row in rows:
        if len(row) == 1:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=NC)
            put(r, 1, row[0], bold=True, bg='9BC487').alignment = ctr
            for c in range(2, NC + 1):
                ws.cell(row=r, column=c).border = box
        else:
            label = row[0]
            vals = row[:13] + [''] + [row[13]]
            total = label.startswith('Grand')
            gb = label == 'Grand Billed Total'
            for c, v in enumerate(vals, 1):
                if c == 14 and total:
                    v = 0
                if gb:
                    put(r, c, v, bold=True, color='C00000', bg='FFFF00', size=12)
                elif total:
                    put(r, c, v, bold=True, bg='D9D9D9', size=12)
                elif c == 2:
                    put(r, c, v, color='C00000', bg='FFFF00')
                else:
                    put(r, c, v)
            ws.row_dimensions[r].height = 22 if total else 20
        r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=10)
    put(r, 1, 'Total Billeble consumer', bold=True, color='C00000', bg='FFFF00', size=12).alignment = ctr
    for c in range(2, 11):
        ws.cell(row=r, column=c).border = box
        ws.cell(row=r, column=c).fill = fill('FFFF00')
    put(r, 11, extra['Total billable consumers'], bold=True, bg='FFFF00', size=12)
    ws.merge_cells(start_row=r, start_column=13, end_row=r, end_column=14)
    put(r, 13, 'Read Pending', bold=True, bg='8DB4E2').alignment = ctr
    ws.cell(row=r, column=14).border = box
    put(r, 15, extra['Read pending'], bold=True, bg='8DB4E2', size=12)
    ws.column_dimensions['A'].width = 22
    for col in 'BCDEFGHIJKLMNO':
        ws.column_dimensions[col].width = 12
    ws.freeze_panes = 'B3'
    from openpyxl.worksheet.properties import PageSetupProperties
    ws.page_setup.orientation = 'landscape'
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


LABEL = {'WC_TOD': 'WC - TOD', 'LTCT_TOD': 'LTCT - TOD', 'HTCT_TOD': 'HTCT - TOD', 'LTCT_NON_TOD': 'LTCT - Non TOD',
         'HTCT_NON_TOD': 'HTCT - Non TOD', 'WC_NON_TOD': 'WC - Non TOD', 'P3': 'WC 3-PH', 'P1': 'WC 1-PH'}


def write_lists(F, folder):
    """Har pending ki list ek chhoti CSV mein (dashboard par click karne par khulti hai)."""
    F = F.copy()
    F['Category'] = F['g'].map(LABEL)
    specs = {
        'l1': (~F['l1'], F['l1s']),
        'l2': (F['l1'] & ~F['l2'], F['l2s']),
        'l3': (F['l2'] & ~F['l3'], 'Not in L3 list'),
        'mco': (F['l3'] & ~F['mco'], 'Not in MCO list'),
        'sync': (F['mco'] & ~F['sync'], 'Sync not received'),
        'read': (F['bl'] & ~F['sent'], 'Read not sent'),
        'billed': (F['bl'] & F['sent'] & ~F['billed'], 'Bill not generated'),
        'exc': (F['exc'], 'Bill date missing'),
    }
    for name, (m, st) in specs.items():
        d = F.loc[m, ['Category', 'cons', 'key']].rename(columns={'cons': 'Consumer No', 'key': 'Meter No'})
        d['Status'] = st[m] if hasattr(st, 'loc') else st
        d.to_csv(os.path.join(folder, f'pending_{name}.csv'), index=False)
        print(f'   pending_{name}.csv: {len(d)} meters')


def run(folder, write_base=True, write_sheet=True, strict=False):
    base_p = [p for p in list_files(folder, 'base') if p.lower().endswith(('.xlsx', '.xls')) and 'updated' not in stem(p)]
    if not base_p:
        raise FileNotFoundError('BASE file nahi mili')
    if strict:   # automatic run: files adhoori hon to summary na banao (purana sahi data dashboard par rahe)
        need = {'BASE': base_p, 'WC_*': list_files(folder, 'wc_'), 'LTCT_*': list_files(folder, 'ltct_'),
                'HTCT_*': list_files(folder, 'htct_'), 'L3': list_files(folder, 'l3', exact=True),
                'MCO_SYNC*': list_files(folder, 'mco_sync'), 'Read_send*': list_files(folder, 'read_send')}
        missing = [k for k, v in need.items() if not v]
        if missing:
            raise FileNotFoundError('Required files are missing, the summary was not updated: ' + ', '.join(missing))
    print('L1/L2 files...')
    L = {'l12': {t: load_l12(list_files(folder, f'{t}_')) for t in ('wc', 'ltct', 'htct')}}
    print('L3...');   L['l3'] = load_keys(list_files(folder, 'l3', exact=True))
    print('MCO...');  L['mco'] = load_keys(list_files(folder, 'mco', exact=True))
    print('Sync...'); L['sync'] = load_keys(list_files(folder, 'mco_sync'))
    print('Read...'); L['read'] = load_keys(list_files(folder, 'read_send'))
    bill = load_bill(list_files(folder, 'cm_0225'))
    if bill is not None:   # Read_send mein na ho par CM_0225 mein data ho, to wo bhi Read sent maana jata hai
        extra_sent = set(bill.index) - L['read']
        L['read'] = L['read'] | set(bill.index)
        print('   CM_0225 se', len(extra_sent), 'extra meter Read sent maane gaye')
    bf = list_files(folder, 'billable')
    if bf:
        print('Billable...')
        bkeys, bpd = load_billable(bf)
        # billable = BILLABLE file + Read_send + Sync aa chuke meter (set union: duplicate nahi), Meter PD nahi
        L['billable'] = (bkeys | L['read'] | L['sync']) - bpd
    else:
        L['billable'] = None
        print('BILLABLE file nahi mili: billable = Sync Done aur Read_send wale meter.')
    if bill is None:
        print('CM_0225 nahi mili: Billed ginti BASE ke purane bill column se hogi.')
    print('BASE padh raha hoon (thoda time lagega)...')
    sheets = pd.read_excel(base_p[0], sheet_name=None, dtype=str, engine=ENGINE)
    flags = []
    for name, df in sheets.items():
        n = name.lower()
        kind = 'tod' if 'tod' in n else ('low' if 'below' in n else None)
        if kind:
            print(' ', name, len(df), 'rows')
            flags.append(process(df, kind, L, bill))
    F = pd.concat(flags)
    rows, extra = summary_rows(F)
    today = datetime.date.today().strftime('%d-%m-%Y')
    out = pd.DataFrame([r + [''] * (14 - len(r)) for r in rows], columns=HEAD)
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = 'Summary'
    build_summary_sheet(wb.active, rows, extra, today)
    wb.save(os.path.join(folder, 'Summary_output.xlsx'))
    print(out.to_string(index=False)); print(extra)
    if write_sheet:   # dashboard ke liye data file (Google Sheet ki zaroorat nahi)
        vals = [['As on', today], [k_ for kv in extra.items() for k_ in kv], HEAD] + rows
        with open(os.path.join(folder, 'dashboard_data.csv'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(','.join(str(x) for x in r) for r in vals))
        print('dashboard_data.csv save ho gayi: dashboard ab ye file Drive se padhega.')
        write_lists(F, folder)
    if write_base:
        print('Updated BASE save ho rahi hai...')
        with pd.ExcelWriter(os.path.join(folder, 'Base_updated.xlsx'), engine='openpyxl') as w:
            build_summary_sheet(w.book.create_sheet('Summary', 0), rows, extra, today)
            for name, df in sheets.items():
                df.to_excel(w, sheet_name=name[:31], index=False)
    return out, extra


if __name__ == '__main__':
    try:
        from google.colab import drive
    except ImportError:
        drive = None
        print('Ye script Google Colab mein chalani hai.')
    if drive:
        print('Drive connect ho raha hai... popup aaye to Allow karo.')
        drive.mount('/content/drive')
        root = '/content/drive/MyDrive'
        folder = os.path.join(root, FOLDER_NAME)
        if not os.path.isdir(folder):
            print(f'{FOLDER_NAME} folder dhoondh raha hoon (sirf 3 level tak)...')
            folder = None
            for r, dirs, _ in os.walk(root):
                if r[len(root):].count(os.sep) >= 3:
                    dirs[:] = []
                if FOLDER_NAME in dirs:
                    folder = os.path.join(r, FOLDER_NAME)
                    break
        if not folder:
            raise FileNotFoundError(f'"{FOLDER_NAME}" folder My Drive mein nahi mila. Folder ko My Drive mein copy ya shortcut bana do.')
        print('Folder mil gaya:', folder)
        print('Files:', [os.path.basename(p) for p in sorted(glob.glob(os.path.join(folder, '*')))])
        run(folder, WRITE_BASE, WRITE_SHEET)
