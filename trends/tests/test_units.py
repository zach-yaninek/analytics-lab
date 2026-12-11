#!/usr/bin/env python3
"""Unit tests with hand-computed values (no IPA data). Run alone or through run_tests.py; pytest also works.

  python3 -I trends/tests/test_units.py
"""
import ast
import datetime as dt
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TRENDS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TRENDS))

import numpy as np  # noqa: E402
import openpyxl  # noqa: E402
import pandas as pd  # noqa: E402

from ipa_trends import cadence as CAD  # noqa: E402
from ipa_trends import cohorts as COH  # noqa: E402
from ipa_trends import compare as CMP  # noqa: E402
from ipa_trends import config as CFG  # noqa: E402
from ipa_trends import exposure as EXP  # noqa: E402
from ipa_trends import inputs as INP  # noqa: E402
from ipa_trends import privacy as PRIV  # noqa: E402
from ipa_trends import stats  # noqa: E402
from ipa_trends.definitions import fleet_exposure_copy as FX  # noqa: E402
from ipa_trends.definitions import htm_copy as H  # noqa: E402
from ipa_trends.errors import ConfigError, InputError  # noqa: E402

T = pd.Timestamp


def close(a, b, tol=1e-12):
    return abs(float(a) - float(b)) <= tol


# ------------------------------------------------------------------------------------------------ cadence
def test_frequency_forms():
    for v, n in (('quarterly', 3), ('monthly', 1), ('Monthly', 1), ('bimonthly', 2), ('semiannual', 6),
                 ('half-yearly', 6), ('annual', 12), ('yearly', 12), ('5 months', 5), ('3M', 3), ('3m', 3),
                 ('1 year', 12), ('2 years', 24), (4, 4), ('7', 7)):
        assert CAD.parse_frequency(v).months == n, v


def test_frequency_rejected():
    for v in ('weekly', '2 weeks', 'fortnightly', 'daily', 'Q', 'QS-OCT', 'M', 'MS', 'A', '2Q', 'W-SUN', '0',
              '25 months', 3.5, None, True, 'sometimes'):
        try:
            CAD.parse_frequency(v)
        except ConfigError as e:
            assert e.code == 'E20'
        else:
            raise AssertionError(f'{v!r} was accepted')


def test_nouns_follow_the_frequency():
    q, m, f = CAD.Cadence(3), CAD.Cadence(1), CAD.Cadence(5)
    assert q.previous(4) == 'the previous four quarters' and m.previous(12) == 'the previous 12 months'
    assert q.variation == 'quarter-to-quarter variation' and f.variation == 'period-to-period variation'
    assert q.canonical == '3M' and f.noun == '5-month period' and m.previous(1) == 'the previous month'


def test_grids_and_labels():
    d0, d1 = T('2025-08-01'), T('2026-09-01')
    cases = {(3, 1, None): (['2025 Q3', '2025 Q4', '2026 Q1', '2026 Q2', '2026 Q3'], [61, 92, 90, 91, 62]),
             (3, 1, '2025-08-01'): (['Aug-Oct 2025', 'Nov 2025-Jan 2026', 'Feb-Apr 2026', 'May-Jul 2026',
                                     'Aug-Oct 2026'], [92, 92, 89, 92, 31]),
             (3, 10, None): (['FY2025 Q4', 'FY2026 Q1', 'FY2026 Q2', 'FY2026 Q3', 'FY2026 Q4'],
                             [61, 92, 90, 91, 62]),
             (5, 1, None): (['Jun-Oct 2025', 'Nov 2025-Mar 2026', 'Apr-Aug 2026'], [92, 151, 153]),
             (6, 1, None): (['2025 H2', '2026 H1', '2026 H2'], [153, 181, 62]),
             (12, 1, None): (['2025', '2026'], [153, 243])}
    for (n, ysm, anchor), (labels, days) in cases.items():
        g = CAD.period_grid(CAD.Cadence(n), d0, d1, ysm, 'end', anchor)
        assert list(g.label) == labels, (n, ysm, anchor, list(g.label))
        assert list(g.covered_days) == days
        assert g.covered_days.sum() == (d1 - d0).days            # periods tile the data window
    g1 = CAD.period_grid(CAD.Cadence(1), d0, d1)
    assert len(g1) == 13 and g1.label.iloc[-1] == 'Aug 2026' and g1.label_long.iloc[0] == 'August 2025'
    assert CAD.period_label(T('2026-10-01'), T('2027-01-01'), 10, 'end') == 'FY2027 Q1'
    assert CAD.period_label(T('2026-10-01'), T('2027-01-01'), 10, 'start') == 'FY2026 Q1'
    assert CAD.period_label(T('2016-01-01'), T('2019-01-01')) == '2016-18'
    assert CAD.period_label(T('2026-06-01'), T('2026-09-01')) == 'Jun-Aug 2026'


def test_edges_are_stable_across_runs():
    """A 5-month grid does not move when the data window moves (edges counted from a fixed anchor)."""
    a = CAD.period_grid(CAD.Cadence(5), T('2025-08-01'), T('2026-09-01'))
    b = CAD.period_grid(CAD.Cadence(5), T('2024-01-01'), T('2027-01-01'))
    assert set(a.period_start) <= set(b.period_start)


def test_statuses():
    g = CAD.period_grid(CAD.Cadence(3), T('2025-08-01'), T('2026-09-01'))
    share = {'2026-04-01': 0.05}
    s = CAD.assign_statuses(g, T('2025-08-01'), T('2026-09-01'), T('2026-09-10'), 14, share, 0.02)
    assert list(s.status) == ['partial', 'final', 'final', 'provisional', 'in_progress'], list(s.status)
    s = CAD.assign_statuses(g, T('2025-08-01'), T('2026-09-01'), T('2026-07-10'), 14, {}, 0.02)
    assert s.status[3] == 'provisional'                   # Q2 ends 1 Jul: only 9 days before the export
    s = CAD.assign_statuses(g, T('2025-08-01'), T('2026-09-01'), T('2026-07-15'), 14, {}, 0.02)
    assert s.status[3] == 'final'
    assert CAD.latest_final(s) == 3


def test_baseline_positions():
    g = CAD.period_grid(CAD.Cadence(3), T('2025-01-01'), T('2026-10-01'))
    g = CAD.assign_statuses(g, T('2025-01-01'), T('2026-10-01'), T('2026-12-01'), 14, {}, 0.02)
    latest = CAD.latest_final(g)
    assert g.label[latest] == '2026 Q3'
    pos, intended, enough = CAD.baseline_positions(g, latest, 12, CAD.Cadence(3))
    assert [g.label[p] for p in pos] == ['2025 Q3', '2025 Q4', '2026 Q1', '2026 Q2'] and intended == 4 and enough
    mask = pd.Series([True] * len(g))
    mask[pos[:3]] = False
    pos2, _, enough2 = CAD.baseline_positions(g, latest, 12, CAD.Cadence(3), mask=mask)
    assert len(pos2) == 1 and not enough2                  # needs at least half of the intended periods


def _edges_445(start, stop):
    """4-4-5 week periods (28, 28, 35 days) from `start` until an edge reaches `stop`."""
    edges, k = [T(start)], 0
    while edges[-1] < T(stop):
        edges.append(edges[-1] + pd.Timedelta(days=(28, 28, 35)[k % 3]))
        k += 1
    return [f'{e:%Y-%m-%d}' for e in edges]


def test_custom_periods():
    """PERIOD_EDGES: the wording says 'period' whatever the length, months and the canonical form stay those of
    RERUN_FREQUENCY (run id, dashboard key), and the baseline counts the explicit periods inside BASELINE_MONTHS."""
    from ipa_trends import report as REP
    yearly = ['2024-01-01', '2025-01-01', '2026-01-01', '2027-01-01']
    P = CFG.resolve({'PERIOD_EDGES': yearly})
    cad = P.cadence
    assert isinstance(cad, CAD.CustomPeriods) and cad.months == 3 and cad.canonical == '3M'
    assert (cad.noun, cad.plural, cad.variation) == ('period', 'periods', 'period-to-period variation')
    assert cad.previous(1) == 'the previous period' and cad.previous(4) == 'the previous four periods'
    assert REP._kind(cad) == 'Report (custom periods)' and P.public()['RERUN_FREQUENCY'] == '3M'
    assert type(CFG.resolve().cadence) is CAD.Cadence
    d0, d1, export = T('2024-01-01'), T('2026-11-15'), T('2026-11-15')

    def baseline(edges, d0=d0):
        g = CAD.period_grid(None, d0, d1, explicit_edges=edges)
        g = CAD.assign_statuses(g, d0, d1, export, 14, {}, 0.02)
        latest = CAD.latest_final(g)
        pos, intended, enough = CAD.baseline_positions(g, latest, 12, CAD.CustomPeriods(3, tuple(edges)))
        return g.label[latest], [g.label[p] for p in pos], intended, enough
    # yearly: 2025 against 2024 (before, 12 // 3 = 4 periods were intended and nothing was ever tested)
    assert baseline(yearly) == ('2025', ['2024'], 1, True)
    half = ['2024-01-01', '2024-07-01', '2025-01-01', '2025-07-01', '2026-01-01', '2026-07-01', '2027-01-01']
    assert baseline(half) == ('2026 H1', ['2025 H1', '2025 H2'], 2, True)
    lab, pos, intended, enough = baseline(_edges_445('2024-01-01', '2026-11-15'))
    assert lab == '28 Sep-25 Oct 2026' and len(pos) == 12 and intended == 12 and enough
    # a 53-week year is longer than the 12-month window: its baseline is the one period before, as for long cadences
    year53 = ['2023-12-31', '2025-01-05', '2026-01-04', '2027-01-03']
    assert baseline(year53, d0=T('2023-12-31')) == ('5 Jan 2025-3 Jan 2026', ['31 Dec 2023-4 Jan 2025'], 1, True)
    # explicit periods the data do not reach still count as intended (a back-run to 2024 has none of its one)
    early = ['2023-01-01'] + yearly
    g = CAD.assign_statuses(CAD.period_grid(None, d0, d1, explicit_edges=early), d0, d1, export, 14, {}, 0.02)
    pos, intended, enough = CAD.baseline_positions(g, 0, 12, CAD.CustomPeriods(3, tuple(early)))
    assert g.label[0] == '2024' and pos == [] and intended == 1 and not enough
    assert CAD.baseline_positions(g, 0, 12, CAD.CustomPeriods(3, tuple(yearly)))[1:] == (1, False)   # none before


def test_next_runs_and_cron():
    runs, cron = CAD.next_runs(CAD.Cadence(3), T('2026-10-01'), 14, 2)
    assert runs[0]['label'] == '2026 Q4' and runs[0]['due'] == '2027-01-15' and cron == '0 7 15 1,4,7,10 *'
    _, cron_m = CAD.next_runs(CAD.Cadence(1), T('2026-10-01'), 14, 2)
    assert cron_m == '0 7 15 * *'
    _, cron5 = CAD.next_runs(CAD.Cadence(5), T('2026-10-01'), 14, 2)
    assert cron5 is None                                    # 5 does not divide 12: daily --only-if-new instead


def test_next_runs_after_the_export():
    """A run's next run is due after its own export date. Exported 15 Nov 2026 with Oct still provisional (10.4% of
    its tickets open), Oct's due date (15 Nov) has passed: it needs a newer export, and the next run is Nov's. A
    back-run (LATEST_PERIOD) is not part of the schedule: it names neither, and its manifest no next_run_after."""
    from ipa_trends import engine
    from ipa_trends import publish as PUB
    from ipa_trends.notebook import next_run_lines
    d0, d1, ex = T('2026-01-01'), T('2026-11-15'), T('2026-11-15')

    def summary(P, months):
        g = CAD.period_grid(CAD.Cadence(months), d0, d1)
        g = CAD.assign_statuses(g, d0, d1, ex, 14, {'2026-10-01': 0.104}, 0.02)
        return engine.make_summary(P, g, None, {}, {}, None, None, None, None, None, ex, 'EXTRACTED_AT', d0, d1)
    M = CFG.resolve({'RERUN_FREQUENCY': 'monthly'})
    s = summary(M, 1)
    assert s['next_runs'][0] == {'label': 'Nov 2026', 'period_start': '2026-11-01', 'period_end': '2026-12-01',
                                 'due': '2026-12-15'}
    assert len(s['next_runs']) == 4 and all(r['due'] > '2026-11-15' for r in s['next_runs'])
    assert s['needs_newer_export'] == [{'label': 'Oct 2026', 'reason': '10.4% of its tickets were still open when '
                                                                       'exported'}]
    assert PUB.next_run_after(s, M) == '2026-12-15'
    assert next_run_lines(s, bold=False) == ['Next run due: 2026-12-15 (for Nov 2026).', 'Oct 2026 needs a newer '
                                             'export: 10.4% of its tickets were still open when exported.']
    B = CFG.resolve({'RERUN_FREQUENCY': 'monthly', 'LATEST_PERIOD': 'Sep 2026'})
    b = summary(B, 1)
    assert b['next_runs'] == b['needs_newer_export'] == [] and PUB.next_run_after(b, B) is None
    assert next_run_lines(b) == []
    q = summary(CFG.resolve(), 3)                          # quarterly: unchanged, Q4 due 15 Jan
    assert q['next_runs'][0]['label'] == '2026 Q4' and q['next_runs'][0]['due'] == '2027-01-15'
    assert q['needs_newer_export'] == []


def test_cohort_bins():
    bins = CAD.cohort_bins(CAD.Cadence(12), '2016-01-01', last_install=T('2026-05-01'))
    labels = [b[0] for b in bins]
    assert labels[0] == 'Before 2016' and labels[1] == '2016' and labels[-1] == '2026', labels
    c = CAD.assign_cohorts(pd.Series([T('2010-03-01'), T('2022-12-31'), pd.NaT, T('2026-02-01')]), bins)
    assert list(c) == ['Before 2016', '2022', 'Unknown', '2026']
    ex = CAD.cohort_bins(None, None, ['2016-01-01', '2019-01-01', '2022-01-01', '2024-01-01', '2027-01-01'])
    assert [b[0] for b in ex] == ['Before 2016', '2016-18', '2019-21', '2022-23', '2024-26', 'From 2027']
    half = CAD.cohort_bins(CAD.Cadence(6), '2022-01-01', last_install=T('2022-08-01'))
    assert [b[0] for b in half] == ['Before 2022', '2022 H1', '2022 H2']


# ------------------------------------------------------------------------------------------------ config
def test_config_defaults_and_errors():
    P = CFG.resolve()
    assert P.cadence.months == 3 and P.baseline_months == 12 and P.history_months == 24
    assert CFG.resolve({'RERUN_FREQUENCY': '24 months'}).baseline_months == 24
    try:
        CFG.collect({'RERUN_FREQUENCEY': 'monthly'})
    except ConfigError as e:
        assert 'did you mean RERUN_FREQUENCY' in e.text()
    else:
        raise AssertionError('misspelt parameter accepted')
    try:
        CFG.resolve({'RERUN_FREQUENCY': 'weekly', 'YEAR_START_MONTH': 13, 'STRATIFY_BY': ['colour']})
    except ConfigError as e:
        assert len(e.problems) == 3
    else:
        raise AssertionError
    s = CFG.parse_sets(['RERUN_FREQUENCY=monthly', 'STRATIFY_BY=[model, family]', 'N_BOOT=500'])
    assert s == {'RERUN_FREQUENCY': 'monthly', 'STRATIFY_BY': ['model', 'family'], 'N_BOOT': 500}
    assert CFG.resolve({'STRATIFY_BY': '["model"]', 'CATEGORY_DIMS': '["fleet"]'}).STRATIFY_BY == ['model']


def test_parameter_names_in_the_wrong_case():
    """papermill passes names as typed: a lower-case parameter name stops the run instead of leaving the default in
    force. Suggestions ignore case; functions, modules and _names are not parameters; a misspelt name next to the
    right one (still in memory after an earlier Run All) gets the Restart & Run All hint."""
    import types

    def problem(fn):
        try:
            fn()
        except ConfigError as e:
            return e
        raise AssertionError('accepted')
    for ns in ({'rerun_frequency': 'monthly'}, {'Rerun_Frequency': 'monthly', 'RERUN_FREQUENCY': 'quarterly'}):
        e = problem(lambda: CFG.collect(ns))
        assert e.code == 'E22' and 'parameter names are written in capitals: RERUN_FREQUENCY' in e.text(), e.text()
    assert CFG.collect({'seed': lambda: 0, 'stats': types.ModuleType('stats'), '_n_boot': 5, 'params': {},
                        'N_BOOT': 500}) == {'N_BOOT': 500}
    left = problem(lambda: CFG.collect({'RERUN_FREQUENCEY': 'monthly', 'RERUN_FREQUENCY': 'monthly'})).text()
    assert 'did you mean RERUN_FREQUENCY?' in left and 'Restart & Run All' in left
    assert 'Restart & Run All' not in problem(lambda: CFG.collect({'RERUN_FREQUENCEY': 'monthly'})).text()
    for item, right in (('rerun_frequency=monthly', 'RERUN_FREQUENCY'), ('n_bot=500', 'N_BOOT')):
        e = problem(lambda: CFG.parse_sets([item]))
        assert e.code == 'E22' and right in e.text() and 'Restart' not in e.text(), e.text()


def test_parameter_files_and_text_values():
    """A relative --params path is also looked for in the trends folder; a malformed YAML or JSON file is E22 with the
    line and column (not E99); a date, a colon or a # in a text value survives YAML and --set."""
    import os

    def problem(fn):
        try:
            fn()
        except ConfigError as e:
            return e
        raise AssertionError('accepted')
    d = Path(tempfile.mkdtemp())
    here = os.getcwd()
    try:
        os.chdir(d)
        assert CFG.load_file('params/quarterly.example.yaml')['RERUN_FREQUENCY'] == 'quarterly'
        e = problem(lambda: CFG.load_file('params/missing.yaml'))
        # resolved on both sides: on Windows the temp folder's short name (RUNNER~1) resolves to the long one
        assert e.code == 'E22' and str((Path.cwd() / 'params' / 'missing.yaml').resolve()) in e.message, e.message
        assert str((TRENDS / 'params' / 'missing.yaml').resolve()) in e.message, e.message
    finally:
        os.chdir(here)
    (d / 'win.yaml').write_text('OUTPUT_DIR: "C:\\Users\\me\\OneDrive - IPA\\Trends"\n', encoding='utf-8')
    e = problem(lambda: CFG.load_file(d / 'win.yaml'))
    assert e.code == 'E22' and 'line 1, column' in e.message and 'single quotes' in e.fix, e.text()
    (d / 'ok.yaml').write_text("OUTPUT_DIR: 'C:\\Users\\me\\OneDrive - IPA\\Trends'\nLATEST_PERIOD: 2026-04-01\n"
                               "REPORT_TITLE: 'IPA: quarterly trends'\n", encoding='utf-8')
    P = CFG.resolve(CFG.load_file(d / 'ok.yaml'))
    assert (P.OUTPUT_DIR, P.LATEST_PERIOD, P.REPORT_TITLE) == ('C:\\Users\\me\\OneDrive - IPA\\Trends', '2026-04-01',
                                                               'IPA: quarterly trends')
    (d / 'comma.json').write_text('{"RERUN_FREQUENCY": "monthly",\n "N_BOOT": 500,\n}\n', encoding='utf-8')
    e = problem(lambda: CFG.load_file(d / 'comma.json'))
    # the position differs by Python version (3.13: the comma, line 2; 3.11-3.12: the closing brace, line 3)
    assert e.code == 'E22' and re.search(r'line \d+, column \d+', e.message), e.text()
    (d / 'bom.json').write_bytes(b'\xef\xbb\xbf{"RERUN_FREQUENCY": "monthly"}')
    assert CFG.load_file(d / 'bom.json') == {'RERUN_FREQUENCY': 'monthly'}
    (d / 'latin1.yaml').write_bytes('REPORT_TITLE: Caf\xe9\n'.encode('latin-1'))
    assert 'UTF-8' in problem(lambda: CFG.load_file(d / 'latin1.yaml')).message
    assert CFG.parse_sets(['REPORT_TITLE=IPA: quarterly trends', 'LATEST_PERIOD=2026-04-01', 'CASE_SHEET=Report #3',
                           'CASE_EXPORTS=[a.xlsx, b.xlsx]', 'N_BOOT=500']) == {
        'REPORT_TITLE': 'IPA: quarterly trends', 'LATEST_PERIOD': '2026-04-01', 'CASE_SHEET': 'Report #3',
        'CASE_EXPORTS': ['a.xlsx', 'b.xlsx'], 'N_BOOT': 500}
    assert CFG.parse_sets(["REPORT_TITLE='IPA: q'", 'LATEST_PERIOD=null', 'EQUIPMENT_LISTS=*.xlsx']) == {
        'REPORT_TITLE': 'IPA: q', 'LATEST_PERIOD': None, 'EQUIPMENT_LISTS': '*.xlsx'}
    assert CFG.resolve({'LATEST_PERIOD': dt.date(2026, 4, 1)}).LATEST_PERIOD == '2026-04-01'
    assert CFG.resolve({'LATEST_PERIOD': 2026}).LATEST_PERIOD == '2026'           # an annual label read as a number
    assert CFG.resolve().PRIVACY_ALLOW == [] and CFG.resolve({'PRIVACY_ALLOW': 'Remote'}).PRIVACY_ALLOW == ['Remote']
    assert problem(lambda: CFG.resolve({'PRIVACY_ALLOW': ['10098']})).code == 'E22'


def test_notebook_parameters_cell():
    import nbformat
    nb = nbformat.read(str(TRENDS / 'ticket_trends.ipynb'), as_version=4)
    cells = [c for c in nb.cells if 'parameters' in c.metadata.get('tags', [])]
    assert len(cells) == 1
    vals = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(cells[0].source).body}
    assert vals == CFG.DEFAULTS
    for c in nb.cells:
        if c.cell_type == 'code':
            assert not c.get('outputs') and c.get('execution_count') is None
            assert not any(line.lstrip().startswith(('%', '!')) for line in c.source.splitlines())


def test_notebook_asks_for_restart_and_run_all():
    """A plain Run All keeps names from earlier runs (a corrected typo would still stop the run), so the notebook's
    instructions say Restart & Run All, and the committed notebook is the generated one."""
    import nbformat
    sys.path.insert(0, str(TRENDS / 'tests'))
    import make_notebook
    nb = nbformat.read(str(TRENDS / 'ticket_trends.ipynb'), as_version=4)
    assert nb.cells[0].cell_type == 'markdown' and 'Restart & Run All' in nb.cells[0].source
    assert '**Run All.**' not in nb.cells[0].source
    assert [c.source for c in nb.cells] == [c.source for c in make_notebook.build().cells]


def test_no_quarter_literals_in_code():
    """Nothing outside cadence.py, the parameter definitions and the notebook's text (which names 'quarterly' as a
    value of RERUN_FREQUENCY, like the parameter comments) is written for quarters or a fixed year."""
    allowed = {'cadence.py', 'config.py', 'notebook_text.py'}
    pat = re.compile(r"\bQ[1-4]\b|'quarter|\"quarter|\b3M\b|\b20[12]\d\b")
    bad = []
    for p in (TRENDS / 'ipa_trends').rglob('*.py'):
        if p.name in allowed or 'definitions' in p.parts or 'style' in p.parts or p.name == 'reconcile.py':
            continue
        text = p.read_text(encoding='utf-8')
        docs = set()                                   # docstrings are prose and may give examples
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node):
                d = node.body[0]
                docs |= set(range(d.lineno, d.end_lineno + 1))
        for i, line in enumerate(text.splitlines(), 1):
            if i not in docs and pat.search(line.split('#', 1)[0]):
                bad.append(f'{p.name}:{i}')
    assert not bad, bad


# ------------------------------------------------------------------------------------------------ exposure
def _mini_pop(starts, installs, ends=None):
    n = len(starts)
    return pd.DataFrame({'serial': [f'X{i}' for i in range(n)], 'customer': ['Customer 001'] * n,
                         'model': ['M'] * n, 'family': ['F'] * n, 'service_status': ['S'] * n, 'country': ['USA'] * n,
                         'install_cohort': pd.Categorical(['2026'] * n), 'start': pd.to_datetime(starts),
                         'end': pd.to_datetime(ends or ['2026-09-01'] * n), 'install_date': pd.to_datetime(installs)})


def _mini_tickets(serials, times):
    n = len(serials)
    return pd.DataFrame({'serial': serials, 'ts': pd.to_datetime(times), 'group': ['Door'] * n,
                         'cgroup': ['Door'] * n, 'ctype': ['Deposit Door'] * n, 'monitoring': [False] * n})


def test_months_split_into_quarters():
    """Install 2026-02-10, calendar quarters to 2026-09-01: 50 / 91 / 62 days."""
    grid = CAD.period_grid(CAD.Cadence(3), T('2026-01-01'), T('2026-09-01'))
    pop = _mini_pop(['2026-02-10'], ['2026-02-10'])
    t = _mini_tickets(['X0', 'X0'], ['2026-03-31 23:59:59', '2026-04-01 00:00:00'])
    cat = EXP.issue_catalog(t)
    mp, outside = EXP.machine_periods(pop, t, grid, cat, [])
    m = mp.sort_values('period_pos').months.to_list()
    assert close(m[0], 50 / 30.4375) and close(m[1], 91 / 30.4375) and close(m[2], 62 / 30.4375)
    assert close(m[0], 1.6427104722792607) and close(m[1], 2.9897330595482545) and close(m[2], 2.0369609856262834)
    whole = FX.months_between(pd.Series([T('2026-02-10')]), pd.Series([T('2026-09-01')]))[0]
    assert close(sum(m), whole) and close(whole, 6.669404517453799)
    assert close(FX.months_between(pd.Series([T('2025-08-01')]), pd.Series([T('2026-09-01')]))[0],
                 13.010266940451745)
    t_by = mp.set_index('period_pos')['all']
    assert t_by[0] == 1 and t_by[1] == 1 and outside == 0  # 23:59:59 on 31 Mar is Q1; midnight 1 Apr is Q2


def test_age_band_per_period():
    """Age at the midpoint of the machine's exposure inside each period (fleet_exposure's halves rule)."""
    grid = CAD.period_grid(None, T('2025-08-01'), T('2026-09-01'),
                           explicit_edges=['2025-08-01', '2026-02-15', '2026-09-01'])
    pop = _mini_pop(['2025-08-01'], ['2021-12-01'])
    cat = EXP.issue_catalog(_mini_tickets([], []))
    mp, _ = EXP.machine_periods(pop, _mini_tickets([], []), grid, cat, [])
    assert list(mp.sort_values('period_pos').age_band.astype(str)) == ['2-4', '4-6']


def test_period_edges_inside_the_data_leave_their_months_out():
    """PERIOD_EDGES that start after the data begin and end before they end: a machine's months summed over the
    periods equal its months between the first edge and the last, the tickets outside are counted apart (W25), and
    the runtime checks pass; a day lost inside the periods still stops the run (C01). Before, the months were
    compared with the whole window, so such edges stopped every run with C01. Without PERIOD_EDGES (a cadence's grid,
    which covers the whole window), the same grid still stops the run: a grid that misses a day of the window is a
    fault, not a choice."""
    from ipa_trends.errors import CheckError
    grid = CAD.period_grid(None, T('2026-01-01'), T('2026-09-01'),
                           explicit_edges=['2026-02-01', '2026-04-01', '2026-07-01'])
    pop = _mini_pop(['2026-01-01', '2026-03-15', '2026-07-15', '2026-01-01'],
                    ['2020-01-01', '2026-03-15', '2026-07-15', '2020-01-01'],
                    ends=['2026-09-01', '2026-09-01', '2026-09-01', '2026-01-20'])   # the last one was removed
    pop['months'] = FX.months_between(pop.start, pop.end)
    t = _mini_tickets(['X0', 'X0', 'X0', 'X2'], ['2026-01-10', '2026-02-10', '2026-08-10', '2026-07-20'])
    cat = EXP.issue_catalog(t)
    mp, outside = EXP.machine_periods(pop, t, grid, cat, [])
    per = mp.groupby('mi').months.sum().reindex(range(4), fill_value=0.0)
    assert outside == 3 and int(mp['all'].sum()) == 1, (outside, mp)
    assert close(per[0], 150 / 30.4375) and close(per[1], 108 / 30.4375) and per[2] == 0 and per[3] == 0, per
    assert EXP.run_checks(EXP.invariants(pop, t, mp, grid, cat, outside, explicit=True)) > 0
    lost = mp.assign(months=mp.months - (mp.mi == 1) * (1 / 30.4375) / (mp.mi == 1).sum())
    for months, explicit, what in ((lost, True, 'a day lost inside the periods'),
                                   (mp, False, 'a cadence grid that misses part of the window')):
        try:
            EXP.run_checks(EXP.invariants(pop, t, months, grid, cat, outside, explicit=explicit))
        except CheckError as e:
            assert e.code == 'C01' and 'months summed over periods' in e.message, e.message
        else:
            raise AssertionError(f'{what} passed the runtime checks')


def test_ledger_and_removal():
    a = pd.DataFrame({'serial': ['A', 'B', 'C'], 'account': ['x', 'y', 'y'], 'model': ['M'] * 3, 'family': ['F'] * 3,
                      'service_status': ['S'] * 3, 'service_plan': ['P'] * 3, 'ownership': [None] * 3,
                      'country': ['USA'] * 3, 'install_date': pd.to_datetime(['2020-01-01'] * 3),
                      'go_live_date': pd.NaT})
    b = a[a.serial != 'B'].assign(account=lambda d: d.account.where(d.serial != 'C', 'z'))
    led, newest = INP.build_ledger([(T('2026-01-14'), a), (T('2026-03-14'), b)])
    led = led.set_index('serial')
    assert newest == T('2026-03-14') and led.loc['A'].on_newest and not led.loc['B'].on_newest
    assert led.loc['B'].removal_estimate == T('2026-02-12')     # midway between 14 Jan and 14 Mar (59 days)
    assert led.loc['C'].account == 'z'                            # attributes from the newest listing
    one, _ = INP.build_ledger([(T('2026-01-14'), a)])
    assert one.on_newest.all() and list(one.serial) == ['A', 'B', 'C']


def test_account_labels_reproduce_pseudonyms():
    labels = INP.account_labels({'b', 'a', 'c'}, ['c', 'd', 'e'])
    assert labels == {'a': 'Customer 001', 'b': 'Customer 002', 'c': 'Customer 003', 'd': 'Customer 004',
                      'e': 'Customer 005'}
    many = INP.account_labels({f'acct{i:04d}' for i in range(1001)}, [])
    order = sorted(many.values())                                  # sorted as strings, as the bootstrap order was
    assert order.index('Customer 1000') == order.index('Customer 100') + 1


# ------------------------------------------------------------------------------------------------ statistics
def test_byar_and_bh():
    lo, hi = FX.byar(np.array([0, 10]))
    assert close(lo[0], 0) and abs(hi[0] - 3.668) < 1e-3 and abs(lo[1] - 4.787) < 1e-3 and abs(hi[1] - 18.391) < 1e-3
    q = H.bh(np.array([0.01, 0.04, 0.03, 0.20]))
    assert np.allclose(q, [0.04, 0.0533333333, 0.0533333333, 0.20])
    assert np.isnan(FX.bh_q(np.array([np.nan, 0.01]))[0])


def test_dl_pool_worked_example():
    """y = (-0.1, 0, 0.05, 0.05), v = 0.002: Q = 7.5, C = 1,500, tau^2 = (7.5 - 3) / 1,500 = 0.003; no residual
    is beyond 3 total standard deviations sqrt(0.002 + 0.003), so winsorising changes nothing."""
    Q, C, df = stats.dl_pool([np.array([-0.1, 0, 0.05, 0.05])], [np.full(4, 0.002)])
    assert close(Q, 7.5, 1e-9) and close(C, 1500, 1e-9) and df == 3 and close((Q - df) / C, 0.003, 1e-12)
    # a one-period doubling in one of 11 pooled cells is pulled in: unwinsorised it alone gives tau^2 = 0.0054
    flat = [0.01 * np.array([1, -1, 1, -1, 1, -1])] * 10
    spike = [np.array([0, 0, 0, 0, 0, math.log(2)])]
    v = [np.full(6, 0.002)] * 11
    Q0, C0, df0 = stats.dl_pool(flat + spike, v, passes=0)
    Q1, C1, df1 = stats.dl_pool(flat + spike, v)
    raw0 = (500 * 5 / 6 * math.log(2) ** 2 + 10 * 0.3 - 55) / 27500                 # 0.00539
    assert close((Q0 - df0) / C0, raw0, 1e-12) and (Q1 - df1) / C1 < 0.1 * raw0


def test_tau2_rules():
    o = [np.array([100, 110, 90, 105, 95])] * 3
    e = [np.full(5, 100.0)] * 3
    tau2, f = stats.tau2_dl(o, e, [1, 1, 1], 0.001)
    assert f['estimable'] and tau2 >= 0.001
    # broken series are left out, not winsorised: a Category that vanished (no ticket in the last period where 82
    # are expected) or appeared (none in the first, 20 expected); a zero inside the history is ordinary variation
    gone = [np.array([100, 104, 96, 112, 0]), np.array([0, 22, 18, 21, 39])]
    tau2_gone, f = stats.tau2_dl(o + gone, e + [np.full(5, x.sum() / 5) for x in gone], [1] * 5, 0.001)
    assert tau2_gone == tau2 and f['broken_cells'] == 2 and f['cells'] == 3
    f = stats.tau2_dl(o + [np.array([8, 6, 0, 9, 7])], e + [np.full(5, 6.0)], [1] * 4, 0.001)[1]
    assert f['broken_cells'] == 0 and f['cells'] == 4
    tau2, f = stats.tau2_dl([np.array([3, 4, 2])], [np.array([3.0, 3.0, 3.0])], [1], 0.001)
    assert not f['estimable'] and tau2 == stats.TAU2_UNESTIMABLE  # cells expecting < 5 tickets do not count


def test_tau2_keeps_ordinary_variation():
    """One cell expecting 800 tickets a period, log-normal period effects with tau^2 = 0.01 over 10 periods: the
    mean estimate is within 10% of 0.01. Winsorising on the sampling standard deviation alone clipped about a
    third of the periods and gave about 0.005."""
    rng = np.random.default_rng(2)
    est = []
    for _ in range(1000):
        o = rng.poisson(800 * np.exp(rng.normal(0, 0.1, 10) - 0.005)).astype(float)
        est.append(stats.tau2_dl([o], [np.full(10, o.sum() / 10)], [1], 1e-12)[1]['raw'])
    assert abs(np.mean(est) - 0.01) < 0.001, np.mean(est)


def test_baseline_phrase_and_sentences():
    """Each row is worded from its own baseline; untested rows give the rate and the reason, never a ratio."""
    from types import SimpleNamespace
    q, m = CAD.Cadence(3), CAD.Cadence(1)
    assert CMP.baseline_phrase(q, 4, 4) == 'the previous four quarters'
    assert CMP.baseline_phrase(q, 3, 4) == 'three of the previous four quarters (those with complete Category labels)'
    assert CMP.baseline_phrase(m, 11, 12) == '11 of the previous 12 months (those with complete Category labels)'
    nan = float('nan')
    base = dict(stratum_dim='fleet', stratum='Fleet', issue='Door', rate_latest=1.92, change_ratio=1.07, ci_lo=0.95,
                ci_hi=1.2, status='no_clear_change', not_tested_reason='', baseline_periods_used=4,
                baseline_set='all', sustained=False, previous_status='')

    def say(cad=q, **kw):
        return CMP.sentence(SimpleNamespace(**{**base, **kw}), '2025 Q1', cad, 4)
    assert say() == ('Door: 1.92 per 100 installed machine-months in 2025 Q1, 7% above the previous four quarters '
                     '(95% interval -5% to +20%).')
    assert say(baseline_periods_used=3, baseline_set='labels') == (
        'Door: 1.92 per 100 installed machine-months in 2025 Q1, 7% above three of the previous four quarters (those '
        'with complete Category labels; 95% interval -5% to +20%).')
    assert say(change_ratio=0.998).startswith('Door: 1.92 per 100 installed machine-months in 2025 Q1, level with')
    untested = say(stratum_dim='install_cohort', stratum='2018', status='not_tested', change_ratio=nan, ci_lo=nan,
                   ci_hi=nan, not_tested_reason='fewer than 10 tickets expected')
    assert untested == ('Door (install cohort 2018): 1.92 per 100 installed machine-months in 2025 Q1; not tested '
                        '(fewer than 10 tickets expected).')
    big = say(status='not_tested', change_ratio=2.04, ci_lo=0.9, ci_hi=4.6, not_tested_reason='unknown stratum')
    assert '%' not in big and big.endswith('; not tested (unknown stratum).')
    gone = say(status='not_tested', rate_latest=nan, change_ratio=float('inf'), not_tested_reason='not estimable')
    assert 'nan' not in gone and 'inf' not in gone and 'no installed machine-months in 2025 Q1' in gone
    flag = dict(status='higher', change_ratio=1.5, ci_lo=1.25, ci_hi=1.8, sustained=True)
    assert say(previous_status='higher', **flag).endswith('not proof of a problem; also flagged last quarter.')
    assert say(previous_status='watch_higher', **flag).endswith('; also on the watch list last quarter.')
    assert say(status='watch_higher', change_ratio=1.5, ci_lo=0.98, ci_hi=2.3, sustained=True,
               previous_status='higher').endswith(': could still be chance; also flagged last quarter.')
    custom = CMP.sentence(SimpleNamespace(**{**base, **flag, 'sustained': False, 'baseline_periods_used': 1}),
                          '28 Sep-25 Oct 2026', CAD.CustomPeriods(3, ('2026-08-31', '2026-09-28', '2026-10-26')), 1)
    assert 'above the previous period' in custom and 'beyond normal period-to-period variation' in custom


def test_baseline_labels_per_row():
    """changes.csv names each row's own baseline: issue-level rows leave out a period with incomplete labels."""
    from types import SimpleNamespace
    from ipa_trends import publish as PUB
    periods = pd.DataFrame({'period_key': ['2024-01-01', '2024-04-01', '2024-07-01', '2024-10-01', '2025-01-01'],
                            'label': ['2024 Q1', '2024 Q2', '2024 Q3', '2024 Q4', '2025 Q1']})
    changes = pd.DataFrame({'stratum_dim': ['fleet', 'fleet'], 'stratum': ['Fleet', 'Fleet'],
                            'issue_key': ['all', 'group|Door'], 'baseline_periods_used': [4, 3],
                            'baseline_set': ['all', 'labels'], 'status': ['no_clear_change'] * 2})
    result = SimpleNamespace(tables={'periods': periods, 'changes': changes}, params={'RERUN_FREQUENCY': '3M'},
                             summary={'latest_period_key': '2025-01-01', 'latest_label': '2025 Q1',
                                      'baseline_labels': ['2024 Q1', '2024 Q2', '2024 Q3', '2024 Q4']},
                             facts={'comparison': {'baseline_positions': [0, 1, 2, 3],
                                                   'baseline_label_positions': [1, 2, 3]}})
    out = PUB.prepare_tables(result, 'run', 'hash')['changes']
    assert list(out.baseline_labels) == ['2024 Q1; 2024 Q2; 2024 Q3; 2024 Q4', '2024 Q2; 2024 Q3; 2024 Q4']
    assert list(out.baseline_set) == ['all', 'labels'] and list(out.baseline_periods_used) == [4, 3]


def _taxonomy_tickets(quarters, split_from=None):
    """Electro/Mechanical tickets per quarter from 2025 Q1: Deposit Door 30 (Door) and SAM 20 (Mechanical); from
    quarter `split_from`, Deposit Door is written 'Deposit Door - Latch' / '- Sensor', both mapped to Door (as in a
    REQUEST_TYPES_LOCAL file). Software: 10 a quarter, one of them a 'Training' ticket in the last quarter only."""
    rows = []
    for q in range(quarters):
        cats = [('SAM', 'Mechanical', 20), ('Issue', 'Software', 10 - (q == quarters - 1))]
        if split_from is not None and q >= split_from:
            cats += [('Deposit Door - Latch', 'Door', 15), ('Deposit Door - Sensor', 'Door', 15)]
        else:
            cats += [('Deposit Door', 'Door', 30)]
        if q == quarters - 1:
            cats += [('Training', 'Software', 1)]      # 10% of Software but one ticket: too few to judge
        for cat, grp, n in cats:
            tc = 'Software' if grp == 'Software' else 'Electro/Mechanical'
            start = T('2025-01-15') + pd.DateOffset(months=3 * q)
            rows += [{'ts': start + pd.Timedelta(hours=i), 'trouble_code': tc, 'category': cat, 'cgroup': grp,
                      'ctype': cat, 'monitoring': False, 'unmapped': False} for i in range(n)]
    return pd.DataFrame(rows)


def _fleet_category_cells(t, latest_start, base_periods):
    """Fleet Category rows of a comparison: tickets in the latest quarter, expected = the baseline quarters' mean."""
    now = t[t.ts >= T(latest_start)].groupby(['cgroup', 'ctype']).size()
    base = t[t.ts < T(latest_start)].groupby(['cgroup', 'ctype']).size() / base_periods
    keys = sorted(set(now.index) | set(base.index))
    return pd.DataFrame({'stratum_dim': 'fleet', 'issue_level': 'category', 'issue_group': [k[0] for k in keys],
                         'issue': [k[1] for k in keys], 'tickets_latest': [now.get(k, 0) for k in keys],
                         'expected_latest': [base.get(k, 0.0) for k in keys]})


def test_taxonomy_gate_appeared_and_vanished():
    """A split Category mapped in REQUEST_TYPES_LOCAL leaves no unmapped tickets, but its new names appear and the
    old name vanishes: the Category-level tests of the Trouble Code's groups are suspended, the groups stay tested.
    It holds at the split quarter and while the baseline still holds a quarter before the split."""
    groups = {'Electro/Mechanical': ['Door', 'Mechanical', 'Not categorised'], 'Software': ['Software']}
    grid = CAD.period_grid(CAD.Cadence(3), T('2025-01-01'), T('2026-01-01'))
    t = _taxonomy_tickets(4, split_from=3)
    every, unmapped_cat, moved, facts = CMP.taxonomy_blocked(t, grid, 3, groups, 0.05, [0, 1, 2],
                                                             _fleet_category_cells(t, '2025-10-01', 3), 10)
    assert every == set() and unmapped_cat == set() and moved == {'Door', 'Mechanical'}
    assert facts == {'appeared': ['Electro/Mechanical / Deposit Door - Latch',
                                  'Electro/Mechanical / Deposit Door - Sensor'], 'vanished': ['Door / Deposit Door'],
                     'appeared_pairs': [['Electro/Mechanical', 'Deposit Door - Latch'],
                                        ['Electro/Mechanical', 'Deposit Door - Sensor']],
                     'vanished_pairs': [['Door', 'Deposit Door']], 'unmapped_pairs': []}
    grid5 = CAD.period_grid(CAD.Cadence(3), T('2025-01-01'), T('2026-04-01'))
    t = _taxonomy_tickets(5, split_from=3)                           # latest 2026 Q1, split in 2025 Q4
    cells = _fleet_category_cells(t, '2026-01-01', 4)                 # Deposit Door: 22.5 expected, none seen
    _, _, moved, facts = CMP.taxonomy_blocked(t, grid5, 4, groups, 0.05, [0, 1, 2, 3], cells, 10)
    assert moved == {'Door', 'Mechanical'} and len(facts['appeared']) == 2 and facts['vanished']
    t = _taxonomy_tickets(5, split_from=1)                           # the whole baseline is after the split
    assert CMP.taxonomy_blocked(t, grid5, 4, groups, 0.05, [1, 2, 3], _fleet_category_cells(
        t[t.ts >= T('2025-04-01')], '2026-01-01', 3), 10)[:3] == (set(), set(), set())
    t = _taxonomy_tickets(4)                                         # no change; one rare 'Training' ticket
    assert CMP.taxonomy_blocked(t, grid, 3, groups, 0.05, [0, 1, 2], _fleet_category_cells(t, '2025-10-01', 3),
                                10)[:3] == (set(), set(), set())
    # unmapped combinations are still caught from the latest period alone, at every level of the groups
    t = _taxonomy_tickets(4, split_from=3)
    t['unmapped'] = t.category.str.contains(' - ')
    every, _, moved, _ = CMP.taxonomy_blocked(t, grid, 3, groups, 0.05, [0, 1, 2],
                                              _fleet_category_cells(t, '2025-10-01', 3), 10)
    assert {'Door', 'Mechanical', 'Unmapped'} <= every and moved == set()
    # an unmapped Category under a Trouble Code that decides the group (1 of Software's 10 latest tickets): only the
    # group's Category level is blocked, and the gate names the unmapped Category, whose cohort rows are held back
    t = _taxonomy_tickets(4)
    t['unmapped'] = t.category == 'Training'
    every, unmapped_cat, moved, facts = CMP.taxonomy_blocked(t, grid, 3, groups, 0.05, [0, 1, 2],
                                                             _fleet_category_cells(t, '2025-10-01', 3), 10)
    assert (every, unmapped_cat, moved) == (set(), {'Software'}, set())
    assert facts['unmapped_pairs'] == [['Software', 'Training']] and facts['appeared_pairs'] == []
    t['unmapped'] = t.category.isin(['Training', 'SAM'])            # SAM's Trouble Code does not decide its group
    assert CMP.taxonomy_blocked(t, grid, 3, groups, 0.05, [0, 1, 2])[3]['unmapped_pairs'] == [['Software', 'Training']]


def test_unmapped_guard_holds_back_all_ticket_tests():
    """An all-ticket cell is held back when its own unmapped tickets exceed MAX_UNMAPPED_SHARE of its unplanned tickets
    in the latest period or in its pooled baseline: a renamed planned-work code used on one model only, or only in the
    baseline, made a false flag in a run marked ready, and the fleet-wide share of the latest period missed both. Each
    cell counts its unmapped tickets from the machine x period frame, as it counts its tickets (so MODEL_FILTER
    applies); the reason names the period and the counts, and says whether the tickets have new Categories under
    Trouble Codes the reference knows or (some of them) a Trouble Code it does not know. W04 blocks when the fleet's
    cell is held back, and its text and fix follow the same distinction."""
    from types import SimpleNamespace

    from ipa_trends import engine
    L, B = 'in 2026 Q3', 'in the baseline (2025 Q3 to 2026 Q2)'
    assert CMP.unmapped_reason([(L, 6, 0, 100), (B, 0, 0, 400)], 0.05) == (
        'possible taxonomy change: in 2026 Q3, 6 of the 100 unplanned tickets (6.0%) have a new Category under a '
        'Trouble Code the reference knows')
    assert CMP.unmapped_reason([(L, 5, 5, 100), (B, 20, 20, 400)], 0.05) == ''     # 5% is not above the share
    # a share just above the limit never reads as the limit, and one ticket takes the singular
    assert CMP.unmapped_reason([(L, 30, 0, 599)], 0.05) == (
        'possible taxonomy change: in 2026 Q3, 30 of the 599 unplanned tickets (5.01%) have a new Category under a '
        'Trouble Code the reference knows')
    assert CMP.unmapped_reason([(L, 1, 1, 19)], 0.05) == (
        'possible taxonomy change: in 2026 Q3, 1 of the 19 unplanned tickets (5.3%) has a Trouble Code x Category '
        'missing from the reference, under a Trouble Code it does not know')
    assert (CMP._pct_over(0.10001, 0.1), CMP._pct_over(0.0500001, 0.05)) == ('10.001%', 'just over 5%')
    assert CMP.unmapped_reason([(L, 0, 0, 100), (B, 120, 90, 400)], 0.05, "the fleet's") == (
        "possible taxonomy change: in the baseline (2025 Q3 to 2026 Q2), 120 of the fleet's 400 unplanned tickets "
        '(30%) have a Trouble Code x Category missing from the reference, 90 of them under a Trouble Code it does not '
        'know')
    assert CMP.unmapped_reason([(L, 40, 40, 90), (B, 30, 30, 300)], 0.05) == (
        'possible taxonomy change: in 2026 Q3, 40 of the 90 unplanned tickets (44%) and in the baseline (2025 Q3 to '
        '2026 Q2), 30 of the 300 unplanned tickets (10%) have a Trouble Code x Category missing from the reference, '
        'all under a Trouble Code it does not know')
    # machine x period counts beside the issue columns: two machines of two models, quarters 2025 Q3 (0) to 2026 Q3 (4)
    grid = CAD.period_grid(CAD.Cadence(3), T('2025-07-01'), T('2026-10-01'))
    pop = _mini_pop(['2025-07-01'] * 2, ['2020-01-01'] * 2, ['2026-10-01'] * 2).assign(model=['M', 'N'])
    t = _mini_tickets(['X0'] * 4 + ['X1'] * 3, ['2025-08-01', '2025-08-02', '2026-07-01', '2026-07-02', '2025-08-01',
                                                '2026-07-01', '2026-07-02'])
    t['unmapped'] = [True, False, True, True, False, False, True]
    t['unknown_code'] = [False, False, True, False, False, False, True]
    t['trouble_code'] = ['Miscellaneous', 'Electronics', 'PM Visit', 'Miscellaneous', 'Electronics', 'Electronics',
                         'PM Visit']
    mp, _ = EXP.machine_periods(pop, t, grid, EXP.issue_catalog(t), ['model'])
    by = mp.set_index(['serial', 'period_pos'])[[EXP.UNMAPPED_COL, EXP.UNKNOWN_CODE_COL, 'all']]
    assert by.loc[('X0', 0)].tolist() == [1, 0, 2] and by.loc[('X0', 4)].tolist() == [2, 1, 2]
    assert by.loc[('X1', 0)].tolist() == [0, 0, 1] and by.loc[('X1', 4)].tolist() == [1, 1, 2]
    assert [list(x) for x in CMP.unmapped_counts(mp, 'model', ['M', 'N'], [4])] == [[2, 1], [1, 1]]
    assert [list(x) for x in CMP.unmapped_counts(mp, 'model', ['M', 'N'], [0, 1, 2, 3])] == [[1, 0], [0, 0]]
    # with MODEL_FILTER ['N'] the fleet is model N: its unmapped tickets only
    assert [list(x) for x in CMP.unmapped_counts(mp[mp.model == 'N'], '_fleet', ['Fleet'], [4])] == [[1], [1]]
    # the guard over comparison rows: the fleet and model M exceed the share in the baseline only, model N nowhere
    c = pd.DataFrame({'stratum_dim': ['fleet', 'model', 'model', 'fleet'], 'stratum': ['Fleet', 'M', 'N', 'Fleet'],
                      'issue_key': ['all', 'all', 'all', 'group|Door'], 'tickets_latest': [100.0, 60, 40, 30],
                      'tickets_baseline': [400.0, 240, 160, 120], 'unmapped_latest': [3.0, 1, 2, np.nan],
                      'unknown_code_latest': [2.0, 0, 2, np.nan], 'unmapped_baseline': [30.0, 30, 0, np.nan],
                      'unknown_code_baseline': [0.0, 0, 0, np.nan]})
    ctx = SimpleNamespace(params=SimpleNamespace(MAX_UNMAPPED_SHARE=0.05), grid=grid, t=t, mp=mp)
    held, facts = CMP.unmapped_guard(ctx, c, 4, [0, 1, 2, 3])
    fleet = ("possible taxonomy change: in the baseline (2025 Q3 to 2026 Q2), 30 of the fleet's 400 unplanned tickets "
             '(7.5%) have a new Category under a Trouble Code the reference knows')
    assert list(held) == [fleet, 'possible taxonomy change: in the baseline (2025 Q3 to 2026 Q2), 30 of the 240 '
                                 'unplanned tickets (12%) have a new Category under a Trouble Code the reference knows',
                          '', '']
    assert facts['all_tickets_held_back'] == fleet and facts['unmapped_exceeded'] == ['baseline']
    assert (facts['unmapped_codes_known'], facts['unmapped_codes_unknown']) == (['Miscellaneous'], [])
    w = INP.Warnings()
    w.add('W04', '12 unplanned ticket(s) in 2 Trouble Code x Category combination(s) are not in the request-type '
                 'reference (see unmapped.csv); groups they affect may go untested', 'old fix')
    engine.unmapped_blocks(w, facts, '2026 Q3')
    msg, fix = w.items[0]['message'], w.items[0]['fix']
    assert len(w.items) == 1 and w.items[0]['blocking']
    assert ('may go untested; in the baseline (2025 Q3 to 2026 Q2), 30 of the 400 unplanned tickets (7.5%) have a new '
            'Category under a Trouble Code the reference knows (Miscellaneous): until they are classified the run '
            "cannot rule out planned, cancelled or duplicate work recoded under that code, so neither the fleet's change "
            'in all unplanned tickets nor any cohort difference in them was tested') in msg
    assert 'renamed Trouble Code would' not in msg and fix.index('CATEGORY_ALIASES') < fix.index('TROUBLE_CODE_ALIASES')
    # some of them under a Trouble Code the reference does not know: a renamed Trouble Code, its parameter first
    w = INP.Warnings()
    engine.unmapped_blocks(w, {'unmapped_exceeded': ['latest'], 'unmapped_tickets_latest': 165,
                               'unplanned_tickets_latest': 370, 'unknown_code_tickets_latest': 120,
                               'unmapped_codes_known': ['Electro/Mechanical'],
                               'unmapped_codes_unknown': ['Scheduled Maintenance']}, 'Sep 2026')
    msg, fix = w.items[0]['message'], w.items[0]['fix']
    assert w.items[0]['blocking'] and ('in Sep 2026, 165 of the 370 unplanned tickets (44.6%) have such a '
                                       'combination, 120 under a Trouble Code the reference does not know (Scheduled '
                                       'Maintenance) and 45 with a new Category under one it knows '
                                       '(Electro/Mechanical): a possible taxonomy change') in msg
    assert fix.index('TROUBLE_CODE_ALIASES') < fix.index('CATEGORY_ALIASES')
    # with the limit given (as the run gives it): a share just above it never reads as the limit; one ticket
    w = INP.Warnings()
    engine.unmapped_blocks(w, {'unmapped_exceeded': ['latest'], 'unmapped_tickets_latest': 30,
                               'unplanned_tickets_latest': 599, 'unknown_code_tickets_latest': 0,
                               'unmapped_codes_known': ['Electronics'], 'unmapped_codes_unknown': []}, '2026 Q3', 0.05)
    assert 'in 2026 Q3, 30 of the 599 unplanned tickets (5.01%) have a new Category' in w.items[0]['message']
    w = INP.Warnings()
    engine.unmapped_blocks(w, {'unmapped_exceeded': ['latest'], 'unmapped_tickets_latest': 1,
                               'unplanned_tickets_latest': 19, 'unknown_code_tickets_latest': 1,
                               'unmapped_codes_known': [], 'unmapped_codes_unknown': ['PM Visit']}, '2026 Q3', 0.05)
    assert ('in 2026 Q3, 1 of the 19 unplanned tickets (5.3%) has such a combination, under a Trouble Code the '
            'reference does not know (PM Visit)') in w.items[0]['message']


def test_cohort_all_ticket_rows_held_back_by_their_own_unmapped_tickets():
    """A cohort's all-ticket row is held back when the cohort's own unmapped tickets exceed MAX_UNMAPPED_SHARE of its
    unplanned tickets over the contrast window, as a time-trend cell is (besides every cohort's row when the fleet's
    cell is held back); issue-level rows are left to the taxonomy gate."""
    mp = pd.DataFrame({'period_pos': [0, 1, 1, 1, 2],
                       'install_cohort': pd.Categorical(['2024', '2024', '2025', '2023', '2025']),
                       EXP.UNMAPPED_COL: [9, 3, 1, 0, 5], EXP.UNKNOWN_CODE_COL: [9, 3, 0, 0, 5]})
    c = pd.DataFrame({'install_cohort': ['2024', '2025', '2023', '2024'], 'issue_level': ['all', 'all', 'all', 'group'],
                      'tickets': [40.0, 30, 50, 10]})
    assert list(COH.own_unmapped(c, mp, [1, 2], '2026 Q2 to 2026 Q3', 0.05)) == [
        'possible taxonomy change: in 2026 Q2 to 2026 Q3, 3 of the 40 unplanned tickets (7.5%) have a Trouble Code x '
        'Category missing from the reference, all under a Trouble Code it does not know',
        'possible taxonomy change: in 2026 Q2 to 2026 Q3, 6 of the 30 unplanned tickets (20%) have a Trouble Code x '
        'Category missing from the reference, 5 of them under a Trouble Code it does not know', '', '']
    assert list(COH.own_unmapped(c, mp.drop(columns=[EXP.UNMAPPED_COL]), [1, 2], 'x', 0.05)) == [''] * 4


def test_two_sided_p():
    assert abs(stats.two_sided_p(np.array([1.959964]))[0] - 0.05) < 1e-6
    assert np.isnan(stats.two_sided_p(np.array([np.nan]))[0])


def test_same_age_ratio():
    """Two cohorts, two age bands: cohort A has 20 + 30 tickets in 100 + 200 months; the other cohort's band rates
    are 30 / 300 = 0.1 and 40 / 400 = 0.1, so A expects 10 + 20 = 30 and its same-age ratio is 50 / 30."""
    O = np.array([[20, 30], [30, 40]])
    M = np.array([[100, 200], [300, 400]])
    ratio, e, o, dropped = COH.same_age_table(O, M, min_comparator=100)
    assert close(ratio[0], 50 / 30, 1e-12) and close(e[0], 30, 1e-12) and dropped[0] == 0
    ratio, e, o, dropped = COH.same_age_table(O, M, min_comparator=350)   # band 1's comparator (300) too small
    assert close(e[0], 20, 1e-12) and close(o[0], 30, 1e-12) and close(dropped[0], 20 / 50, 1e-12)


def test_cohort_positions_per_issue():
    """The newest testable cohort of each issue is 'newest'; newer, still-filling cohorts are 'too_new'."""
    dated = ['Before 2016', '2016', '2017', '2018']
    exp = {'a': [50, 20, 30, 3],          # 2018 still filling up: 2017 is the newest testable cohort
           'b': [50, 20, 4, 3],           # 2017 and 2018 too small: 2016 is the newest testable cohort
           'c': [50, 2, 4, 3],            # nothing after the oldest is testable: no 'too_new', 2018 is 'newest'
           'd': [50, 20, 30, 40]}         # the usual case
    c = pd.DataFrame([{'install_cohort': k, 'issue_key': i, 'expected_crude': e}
                      for i, es in exp.items() for k, e in zip(dated + ['Unknown'], es + [12])])
    pos = COH.positions(c, dated, 10).groupby([c.issue_key, c.install_cohort]).first()
    assert [pos['a', k] for k in dated + ['Unknown']] == ['oldest', 'interior', 'newest', 'too_new', 'undated']
    assert [pos['b', k] for k in dated] == ['oldest', 'newest', 'too_new', 'too_new']
    assert [pos['c', k] for k in dated] == ['oldest', 'interior', 'interior', 'newest']
    assert [pos['d', k] for k in dated] == ['oldest', 'interior', 'interior', 'newest']
    # a cohort whose newer installs would expect fewer than 40 tickets is compared like the newest one, also when a
    # newer cohort is testable (the day 2018 reaches 10 expected tickets, 2017's newer side is still tiny)
    c['expected_newer_side'] = c.install_cohort.map({'Before 2016': 900, '2016': 120, '2017': 39, '2018': 0,
                                                     'Unknown': np.nan})
    pos = COH.positions(c, dated, 10).groupby([c.issue_key, c.install_cohort]).first()
    assert [pos['d', k] for k in dated] == ['oldest', 'interior', 'newest', 'newest']
    assert [pos['a', k] for k in dated] == ['oldest', 'interior', 'newest', 'too_new']     # unchanged
    assert pos['d', 'Unknown'] == 'undated'
    assert [pos['c', k] for k in dated] == ['oldest', 'interior', 'interior', 'newest']   # 2017 is not testable
    # ... but only where the same-age ratio can be trusted (24 months of history): otherwise the peak test stays
    pos = COH.positions(c, dated, 10, same_age_ok=pd.Series(False, index=c.index))
    pos = pos.groupby([c.issue_key, c.install_cohort]).first()
    assert [pos['d', k] for k in dated] == ['oldest', 'interior', 'interior', 'newest']


def test_cohort_call_rule():
    """Interior: a peak (1.5x the rest, 1.25x newer and older) and, with enough history, 1.25x the same age; newest:
    1.5x the rest and 1.5x the same age. The p-value is the largest of the comparisons the rule uses."""
    def row(pos, crude, newer, older, same, dropped=0.0, p=(1e-6, 2e-5, 3e-4, 4e-3)):
        return {'position': pos, 'crude_ratio': crude, 'newer_ratio': newer, 'older_ratio': older,
                'same_age_ratio': same, 'same_age_dropped_share': dropped, 'p_crude': p[0], 'p_newer': p[1],
                'p_older': p[2], 'p_same_age': p[3]}
    c = pd.DataFrame([row('interior', 2.8, 1.9, 3.8, 1.6),                 # 0 peak, and above the same age
                      row('interior', 2.6, 2.3, 2.8, 1.0),                 # 1 peak, in line with the same age
                      row('interior', 2.6, 2.3, 2.8, 1.0),                 # 2 the same, history too short
                      row('interior', 2.0, 1.1, 2.4, 1.6),                 # 3 no peak (in line with newer installs)
                      row('newest', 3.3, np.nan, 3.3, 2.9),                # 4 newest
                      row('newest', 3.3, np.nan, 3.3, 1.2),                # 5 newest, in line with the same age
                      row('newest', 3.3, np.nan, 3.3, 2.9, dropped=0.5),   # 6 same age not estimable
                      row('too_new', 9.0, np.nan, 9.0, 9.0),               # 7 never called
                      row('interior', 0.5, 0.7, 0.6, 0.7),                 # 8 lower: the mirror image
                      row('interior', 2.8, 1.9, 3.8, 1.6, p=(1e-6, 2e-5, 3e-4, np.nan)),   # 9 missing p counts as 1
                      row('oldest', 3.0, 3.0, np.nan, 3.0)])               # 10 never called
    check = [True, True, False, True, True, True, False, False, True, True, False]
    up, down, p_call, age_like = COH.call_rule(c, 0.5, check)
    assert list(up) == [True, False, True, False, True, False, False, False, False, True, False]
    assert list(down) == [False] * 8 + [True, False, False]
    assert close(p_call[0], 4e-3) and close(p_call[2], 3e-4) and close(p_call[4], 4e-3) and close(p_call[8], 4e-3)
    assert close(p_call[9], 1.0) and all(close(p_call[i], 1.0) for i in (1, 3, 5, 6, 7, 10))
    assert list(age_like) == [False, True] + [False] * 9


def test_cohort_taxonomy_gate():
    """Cohort rows are held back by the comparison's taxonomy gate: every level of the groups unmapped combinations
    block, the all-ticket rows when unmapped tickets exceed MAX_UNMAPPED_SHARE, and at the Category level only the
    Categories the gate names (appeared, matched by name within the groups it holds back, and vanished), not the
    whole group as the time trend does: a split of Computer Board used to hold back the planted Touchscreen 2022-23
    call-out. A Category whose fleet series starts or stops within the history is held back too, because the same-age
    ratio spans the whole history (a renamed Category's 2026 installs read 17.5x their same-age comparators on the
    synthetic fixture)."""
    hist, win = list(range(10)), [6, 7, 8, 9]                 # ten final periods, the window is the last four
    mp = pd.DataFrame({'period_pos': hist, 'months': 1000.0,
                       'new': [0] * 8 + [30, 30],             # starts in the window (a new name): 36 expected before
                       'old': [30] * 5 + [0] * 5,             # stops before the window (an old name): 60 expected in it
                       'mid': [0] * 3 + [30] * 7,             # starts before the window: it has tickets there
                       'steady': [30] * 10, 'rare': [0] * 8 + [2, 2]})       # 'rare': 2.4 expected before the window
    assert COH.broken_series(mp, hist, win, ['new', 'old', 'mid', 'steady', 'rare'], 10) == ['new', 'old']
    assert COH.broken_series(mp, hist, win, ['new'], 40) == [] and COH.broken_series(mp, win, win, ['new'], 10) == []
    c = pd.DataFrame({'issue_key': ['all', 'group|Door', 'category|Door|Deposit Door', 'group|Electronics',
                                    'category|Electronics|Main Board', 'category|Electronics|Touchscreen',
                                    'category|Mechanical|SAM', 'category|Mechanical|Belt', 'category|Network|Firewall',
                                    'category|Network|Main Board'],
                      'issue_level': ['all', 'group', 'category', 'group'] + ['category'] * 6,
                      'issue_group': ['', 'Door', 'Door', 'Electronics', 'Electronics', 'Electronics', 'Mechanical',
                                      'Mechanical', 'Network', 'Network']})
    c['issue'] = ['All unplanned tickets', 'Door', 'Deposit Door', 'Electronics', 'Main Board', 'Touchscreen', 'SAM',
                  'Belt', 'Firewall', 'Main Board']
    held = "possible taxonomy change: 6.0% of the latest quarter's unplanned tickets have ..."
    tax = {'taxonomy_blocked_groups': ['Door'], 'taxonomy_blocked_category_groups': ['Electronics', 'Mechanical'],
           'taxonomy_moved_groups': ['Mechanical'], 'taxonomy_appeared': ['Electronics / Main Board'],
           'taxonomy_vanished': ['Mechanical / SAM'], 'taxonomy_appeared_pairs': [['Electronics', 'Main Board']],
           'taxonomy_vanished_pairs': [['Mechanical', 'SAM']], 'all_tickets_held_back': held}
    why = COH.taxonomy_reasons(c, tax, broken=['category|Network|Firewall'])
    # Touchscreen and Belt, siblings of a named Category, stay tested (they used to read 'new Categories in this
    # group' and 'a Category in this group appeared or disappeared'), and so does a Main Board of another group
    assert list(why) == [held, 'possible taxonomy change (unmapped Categories)',
                         'possible taxonomy change (unmapped Categories)', '', COH.TAXONOMY_APPEARED, '',
                         COH.TAXONOMY_VANISHED, '',
                         'possible taxonomy change (this Category starts or stops within the history)', '']
    assert COH.TAXONOMY_APPEARED == 'possible taxonomy change (this Category appeared in the latest period)'
    assert COH.TAXONOMY_VANISHED == 'possible taxonomy change (this Category disappeared from the latest period)'
    assert COH.held_categories(c, tax) == [('Electronics', 'Main Board'), ('Mechanical', 'SAM')]
    assert COH.held_categories(c, {**tax, 'taxonomy_appeared_pairs': [], 'taxonomy_vanished_pairs': []}) == []
    assert list(COH.taxonomy_reasons(c, None)) == [''] * 10
    assert list(COH.taxonomy_reasons(c, {**tax, 'all_tickets_held_back': ''}))[0] == ''
    # a Category whose name holds ' / ' is matched whole; an appeared name under no group the gate holds is not held
    odd = c.assign(issue_key=c.issue_key.str.replace('Main Board', 'Board / Main', regex=False))
    assert list(COH.taxonomy_reasons(odd, {**tax, 'taxonomy_appeared_pairs': [['Electronics', 'Board / Main']]}))[4] \
        == COH.TAXONOMY_APPEARED
    assert list(COH.taxonomy_reasons(c, {**tax, 'taxonomy_blocked_category_groups': ['Mechanical']}))[4] == ''
    # and so is a Trouble Code that holds ' / ' (a REQUEST_TYPES_LOCAL code 'Door / Lock' whose Category appeared):
    # the gate's pairs are read, never its display text
    lock = {'taxonomy_blocked_category_groups': ['Door'], 'taxonomy_moved_groups': ['Door'],
            'taxonomy_appeared': ['Door / Lock / Deposit Door'], 'taxonomy_appeared_pairs': [['Door / Lock',
                                                                                              'Deposit Door']]}
    assert list(COH.taxonomy_reasons(c, lock))[2] == COH.TAXONOMY_APPEARED
    assert COH.held_categories(c, lock) == [('Door', 'Deposit Door')]
    # the unmapped Categories of a group whose Category level unmapped combinations block are held back too (a new
    # name that takes over step by step never appears); their siblings, and the same name in another group, are not
    gradual = {'taxonomy_blocked_category_groups': ['Electronics'], 'taxonomy_unmapped_pairs': [['Electronics',
                                                                                                'Main Board']]}
    why = list(COH.taxonomy_reasons(c, gradual))
    assert why[4] == COH.TAXONOMY_UNMAPPED and why[5] == '' and why[9] == '' and why.count('') == 9
    assert COH.TAXONOMY_UNMAPPED == 'possible taxonomy change (this Category is missing from the request-type ' \
                                    'reference)'
    assert list(COH.taxonomy_reasons(c, {**gradual, 'taxonomy_blocked_category_groups': []})) == [''] * 10
    assert COH.held_categories(c, gradual) == []          # W27 names the appeared and vanished Categories only


def test_cohort_taxonomy_notes():
    """The report says when cohort rows were held back as a possible taxonomy change: the cohort chart's footer gives
    it among the reasons for 'Not tested' when a row it draws was held back so (it used to list only too few tickets,
    machines or accounts), and report.html names the Categories whose series starts or stops within the cohort
    history (facts.json: cohorts.taxonomy_broken_series), which no warning names."""
    import contextlib
    import io
    from ipa_trends import style as STYLE
    rows = [_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'no_clear_change', 1.0, 0.9, 1.1, 0.9, 4)]
    broken = 'possible taxonomy change (this Category starts or stops within the history)'
    cc = pd.DataFrame({'issue_key': ['all'] * 2 + ['category|Network|Firewall'] * 2 + ['group|Door'] * 2,
                       'issue_level': ['all'] * 2 + ['category'] * 2 + ['group'] * 2,
                       'issue': ['All unplanned tickets'] * 2 + ['Firewall'] * 2 + ['Door'] * 2,
                       'install_cohort': ['2021', '2022'] * 3, 'eligible': [True, True, False, False, True, True],
                       'status': ['no_clear_difference'] * 2 + ['not_tested'] * 2 + ['no_clear_difference'] * 2,
                       'not_tested_reason': ['', '', broken, broken, '', ''],
                       'rate_per_100': [2.0, 2.2, 0.3, 0.4, 0.5, 0.6], 'ci_lo': [1.8, 2.0, 0.1, 0.2, 0.4, 0.5],
                       'ci_hi': [2.2, 2.4, 0.5, 0.6, 0.6, 0.7], 'crude_ratio': [0.95, 1.05, 0.9, 1.1, 0.9, 1.1],
                       'machines': 100, 'machine_months': 1200.0, 'tickets': [24, 26, 4, 5, 6, 7],
                       'window_periods': 4})
    R, REP = _report_run(rows, cc)
    assert R.broken_series_text() == ''
    R.facts['cohorts']['taxonomy_broken_series'] = ['Network / Firewall']
    line = ('Not compared by install cohort, as a possible taxonomy change: Network / Firewall, whose series starts '
            'or stops within the cohort history (a renamed or split Category, for example).')
    assert R.broken_series_text() == line
    R.facts['cohorts']['taxonomy_broken_series'] = ['Network / Firewall', 'Door / Deposit Door']
    assert 'Network / Firewall, Door / Deposit Door, whose series start or stop within' in R.broken_series_text()
    R.facts['cohorts']['taxonomy_broken_series'] = ['Network / Firewall']
    with tempfile.TemporaryDirectory() as d:
        REP._write_html(R, [], Path(d) / 'report.html')
        html = (Path(d) / 'report.html').read_text(encoding='utf-8')
    assert line in html.split('<section id="cohorts">', 1)[1].split('</section>', 1)[0]
    # the chart's footer: Firewall drawn (through COHORT_MAP_ISSUES), then only rows that were not held back
    for issues, want in ((['Firewall'], True), (['Door'], False)):
        R, REP = _report_run(rows, cc, COHORT_MAP_ISSUES=issues)
        R.facts['cohort_bins'] = ['2021', '2022']
        S = STYLE.load()
        if S is None:
            return
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):    # save() prints
            REP.chart_cohort_profile(S, R, Path(d) / 'cohorts.png')
        texts = re.sub(r'\s+', ' ', ' '.join(t for drawn in S.TEXTS.values() for t in drawn))
        assert 'Not tested: too few tickets, machines or accounts, ' in texts, texts
        assert ('too few machines to compare with, or a possible taxonomy change (a renamed, split or unmapped '
                'Category).' in texts) == want, texts


def test_cohort_window_labels_and_history():
    grid = CAD.period_grid(CAD.Cadence(3), T('2024-01-01'), T('2026-10-01'))
    full = [7, 8, 9, 10]
    assert COH.window_label(grid, full) == '2025 Q4 to 2026 Q3'
    assert COH.window_label(grid, [8, 9, 10], full) == '2026 Q1 to 2026 Q3'
    assert COH.window_label(grid, [7, 9, 10], full) == '2025 Q4 to 2026 Q3 except 2026 Q1 (incomplete Category labels)'
    assert COH.window_label(grid, [10], full) == '2026 Q3' and COH.window_label(grid, []) == ''
    assert COH.history_months(grid, list(range(11))) == 33 and COH.history_months(grid, list(range(1, 8))) == 21
    assert COH.history_months(grid, []) == 0


def test_cohort_sentences():
    """Not-tested rows state the rate and the reason, with no ratios; ratios are written only when finite; each row
    uses its own window label."""
    base = {'issue': 'Touchscreen', 'install_cohort': '2026', 'rate_per_100': 0.6612,
            'window_label': '2026 Q1 to 2026 Q3', 'status': 'not_tested',
            'not_tested_reason': 'too new: still filling up (8.7 expected tickets)',
            'position': 'too_new', 'crude_ratio': np.inf, 'newer_ratio': np.nan, 'older_ratio': 0.9,
            'same_age_ratio': np.nan, 'same_age_check': False, 'persisting': False}
    r = pd.Series(base)
    assert COH.sentence(r, 'ignored') == ('Touchscreen, 2026 installs: 0.66 per 100 installed machine-months over '
                                          '2026 Q1 to 2026 Q3; not tested (too new: still filling up (8.7 expected '
                                          'tickets)).')
    r = pd.Series({**base, 'install_cohort': 'Before 2016', 'status': 'no_clear_difference', 'position': 'oldest'})
    s = COH.sentence(r)
    assert s.startswith('Touchscreen, installs before 2016: 0.66 per 100') and 'inf' not in s and 'nan' not in s
    r = pd.Series({**base, 'install_cohort': '2022', 'status': 'stands_out_higher', 'position': 'interior',
                   'crude_ratio': 2.75, 'newer_ratio': 1.85, 'older_ratio': 3.78, 'same_age_ratio': 1.65,
                   'same_age_check': True, 'persisting': True})
    assert COH.sentence(r).endswith('2.8x the rest of the fleet (1.9x newer installs, 3.8x older installs, 1.6x other '
                                    'cohorts at the same age over the whole history); it stood out in the previous '
                                    'window too.')
    r = pd.Series({**base, 'status': 'stands_out_higher', 'position': 'newest', 'crude_ratio': 3.27,
                   'same_age_ratio': 2.92, 'window_label': None})
    assert COH.sentence(r, '2025 Q4 to 2026 Q3') == (
        'Touchscreen, 2026 installs: 0.66 per 100 installed machine-months over 2025 Q4 to 2026 Q3, 3.3x the rest of '
        'the fleet and 2.9x other cohorts at the same age over the whole history.')


def test_day_factors():
    grid = CAD.period_grid(CAD.Cadence(1), T('2026-01-01'), T('2026-04-01'))
    days = pd.date_range('2026-01-01', '2026-03-31', freq='D')
    _, business = stats.day_types(T('2026-01-01'), T('2026-04-01'))
    flat = pd.DataFrame({'ts': np.repeat(days, 3)})
    f, w, _ = stats.day_factors(flat, grid, [0, 1, 2])
    assert close(w, 1.0, 1e-12) and np.allclose(f, 1.0)
    planted = pd.DataFrame({'ts': np.concatenate([np.repeat(d, 10 if b else 3) for d, b in zip(days, business)])})
    f, w, _ = stats.day_factors(planted, grid, [0, 1, 2])
    assert close(w, 0.3, 1e-9)                        # non-business days at 3 tickets vs 10
    assert f[1] > f[0]                                 # February (no holiday weekdays lost) vs January (2 holidays)


# ------------------------------------------------------------------------------------------------ report wording
def _report_change(dim, stratum, key, issue, status, ratio, lo, hi, q, used, sustained=False, previous=''):
    return {'stratum_dim': dim, 'stratum': stratum, 'issue_key': key, 'issue': issue,
            'issue_level': 'all' if key == 'all' else ('group' if key.startswith('group|') else 'category'),
            'status': status, 'eligible': status != 'not_tested', 'change_ratio': ratio, 'ci_lo': lo, 'ci_hi': hi,
            'q_value': q, 'rate_latest': 2.0 * ratio, 'rate_baseline': 2.0, 'baseline_periods_used': used,
            'sustained': sustained, 'previous_status': previous, 'survivor_note': '', 'not_tested_reason': ''}


def _report_run(changes, contrasts=None, history=None, latest=4, label_ok=None, dq=None, **params):
    """A report _Run on hand-made tables: the 11 quarters 2025 Q1 (position 0) to 2027 Q3 (in progress), with the
    four quarters before `latest` as its baseline."""
    import types
    from ipa_trends import report as REP
    P = CFG.resolve({'HISTORY_MONTHS': history, **params})
    grid = CAD.period_grid(CAD.Cadence(3), T('2025-01-01'), T('2027-10-01'))
    grid['status'] = ['final'] * (len(grid) - 1) + ['in_progress']
    grid['status_reason'] = [''] * (len(grid) - 1) + ['the data end inside it']
    grid['role'] = ['baseline' if latest - 4 <= i < latest else ('latest' if i == latest else '')
                    for i in range(len(grid))]
    grid['label_ok'] = label_ok if label_ok is not None else [True] * len(grid)
    base = [grid.label[i] for i in range(latest - 4, latest)]
    summary = {'latest_label': grid.label[latest], 'baseline_labels': base, 'tested': int(sum(
        r['status'] != 'not_tested' for r in changes)), 'cohort_window': f'{base[1]} to {grid.label[latest]}'}
    facts = {'cohorts': {'window': base[1:] + [grid.label[latest]]}, 'blank_category_limit': 0.083}
    result = types.SimpleNamespace(summary=summary, facts=facts, warnings=[])
    tables = {'periods': grid, 'changes': pd.DataFrame(changes), 'cohort_contrasts': contrasts}
    if dq is not None:
        tables['data_quality'] = dq
    return REP._Run(result, tables, P, 'run'), REP


def test_report_baseline_phrase():
    """Each change row is worded from its own baseline: issue-level rows leave out baseline periods whose Category
    labels are incomplete, and say so instead of naming the run's full baseline."""
    from ipa_trends.report import _baseline_phrase as bp
    q, m = CAD.Cadence(3), CAD.Cadence(1)
    assert bp(q, 4, 4) == 'the previous four quarters' and bp(q, 1, 1) == 'the previous quarter'
    assert bp(q, 3, 4) == 'three of the previous four quarters (those with complete Category labels)'
    assert bp(q, 0, 4) == 'no baseline' and bp(m, 12, 12) == 'the previous 12 months'
    assert bp(m, 11, 12) == '11 of the previous 12 months (those with complete Category labels)'
    rows = [_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'higher', 1.3, 1.1, 1.5, 0.01, 4,
                           True, 'watch_higher'),
            _report_change('fleet', 'Fleet', 'group|Door', 'Door', 'higher', 1.5, 1.2, 1.9, 0.001, 3, True, 'higher'),
            _report_change('model', 'MV-2.0', 'group|Door', 'Door', 'watch_higher', 1.4, 1.05, 1.9, 0.1, 3, True,
                           'watch_higher')]
    R, REP = _report_run(rows, label_ok=[False] + [True] * 10)
    assert R.dropped == ['2025 Q1'] and 'leave out 2025 Q1 (Category labels incomplete)' in R.defs(issues=True)[2]
    assert '2025 Q1 is left out of issue-level baselines (Category labels incomplete).' in R.data_notes()
    door = R.flags[R.flags.issue_key == 'group|Door'].iloc[0]
    item = R.change_item(door)
    assert 'three of the previous four quarters (those with complete Category labels)' in item, item
    assert item.endswith('; also flagged last quarter.'), item
    line = R.fleet_line()
    assert '30% above the previous four quarters' in line and line.endswith('also on the watch list last quarter.')
    rows_html, own = REP._change_rows(R, R.flags)                  # Door first (smaller q-value), then the fleet
    assert own and rows_html[1][5] == 'the previous four quarters' and rows_html[1][-1] == \
        'yes, also on the watch list last quarter'
    assert rows_html[0][5].startswith('three of the previous four')
    assert rows_html[0][-1] == 'yes, also flagged last quarter'
    watch, _ = REP._change_rows(R, R.watch, watch=True)
    assert watch[0][-1] == 'could still be chance; also on the watch list last quarter'
    assert R.baseline_summary(R.changes) == ('the previous four quarters for all unplanned tickets; three of the '
                                             'previous four quarters (those with complete Category labels) for issues')
    assert ('1 more change is on the watch list: reported, not flagged, because it could still be chance.'
            in R.key_messages())
    full, _ = _report_run([dict(r, baseline_periods_used=4) for r in rows])     # labels complete: no extra column
    plain, own = REP._change_rows(full, full.flags)
    assert not own and len(plain[0]) == len(rows_html[0]) - 1 and full.dropped == []
    assert full.flags.iloc[0].issue == 'Door'
    assert 'above the previous four quarters' in full.change_item(full.flags.iloc[0])
    assert full.baseline_summary(None) == full.previous


def test_report_not_flagged_wording():
    """'No change was beyond normal variation' only when every tested interval includes no change; otherwise the
    report says nothing was flagged and how many changes with intervals excluding no change could still be chance."""
    calm = [_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'no_clear_change', 1.05, 0.9, 1.2, 0.8, 4),
            _report_change('fleet', 'Fleet', 'group|Door', 'Door', 'no_clear_change', 0.95, 0.8, 1.1, 0.8, 4)]
    R, _ = _report_run(calm)
    assert R.none_flagged() == ('No change in 2026 Q1 was beyond normal quarter-to-quarter variation (2 issue and '
                                'breakdown cells tested).')
    many = calm + [_report_change('fleet', 'Fleet', 'group|Electronics', 'Electronics', 'no_clear_change', 0.7, 0.55,
                                  0.9, 0.24, 4),
                   _report_change('family', 'alEx', 'group|Door', 'Door', 'no_clear_change', 0.88, 0.8, 0.97, 0.3, 4)]
    R, _ = _report_run(many)
    assert R.beyond() == (1, 1, 0)
    text = R.none_flagged()
    assert text.startswith('No change in 2026 Q1 was flagged (a flag needs a q-value below 0.05 after correcting for 4 '
                           'tested cells, and a change of at least 20%); 1 change with an interval excluding no change '
                           'could still be chance;'), text
    assert 'beyond normal variation' not in text and 'was under the 20% practical threshold' in text


def test_report_not_flagged_charts():
    """With no flag but changes whose intervals exclude no change, the chart titles say nothing was flagged and name
    what could still be chance; the changes chart's legend says 'Not flagged' and its subtitle counts the cells it
    leaves out."""
    from ipa_trends import style as STYLE
    S = STYLE.load()
    if S is None:
        return
    rows = [_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'no_clear_change', 1.05, 0.9, 1.2, 0.8, 4),
            _report_change('fleet', 'Fleet', 'group|Electronics', 'Electronics', 'no_clear_change', 0.7, 0.55, 0.9,
                           0.24, 4),
            _report_change('model', 'MV-2.0', 'group|Door', 'Door', 'no_clear_change', 1.5, 1.1, 2.0, 0.3, 4)]
    R, REP = _report_run(rows)
    import contextlib
    import io
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):    # save() prints the path
        groups = REP.chart_group_trends(S, R, Path(d) / 'groups.png')
        changes = REP.chart_changes(S, R, Path(d) / 'changes.png')
    assert groups == 'No request group was flagged in 2026 Q1; Electronics (-30%) could still be chance', groups
    assert changes == 'No change in 2026 Q1 was flagged; 2 changes could still be chance', changes
    texts = [t for drawn in S.TEXTS.values() for t in drawn]
    assert 'Not flagged' in texts and not any('No clear change' in t for t in texts)
    assert any('1 of the 2 changes that could still be chance is in a cell not drawn here' in t for t in texts)


def test_report_forest_rows():
    """The changes chart lists fleet-level flags first and keeps a row of each flagged direction its title counts."""
    head = [_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'no_clear_change', 1.0, 0.9, 1.1, 0.9, 4)]
    up = [_report_change('install_cohort', str(2010 + i), 'group|Door', 'Door', 'higher', 1.6, 1.3, 2.0,
                         0.001 * (i + 1), 4) for i in range(16)]
    fleet_down = _report_change('fleet', 'Fleet', 'cat|Electronics|Computer Board', 'Computer Board', 'lower', 0.5,
                                0.35, 0.75, 0.04, 4)
    R, REP = _report_run(head + up + [fleet_down])
    h, extra, hidden = REP._forest_rows(R)
    assert len(h) == 1 and len(extra) == REP.MAX_FOREST_ROWS - 1 and hidden == 17 - len(extra)
    assert extra.iloc[0].issue == 'Computer Board'                 # fleet-level first, though its q-value is larger
    assert extra.attrs['forced'] == []                             # ... so it is among the strongest rows anyway
    far_down = dict(fleet_down, stratum_dim='model', stratum='MV-2.0', q_value=0.049)
    R, REP = _report_run(head + up + [far_down])
    _, extra, hidden = REP._forest_rows(R)
    assert len(extra) == REP.MAX_FOREST_ROWS - 1 and 'lower' in set(extra.status) and hidden == 3
    assert list(extra.q_value) == sorted(extra.q_value)            # still strongest first
    assert extra.attrs['forced'] == ['lower']                      # kept for the title, not for its strength


def test_report_history_note_for_back_runs():
    """A back-run's time charts end at its own period: the note says the later periods are left out, not earlier."""
    from types import SimpleNamespace
    from ipa_trends import report as REP
    def note(before, after):
        R = SimpleNamespace(hidden_periods=before + after, hidden_before=before, hidden_after=after,
                            labels=['2024 Q1', '2025 Q1'], plural='quarters', noun='quarter')
        return REP._Run.history_note(R)
    assert note(0, 0) == ''
    assert note(2, 0) == 'Quarters before 2024 Q1 are not shown (HISTORY_MONTHS); rates.csv holds every quarter.'
    assert note(0, 6) == ('Quarters after 2025 Q1 are not shown (a back-run reports as of 2025 Q1); rates.csv holds '
                          'every quarter.')
    assert 'before 2024 Q1 (HISTORY_MONTHS) and after 2025 Q1' in note(2, 6)


def test_report_history_and_cohort_rule():
    """HISTORY_MONTHS limits the time charts' axis but always keeps the baseline and latest periods; the cohort rule
    text follows the parameters and never claims that a peak rules out every age effect."""
    rows = [_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'no_clear_change', 1.0, 0.9, 1.1, 0.9, 4)]
    R, _ = _report_run(rows, history=None, latest=9)               # default 24 months: 2025 Q4 to 2027 Q3
    assert R.labels[0] == '2025 Q4' and len(R.labels) == 8 and R.hidden_periods == 3
    assert R.labels[R.latest_pos] == '2027 Q2' and [R.labels[i] for i in R.baseline_pos][0] == '2026 Q2'
    assert R.history_note() == 'Quarters before 2025 Q4 are not shown (HISTORY_MONTHS); rates.csv holds every quarter.'
    R, _ = _report_run(rows, history=12, latest=6)                 # 12 months, but the baseline starts in 2025 Q3
    assert R.labels[0] == '2025 Q3' and R.hidden_periods == 2 and R.baseline_pos == [0, 1, 2, 3]
    assert R.labels[R.latest_pos] == '2026 Q3' and R.status[-1] == 'in_progress'
    assert len(R.series('fleet', 'all')) == len(R.labels) == 9 and len(R.series('fleet', 'all', every=True)) == 11
    assert 'ok' not in R.series('fleet', 'all').columns and list(R.series('fleet', 'all').label) == R.labels
    R, _ = _report_run(rows, history=60)
    assert R.hidden_periods == 0 and R.history_note() == ''
    for form in ('full', 'definition', 'lede', 'short'):
        text = R.cohort_rule(form)
        assert '1.5x the rest of the fleet' in text and '1.25x both newer and older installs' in text, form
        assert 'cannot produce' not in text and 'same age' in text and '0.05' in text, form
        assert 'Benjamini-Hochberg-corrected largest' in text, form
    full = R.cohort_rule('full')
    assert 'rises or falls steadily with machine age' in full and 'wear-out window' in full and '24 months' in full
    assert 'still filling up' in full and 'largest p-value' in full and '12 months of final quarters' in full
    R6, _ = _report_run(rows, MIN_CONTRAST=0.6, Q_CUT=0.01, WATCH_Q=0.1)
    assert '1.6x the rest of the fleet and at least 1.3x both' in R6.cohort_rule('full')
    assert 'below 0.01' in R6.cohort_rule('lede')
    assert 'for the fleet and by install cohort only, the Categories' in R.method_items()[0]
    assert 'nine analysed groups' in R.group_definition() and 'Not categorised' in R.group_definition()


def test_report_same_age_note():
    """The cohort section says whether this run's final history is long enough for the same-age check, for all
    unplanned tickets and for issues (whose periods need complete Category labels)."""
    rows = [_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'no_clear_change', 1.0, 0.9, 1.1, 0.9, 4)]
    cc = pd.DataFrame({'issue_key': ['all', 'group|Door'], 'issue_level': ['all', 'group'],
                       'issue': ['All unplanned tickets', 'Door'], 'install_cohort': ['2022', '2022'],
                       'status': ['no_clear_difference'] * 2, 'eligible': [True, True], 'crude_ratio': [1.1, 1.2],
                       'window_periods': [4, 4]})
    R, REP = _report_run(rows, cc)                                 # 15 months: 2025 Q1 to 2026 Q1
    assert R.history_months() == {'all': 15, 'labels': 15}
    assert R.same_age_note() == R.same_age_note(gaps_only=True) == (
        'This run has only 15 months of final history, so the same-age check does not apply yet: a peak could still '
        'reflect machine age (a wear-out window).')
    R, _ = _report_run(rows, cc, latest=9)                         # 30 months: 2025 Q1 to 2027 Q2
    assert R.same_age_note() == 'This run has 30 months of final history, so the same-age check applies.'
    assert R.same_age_note(gaps_only=True) == '' and REP.SAME_AGE_HISTORY_MONTHS == 24
    R, _ = _report_run(rows, cc, latest=9, label_ok=[False] * 3 + [True] * 8)
    assert R.history_months() == {'all': 30, 'labels': 21}
    assert R.same_age_note().startswith('This run has 30 months of final history, but only 21 with complete Category '
                                        'labels, so for issues the same-age check does not apply yet')
    R.facts['cohorts']['history_months'] = {'all': 33, 'labels': 30}    # the cohorts' own figures come first
    assert R.same_age_note() == 'This run has 33 months of final history, so the same-age check applies.'
    R, _ = _report_run(rows, cc.iloc[:1], latest=9, label_ok=[False] * 3 + [True] * 8)   # no issue rows
    assert R.same_age_note(gaps_only=True) == ''
    # a cohort item names the row's own window: the engine's sentence when it does, else the same facts
    row = {'issue': 'Touchscreen', 'install_cohort': '2023', 'rate_per_100': 1.64, 'crude_ratio': 2.8,
           'newer_ratio': 2.75, 'older_ratio': 2.8, 'same_age_ratio': 2.0, 'position': 'interior',
           'window_label': '2026 Q1 to 2026 Q3', 'sentence': 'Touchscreen, 2023 installs: over 2025 Q4 to 2026 Q3.'}
    item = next(pd.DataFrame([row]).itertuples())
    assert R.cohort_item(item) == ('Touchscreen, 2023 installs: 1.64 per 100 installed machine-months over 2026 Q1 '
                                   'to 2026 Q3, 2.8x the rest of the fleet (2.8x newer installs, 2.8x older installs).')
    item = next(pd.DataFrame([dict(row, sentence='Touchscreen over 2026 Q1 to 2026 Q3.')]).itertuples())
    assert R.cohort_item(item) == 'Touchscreen over 2026 Q1 to 2026 Q3.'


def test_report_data_quality_gate():
    """The data-quality chart draws and counts the run's own Category gate (label_ok), not MAX_BLANK_CATEGORY_SHARE."""
    from ipa_trends import style as STYLE
    S = STYLE.load()
    if S is None:
        return
    rows = [_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'no_clear_change', 1.0, 0.9, 1.1, 0.9, 4)]
    blank = [0.06, 0.07, 0.04, 0.03, 0.065, 0.12, 0.04, 0.03, 0.04, 0.03, 0.30]     # above 5% but under 8.3% in five
    ok = [b <= 0.083 for b in blank]
    R, REP = _report_run(rows, label_ok=ok, history=60)
    R.dq = pd.DataFrame({'period_key': list(R.periods.period_key), 'open_share': 0.0, 'blank_category_share': blank,
                         'unlisted_share': 0.01, 'label_ok': ok})
    import contextlib
    import io
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):    # save() prints the path
        title = REP.chart_data_quality(S, R, Path(d) / 'dq.png')
    assert title == '1 quarter had too many blank Categories for issue-level tests', title     # the in-progress one
    texts = [t for drawn in S.TEXTS.values() for t in drawn]                                 # is not counted
    assert any('5% or twice the typical share (8.3% in this run)' in t for t in texts), texts


# ------------------------------------------------------------------------------------------------ inputs
def _workbook(path, header, rows, sheet='ipa_repair cases', title_rows=()):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for r in title_rows:
        ws.append(r)
    ws.append(header)
    for r in rows:
        ws.append(r)
    wb.save(path)


def test_unmapped_combinations_count_only_unmapped_tickets():
    """With nothing unmapped (IPA's reference export), no combination and no ticket is counted: assigning columns from
    the whole table to the empty selection used to restore the whole table's index and count every ticket (R7)."""
    t = pd.DataFrame({'trouble_code': ['Door', 'Door', None, 'Network'], 'category': ['Latch', None, 'X', 'Y'],
                      'unmapped': [False] * 4}, index=[10, 11, 12, 13])
    none = INP.unmapped_combinations(t)
    assert none.empty and list(none.columns) == ['trouble_code', 'category', 'tickets']
    t['unmapped'] = [False, True, True, True]
    some = INP.unmapped_combinations(t)
    from ipa_trends.definitions import followups_copy as FU
    assert some.tickets.sum() == 3 and len(some) == 3 and ('Door', FU.BLANK) in set(zip(some.trouble_code,
                                                                                        some.category))


def test_planned_codes_read_through_spelling_and_aliases():
    """A planned-work Trouble Code written another way ('Preventive Maintenance', other case, spacing or punctuation)
    is read as the code CASE_VIEWS names, so planned work stays out of the unplanned tickets, and W28 counts the
    rows; a rename no spelling rule recognises is classified through TROUBLE_CODE_ALIASES, before the views run."""
    assert INP.PLANNED_CODES == ('Preventative Maintenance', 'Installation')        # read from the verbatim views
    assert INP.code_key(' Preventive-MAINTENANCE ') == INP.code_key('Preventative Maintenance')
    assert INP.code_key('Preventive Maint.') != INP.code_key('Preventative Maintenance')
    codes = ['Preventive Maintenance', 'PREVENTATIVE  maintenance', 'installation', 'Preventative Maintenance',
             'Scheduled Maintenance', 'Preventive Maint.', 'Electronics', None]
    n = len(codes)
    frame = pd.DataFrame({'Case Number': [f'C{i}' for i in range(n)], 'Account Name': 'Fake Clinic 1',
                          'Serial #': [f'S{i}' for i in range(n)],
                          'Date/Time Opened': [dt.datetime(2026, 7, 1 + i, 9) for i in range(n)],
                          'Case Record Type': 'General Case', 'Status': 'Trouble Closed', 'Trouble Code': codes,
                          'Trouble Code Category': ['Annual', None, None, 'Annual', 'Paid PM', 'Annual', 'Touchscreen',
                                                    None], 'Trouble Reported': 'Fake text'},
                         index=pd.Index(range(2, n + 2), name='excel_row')).astype(object)
    frame = frame.where(frame.notna(), None)

    def read(aliases=None):
        w = INP.Warnings()
        t, _, _, facts, _ = INP.build_tickets(frame.copy(), {}, CFG.resolve({'TROUBLE_CODE_ALIASES': aliases or {}}),
                                              w)
        return t, facts, {x['code']: x for x in w.items}
    t, facts, w = read()
    assert list(t.service_group == 'Planned work') == [True] * 4 + [False] * 4
    assert facts['planned'] == 4 and facts['planned_codes_respelt'] == 3 and facts['unplanned'] == 4
    assert list(t.trouble_code[:3]) == ['Preventative Maintenance', 'Preventative Maintenance', 'Installation']
    assert w['W28']['message'].startswith('case export: 3 ticket(s) have a planned-work Trouble Code written another '
                                          "way ('PREVENTATIVE\\u0020\\u0020maintenance' read as 'Preventative "
                                          "Maintenance': 1; ")
    assert not w['W28']['blocking'] and 'TROUBLE_CODE_ALIASES' in w['W28']['fix']
    t, facts, w = read({'Scheduled Maintenance': 'Preventative Maintenance'})
    assert facts['planned'] == 5 and t.service_group[4] == 'Planned work' and facts['planned_codes_respelt'] == 3
    try:
        CFG.resolve({'TROUBLE_CODE_ALIASES': ['Scheduled Maintenance']})
    except ConfigError as e:
        assert e.code == 'E22' and 'TROUBLE_CODE_ALIASES' in e.message
    else:
        raise AssertionError('a list accepted as TROUBLE_CODE_ALIASES')


def test_excluded_categories_read_through_spelling_and_w28_shows_written_forms():
    """CASE_VIEWS also leaves out the Categories 'Cancelled Request' and 'Duplicate Case' (read from the views, as the
    planned-work codes are). A Category written another way ('Canceled Request', 'Duplicate case', other spacing) is
    read as the one the views name before they run, so cancelled and duplicate cases stay out of the unplanned
    tickets, and W28 lists the written forms with their Trouble Codes. W28 shows differences that do not show in
    print (a non-breaking space, a zero-width space, a doubled space), and counts rows an alias maps apart from rows
    read through the spelling rule, so R7's count stays a count of respelt planned-work codes."""
    assert INP.EXCLUDED_CATEGORIES == ('Cancelled Request', 'Duplicate Case')        # read from the verbatim views
    assert INP.code_key('Canceled  request') == INP.code_key('Cancelled Request')
    codes = ['Miscellaneous'] * 5 + ['Electronics', 'Preventative\xa0Maintenance', 'Preventive Maintenance\u200b',
                                     'Scheduled Maintenance', 'Preventive Maintenance']
    cats = ['Canceled Request', 'Duplicate case', 'cancelled  request', 'Duplicate', 'Cancelled Request',
            'Duplicate-Case', 'Annual', 'Annual', 'Annual', 'Canceled Request']
    n = len(codes)
    frame = pd.DataFrame({'Case Number': [f'C{i}' for i in range(n)], 'Account Name': 'Fake Clinic 1',
                          'Serial #': [f'S{i}' for i in range(n)],
                          'Date/Time Opened': [dt.datetime(2026, 7, 1 + i, 9) for i in range(n)],
                          'Case Record Type': 'General Case', 'Status': 'Trouble Closed', 'Trouble Code': codes,
                          'Trouble Code Category': cats, 'Trouble Reported': 'Fake text'},
                         index=pd.Index(range(2, n + 2), name='excel_row')).astype(object)
    w = INP.Warnings()
    t, _, _, facts, _ = INP.build_tickets(frame, {}, CFG.resolve(
        {'TROUBLE_CODE_ALIASES': {'Scheduled Maintenance': 'Preventive Maintenance'}}), w)
    assert list(t.service_group) == ['Cancelled request', 'Duplicate case', 'Cancelled request', 'Other recorded issue',
                                     'Cancelled request', 'Duplicate case'] + ['Planned work'] * 4
    assert list(t.unplanned) == [False] * 3 + [True] + [False] * 6
    assert (facts['planned_codes_respelt'], facts['planned_codes_aliased'], facts['excluded_categories_respelt'],
            facts['excluded_categories_aliased']) == (3, 1, 4, 0)
    msg = {x['code']: x for x in w.items}['W28']['message']
    for part in ("3 ticket(s) have a planned-work Trouble Code written another way (",
                 "'Preventative\\u00a0Maintenance' read as 'Preventative Maintenance': 1",
                 "'Preventive Maintenance\\u200b' read as 'Preventative Maintenance': 1",
                 "4 ticket(s) have a Category that CASE_VIEWS excludes written another way (",
                 "'Canceled Request' (Trouble Code Miscellaneous) read as 'Cancelled Request': 1",
                 "'Duplicate-Case' (Trouble Code Electronics) read as 'Duplicate Case': 1",
                 "'cancelled\\u0020\\u0020request' (Trouble Code Miscellaneous) read as 'Cancelled Request': 1",
                 "1 ticket(s) have a Trouble Code that TROUBLE_CODE_ALIASES maps to a planned-work code ('Scheduled "
                 "Maintenance' read as 'Preventative Maintenance': 1)"):
        assert part in msg, (part, msg)
    assert '\xa0' not in msg and '\u200b' not in msg and "'Duplicate'" not in msg


def test_case_months_include_months_without_rows():
    """The completeness check (W03) sees every month of the covered window, a month with no case rows included."""
    from ipa_trends import engine
    ts = pd.Series(pd.to_datetime(['2026-01-05', '2026-01-20', '2026-03-02', '2026-03-30', '2026-04-10']))
    m = engine.case_months(ts, pd.Timestamp('2026-01-01'), pd.Timestamp('2026-04-11'))
    assert [str(p) for p in m.index] == ['2026-01', '2026-02', '2026-03', '2026-04'] and m['2026-02'] == 0
    aware = ts.dt.tz_localize('America/New_York')
    assert engine.case_months(aware, aware.min().normalize(), aware.max().normalize() + pd.Timedelta(days=1)).equals(m)


def test_completeness_check_counts_whole_edge_months():
    """W03 judges an edge month when the window covers it whole: a DATA_END declared at a quarter's end whose last
    month has no rows is blocking (that month used to be skipped as possibly partial, and the quarter went out final
    with two months of tickets), and so is an empty first month with DATA_START on its first day. A partly covered
    edge month stays out of the monthly check and of the typical month; the edge-gap check judges it instead."""
    from ipa_trends import engine
    days = pd.date_range('2026-01-01', '2026-08-31 23:00', freq='7h')        # January to August, ~106 rows a month

    def w03(d0, d1, stamps=days):
        w = INP.Warnings()
        engine.completeness_check(pd.Series(stamps), T(d0), T(d1), w)
        return [(x['code'], x['message'], x['blocking']) for x in w.items]
    out = w03('2026-01-01', '2026-10-01')                 # DATA_END 2026-09-30, September missing
    assert len(out) == 1 and out[0][0] == 'W03' and '(2026-09)' in out[0][1] and out[0][2]
    assert w03('2026-01-01', '2026-09-01') == []          # the window ends with August: nothing is missing
    out = w03('2026-01-01', '2026-09-16')                 # September partly covered (and empty): not a month in
    assert len(out) == 1 and '(2026-09)' not in out[0][1] and out[0][2]     # the check, but the rows stop short
    assert 'the case rows stop on 2026-08-31, 15 days before DATA_END (2026-09-15' in out[0][1]
    late = days[days >= '2026-01-28']                     # January holds its last four days only
    assert w03('2026-01-28', '2026-09-01', late) == []    # a partly covered first month is not judged
    out = w03('2026-01-01', '2026-09-01', late)           # DATA_START 2026-01-01: January is covered whole
    assert len(out) == 1 and '(2026-01)' in out[0][1]
    mid = days[(days < '2026-04-01') | (days >= '2026-05-01')]
    assert '(2026-04)' in w03('2026-01-15', '2026-08-20', mid)[0][1]     # an interior month, as before


def test_completeness_check_edge_gaps():
    """W03 also blocks when the case rows stop well before a declared DATA_END (or start well after DATA_START): the
    business days in between would hold at least 30 rows at the recent usual rate, and are at least 5% of the
    business days of the reporting period they fall in. Before, a quarter cut after September 9 (30% of the month's
    rows, over the 20% bar) and a partly covered last month that is empty (ANCHOR_DATE on the 15th, or 4-4-5
    PERIOD_EDGES) went out ready, the latest period reading as a false fall. A day missing from a quarter does not
    block: it moves the quarter's rate by under 2%. It blocks a month of 20 business days or fewer, of which it is 5%,
    once it would hold 30 rows. Weekends and US federal holidays count for nothing, and an end taken from the rows
    themselves leaves no gap."""
    from ipa_trends import engine
    from pandas.tseries.holiday import USFederalHolidayCalendar
    days = pd.date_range('2024-01-01', '2026-12-31')
    business = (days.dayofweek < 5) & ~days.isin(USFederalHolidayCalendar().holidays(days[0], days[-1]))

    def series(on_business, on_other):
        n = np.where(business, on_business, on_other)
        return pd.Series(np.repeat(days.to_numpy(), n)) + pd.to_timedelta(np.arange(n.sum()) % 12 + 7, unit='h')
    usual, quiet = series(8, 2), series(40, 0)                # rows a business day / a weekend day or holiday
    fell = series(np.where(days < T('2026-06-01'), 40, 8), 0)  # 40 rows a business day, 8 from June 2026

    def grid(edges, labels=None):
        e = [T(x) for x in edges]
        return pd.DataFrame({'period_start': e[:-1], 'period_end': e[1:],
                             'label': labels or [f'{a:%Y-%m-%d}' for a in e[:-1]]})
    quarters = grid(pd.date_range('2024-01-01', '2027-01-01', freq='QS'))
    quarters['label'] = [f'{a.year} Q{(a.month - 1) // 3 + 1}' for a in quarters.period_start]
    months = grid(pd.date_range('2024-01-01', '2027-01-01', freq='MS'))

    def w03(d0, d1, since=None, until=None, stamps=usual, periods=quarters):   # rows inside the window, as passed
        w = INP.Warnings()
        engine.completeness_check(stamps[(stamps >= T(since or d0)) & (stamps < T(until or d1))], T(d0), T(d1), w,
                                  periods)
        return [(x['message'], x['blocking'], x['fix']) for x in w.items if x['code'] == 'W03']
    out = w03('2024-01-01', '2026-10-01', until='2026-09-10')            # DATA_END 2026-09-30, cut after Sep 9
    assert len(out) == 1 and out[0][1] and '(2026-09)' not in out[0][0] and 'DATA_END only to days' in out[0][2]
    assert out[0][0].startswith('the case rows stop on 2026-09-09, 21 days before DATA_END (2026-09-30; about 120 '
                                'rows expected in between, 15 of the 64 business days of 2026 Q3)'), out
    mid = grid(['2024-01-15'] + [f'{y}-{m:02d}-15' for y in (2024, 2025, 2026) for m in range(2, 13)] + ['2027-01-15'])
    out = w03('2024-01-01', '2026-09-15', until='2026-09-01', periods=mid)   # periods from the 15th, no Sep rows
    assert len(out) == 1 and 'stop on 2026-08-31, 14 days before DATA_END (2026-09-14; about 72 rows expected in ' \
                             'between, 9 of the 20 business days of 2026-08-15)' in out[0][0], out
    f445 = grid(['2024-01-01', '2026-06-28', '2026-09-27', '2026-12-27'], ['earlier', 'FY Q1', 'FY Q2'])
    out = w03('2024-01-01', '2026-09-27', until='2026-09-01', periods=f445)  # 4-4-5 edges, DATA_END 2026-09-26
    assert len(out) == 1 and 'stop on 2026-08-31, 26 days before DATA_END (2026-09-26; about 144 rows' in out[0][0]
    out = w03('2024-01-01', '2026-10-01', since='2024-01-22')            # DATA_START 2024-01-01, rows from Jan 22
    assert len(out) == 1 and 'start on 2024-01-22, 21 days after DATA_START (2024-01-01; about 104 rows' in out[0][0]
    assert w03('2024-01-01', '2026-09-10') == []                         # no DATA_END: the rows' own last day
    assert w03('2024-01-01', '2026-10-01') == []                         # the export covers DATA_END
    assert w03('2024-01-01', '2026-10-01', until='2026-09-28') == []     # 3 business days missing: about 24 rows
    assert 'about 32 rows' in w03('2024-01-01', '2026-10-01', until='2026-09-25')[0][0]          # 4: about 32
    # a period the window covers only in part is never compared: DATA_END 2026-09-29 leaves 2026 Q3 in progress, and
    # DATA_START 2024-02-15 makes 2024 Q1 partial, so stretches inside them do not block
    assert w03('2024-01-01', '2026-09-30', until='2026-09-10') == []
    assert w03('2024-02-15', '2026-10-01', since='2024-03-11') == []
    # a stretch reaching back into a period the window covers whole is judged there (2026-08 loses 10 of 21 days)
    out = w03('2024-01-01', '2026-09-30', until='2026-08-18', periods=months)
    assert len(out) == 1 and '10 of the 21 business days of 2026-08-01' in out[0][0], out
    # 40 rows a business day and none on other days: a weekend or holiday stretch never counts; one business day
    # missing (about 40 rows) blocks neither a quarter nor a month of 21 business days, only a month of 20 or fewer
    # (1 of the 19 of November 2026); two block a month (2 of 21 business days) but not a quarter (2 of 64)
    assert w03('2024-01-01', '2026-09-28', until='2026-09-26', stamps=quiet) == []   # DATA_END Sunday Sep 27
    assert w03('2024-01-01', '2026-09-08', until='2026-09-05', stamps=quiet) == []   # DATA_END Labor Day
    assert w03('2024-01-01', '2026-12-28', until='2026-12-25', stamps=quiet) == []   # DATA_END Sunday after Christmas
    for periods in (quarters, months):
        assert w03('2024-01-01', '2026-09-29', until='2026-09-26', stamps=quiet, periods=periods) == []  # to Monday
    assert w03('2024-01-01', '2026-10-01', until='2026-09-29', stamps=quiet) == []
    assert '2 of the 21 business days of 2026-09-01' in w03('2024-01-01', '2026-10-01', until='2026-09-29',
                                                            stamps=quiet, periods=months)[0][0]
    assert w03('2024-01-01', '2026-12-01', until='2026-11-30', stamps=quiet) == []   # DATA_END Monday Nov 30
    assert w03('2024-01-01', '2026-12-01', until='2026-11-30', stamps=quiet, periods=months)[0][0].startswith(
        'the case rows stop on 2026-11-27, 3 days before DATA_END (2026-11-30; about 40 rows expected in between, '
        '1 of the 19 business days of 2026-11-01)')
    assert 'about 160 rows' in w03('2024-01-01', '2026-10-01', until='2026-09-25', stamps=quiet)[0][0]
    # the rate is the recent one: after a fall from 40 to 8 rows a business day, 4 days missing expect about 32 rows
    out = w03('2024-01-01', '2026-10-01', until='2026-09-25', stamps=fell)
    assert len(out) == 1 and 'about 32 rows expected in between, 4 of the 64 business days of 2026 Q3' in out[0][0]
    aware = usual.dt.tz_localize('America/New_York')
    out = w03(T('2024-01-01', tz='America/New_York'), T('2026-10-01', tz='America/New_York'), stamps=aware,
              until=T('2026-09-10', tz='America/New_York'),
              periods=quarters.assign(period_start=quarters.period_start.dt.tz_localize('America/New_York'),
                                      period_end=quarters.period_end.dt.tz_localize('America/New_York')))
    assert len(out) == 1 and 'stop on 2026-09-09, 21 days before DATA_END (2026-09-30' in out[0][0]
    assert '15 of the 64 business days of 2026 Q3' in out[0][0]


def test_reader_tolerances():
    d = Path(tempfile.mkdtemp())
    header = INP.CASE_REQUIRED
    row = ['C1', 'Fake Clinic 1', 'S1', dt.datetime(2026, 1, 5, 9, 30), 'General Case', 'Trouble Closed', 'Network',
           'Firewall', 'text']
    _workbook(d / 'a.xlsx', ['  case number '] + header[1:], [row, [None] * 9, ['Generated By: Fake'] + [None] * 8],
              title_rows=[['Report title'], ['As of today']])
    w = INP.Warnings()
    fr, meta = INP.read_sheet(d / 'a.xlsx', 'ipa_repair cases', INP.CASE_REQUIRED, INP.CASE_OPTIONAL, INP.CASE_KNOWN,
                              {}, w, 'case export')
    assert meta['header_row'] == 3 and len(fr) == 1 and meta['non_data_rows'] == 1 and meta['blank_rows'] == 1
    renamed = ['Case Number', 'Account Name', 'Serial #', 'Date/Time Opened', 'Case Record Type', 'Status',
               'Trouble Code', 'Trouble Code Cat.', 'Trouble Reported']
    _workbook(d / 'b.xlsx', renamed, [row])
    try:
        INP.read_sheet(d / 'b.xlsx', 'ipa_repair cases', INP.CASE_REQUIRED, INP.CASE_OPTIONAL, INP.CASE_KNOWN, {},
                       INP.Warnings(), 'case export')
    except InputError as e:
        assert e.code == 'E03' and "COLUMN_ALIASES = {'Trouble Code Cat.': 'Trouble Code Category'}" in e.message
        assert 'Fake Clinic' not in e.text()
    else:
        raise AssertionError
    fr, _ = INP.read_sheet(d / 'b.xlsx', 'ipa_repair cases', INP.CASE_REQUIRED, INP.CASE_OPTIONAL, INP.CASE_KNOWN,
                           {'Trouble Code Cat.': 'Trouble Code Category'}, INP.Warnings(), 'case export')
    assert 'Trouble Code Category' in fr.columns
    _workbook(d / 'c.xlsx', header, [row], sheet='Report 1')
    w = INP.Warnings()
    INP.read_sheet(d / 'c.xlsx', 'ipa_repair cases', INP.CASE_REQUIRED, INP.CASE_OPTIONAL, INP.CASE_KNOWN, {}, w,
                   'case export')
    assert any(x['code'] == 'W18' for x in w.items)
    (d / 'old.xls').write_bytes(b'not a zip')
    try:
        INP.read_sheet(d / 'old.xls', 's', [], [], [], {}, INP.Warnings(), 'case')
    except InputError as e:
        assert e.code == 'E01' and '.xls' in e.message


def test_dates_as_text():
    s = pd.Series(['11/21/2025 7:11 AM', '01/02/2026 1:05 PM', None, '12/31/2025 11:59 PM'])
    out, f = INP.parse_dates(s, 'Date/Time Opened', 'case')
    assert out[0] == T('2025-11-21 07:11') and out[1] == T('2026-01-02 13:05') and pd.isna(out[2])
    assert out[3] == T('2025-12-31 23:59') and f['format'] == '%m/%d/%Y %I:%M %p'
    mixed = pd.Series(['13/04/2027 10:00', '04/13/2027 10:00'])
    try:
        INP.parse_dates(mixed, 'Date/Time Opened', 'case')
    except InputError as e:
        assert e.code == 'E05'
    else:
        raise AssertionError('mixed day-first and month-first dates accepted')
    tz, f = INP.parse_dates(pd.Series(['2026-01-05T14:30:00Z']), 'Date/Time Opened', 'case')
    assert tz[0] == T('2026-01-05 09:30') and f['tz_converted'] == 1         # UTC -> US Eastern (EST)
    bad = pd.Series(['not a date'])
    try:
        INP.parse_dates(bad, 'Date/Time Opened', 'case')
    except InputError as e:
        assert e.code == 'E05' and 'not a date' not in e.text()
    else:
        raise AssertionError


def test_clock_conversion():
    w = INP.Warnings()
    s = pd.Series(pd.to_datetime(['2026-03-31 23:30', '2026-11-01 01:30']))
    out, amb = INP.to_eastern(s, 'America/Chicago', w)
    assert out[0] == T('2026-04-01 00:30') and amb == 1         # 23:30 Central on 31 Mar is Q2 in Eastern


def test_closed_only_check():
    """W26 looks at every ticket opened in the 14 days before the export, whatever DATA_END says: none open among 30
    or more is blocking; one open, fewer than 30, or only older tickets (an earlier DATA_END) is not."""
    from ipa_trends.engine import closed_only_check
    ex = T('2026-11-15')

    def codes(opened, open_flags):
        w = INP.Warnings()
        closed_only_check(pd.DataFrame({'ts': pd.to_datetime(opened), 'is_open': open_flags}), ex, w)
        return [(x['code'], x.get('blocking')) for x in w.items]
    recent = list(pd.date_range('2026-11-02 09:00', periods=40, freq='7h'))     # 2 to 13 Nov
    assert codes(recent, [False] * 40) == [('W26', True)]
    assert codes(recent, [False] * 39 + [True]) == []
    assert codes(recent[:29], [False] * 29) == []
    older = list(pd.date_range('2026-09-01', periods=200, freq='5h'))           # before DATA_END = 30 Sep
    assert codes(older + recent[:10], [False] * 210) == []
    assert codes(recent + [ex + pd.Timedelta(hours=8)], [False] * 41)[0] == ('W26', True)     # the export day counts


# ------------------------------------------------------------------------------------------------ failures, publishing
def test_exit_codes_follow_the_codes():
    """Every code is raised with the class whose exit code the README documents: 1 for C and P codes, 2 for E01-E31
    (inputs, parameters, the output folder), 3 for E99. E30 and E31 are OutputErrors."""
    from ipa_trends import errors as ERR
    codes = ('E01', 'E10', 'E22', 'E25', 'E30', 'E31', 'C01', 'P01', 'E99', 'E1', 'X01', None)
    assert [ERR.exit_code_for(c) for c in codes] == [2, 2, 2, 2, 2, 2, 1, 1, 3, 3, 3, 3]
    classes = {c.__name__: c for c in (ERR.TrendsError, ERR.ConfigError, ERR.InputError, ERR.OutputError,
                                        ERR.CheckError, ERR.PrivacyError)}
    seen = set()
    for p in (TRENDS / 'ipa_trends').rglob('*.py'):
        for cls, code in re.findall(r"(\w+Error)\(\[?\(?'([ECP]\d{2})'", p.read_text(encoding='utf-8')):
            if cls in classes:
                seen.add(code)
                assert classes[cls].exit_code == ERR.exit_code_for(code), (p.name, cls, code)
    assert {'E01', 'E10', 'E20', 'E22', 'E30', 'E31', 'C01', 'P01', 'E99'} <= seen, sorted(seen)
    assert ERR.NotebookError('E10', 'E10: x').exit_code == 2 and ERR.NotebookError('E99', 'E99: x').exit_code == 3
    assert [ERR.stage_for(c) for c in ('E05', 'E22', 'E30', 'C01', 'P01', 'E99')] == [
        'inputs', 'parameters', 'publish', 'checks', 'privacy scan', 'run']


def test_failure_record():
    """failed/<stamp>/error.txt holds the code, stage and exit code, never the message (it can name local paths);
    nothing is written for E31, or inside a git work tree that does not ignore OUTPUT_DIR."""
    import shutil
    from ipa_trends import __version__
    from ipa_trends import publish as PUB
    from ipa_trends.errors import OutputError
    d = Path(tempfile.mkdtemp())
    e = InputError('E01', 'no case export matches /home/someone/IPA_CaseHistory_*.xlsx', 'save it')
    path, note = PUB.record_failure(d / 'out', e)
    assert path.read_text() == f'code: E01\nstage: inputs\nexit_code: 2\npackage_version: {__version__}\n'
    assert path.parent.parent == d / 'out' / 'failed' and str(path) in note
    again, _ = PUB.record_failure(d / 'out', e)
    assert again != path and again.exists() and path.exists()          # a second failure keeps the first record
    nb = d / 'executed.ipynb'
    nb.write_text('{}')
    path, note = PUB.record_failure(d / 'out', e, files={'executed_notebook.ipynb': nb})
    assert (path.parent / 'executed_notebook.ipynb').exists() and 'with executed_notebook.ipynb' in note
    assert PUB.record_failure(d / 'e31', OutputError('E31', 'x'))[0] is None and not (d / 'e31').exists()
    if shutil.which('git'):
        repo = d / 'repo'
        repo.mkdir()
        subprocess.run(['git', 'init', '-q', str(repo)], check=True, capture_output=True)
        path, note = PUB.record_failure(repo / 'out', e)
        assert path is None and 'git repository' in note and not (repo / 'out').exists()
        (d / 'stage').mkdir()
        (d / 'stage' / 'manifest.json').write_text('{}')
        try:
            PUB.place_run(d / 'stage', repo / 'out', 'r1')
        except OutputError as e31:
            assert e31.code == 'E31' and e31.exit_code == 2 and not (repo / 'out').exists()
        else:
            raise AssertionError('no E31')
        (repo / '.gitignore').write_text('out/\n')
        assert PUB.record_failure(repo / 'out', e)[0] is not None


def test_failures_are_recorded_with_exit_codes():
    """An input error stops a publishing run with exit 2 and a failure record, from the engine and the command line;
    a parameter problem is recorded when OUTPUT_DIR can still be read; a run that does not publish writes nothing."""
    import contextlib
    import io
    from ipa_trends import cli, engine
    d = Path(tempfile.mkdtemp())
    p = {'CASE_EXPORTS': str(d / 'missing' / '*.xlsx'), 'OUTPUT_DIR': str(d / 'out')}
    for publish in (False, True):
        try:
            engine.run(p, publish=publish, verbose=False)
        except InputError as e:
            assert e.code == 'E01' and e.stage == 'inputs' and e.exit_code == 2
            record = e.failure_record
        else:
            raise AssertionError('no E01')
        assert (record is not None) == publish and (d / 'out').exists() == publish
    assert record[0].read_text().startswith('code: E01\nstage: inputs\nexit_code: 2\n')
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = cli.main(['run', '--set', f'CASE_EXPORTS={d}/missing/*.xlsx', '--set', f'OUTPUT_DIR={d}/cli'])
    assert rc == 2 and len(list((d / 'cli' / 'failed').glob('*/error.txt'))) == 1 and 'Failure record' in err.getvalue()
    with contextlib.redirect_stderr(io.StringIO()):
        rc = cli.main(['run', '--set', 'RERUN_FREQUENCY=weekly', '--set', f'OUTPUT_DIR={d}/cfg'])
    rec = next((d / 'cfg' / 'failed').glob('*/error.txt')).read_text()
    assert rc == 2 and rec.startswith('code: E20\nstage: parameters\nexit_code: 2\n')
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = cli.main(['run', '--params', str(d / 'missing.yaml')])
    assert rc == 2 and 'no failure record was written: OUTPUT_DIR could not be read' in err.getvalue()


def test_private_log():
    """An unexpected error's traceback goes to a new 0600 file in this user's 0700 folder; when that cannot be
    written, E99 says so and still never shows the exception's message (exit 3 on the command line)."""
    import contextlib
    import io
    import os
    import shutil
    import stat
    from ipa_trends import cli, engine
    leak = "could not convert string to float: 'Fake Memorial Hospital 017'"
    d = Path(tempfile.mkdtemp())
    saved, umask = tempfile.tempdir, os.umask(0o022)
    tempfile.tempdir = str(d)

    def boom(args):
        raise ValueError(leak)
    real = cli.cmd_next_runs
    try:
        try:
            boom(None)
        except ValueError as e:
            err = engine.unexpected(e, 'analysis')
        assert err.code == 'E99' and err.exit_code == 3 and leak not in err.text() and 'private log' in err.text()
        assert 'during analysis, in test_units.' not in err.text()            # only frames of the package are named
        log = next(d.glob('ipa_trends_logs_*/*.log'))
        assert leak in log.read_text()
        if os.name == 'posix':
            assert stat.S_IMODE(log.stat().st_mode) == 0o600 and stat.S_IMODE(log.parent.stat().st_mode) == 0o700
            assert log.parent.name == f'ipa_trends_logs_{os.getuid()}'
        shutil.rmtree(log.parent)
        log.parent.write_text('a file where the log folder should be')
        cli.cmd_next_runs = boom
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            rc = cli.main(['next-runs'])
        assert rc == 3 and 'could not be saved' in out.getvalue() and 'Fake Memorial' not in out.getvalue()
    finally:
        cli.cmd_next_runs = real
        tempfile.tempdir = saved
        os.umask(umask)


def test_latest_swap_survives_a_lock():
    """latest/ is replaced as a whole. A lock while swapping (os.replace refused, as on Windows while Excel holds a
    file), or a full disk, leaves it exactly as it was, with no latest.new/, latest.old/ or .partial file left (E30,
    exit 2); if latest/ cannot even be put back, E30 says where the previous run is. A clean run then replaces
    latest/ whole, its manifest.json last."""
    import os
    from ipa_trends import publish as PUB
    from ipa_trends.errors import OutputError
    d = Path(tempfile.mkdtemp())

    def staged(name, files):
        for rel, text in files.items():
            (d / name / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / name / rel).write_text(text)
        return d / name
    one = staged('one', {'rates.csv': '1', 'unmapped.csv': '1', 'charts/a.png': '1', 'manifest.json': '1'})
    two = staged('two', {'rates.csv': '2', 'charts/b.png': '2', 'manifest.json': '2'})
    out, latest = d / 'out', d / 'out' / 'latest'

    def state(folder=latest):
        return {p.relative_to(folder).as_posix(): p.read_text() for p in folder.rglob('*') if p.is_file()}
    assert PUB.place_run(one, out, 'run1') == out / 'runs' / 'run1'
    first = state()
    assert first == {'rates.csv': '1', 'unmapped.csv': '1', 'charts/a.png': '1', 'manifest.json': '1'}
    real, waits = os.replace, PUB.RETRY_WAITS
    PUB.RETRY_WAITS = ()
    lock, full, eio = PermissionError(13, 'in use'), OSError(28, 'No space left on device'), OSError(5, 'I/O error')
    locks = [('moving latest/ aside', lambda src, dst: Path(src) == latest, 'latest/ was not updated', lock),
             ('moving latest.new/ in', lambda src, dst: Path(src).name.startswith('latest.new'),
              'latest/ was not updated', lock),
             ('a file in runs/', lambda src, dst: Path(dst) == out / 'runs' / 'run3' / 'rates.csv',
              'latest/ was not updated', lock),
             # any other failure to write OUTPUT_DIR is E30 as well, with the system's reason
             ('a full disk in runs/', lambda src, dst: Path(dst) == out / 'runs' / 'run3' / 'rates.csv',
              'No space left on device. latest/ was not updated', full),
             ('a full disk in latest.new/', lambda src, dst: Path(dst).parent.name.startswith('latest.new'),
              'No space left on device. latest/ was not updated', full),
             ('an I/O error moving latest.new/ in', lambda src, dst: Path(src).name.startswith('latest.new'),
              'I/O error. latest/ was not updated', eio),
             ('putting latest/ back as well', lambda src, dst: Path(src).name.startswith(('latest.new', 'latest.old')),
              'latest/ is missing: the previous run is in latest.old-', lock),
             ('the manifest, copied into latest/ last', lambda src, dst: Path(dst) == latest / 'manifest.json',
              'latest/ holds this run without its manifest', lock)]
    try:
        for what, locked, says, exc in locks:
            def replace(src, dst, *a, **k):
                if locked(src, dst):
                    raise exc
                return real(src, dst, *a, **k)
            os.replace = replace
            try:
                PUB.place_run(two, out, 'run3' if 'runs' in what else 'run2')
            except OutputError as e:
                assert e.code == 'E30' and e.exit_code == 2 and says in e.message, (what, e.message)
            else:
                raise AssertionError(f'no E30 when {what}')
            finally:
                os.replace = real
            assert not list(out.rglob('*.partial')), what
            if 'back' in what:
                assert [state(o) for o in out.glob('latest.old*')] == [first] and not latest.exists()
            elif 'manifest' in what:                                    # no manifest: --only-if-new runs again
                assert state() == {'rates.csv': '2', 'charts/b.png': '2'} and not list(out.glob('latest.old*'))
            else:
                assert state() == first and sorted(p.name for p in out.iterdir()) == [PUB.LOCK_NAME, 'latest',
                                                                                      'runs'], what
        assert state(out / 'runs' / 'run2') == state(two)                # the run folder itself was published
    finally:
        os.replace, PUB.RETRY_WAITS = real, waits
    calls = []

    def spy(src, dst, *a, **k):
        calls.append((Path(src).name, Path(dst).relative_to(out).as_posix()))
        return real(src, dst, *a, **k)
    os.replace = spy
    try:
        PUB.place_run(two, out, 'run2')
    finally:
        os.replace = real
    assert state() == {'rates.csv': '2', 'charts/b.png': '2', 'manifest.json': '2'}
    assert sorted(p.name for p in out.iterdir()) == [PUB.LOCK_NAME, 'latest', 'runs']      # the lock file stays
    # latest/ is swapped as a folder, and its manifest.json arrives last, as a new file (a flow watches it)
    aside = next(i for i, c in enumerate(calls) if c[0] == 'latest' and c[1].startswith('latest.old-'))
    moved_in = next(i for i, c in enumerate(calls) if c[0].startswith('latest.new-') and c[1] == 'latest')
    assert aside < moved_in < len(calls) - 1
    assert calls[-1] == ('manifest.json.partial', 'latest/manifest.json')
    assert not [c for c in calls if c[1].startswith('latest.new') and c[1].endswith('/manifest.json')]


def _published(P, real, label='2026 Q3', warnings=(), models=('LVD-Remote-2.0',), case='a'):
    """publish.publish() on a hand-made run (nothing is read): every table is empty except strata.csv, which lists
    `models`; `case` stands for the case export's bytes (another value, another run_id)."""
    from types import SimpleNamespace
    from ipa_trends import publish as PUB
    inputs = {'case_export': {'file': 'IPA_CaseHistory_2026-11-15.xlsx', 'sha256': case * 64},
              'equipment_lists': [{'file': 'IPA_Active_Equipment_list_2026-11-14.xlsx', 'sha256': 'b' * 64,
                                   'snapshot_date': '2026-11-14'}]}
    run = SimpleNamespace(params=P.public(), summary={'latest_label': label}, warnings=list(warnings), checks=[],
                          tables={'strata': pd.DataFrame({'stratum_dim': 'model', 'member': list(models)})},
                          facts={'inputs': inputs, 'data_window': ['2024-01-01', '2026-11-14'],
                                 'extracted_at': '2026-11-15', 'extracted_at_source': 'parameter'})
    return PUB.publish(run, {'real': real}, P, out=lambda *a, **k: None)


def test_runs_not_ready_to_distribute_leave_latest_alone():
    """Only a run ready to distribute (a final period, no blocking warning) replaces latest/, the dashboard feed. A run
    that is not ready goes to runs/<run_id>/ only, like a back-run, and latest/ keeps the last ready run; the manifest,
    the console and the email say so, naming its run folder; when a run is both, not being ready is named first.
    (run_tests.py publishes a missing-month export.)"""
    import contextlib
    import io
    import json
    from types import SimpleNamespace
    from ipa_trends import cli
    from ipa_trends import publish as PUB
    d = Path(tempfile.mkdtemp())
    P = CFG.resolve({'OUTPUT_DIR': str(d / 'out'), 'MAKE_CHARTS': False, 'MAKE_REPORT': False})
    real = PRIV.real_sets({'Fake Memorial Hospital 017'}, set(), set(), {})
    latest = d / 'out' / 'latest'

    def state():
        return {p.relative_to(latest).as_posix(): p.read_bytes() for p in latest.rglob('*') if p.is_file()}
    first = _published(P, real)
    kept = state()
    assert first['latest_dir'] == latest and json.loads(kept['manifest.json'])['run_id'] == first['run_id']
    missing = {'code': 'W03', 'message': 'the month 2025-11 has no case rows', 'blocking': True}
    for label, warnings, case in (('2026 Q3', [missing], 'c'), (None, [], 'd')):        # blocked; no final period
        held = _published(P, real, label, warnings, case=case)
        man = json.loads((held['run_dir'] / 'manifest.json').read_text())
        assert state() == kept, 'latest/ was replaced by a run that is not ready to distribute'
        note = f"not ready to distribute: latest/ was not changed; the files are in runs/{held['run_id']}/"
        assert held['latest_dir'] is None and held['latest_note'] == note
        assert (held['run_dir'] / 'rates_final.csv').exists()
        assert (man['distribution_ready'], man['replaces_latest'], man['latest_note']) == (False, False, note), man
    again = _published(P, real, case='e')                       # a ready run replaces latest/ again
    assert json.loads(state()['manifest.json'])['run_id'] == again['run_id'] != first['run_id']
    assert json.loads(state()['manifest.json'])['replaces_latest'] is True

    def result(label='2026 Q3', *blocking):
        return SimpleNamespace(summary={'latest_label': label}, warnings=[{'code': 'W20', 'blocking': False}] + [
            {'code': c, 'blocking': True} for c in blocking])
    assert PUB.distribution_ready(result()) and not PUB.distribution_ready(result('2026 Q3', 'W03'))
    assert not PUB.distribution_ready(result(None))                       # no final period: rates only
    held = 'not ready to distribute: latest/ was not changed; the files are in runs/r1/'
    assert [PUB.latest_note(latest, ready, 'r1') for latest, ready in ((True, True), (False, False), (False, True))] \
        == [None, held, 'a back-run: latest/ was not changed']
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        cli._print_result(SimpleNamespace(summary={}, warnings=[], paths={
            'run_dir': '/x/runs/r1', 'latest_dir': None, 'distribution_ready': False, 'latest_note': held}))
    assert f'Outputs: /x/runs/r1 ({held})' in said.getvalue() and 'back-run' not in said.getvalue(), said.getvalue()
    for params, ready, says in (({}, True, 'Dashboard tables: latest/rates_final.csv'),
                                ({}, False, 'Dashboard tables: runs/run/rates_final.csv (not ready to distribute: '
                                            'latest/ was not changed)'),
                                ({'LATEST_PERIOD': '2025 Q4'}, True, 'Dashboard tables: runs/run/rates_final.csv '
                                                                     '(a back-run: latest/ was not changed)'),
                                ({'LATEST_PERIOD': '2025 Q4'}, False, 'runs/run/rates_final.csv (not ready')):
        R, REP = _report_run([_report_change('fleet', 'Fleet', 'all', 'All unplanned tickets', 'not_flagged', 1.05,
                                             0.9, 1.2, 0.5, 4)], **params)
        R.ready = ready
        email = '\n'.join(t for _, t in REP._email_lines(R, pdf=False))
        assert says in email, (params, ready, email)


def test_rerun_key_holds_dates_and_taxonomy():
    """--only-if-new must rerun when the numbers can change without new file bytes: an equipment list renamed to
    correct its snapshot date, REQUEST_TYPES_LOCAL edited in place, or (without EXTRACTED_AT and a workbook 'created'
    stamp) an export whose modified time gives a new export date."""
    import os
    from ipa_trends import publish as PUB
    d = Path(tempfile.mkdtemp())

    def workbook(path, created):
        wb = openpyxl.Workbook()
        wb.active['A1'] = 'x'
        wb.save(path)
        if created is None:                      # openpyxl always writes a created stamp: take it out
            import zipfile
            with zipfile.ZipFile(path) as z:
                items = {n: z.read(n) for n in z.namelist()}
            core = items['docProps/core.xml'].decode()
            items['docProps/core.xml'] = re.sub(r'<dcterms:created[^>]*>[^<]*</dcterms:created>', '', core).encode()
            with zipfile.ZipFile(path, 'w') as z:
                for n, b in items.items():
                    z.writestr(n, b)
        return path
    case, eq = workbook(d / 'case.xlsx', None), workbook(d / 'eq.xlsx', True)
    local = d / 'local.csv'
    local.write_text('trouble_code,category,group\nNetwork,Connectivity,Network\n', encoding='utf-8')
    P = CFG.resolve({'REQUEST_TYPES_LOCAL': str(local)})

    def key(snaps):
        return PUB.input_key(P.public(), INP.key_inputs(P, case, snaps))
    first = key([(pd.Timestamp('2026-10-19'), eq)])
    assert key([(pd.Timestamp('2026-10-19'), eq)]) == first                       # same inputs, same key
    assert key([(pd.Timestamp('2026-10-20'), eq)]) != first                       # a corrected snapshot date
    local.write_text('trouble_code,category,group\nNetwork,Connectivity,Software\n', encoding='utf-8')
    second = key([(pd.Timestamp('2026-10-19'), eq)])
    assert second != first                                                         # the local taxonomy, in place
    os.utime(case, (case.stat().st_atime, case.stat().st_mtime - 3 * 86400))
    assert INP.workbook_created(case) is None and key([(pd.Timestamp('2026-10-19'), eq)]) != second
    assert INP.workbook_created(eq) is not None and INP.export_mtime_date(P, INP.workbook_created(eq), eq) == ''


def test_publication_is_serialized_per_output_dir():
    """Runs publishing into one OUTPUT_DIR at the same time take turns (an OS lock on OUTPUT_DIR/.publish.lock):
    latest/ ends as one whole run, never a manifest without its tables, and no staging folder is left. A lock held by
    another process makes a run wait, then stop with E30 without writing anything. The OS releases it when that
    process ends, however it ends: the lock file it leaves never blocks a later run, and no run deletes it."""
    import threading
    import time
    from ipa_trends import publish as PUB
    from ipa_trends.errors import OutputError
    d = Path(tempfile.mkdtemp())

    def staged(name):
        for rel in [f't{i}.csv' for i in range(30)] + ['manifest.json']:
            (d / name / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / name / rel).write_text(name)
        return d / name
    stages, out = [staged(f's{k}') for k in range(4)], d / 'out'
    real_copy, errors = PUB._atomic_copy, []

    def slow_copy(src, dst, *a, **k):                    # widen the window two unserialized runs would collide in
        time.sleep(0.002)
        return real_copy(src, dst, *a, **k)

    def publish(stage, k):
        try:
            PUB.place_run(stage, out, f'run{k}')
        except Exception as e:                           # noqa: BLE001 - collected and asserted below
            errors.append(e)
    PUB._atomic_copy = slow_copy
    try:
        threads = [threading.Thread(target=publish, args=(st, k)) for k, st in enumerate(stages)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
    finally:
        PUB._atomic_copy = real_copy
    assert not errors, errors
    latest = {p.relative_to(out / 'latest').as_posix(): p.read_text() for p in (out / 'latest').rglob('*')
              if p.is_file()}
    assert len(latest) == 31 and len(set(latest.values())) == 1, latest      # one whole run, manifest included
    assert {p.name for p in out.iterdir()} - {PUB.LOCK_NAME} == {'latest', 'runs'}      # no staging folder is left
    lock, saved = out / PUB.LOCK_NAME, (PUB.LOCK_WAIT_SECONDS, PUB.LOCK_POLL_SECONDS)
    # another process (a run publishing) holds the lock until it is killed, as a run that stops does
    (d / 'holder.py').write_text('import sys, time\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\n'
                                 'from ipa_trends import publish as PUB\nwith PUB._publish_lock(Path(sys.argv[2])):\n'
                                 '    print("held", flush=True)\n    time.sleep(120)\n', encoding='utf-8')
    holder = subprocess.Popen([sys.executable, '-I', '-B', str(d / 'holder.py'), str(TRENDS), str(out)],
                              stdout=subprocess.PIPE, text=True)
    PUB.LOCK_WAIT_SECONDS, PUB.LOCK_POLL_SECONDS = 0.3, 0.05
    try:
        assert holder.stdout.readline().strip() == 'held', 'the other process did not take the lock'
        t0 = time.monotonic()
        try:
            PUB.place_run(stages[0], out, 'held')
        except OutputError as e:
            held = e
        else:
            raise AssertionError('no E30 while another run holds the lock')
        assert held.code == 'E30' and held.exit_code == 2 and 'another run is still publishing' in held.message
        assert time.monotonic() - t0 >= 0.3 and not (out / 'runs' / 'held').exists() and lock.exists()
        holder.kill()                                 # stops without cleaning up: its lock file stays on disk
        holder.wait(30)
        lock.write_text('12345 2026-12-08T03:00:00\n')  # as an earlier version left it: content does not matter
        PUB.LOCK_WAIT_SECONDS = 10                    # time for Windows to release a dead process's lock
        t0 = time.monotonic()
        try:
            PUB.place_run(stages[0], out, 'after')
        except OutputError as e:
            raise AssertionError(f'a lock file left by a run that stopped blocked the next run: {e.message}') from None
        assert time.monotonic() - t0 < 5 and (out / 'runs' / 'after' / 'manifest.json').read_text() == 's0'
        assert sorted(p.name for p in out.iterdir()) == [PUB.LOCK_NAME, 'latest', 'runs']    # the lock file stays
        assert 'nothing to delete' in held.fix, held.fix                     # deleting the lock file is never the fix
    finally:
        holder.kill()
        holder.wait(30)
        holder.stdout.close()
        PUB.LOCK_WAIT_SECONDS, PUB.LOCK_POLL_SECONDS = saved


def test_publication_lock_admits_one_run_when_two_see_an_old_lock():
    """Two runs (two threads of one process) start while a lock file left by a run that stopped hours ago is on disk.
    Only one may be publishing at any moment, both must publish, and the lock file is never deleted: it is the same
    file (same inode) before and after. Before, a lock file was deleted once it looked stale, so two runs that found
    an old one could both delete it, one of them after the other had taken a new lock, and publish at the same time.
    Without any lock this test fails: the first run waits inside its copy until the second one is there too."""
    import os
    import threading
    import time
    from ipa_trends import publish as PUB
    d = Path(tempfile.mkdtemp())
    for k in range(2):
        (d / f's{k}').mkdir()
        (d / f's{k}' / 'rates.csv').write_text(f's{k}')
        (d / f's{k}' / 'manifest.json').write_text(f's{k}')
    out = d / 'out'
    out.mkdir()
    lock = out / PUB.LOCK_NAME
    lock.write_text('4242 2026-12-08T03:00:00\n')                         # left by a run that stopped
    os.utime(lock, (time.time() - 7200, time.time() - 7200))
    held = os.open(lock, os.O_RDONLY)                 # keeps the file in use, so a new file could not take its inode
    inode = os.stat(lock).st_ino
    second = threading.Event()
    seen, guard, errors = {'inside': 0, 'most': 0}, threading.Lock(), []
    real = PUB._place, PUB.LOCK_POLL_SECONDS

    def place(stage, target, label, output_dir):
        with guard:
            seen['inside'] += 1
            seen['most'] = max(seen['most'], seen['inside'])
            if seen['inside'] > 1:
                second.set()
        second.wait(1.0)                                                  # stay while a second run could come in
        try:
            return real[0](stage, target, label, output_dir)
        finally:
            with guard:
                seen['inside'] -= 1

    def publish(k):
        try:
            PUB.place_run(d / f's{k}', out, f'run{k}', latest=False)
        except Exception as e:                                            # noqa: BLE001 - asserted below
            errors.append(e)
    PUB._place, PUB.LOCK_POLL_SECONDS = place, 0.05
    try:
        threads = [threading.Thread(target=publish, args=(k,)) for k in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        assert not errors, errors
        assert seen['most'] == 1, f"{seen['most']} runs were publishing at the same time"
        assert lock.exists() and os.stat(lock).st_ino == inode, 'the lock file was deleted and made again'
        assert os.name != 'posix' or os.fstat(held).st_nlink == 1, 'the lock file was deleted'
    finally:
        PUB._place, PUB.LOCK_POLL_SECONDS = real
        os.close(held)
    assert [(out / 'runs' / f'run{k}' / 'manifest.json').read_text() for k in range(2)] == ['s0', 's1']


def test_publication_lock_needs_read_access_only():
    """The lock file is never deleted, so on a shared OUTPUT_DIR the next user often may not write it: another user
    created it (0644 under the usual umask). It is created readable and writable by everyone the umask allows, and a
    run that cannot open it read-write opens it read-only, which the OS lock accepts: that run publishes, waits while
    another process holds the lock, and makes another process wait while it holds it. A lock file the run cannot open
    at all stops it with E30, saying that the file may belong to another user and that everyone who publishes there
    needs read access to it; an OUTPUT_DIR it cannot write, and a drive that locks only files a run may write (NFS),
    still say so. Before, the file was created 0600 and a second user got E30 on every run."""
    import errno
    import os
    import stat
    from ipa_trends import publish as PUB
    from ipa_trends.errors import OutputError
    d = Path(tempfile.mkdtemp())
    stage, out = d / 'stage', d / 'out'
    stage.mkdir()
    (stage / 'rates.csv').write_text('s')
    (stage / 'manifest.json').write_text('s')
    umask = os.umask(0o002)                                               # a group-shared folder's umask
    try:
        PUB.place_run(stage, out, 'first', latest=False)
    finally:
        os.umask(umask)
    lock = out / PUB.LOCK_NAME
    if os.name == 'posix':
        assert stat.S_IMODE(lock.stat().st_mode) == 0o664, oct(lock.stat().st_mode)
    real_open, opened = os.open, []

    def refused(also_read=False):                # how os.open answers a user who may not write (or read) the file
        def opener(path, flags, *a, **k):
            if Path(path).name == PUB.LOCK_NAME and (also_read or flags & (os.O_RDWR | os.O_WRONLY)):
                raise PermissionError(errno.EACCES, 'Permission denied')
            fd = real_open(path, flags, *a, **k)
            if Path(path).name == PUB.LOCK_NAME:
                opened.append(flags & (os.O_RDWR | os.O_WRONLY))
            return fd
        return opener
    (d / 'other.py').write_text(                 # another run, which may write the lock file: holds it, or tries it
        'import sys, time\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\n'
        'from ipa_trends import publish as PUB\nfrom ipa_trends.errors import OutputError\n'
        'PUB.LOCK_WAIT_SECONDS, PUB.LOCK_POLL_SECONDS = 0.3, 0.05\ntry:\n'
        '    with PUB._publish_lock(Path(sys.argv[2])):\n        print("held", flush=True)\n'
        '        time.sleep(float(sys.argv[3]))\nexcept OutputError as e:\n    print(e.code, flush=True)\n',
        encoding='utf-8')
    holder = subprocess.Popen([sys.executable, '-I', '-B', str(d / 'other.py'), str(TRENDS), str(out), '120'],
                              stdout=subprocess.PIPE, text=True)
    saved = os.open, PUB.LOCK_WAIT_SECONDS, PUB.LOCK_POLL_SECONDS, PUB.RETRY_WAITS, PUB._os_lock
    try:
        assert holder.stdout.readline().strip() == 'held', 'the other process did not take the lock'
        os.open, PUB.LOCK_WAIT_SECONDS, PUB.LOCK_POLL_SECONDS = refused(), 0.3, 0.05
        try:
            PUB.place_run(stage, out, 'held', latest=False)
        except OutputError as e:
            assert e.code == 'E30' and 'another run is still publishing' in e.message, e.text()
        else:
            raise AssertionError('a run that may only read the lock file published while another run held the lock')
        assert opened and not any(opened) and not (out / 'runs' / 'held').exists(), opened
        holder.kill()
        holder.wait(30)
        PUB.LOCK_WAIT_SECONDS = 10                                        # time for Windows to release a dead lock
        PUB.place_run(stage, out, 'read_only', latest=False)
        assert (out / 'runs' / 'read_only' / 'manifest.json').read_text() == 's' and not any(opened)
        with PUB._publish_lock(out):                                      # held through a read-only descriptor
            other = subprocess.run([sys.executable, '-I', '-B', str(d / 'other.py'), str(TRENDS), str(out), '0'],
                                   capture_output=True, text=True, timeout=60)
        assert other.stdout.strip() == 'E30', ('a run took the lock while a read-only descriptor held it',
                                               other.stdout, other.stderr)
        PUB.RETRY_WAITS = ()
        os.open = refused(also_read=True)                                 # may not even read it
        try:
            PUB.place_run(stage, out, 'unreadable', latest=False)
        except OutputError as e:
            assert e.code == 'E30' and 'may belong to another user' in e.message and 'read access' in e.fix, e.text()
        else:
            raise AssertionError('a lock file the run cannot open did not stop it')
        os.open = refused()                                               # a new OUTPUT_DIR this user cannot write
        try:
            PUB.place_run(stage, d / 'new_out', 'new', latest=False)
        except OutputError as e:
            assert e.code == 'E30' and 'could not create' in e.message and 'read-only' in e.message, e.text()
        else:
            raise AssertionError('a lock file that could not be created did not stop the run')

        def no_lock_on_read_only(fd):                                     # NFS: flock needs a descriptor for writing
            raise OSError(errno.EBADF, 'Bad file descriptor')
        PUB._os_lock = no_lock_on_read_only
        try:
            PUB.place_run(stage, out, 'nfs', latest=False)
        except OutputError as e:
            assert e.code == 'E30' and 'may only read it' in e.message and 'write access' in e.fix, e.text()
        else:
            raise AssertionError('a lock that could not be taken did not stop the run')
        assert not [r for r in ('held', 'unreadable', 'new', 'nfs') if (out / 'runs' / r).exists()]
    finally:
        os.open, PUB.LOCK_WAIT_SECONDS, PUB.LOCK_POLL_SECONDS, PUB.RETRY_WAITS, PUB._os_lock = saved
        holder.kill()
        holder.wait(30)
        holder.stdout.close()


def test_shared_output_dir_between_two_user_accounts():
    """On a shared OUTPUT_DIR (Linux, macOS), user accounts' runs take turns. A copy of latest/ that an earlier run left
    and this run cannot delete (a file in it is open, or another account owns it) no longer stops every later run
    with E30: it is left in place and named in a note, and a later run that can delete it does. Without latest/, a
    latest.old-<id>/ that may hold the only copy of the previous run stays when the swap fails. A folder that another
    account owns and this one may not write is named in the E30, never Excel: OUTPUT_DIR itself (for the lock file or
    latest.new-<id>/), the folder above a missing OUTPUT_DIR (also one this account may not even search, which stopped
    the run with E99 before), runs/, or that account's run folder with the same id.
    The sticky bit on OUTPUT_DIR (chmod +t), which lets only latest/'s owner move it, is named as the cause, in the
    E30 and in the note. As root on POSIX, real accounts (uids 5001-5003, group 4242) publish in turn: A with umask
    002 is the scheduled job and B with 022 makes one manual run in a setgid group folder (before, the first A run
    after B's published, and every later A run stopped with E30, so latest/ stayed at that run); then the sticky bit,
    an OUTPUT_DIR only A may write, one run_id published by both, and a copy left by B in an OUTPUT_DIR owned by C, the
    account that runs, which is judged by the copy's own owner. Otherwise the E30s and the sticky bit are simulated:
    this account is taken for another, and the OS refusal that the sticky bit gives is made up."""
    import errno
    import json
    import os
    import shutil
    import stat
    from ipa_trends import publish as PUB
    from ipa_trends.errors import OutputError
    d = Path(tempfile.mkdtemp())

    def staged(name, text, base=d):
        (base / name).mkdir()
        for f in ('rates.csv', 'manifest.json'):
            (base / name / f).write_text(text)
        return base / name

    def state(folder):                           # the text all its files hold (one run's), a list if they differ
        texts = sorted({p.read_text() for p in Path(folder).iterdir() if p.is_file()}) if folder.exists() else []
        return texts[0] if len(texts) == 1 else (texts or None)

    def e30(*a, **k):                            # place_run(*a, **k) must stop with E30
        try:
            PUB.place_run(*a, **k)
        except OutputError as e:
            assert e.code == 'E30', e.text()
            return e
        raise AssertionError('the run did not stop with E30')
    out = d / 'out'
    PUB.place_run(staged('s0', '0'), out, 'run0')
    stuck = out / 'latest.old-1-abcdef'
    (stuck / 'charts').mkdir(parents=True)
    (stuck / 'rates.csv').write_text('old')
    notes, real_rmtree, real_replace, waits = [], PUB.shutil.rmtree, os.replace, PUB.RETRY_WAITS

    def rmtree(path, *a, **k):                   # a file in it is open in Excel, or another account owns it
        if Path(path).name != stuck.name:
            return real_rmtree(path, *a, **k)
    PUB.shutil.rmtree = rmtree
    try:
        PUB.place_run(staged('s1', '1'), out, 'run1', out=notes.append)
    finally:
        PUB.shutil.rmtree = real_rmtree
    assert (out / 'latest' / 'manifest.json').read_text() == '1' and stuck.exists()
    assert len(notes) == 1 and stuck.name in notes[0] and 'could not be deleted' in notes[0], notes
    assert 'updated all the same' in notes[0] and 'later run deletes it' in notes[0], notes
    notes.clear()
    PUB.place_run(staged('s2', '2'), out, 'run2', out=notes.append)          # free again: deleted, no note
    assert not stuck.exists() and not notes and (out / 'latest' / 'manifest.json').read_text() == '2', notes
    assert sorted(p.name for p in out.iterdir()) == [PUB.LOCK_NAME, 'latest', 'runs']
    only = d / 'only'                            # no latest/: the previous run is in latest.old-<id>/ only
    PUB.place_run(staged('o0', 'o0'), only, 'run0')
    os.rename(only / 'latest', only / 'latest.old-2-abcdef')

    def replace(src, dst, *a, **k):              # latest.new-<id>/ cannot be moved in (a file in it is locked)
        if Path(dst) == only / 'latest':
            raise PermissionError(errno.EACCES, 'in use')
        return real_replace(src, dst, *a, **k)
    os.replace, PUB.RETRY_WAITS = replace, ()
    try:
        e = e30(staged('o1', 'o1'), only, 'run1')
    finally:
        os.replace, PUB.RETRY_WAITS = real_replace, waits
    assert 'latest/ was not created; this run is in runs/run1/' in e.message, e.text()
    assert 'another user account' not in e.message, e.text()             # its own folders: never blamed on one
    assert sorted(p.name for p in only.iterdir()) == [PUB.LOCK_NAME, 'latest.old-2-abcdef', 'runs']
    assert state(only / 'latest.old-2-abcdef') == 'o0' and state(only / 'runs' / 'run1') == 'o1'
    PUB.place_run(staged('o2', 'o2'), only, 'run2')                        # replaces latest/, then deletes the copy
    assert sorted(p.name for p in only.iterdir()) == [PUB.LOCK_NAME, 'latest', 'runs'] and state(only / 'latest') == \
        'o2'
    if os.name != 'posix':
        return
    if os.geteuid() != 0:                        # simulated: this account is taken for another one
        euid = PUB._EUID
        PUB._EUID, PUB.RETRY_WAITS = (lambda: os.geteuid() + 1), ()
        try:
            os.chmod(out / 'runs', 0o555)        # runs/, owned by "another account" that this one may not write
            try:
                e = e30(staged('s3', '3'), out, 'run3')
            finally:
                os.chmod(out / 'runs', 0o755)
            assert 'could not create runs/run3/: runs/ belongs to another user account' in e.message, e.text()
            assert 'Excel' not in e.message and 'umask 002' in e.fix, e.text()
            ro = d / 'ro'                        # a new OUTPUT_DIR, with no lock file yet, and a missing one below it
            ro.mkdir()
            os.chmod(ro, 0o555)
            try:
                e, e2 = e30(staged('s4', '4'), ro, 'run4'), e30(staged('s5', '5'), ro / 'below', 'run5')
                os.chmod(ro, 0o600)              # one this account may not even search (Path.exists raises below it)
                e3, e4 = e30(staged('s10', '10'), ro / 'below', 'run10'), e30(staged('s11', '11'), ro, 'run11')
            finally:
                os.chmod(ro, 0o755)
            assert not [x for x in (e, e4) if 'could not create .publish.lock in OUTPUT_DIR: OUTPUT_DIR belongs to '
                        'another user account, and this one may not write to it. This run was not published' not in
                        x.message], (e.text(), e4.text())
            assert not [x for x in (e2, e3) if 'could not reach or create OUTPUT_DIR: a folder above OUTPUT_DIR '
                        'belongs to another user account, and this one may not open it or write to it' not in
                        x.message or 'open every folder above it' not in x.fix], (e2.text(), e3.text())
            assert not [x for x in (e, e2, e3, e4) if 'Excel' in x.message or 'umask 002' not in x.fix], \
                (e.text(), e2.text(), e3.text(), e4.text())
            os.chmod(out, 0o555)                 # OUTPUT_DIR, once the lock file and runs/ are there: latest.new-<id>/
            try:
                e = e30(staged('s6', '6'), out, 'run6')
            finally:
                os.chmod(out, 0o755)
            assert 'beside latest/: OUTPUT_DIR belongs to another user account' in e.message, e.text()
            assert 'latest/ was not updated' in e.message and 'Excel' not in e.message, e.text()
            assert state(out / 'runs' / 'run6') == '6' and state(out / 'latest') == '2'
            os.chmod(out / 'runs' / 'run6', 0o555)     # "another account's" run with the same id
            try:
                e = e30(staged('s7', '7'), out, 'run6')
            finally:
                os.chmod(out / 'runs' / 'run6', 0o755)
            assert 'could not replace runs/run6/rates.csv: runs/run6/ belongs to another user account' in e.message
            assert 'Excel' not in e.message and state(out / 'runs' / 'run6') == '6', e.text()
            os.chmod(out, 0o1755)                # the sticky bit: the OS lets only latest/'s owner move it

            def sticky(src, dst, *a, **k):
                if Path(src) == out / 'latest':
                    raise PermissionError(errno.EPERM, 'Operation not permitted')
                return real_replace(src, dst, *a, **k)
            os.replace = sticky
            try:
                e = e30(staged('s8', '8'), out, 'run8')
            finally:
                os.replace = real_replace
            assert 'could not replace latest/: OUTPUT_DIR has the sticky bit (chmod +t)' in e.message, e.text()
            assert 'latest/ was not updated' in e.message and 'chmod -t OUTPUT_DIR' in e.fix, e.text()
            assert 'umask' not in e.fix and state(out / 'runs' / 'run8') == '8' and state(out / 'latest') == '2'
            emptied = out / 'latest.new-3-abcdef'      # another account's copy, emptied: only it may remove it

            def keep(path, *a, **k):
                if Path(path) != emptied:
                    return real_rmtree(path, *a, **k)
            emptied.mkdir()
            PUB.shutil.rmtree = keep
            try:
                PUB.place_run(staged('s9', '9'), out, 'run9', out=notes.append)
            finally:
                PUB.shutil.rmtree = real_rmtree
            assert state(out / 'latest') == '9' and len(notes) == 1 and emptied.name in notes[0], notes
            assert 'OUTPUT_DIR has the sticky bit' in notes[0] and 'chmod -t OUTPUT_DIR' in notes[0], notes
        finally:
            PUB._EUID, PUB.RETRY_WAITS, os.replace, PUB.shutil.rmtree = euid, waits, real_replace, real_rmtree
            os.chmod(out, 0o755)
        return
    # root: real user accounts in a folder they can reach
    shared = Path(tempfile.mkdtemp(prefix='ipa_trends_shared_', dir='/tmp' if os.path.isdir('/tmp') else None))
    os.chmod(shared, 0o755)
    gid, uids = 4242, {'A': 5001, 'B': 5002, 'C': 5003}

    def plant(out, name, who, mode):             # a copy of latest/ that a run of `who` left (it stopped midway)
        (out / name).mkdir()
        (out / name / 'rates.csv').write_text('left')
        for p, m in ((out / name, mode), (out / name / 'rates.csv', mode & 0o666)):
            os.chown(p, uids[who], gid)
            os.chmod(p, m)

    def turns(name, umasks, seq, owner=(0, gid), mode=0o2775, ids=None, before=None):
        out = shared / name
        out.mkdir()
        os.chown(out, *owner)
        os.chmod(out, mode)
        results = []
        for i, who in enumerate(seq):
            if before and i in before:
                before[i](out)                   # as root, between two runs
            stage = staged(f'{name}_{i}', f'{who}{i}', base=shared)
            os.chmod(stage, 0o755)
            for f in stage.iterdir():
                os.chmod(f, 0o644)
            r, w = os.pipe()
            pid = os.fork()
            if pid == 0:                         # the child publishes as that account, and reports through the pipe
                res = {}
                try:
                    os.close(r)
                    os.setgroups([gid])
                    os.setgid(gid)
                    os.setuid(uids[who])
                    os.umask(umasks[who])
                    PUB.RETRY_WAITS = (0.05,)
                    got = []
                    try:
                        PUB.place_run(stage, out, ids[i] if ids else f'run{i}_{who}', out=got.append)
                        res = {'published': True, 'notes': got}
                    except OutputError as e:
                        res = {'published': False, 'code': e.code, 'message': e.message, 'fix': e.fix}
                except BaseException as e:       # noqa: BLE001
                    res = {'published': False, 'code': type(e).__name__, 'message': str(e)}
                finally:
                    os.write(w, json.dumps(res).encode())
                    os._exit(0)
            os.close(w)
            with os.fdopen(r) as f:
                res = json.loads(f.read() or '{}')
            os.waitpid(pid, 0)
            results.append((who, res, state(out / 'latest'), sorted(p.name for p in out.glob('latest.*'))))
        return results
    try:
        got = turns('mixed', {'A': 0o002, 'B': 0o022}, 'ABAA')
        assert [res.get('published') for _, res, _, _ in got] == [True] * 4, got
        assert [held for _, _, held, _ in got] == ['A0', 'B1', 'A2', 'A3'], got
        assert len(got[-1][3]) == 1 and got[-1][3][0].startswith('latest.old-'), got
        assert all(any('belongs to another user account' in n and got[-1][3][0] in n for n in res['notes'])
                   for _, res, _, _ in got[2:]), got
        got = turns('reversed', {'A': 0o022, 'B': 0o002}, 'ABA')   # B may not write A's runs/ (0o2755)
        (_, a0, _, _), (_, b1, held1, _), (_, a2, held2, _) = got
        assert a0['published'] and a2['published'] and (held1, held2) == ('A0', 'A2'), got
        assert not b1['published'] and b1['code'] == 'E30', b1
        assert 'could not create runs/run1_B/: runs/ belongs to another user account' in b1['message'], b1
        assert 'Excel' not in b1['message'] and 'latest/ was not changed' in b1['message'], b1
        assert stat.S_IMODE((shared / 'reversed' / PUB.LOCK_NAME).stat().st_mode) == 0o644
        # the sticky bit (3775): only latest/'s owner may move it, whatever the group, umask or ACLs
        got = turns('sticky', {'A': 0o002, 'B': 0o002}, 'BAB', mode=0o3775,
                    before={2: lambda out: plant(out, 'latest.new-1-abcdef', 'A', 0o2775)})
        (_, b0, held0, _), (_, a1, held1, left1), (_, b2, held2, left2) = got
        assert b0['published'] and not a1['published'] and a1['code'] == 'E30' and b2['published'], got
        assert 'could not replace latest/: OUTPUT_DIR has the sticky bit (chmod +t)' in a1['message'], a1
        assert 'latest/ was not updated' in a1['message'] and 'chmod -t OUTPUT_DIR' in a1['fix'], a1
        assert 'umask' not in a1['fix'] and (held0, held1, held2) == ('B0', 'B0', 'B2') and left1 == [], got
        assert state(shared / 'sticky' / 'runs' / 'run1_A') == 'A1', 'the failed run is incomplete in runs/'
        assert left2 == ['latest.new-1-abcdef'] and len(b2['notes']) == 1, got     # emptied, but A's to remove
        assert 'latest.new-1-abcdef/' in b2['notes'][0] and 'OUTPUT_DIR has the sticky bit' in b2['notes'][0], b2
        # an OUTPUT_DIR that only A may write (A:4242 2755): B first, then without latest/ (only latest.old-<id>/)
        copies = []
        got = turns('owned', {'A': 0o002, 'B': 0o002}, 'BABA', owner=(uids['A'], gid), mode=0o2755,
                    before={2: lambda out: os.rename(out / 'latest', out / 'latest.old-1-abcdef'),
                            3: lambda out: copies.append(state(out / 'latest.old-1-abcdef'))})
        (_, b0, _, _), (_, a1, held1, _), (_, b2, held2, left2), (_, a3, held3, left3) = got
        assert not b0['published'] and a1['published'] and not b2['published'] and a3['published'], got
        assert ('could not create .publish.lock in OUTPUT_DIR: OUTPUT_DIR belongs to another user account'
                in b0['message']), b0
        assert 'beside latest/: OUTPUT_DIR belongs to another user account' in b2['message'], b2
        assert 'latest/ was not created' in b2['message'] and left2 == ['latest.old-1-abcdef'], got
        assert copies == ['A1'] and state(shared / 'owned' / 'runs' / 'run2_B') == 'B2', copies
        assert (held1, held2, held3) == ('A1', None, 'A3') and left3 == [], got
        assert not [r for r in (b0, b2) if 'Excel' in r['message'] or 'umask 002' not in r['fix']], got
        # one run_id (the same inputs and parameters) published by both: A's run folder (umask 022) stops B's run
        got = turns('same_id', {'A': 0o022, 'B': 0o002}, 'AB', ids=['same', 'same'])
        (_, a0, _, _), (_, b1, held1, _) = got
        assert a0['published'] and not b1['published'] and held1 == 'A0', got
        assert 'could not replace runs/same/rates.csv: runs/same/ belongs to another user account' in b1['message']
        assert 'Excel' not in b1['message'] and state(shared / 'same_id' / 'runs' / 'same') == 'A0', b1
        # a copy left by B in an OUTPUT_DIR owned by C, the account that runs: judged by the copy's own owner
        got = turns('third', {'C': 0o002}, 'CC', owner=(uids['C'], gid),
                    before={1: lambda out: plant(out, 'latest.old-1-abcdef', 'B', 0o2755)})
        (_, c0, _, _), (_, c1, held1, left1) = got
        assert c0['published'] and c1['published'] and held1 == 'C1' and left1 == ['latest.old-1-abcdef'], got
        assert len(c1['notes']) == 1 and 'belongs to another user account' in c1['notes'][0], c1
        assert 'Excel' not in c1['notes'][0] and 'sticky' not in c1['notes'][0], c1
    finally:
        shutil.rmtree(shared, ignore_errors=True)


def test_leftover_notes_are_judged_while_the_lock_is_held():
    """A copy of latest/ that a run could not delete is judged (another account's, or locked) from its own owner while
    the publication lock is held, and named once the lock is released, unless the run that took the lock next has
    deleted it by then. Before, it was judged after the lock was released, from what was there by then: a copy that
    the next run had deleted was still named, and judged by OUTPUT_DIR's owner (which blamed Excel for a folder that
    another account owned)."""
    import contextlib
    from ipa_trends import publish as PUB
    d = Path(tempfile.mkdtemp())
    for name in ('s0', 's1'):
        (d / name).mkdir()
        for f in ('rates.csv', 'manifest.json'):
            (d / name / f).write_text(name)
    out = d / 'out'
    PUB.place_run(d / 's0', out, 'run0')
    stuck = out / 'latest.old-1-abcdef'
    stuck.mkdir()
    (stuck / 'rates.csv').write_text('old')
    notes, real_rmtree, real_lock, real_kind, held, judged = [], PUB.shutil.rmtree, PUB._publish_lock, \
        PUB._left_kind, [False], []

    def rmtree(path, *a, **k):                   # this run cannot delete it (a file in it is open, say)
        if Path(path) != stuck:
            return real_rmtree(path, *a, **k)

    @contextlib.contextmanager
    def then_the_next_run(output_dir):           # the next run takes the lock as soon as it is free, and can
        with real_lock(output_dir):              # delete the copy
            held[0] = True
            try:
                yield
            finally:
                held[0] = False
        real_rmtree(stuck)

    def kind(folder):                            # when, and on what, the copy is judged
        judged.append((folder.name, held[0]))
        return real_kind(folder)
    PUB.shutil.rmtree, PUB._publish_lock, PUB._left_kind = rmtree, then_the_next_run, kind
    try:
        PUB.place_run(d / 's1', out, 'run1', out=notes.append)
    finally:
        PUB.shutil.rmtree, PUB._publish_lock, PUB._left_kind = real_rmtree, real_lock, real_kind
    assert not stuck.exists() and (out / 'latest' / 'manifest.json').read_text() == 's1'
    assert judged == [(stuck.name, True)], f'the copy was not judged (once) while the lock was held: {judged}'
    assert not notes, f'a note names a copy that was deleted before it was written: {notes}'


def test_a_leftover_copy_is_judged_by_its_owner_and_what_is_left_in_it():
    """Why an earlier run's copy of latest/ could not be deleted: another account's copy is 'sticky' only when nothing
    is left in it and OUTPUT_DIR has the sticky bit (only removing the folder itself was refused), and 'foreign' when
    files are left in it (they could not be deleted either) or without the sticky bit; this account's own copy is
    'locked' (a file in it is open), and so is every copy on Windows; a copy that is gone, None. Simulated: this
    account is taken for another, so its own folders are another account's."""
    import os
    import shutil
    from ipa_trends import publish as PUB
    d = Path(tempfile.mkdtemp())
    out = d / 'out'
    empty, full, gone = out / 'latest.new-1-abcdef', out / 'latest.old-2-abcdef', out / 'latest.new-3-abcdef'
    empty.mkdir(parents=True)
    full.mkdir()
    (full / 'rates.csv').write_text('left')
    euid = PUB._EUID
    try:
        if os.name == 'posix':
            PUB._EUID = lambda: os.stat(out).st_uid + 1             # another account's copies, in its OUTPUT_DIR
            os.chmod(out, 0o1777)
            assert (PUB._left_kind(empty), PUB._left_kind(full)) == ('sticky', 'foreign')
            os.chmod(out, 0o755)
            assert (PUB._left_kind(empty), PUB._left_kind(full)) == ('foreign', 'foreign')
            assert PUB._left_kind(gone) is None
            PUB._EUID = lambda: os.stat(out).st_uid                 # this account's own copies
            os.chmod(out, 0o1777)
            assert (PUB._left_kind(empty), PUB._left_kind(full)) == ('locked', 'locked')
        PUB._EUID = None                                            # Windows: no owners to compare
        assert (PUB._left_kind(empty), PUB._left_kind(full), PUB._left_kind(gone)) == ('locked', 'locked', None)
    finally:
        PUB._EUID = euid
        os.chmod(out, 0o755)
        shutil.rmtree(d, ignore_errors=True)


def test_a_symlinked_output_dir_is_judged_by_the_folder_it_points_to():
    """An OUTPUT_DIR that is a symlink belongs to the account that owns the folder it points to, not to the account
    that made the link: a run of that account that may not write there stops with an E30 naming OUTPUT_DIR as another
    account's, never Excel. Before, the link's own owner was read, so the run was told a file was probably open in
    Excel. Linux and macOS only; as root, the link is made another account's and this run is taken for it."""
    import os
    import shutil
    from ipa_trends import publish as PUB
    from ipa_trends.errors import OutputError
    if os.name != 'posix':
        return
    d = Path(tempfile.mkdtemp())
    link = d / 'out'
    euid, waits = PUB._EUID, PUB.RETRY_WAITS
    try:
        if os.geteuid() == 0:                    # root may write anywhere: only the owner judged is checked
            (d / 'real').mkdir()
            os.symlink(d / 'real', link)
            os.lchown(link, 4321, -1)
            PUB._EUID = lambda: 4321
            assert PUB._foreign(link / PUB.LOCK_NAME, link) == 'OUTPUT_DIR'
            return
        os.symlink('/', link)                    # '/' belongs to root, and this account may not write it
        assert PUB._foreign(link / PUB.LOCK_NAME, link) == 'OUTPUT_DIR'
        if os.access('/', os.W_OK):
            return
        (d / 's0').mkdir()
        for f in ('rates.csv', 'manifest.json'):
            (d / 's0' / f).write_text('s0')
        PUB.RETRY_WAITS = ()
        try:
            PUB.place_run(d / 's0', link, 'run0')
        except OutputError as e:
            assert e.code == 'E30' and 'could not create .publish.lock in OUTPUT_DIR: OUTPUT_DIR belongs to another ' \
                'user account' in e.message and 'Excel' not in e.message, e.text()
        else:
            raise AssertionError('a run published into a folder it may not write')
    finally:
        PUB._EUID, PUB.RETRY_WAITS = euid, waits
        shutil.rmtree(d, ignore_errors=True)


def test_hand_made_copies_of_latest_are_kept():
    """Only the package's own copies of latest/ (latest.new-<pid>-<6 hex digits>/, latest.old-...) are deleted, before
    and after the swap: copies an analyst made by hand (latest.old/, latest.new_backup/, latest.old-2025-12-01/) stay,
    with their files, and no note names them. Before, every folder whose name began with latest.new or latest.old was
    deleted."""
    from ipa_trends import publish as PUB
    d = Path(tempfile.mkdtemp())
    for name in ('s0', 's1', 's2'):
        (d / name).mkdir()
        for f in ('rates.csv', 'manifest.json'):
            (d / name / f).write_text(name)
    out = d / 'out'
    PUB.place_run(d / 's0', out, 'run0')
    mine = ('latest.old', 'latest.new_backup', 'latest.old-2025-12-01')
    for name in mine:
        (out / name).mkdir()
        (out / name / 'my_notes.txt').write_text(name)
    (out / 'latest.new-42-0a1b2c' / 'charts').mkdir(parents=True)  # left by a run that stopped midway
    notes = []
    PUB.place_run(d / 's1', out, 'run1', out=notes.append)
    PUB.place_run(d / 's2', out, 'run2', latest=False, out=notes.append)
    left = sorted(p.name for p in out.iterdir())
    assert left == sorted([PUB.LOCK_NAME, 'latest', 'runs', *mine]), left
    assert [(out / name / 'my_notes.txt').read_text() for name in mine] == list(mine) and not notes, notes
    assert (out / 'latest' / 'manifest.json').read_text() == 's1'


def test_notebook_error_codes():
    """--engine notebook takes the whole code from the notebook's error text (E10, not 'E1') and exits as that
    code's class does; anything but a coded error is E99, without its message, which goes to the private log."""
    from ipa_trends import cli

    class Failed(Exception):
        def __init__(self, ename, evalue):
            self.ename, self.evalue = ename, evalue
    cases = [('InputError', 'E10: case export: 60 of 5135 rows have no Case Number or Serial #', 'E10', 2),
             ('InputError', 'E01: no case export matches data/raw/IPA_CaseHistory_*.xlsx', 'E01', 2),
             ('ConfigError', '2 parameter problem(s):\nE20: RERUN_FREQUENCY = weekly\nE22: X is not a parameter',
              'E20', 2), ('OutputError', 'E30: could not replace latest/', 'E30', 2),
             ('CheckError', 'C01: runtime check(s) failed', 'C01', 1), ('PrivacyError', 'P01: the scan', 'P01', 1),
             ('TrendsError', 'E99: unexpected KeyError during analysis', 'E99', 3), ('KeyError', "'E10'", 'E99', 3)]
    d = Path(tempfile.mkdtemp())
    saved, tempfile.tempdir = tempfile.tempdir, str(d)
    try:
        for ename, evalue, code, rc in cases:
            e = cli._notebook_error(Failed(ename, evalue), {})
            assert (e.code, e.exit_code) == (code, rc), (ename, evalue, e.code)
            assert (e.text() == evalue) == (ename != 'KeyError')
        e = cli._notebook_error(Failed('ValueError', "could not convert string to float: 'Fake Memorial'"), {})
        assert e.code == 'E99' and 'unexpected ValueError; the executed notebook shows where' in e.text()
        assert 'Fake Memorial' not in e.text() and 'private log' in e.text() and 'Fix:' in e.text()
        e = cli._notebook_error(RuntimeError('Kernel died'), {}, executed=False)
        assert e.code == 'E99' and 'could not be run (unexpected RuntimeError)' in e.text()
        assert 'Kernel died' not in e.text() and 'executed notebook' not in e.text()
        logs = ''.join(p.read_text() for p in d.glob('ipa_trends_logs_*/*.log'))
        assert 'Fake Memorial' in logs and 'Kernel died' in logs
    finally:
        tempfile.tempdir = saved
    assert cli._notebook_error(None, {}).code == 'E99'
    assert cli._notebook_error(Failed('InputError', 'E05: x'), {'code': 'E05', 'stage': 'inputs'}).stage == 'inputs'


def test_notebook_engine_injects_base_dir():
    """--engine notebook always injects BASE_DIR, so the notebook reads and writes the folders the parameters name;
    a failure under the nbclient fallback (papermill missing) keeps its code and exit code and is recorded."""
    import contextlib
    import io
    import json
    import os
    import nbformat
    from ipa_trends import cli, nbexec
    d = Path(tempfile.mkdtemp())
    (d / 'tmp').mkdir()
    (d / 'p.json').write_text(json.dumps({'BASE_DIR': str(d / 'base'), 'OUTPUT_DIR': 'output'}))
    seen = {}

    class Failed(Exception):
        ename, evalue = 'InputError', 'E01: no case export matches data/raw/IPA_CaseHistory_*.xlsx'

    def fake(notebook, out_path, params, cwd=None, kernel_name='python3'):
        seen.update(params, env=os.environ.get('IPA_TRENDS_RESULT'))
        nbformat.write(nbformat.v4.new_notebook(), str(out_path))
        raise Failed()
    real_exec, real_pm, saved_tmp = nbexec.execute, sys.modules.get('papermill'), tempfile.tempdir
    nbexec.execute, sys.modules['papermill'], tempfile.tempdir = fake, None, str(d / 'tmp')
    try:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = cli.main(['run', '--engine', 'notebook', '--params', str(d / 'p.json')])
    finally:
        nbexec.execute, tempfile.tempdir = real_exec, saved_tmp
        if real_pm is None:
            sys.modules.pop('papermill', None)
        else:
            sys.modules['papermill'] = real_pm
    assert seen['BASE_DIR'] == str((d / 'base').resolve()) and seen['OUTPUT_DIR'] == 'output'
    assert seen['env'].endswith('result.json') and 'IPA_TRENDS_RESULT' not in os.environ
    assert rc == 2 and 'E01: no case export' in err.getvalue() and 'E99' not in err.getvalue()
    assert len(list((d / 'base' / 'output' / 'failed').glob('*/error.txt'))) == 1
    # its inputs are missing, so the executed notebook cannot be scanned: it stays in its temporary folder, named
    kept = list((d / 'tmp').glob('ipa_trends_nb_*/executed.ipynb'))
    assert len(kept) == 1 and str(kept[0]) in err.getvalue()


def test_notebook_copy_leaves_out_parameter_values():
    """The executed notebook filed by --engine notebook keeps no parameter value: neither the injected cell nor the
    notebook's own parameters cell (a value typed there), nor papermill's metadata."""
    import nbformat
    from ipa_trends import cli
    nb = nbformat.v4.new_notebook()
    own = nbformat.v4.new_code_cell("REPORT_TITLE = 'Trends for Fake Memorial Hospital 001'")
    own.metadata['tags'] = ['parameters']
    inj = nbformat.v4.new_code_cell("CASE_EXPORTS = 'C:/Users/someone/IPA/IPA_CaseHistory_*.xlsx'")
    inj.metadata['tags'] = ['injected-parameters']
    nb.cells = [own, inj, nbformat.v4.new_code_cell('print(1)')]
    nb.metadata['papermill'] = {'parameters': {'CASE_EXPORTS': 'C:/Users/someone'}, 'input_path': 'C:/x.ipynb',
                                'output_path': 'C:/y.ipynb'}
    d = Path(tempfile.mkdtemp())
    for published, says in ((True, 'manifest.json'), (False, 'keeps no record')):
        path = d / f'nb_{published}.ipynb'
        nbformat.write(nb, str(path))
        cli._prepare_filed_copy(path, published=published)
        text = path.read_text(encoding='utf-8')
        assert 'Fake Memorial' not in text and 'someone' not in text and 'x.ipynb' not in text, text
        assert says in text and 'print(1)' in text
        nbformat.validate(nbformat.read(str(path), as_version=4))


def _shown_as_images(name):
    """A notebook that shows `name` only in images, in every way a notebook can: a Markdown cell's attachments (an
    SVG, base64-encoded as Jupyter stores it, and a PNG), an SVG output, an HTML output with an SVG data: URI, a
    Markdown cell with one, inline SVG in an HTML output, and a PNG, PDF, JavaScript and widget view (with its saved
    state). Its text outputs (Markdown, HTML, JSON) hold only words the scan accepts."""
    import base64
    import nbformat
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="40"><text x="5" y="25">{name}</text></svg>'
    svg64 = base64.b64encode(svg.encode()).decode()
    png64 = base64.b64encode(b'\x89PNG\r\n\x1a\n' + name.encode()).decode()   # stands for a PNG that shows the name
    nb = nbformat.v4.new_notebook()
    md = nbformat.v4.new_markdown_cell('Site notes: ![a](attachment:note.svg) ![b](attachment:chart.png)\n\n'
                                       f'<img src="data:image/svg+xml;base64,{svg64}" alt="note">')
    md['attachments'] = {'note.svg': {'image/svg+xml': svg64}, 'chart.png': {'image/png': png64}}
    code = nbformat.v4.new_code_cell('show()')
    out = nbformat.v4.new_output
    view = {'model_id': 'wm7f3e', 'version_major': 2, 'version_minor': 0}
    code.outputs = [
        out('display_data', data={'image/svg+xml': svg, 'text/plain': '<IPython.core.display.SVG object>'}),
        out('display_data', data={'text/html': f'<p>Chart</p><img src="data:image/svg+xml;base64,{svg64}">'}),
        out('display_data', data={'image/png': png64, 'text/plain': '<Figure size 640x480 with 1 Axes>'},
            metadata={'image/png': {'width': 400}}),
        out('display_data', data={'application/pdf': png64, 'application/javascript': f'element.text("{name}")',
                                  'application/vnd.jupyter.widget-view+json': view, 'text/plain': 'Image(value=...)'}),
        out('display_data', data={'text/markdown': f'- Deposit Door: higher ![x](data:image/png;base64,{png64})',
                                  'application/json': {'periods': ['2026 Q3'], 'tickets': [12, 3]}}),
        out('execute_result', execution_count=1, data={'text/html': f'<div>{svg}</div><p>Door: normal</p>',
                                                       'text/plain': 'kept'})]
    nb.cells = [md, code]
    nb.metadata['widgets'] = {'application/vnd.jupyter.widget-state+json': {
        'state': {'wm7f3e': {'model_name': 'ImageModel', 'state': {'value': png64}}}, 'version_major': 2}}
    return nb, svg64, png64


def test_notebook_copy_keeps_only_what_the_scan_reads():
    """The filed copy of an executed notebook keeps only what its privacy scan reads: no cell attachment, no output
    format but text/plain, text/markdown, text/html and JSON (an image, SVG included, a PDF, JavaScript or a widget
    view becomes a short note), no widget state, no data: URI and no inline SVG drawing. A synthetic account name
    that the notebook shows in images only is then in the copy in no form, and the scan of the copy is 0."""
    import nbformat
    from ipa_trends import cli, engine
    name = 'Fake Community Clinic 012'
    nb, svg64, png64 = _shown_as_images(name)
    d = Path(tempfile.mkdtemp())
    path = d / 'executed.ipynb'
    nbformat.write(nb, str(path))
    cli._prepare_filed_copy(path)
    text = path.read_text(encoding='utf-8')
    for shown in (name, svg64[:24], svg64[-24:], png64[:24], 'element.text', 'ImageModel', 'wm7f3e'):
        assert shown not in text, shown
    kept = nbformat.read(str(path), as_version=4)
    nbformat.validate(kept)
    md, code = kept.cells
    assert 'attachments' not in md and md.source.startswith('Site notes: ') and cli.ATTACHMENTS_LEFT_OUT in md.source
    assert not re.search(r'data:[^,\s]*,', text, re.I) and '<svg' not in text and 'widgets' not in kept.metadata
    formats = [sorted(o.get('data', {})) for o in code.outputs]
    assert formats == [['text/plain'], ['text/html'], ['text/plain'], ['text/plain'],
                       ['application/json', 'text/markdown'], ['text/html', 'text/plain']], formats
    notes = [o.data.get('text/plain') for o in code.outputs]
    assert notes[0] == notes[2] == cli.LEFT_OUT and 'charts/' in cli.LEFT_OUT
    assert notes[3] == f'Image(value=...)\n{cli.LEFT_OUT}'            # readable text is kept, with the note after it
    assert code.outputs[2].metadata == {}                               # the PNG's size went with it
    assert code.outputs[1].data['text/html'] == '<p>Chart</p><img src="">'
    assert code.outputs[4].data['text/markdown'] == '- Deposit Door: higher ![x]()'
    assert code.outputs[4].data['application/json'] == {'periods': ['2026 Q3'], 'tickets': [12, 3]}
    assert code.outputs[5].data['text/html'] == f'<div>{cli.SVG_LEFT_OUT}</div><p>Door: normal</p>'
    real = PRIV.real_sets({name}, set(), set(), {'text': set(), 'digit': set()})
    saved = engine.real_strings
    engine.real_strings = lambda P: real
    try:
        assert engine.scan_notebook(CFG.resolve(), path) == 0
    finally:
        engine.real_strings = saved
    # text the scan reads is kept as it was, and a text that only mentions data (not a data: URI) is not touched
    plain = nbformat.v4.new_notebook()
    cell = nbformat.v4.new_markdown_cell('2026 Q1 starts before the data: 80 of 90 days covered, metadata: none')
    run = nbformat.v4.new_code_cell('x')
    run.outputs = [nbformat.v4.new_output('stream', name='stdout', text='Door: 3 tickets\n'),
                   nbformat.v4.new_output('display_data', data={'text/markdown': '**Fleet:** 6.4',
                                                                'text/plain': '<Markdown>'})]
    plain.cells = [cell, run]
    nbformat.write(plain, str(d / 'plain.ipynb'))
    cli._prepare_filed_copy(d / 'plain.ipynb')
    again = nbformat.read(str(d / 'plain.ipynb'), as_version=4)
    assert [c.source for c in again.cells] == [c.source for c in plain.cells]
    assert again.cells[1].outputs == plain.cells[1].outputs


def test_notebook_copy_keeps_text_shown_as_written():
    """The filed copy leaves out only what is drawn. An <svg> or a data: URI in Markdown code (a code span, a fenced
    block), console output or an error message is kept as written; an <svg> that is not closed loses its start tag
    only, not the rest of the cell; an output's readable text/plain is kept, the note after it. A data: URI or SVG
    written with character references in an attribute or a Markdown link (src="&#100;ata:...") is left out. Code
    that a renderer may read as HTML (inside raw HTML, after a link, a table cell, Pandoc's {=html}) is not kept."""
    import nbformat
    from ipa_trends import cli
    out = nbformat.v4.new_output
    png = 'iVBORw0KGgpGYWtlIFJlZ2lvbmFsIE1lZGljYWwgQ2VudGVyIDAwMQ=='       # stands for a PNG
    note = 'Charts are saved as PNG files, not as `<svg>` files.\n\nNext steps:\n- send `latest/report.pdf`'
    fence = 'SVG source:\n\n```html\n<svg width="10"><path d="M0 0"/></svg>\n```\n\nAfter the fence.'
    bare = 'Charts are not saved as <svg> files.\n\nNext steps: send the report.'
    mixed = f'`<svg>` and ![x](&#100;ata:image/png;base64,{png}) <svg><path d="M0 0"/></svg>'
    drawn = '<svg><path d="M0 0"/></svg>'
    as_html = [f'<div>\n`{drawn}`\n</div>', f'[x](`) {drawn} `', f'`{drawn}`{{=html}}', f'```{{=html}}\n{drawn}\n```',
               f'| `a | {drawn} ` |\n|---|---|']
    link = '<a title="Missing data: 3 months" href="https://example.org/?a=1&amp;b=2">notes</a>'
    code = nbformat.v4.new_code_cell('show()')
    code.outputs = [
        out('error', ename='ValueError', evalue='bad value: data:text/csv,1,2',
            traceback=['\x1b[0;31mValueError\x1b[0m: bad value: data:text/csv,1,2']),
        out('stream', name='stdout', text='see data:text/csv,1,2 and <svg width=1> here\n'),
        out('display_data', data={'text/plain': 'Eq(x, 2)', 'text/latex': '$x = 2$'}),
        out('display_data', data={'image/png': png, 'text/plain': '<Figure size 640x480 with 1 Axes>'}),
        out('display_data', data={'text/html': '<p>An unclosed <svg width=1> drawing</p><p>Kept after</p>'}),
        out('display_data', data={'text/html': f'<img src="&#100;ata:image/png;base64,{png}" alt="chart">'
                                               f'<img srcset="a.png 1x, &#x64;ata:image/png;base64,{png} 2x">'
                                               '<iframe srcdoc="&lt;svg&gt;&lt;path d=&quot;M0 0&quot;/&gt;"></iframe>'
                                               + link})]
    nb = nbformat.v4.new_notebook()
    nb.cells = [nbformat.v4.new_markdown_cell(t) for t in (note, fence, bare, mixed)] + [code]
    nb.cells += [nbformat.v4.new_markdown_cell(t) for t in as_html]
    path = Path(tempfile.mkdtemp()) / 'executed.ipynb'
    nbformat.write(nb, str(path))
    cli._prepare_filed_copy(path)
    kept = nbformat.read(str(path), as_version=4)
    nbformat.validate(kept)
    assert [c.source for c in kept.cells[:3]] == [note, fence, bare.replace('<svg>', cli.SVG_LEFT_OUT)]
    assert kept.cells[3].source == f'`<svg>` and ![x]() {cli.SVG_LEFT_OUT}'
    assert [c.source for c in kept.cells[5:]] == [t.replace(drawn, cli.SVG_LEFT_OUT) for t in as_html]
    o = kept.cells[4].outputs
    assert o[0] == code.outputs[0] and o[1] == code.outputs[1]           # the error and the stream as they were
    assert o[2].data == {'text/plain': f'Eq(x, 2)\n{cli.LEFT_OUT}'} and o[3].data == {'text/plain': cli.LEFT_OUT}
    assert o[4].data['text/html'] == f'<p>An unclosed {cli.SVG_LEFT_OUT} drawing</p><p>Kept after</p>'
    assert o[5].data['text/html'] == '<img src="" alt="chart"><img srcset=""><iframe srcdoc=""></iframe>' + link
    assert png[:16] not in path.read_text(encoding='utf-8')


def test_notebook_engine_publishes_after_the_scan():
    """--engine notebook: the notebook only stages its run, and the command line publishes it, with the executed
    notebook in its run folder (not in latest/), once the notebook's outputs pass the privacy scan. A real identifier
    in them (P01, exit 1) publishes nothing, latest/ included, and deletes the notebook; so does a P01 from the run's
    own scan inside the notebook, whose parameters cell may hold the leak. No temporary folder stays."""
    import contextlib
    import io
    import json
    import os
    import nbformat
    from ipa_trends import cli, engine, nbexec
    d = Path(tempfile.mkdtemp())
    (d / 'tmp').mkdir()
    out, mode = d / 'out', {}

    class Failed(Exception):
        ename, evalue = 'PrivacyError', ("P01: the privacy scan found real identifiers in 1 output field(s): "
                                         "['report and charts']; nothing was published")

    def fake(notebook, out_path, params, cwd=None, kernel_name='python3'):     # what run_and_show does in the kernel
        handoff = Path(os.environ['IPA_TRENDS_RESULT'])
        if mode.get('p01'):                      # e.g. an account name in REPORT_TITLE
            nbformat.write(nbformat.v4.new_notebook(), str(out_path))
            handoff.write_text(json.dumps({'ok': False, 'code': 'P01', 'stage': 'privacy scan', 'exit_code': 1}))
            raise Failed()
        stage = handoff.parent / 'stage'
        stage.mkdir()
        (stage / 'rates.csv').write_text('a\n1\n')
        (stage / 'manifest.json').write_text('{}')
        nbformat.write(nbformat.v4.new_notebook(), str(out_path))
        handoff.write_text(json.dumps({'ok': True, 'run_id': 'r1', 'output_dir': str(out), 'staged': str(stage),
                                       'run_dir': str(out / 'runs' / 'r1'), 'latest_dir': str(out / 'latest'),
                                       'distribution_ready': True, 'warnings': [],
                                       'summary': {'latest_label': '2026 Q3', 'frequency_name': 'quarterly'}}))
    saved = nbexec.execute, sys.modules.get('papermill'), engine.scan_notebook, tempfile.tempdir
    nbexec.execute, sys.modules['papermill'], tempfile.tempdir = fake, None, str(d / 'tmp')
    argv = ['run', '--engine', 'notebook', '--set', f'OUTPUT_DIR={out}', '--quiet']
    try:
        engine.scan_notebook = lambda P, path: 2
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = cli.main(argv)
        assert rc == 1 and 'P01' in err.getvalue() and not (out / 'latest').exists() and not (out / 'runs').exists()
        rec = next(out.glob('failed/*/error.txt'))
        assert rec.read_text().startswith('code: P01\nstage: notebook privacy scan\nexit_code: 1\n')
        assert not (rec.parent / 'executed_notebook.ipynb').exists() and not list((d / 'tmp').iterdir())
        engine.scan_notebook = lambda P, path: 0
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            rc = cli.main(argv)
        assert rc == 0 and (out / 'latest' / 'rates.csv').exists() and 'Executed notebook saved to' in said.getvalue()
        assert (out / 'runs' / 'r1' / 'executed_notebook.ipynb').exists()
        assert not (out / 'latest' / 'executed_notebook.ipynb').exists() and not list((d / 'tmp').iterdir())
        mode['p01'] = True
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = cli.main(['run', '--engine', 'notebook', '--set', f'OUTPUT_DIR={d / "out2"}', '--quiet'])
        rec = next((d / 'out2').glob('failed/*/error.txt'))
        assert rc == 1 and rec.read_text().startswith('code: P01\nstage: privacy scan\nexit_code: 1\n')
        assert not (rec.parent / 'executed_notebook.ipynb').exists() and not (d / 'out2' / 'runs').exists()
        assert 'so it was deleted' in err.getvalue() and not list((d / 'tmp').iterdir())
    finally:
        nbexec.execute, engine.scan_notebook, tempfile.tempdir = saved[0], saved[2], saved[3]
        if saved[1] is None:
            sys.modules.pop('papermill', None)
        else:
            sys.modules['papermill'] = saved[1]


def test_only_if_new_runs_when_latest_cannot_be_looked_at():
    """--only-if-new: when latest/manifest.json cannot even be looked at (OUTPUT_DIR lies below a folder this account
    may not search, where Path.exists raises PermissionError), the latest run is taken as not published, so the run
    goes ahead and publishing stops it with an E30 that names the folder; before, the check itself stopped the run
    with E99. Simulated by making Path.exists raise; on POSIX, not as root, also with a real folder of mode 0."""
    import os
    import types
    from unittest import mock
    from ipa_trends import cli
    d = Path(tempfile.mkdtemp())
    P = types.SimpleNamespace(output_dir=d / 'locked' / 'out')

    def refused(self, *args, **kwargs):
        raise PermissionError(13, 'Permission denied', str(self))
    with mock.patch.object(Path, 'exists', refused):
        assert cli._already_published(P) is False
    if os.name == 'posix' and os.geteuid() != 0:          # root may search any folder
        (d / 'locked').mkdir()
        os.chmod(d / 'locked', 0)
        try:
            assert cli._already_published(P) is False
        finally:
            os.chmod(d / 'locked', 0o700)


def test_notebook_only_if_new_reads_the_notebook_parameters():
    """--engine notebook --only-if-new compares the latest run with the parameters the notebook will run with: its
    parameters cell overlaid with the parameter file and --set. After a quarterly run, editing the cell to monthly
    runs and publishes a monthly run; an unchanged notebook with unchanged inputs is skipped; a cell whose values
    cannot be read without running it (a value that is not a literal, a parameter set in another cell) never is."""
    import contextlib
    import io
    import json
    import os
    import shutil
    import nbformat
    from ipa_trends import cli, engine, nbexec
    from ipa_trends import publish as PUB
    d = Path(tempfile.mkdtemp())
    (d / 'tmp').mkdir()
    raw, out, scratch = d / 'raw', d / 'out', d / 'ticket_trends.ipynb'
    raw.mkdir()
    for f in ('IPA_CaseHistory_2026-11-15.xlsx', 'IPA_Active_Equipment_list_2026-11-14.xlsx'):
        wb = openpyxl.Workbook()
        wb.active['A1'] = f                       # the rerun key reads the files' bytes and dates only
        wb.save(raw / f)
    shutil.copy(TRENDS / 'ticket_trends.ipynb', scratch)
    runs = []

    def fake(notebook, out_path, params, cwd=None, kernel_name='python3'):  # the kernel: its cell, then the injected
        ns = {}
        exec(next(c.source for c in nbformat.read(str(notebook), as_version=4).cells
                  if 'parameters' in c.metadata.get('tags', [])), ns)
        ns.update(params)
        P = CFG.resolve(CFG.collect(ns))
        key = PUB.input_key(P.public(), INP.key_inputs(P, *INP.find_inputs(P, INP.Warnings())))
        runs.append(f"r{len(runs)}_{P.public()['RERUN_FREQUENCY']}_{key[:8]}")
        handoff = Path(os.environ['IPA_TRENDS_RESULT'])
        (handoff.parent / 'stage').mkdir()
        (handoff.parent / 'stage' / 'manifest.json').write_text(json.dumps({'input_key': key,
                                                                             'parameters': P.public()}))
        nbformat.write(nbformat.v4.new_notebook(), str(out_path))
        handoff.write_text(json.dumps({'ok': True, 'run_id': runs[-1], 'output_dir': str(P.output_dir),
                                       'staged': str(handoff.parent / 'stage'), 'latest_dir': str(out / 'latest'),
                                       'distribution_ready': True, 'params': P.public(), 'summary': {},
                                       'warnings': []}))

    def run(*extra):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            rc = cli.main(['run', '--engine', 'notebook', '--set', f'CASE_EXPORTS={raw}/IPA_CaseHistory_*.xlsx',
                           '--set', f'EQUIPMENT_LISTS={raw}/IPA_Active_Equipment_list_*.xlsx', '--set',
                           f'OUTPUT_DIR={out}', '--quiet'] + list(extra))
        assert rc == 0, rc
        return 'Nothing new' in said.getvalue()

    def latest():
        return json.loads((out / 'latest' / 'manifest.json').read_text())['parameters']['RERUN_FREQUENCY']

    def edit(nb_path, change):
        nb = nbformat.read(str(nb_path), as_version=4)
        change(nb, next(c for c in nb.cells if 'parameters' in c.metadata.get('tags', [])))
        nbformat.write(nb, str(nb_path))

    def cell_text(old, new):
        def change(nb, cell):
            assert old in cell.source
            cell.source = cell.source.replace(old, new)
        return change
    saved = nbexec.execute, sys.modules.get('papermill'), engine.scan_notebook, tempfile.tempdir, cli.NOTEBOOK
    nbexec.execute, sys.modules['papermill'], tempfile.tempdir, cli.NOTEBOOK = fake, None, str(d / 'tmp'), scratch
    engine.scan_notebook = lambda P, path: 0     # the workbooks above hold nothing to scan for
    try:
        assert not run() and latest() == '3M' and len(runs) == 1                  # a quarterly run
        assert run('--only-if-new') and len(runs) == 1                            # nothing new: skipped
        edit(scratch, cell_text("RERUN_FREQUENCY = 'quarterly'", "RERUN_FREQUENCY = 'monthly'"))
        assert not run('--only-if-new') and len(runs) == 2 and latest() == '1M'   # the cell says monthly: it runs
        assert run('--only-if-new') and len(runs) == 2                            # and is then up to date
        assert not run('--only-if-new', '--set', 'RERUN_FREQUENCY=quarterly') and latest() == '3M'   # --set wins
        assert run('--only-if-new', '--set', 'RERUN_FREQUENCY=quarterly') and len(runs) == 3
        edit(scratch, cell_text("RERUN_FREQUENCY = 'monthly'", "RERUN_FREQUENCY = 'quarter' + 'ly'"))
        assert not run('--only-if-new') and not run('--only-if-new') and len(runs) == 5   # not a literal: never skipped
        assert not list((d / 'tmp').iterdir())
    finally:
        nbexec.execute, engine.scan_notebook, tempfile.tempdir, cli.NOTEBOOK = saved[0], saved[2], saved[3], saved[4]
        if saved[1] is None:
            sys.modules.pop('papermill', None)
        else:
            sys.modules['papermill'] = saved[1]

    # what the notebook will run with, read from copies of the committed notebook
    def read(change, name):
        path = d / f'{name}.ipynb'
        shutil.copy(TRENDS / 'ticket_trends.ipynb', path)
        edit(path, change)
        return cli._cell_parameters(path)

    def add_cell(source):
        return lambda nb, cell: nb.cells.insert(nb.cells.index(cell) + 1, nbformat.v4.new_code_cell(source))
    assert read(lambda nb, cell: None, 'same') == CFG.DEFAULTS
    assert read(cell_text('# ---- Cadence', 'import os  # ---- Cadence'), 'ignored') == CFG.DEFAULTS
    other = add_cell('%matplotlib inline\nfrom IPython.display import HTML, SVG\nsite = 1')   # no parameter
    assert read(other, 'other') == CFG.DEFAULTS
    assert read(cell_text("REPORT_TITLE = 'IPA service-ticket trends'", "REPORT_TITLE = 'Trends'"), 'title') == {
        **CFG.DEFAULTS, 'REPORT_TITLE': 'Trends'}
    for name, change in (('untagged', lambda nb, cell: cell.metadata.update(tags=[])),
                         ('not_literal', cell_text('N_BOOT = 2000', 'N_BOOT = 2 * 1000')),
                         ('magic_in_cell', cell_text('# ---- Cadence', '%load_ext autoreload')),
                         ('other_cell', add_cell("OUTPUT_DIR = 'elsewhere'")),
                         ('loop', add_cell('for N_BOOT in (400,):\n    pass')),
                         ('imported', add_cell('from settings import N_BOOT')),
                         ('defined', add_cell('def OUTPUT_DIR():\n    pass')),
                         ('star', add_cell('from os.path import *'))):
        assert read(change, name) is None, name
    assert cli._cell_parameters(d / 'missing.ipynb') is None
    # names the notebook would stop on (E22): the run is not skipped, so the notebook says so
    for name, change in (('typo', cell_text("RERUN_FREQUENCY = 'quarterly'", "RERUN_FREQUENCEY = 'monthly'")),
                         ('lower', cell_text("RERUN_FREQUENCY = 'quarterly'", "rerun_frequency = 'monthly'"))):
        read(change, name)
        cli.NOTEBOOK = d / f'{name}.ipynb'
        try:
            assert cli._notebook_run_params(CFG.resolve()) is None, name
        finally:
            cli.NOTEBOOK = saved[4]


def test_notebook_only_if_new_never_skips_code_that_can_set_a_parameter():
    """--only-if-new with --engine notebook never skips a notebook whose other cells can set a parameter without an
    assignment the command line can read: a magic other than %matplotlib, %load_ext, %autoreload and %config (%run of
    a parameter file, %time around an assignment, a cell magic), a call to exec, eval, globals, locals, vars, setattr,
    __import__ or get_ipython, or a module imported under an ALL-CAPS name (the notebook stops on it, E22); nor one
    that reaches the notebook's namespace another way (__main__.N_BOOT = 400, a __dict__, a frame's f_globals, a
    function's __globals__) or uses those functions under another name (run = exec). The committed notebook, whose
    run cell hands globals() to config.collect, is still read, and so are those magics and ordinary code."""
    import shutil
    import nbformat
    from ipa_trends import cli
    d = Path(tempfile.mkdtemp())

    def read(name, source):
        path = d / f'{name}.ipynb'
        shutil.copy(TRENDS / 'ticket_trends.ipynb', path)
        nb = nbformat.read(str(path), as_version=4)
        if source is not None:
            cell = next(c for c in nb.cells if 'parameters' in c.metadata.get('tags', []))
            nb.cells.insert(nb.cells.index(cell) + 1, nbformat.v4.new_code_cell(source))
        nbformat.write(nb, str(path))
        return cli._cell_parameters(path)
    assert read('committed', None) == CFG.DEFAULTS
    assert read('kept_magics', '%matplotlib inline\n%load_ext autoreload\n%autoreload 2\n'
                               "%config InlineBackend.figure_format = 'retina'\n!echo ok") == CFG.DEFAULTS
    assert read('collect', 'params = config.collect(globals())') == CFG.DEFAULTS
    assert read('ordinary', "import pandas as pd\nfrom IPython.display import display\ndf = pd.DataFrame({'a': [1]})\n"
                            "df.columns = ['b']\nif __name__ == '__main__':\n    display(df)") == CFG.DEFAULTS
    for name, source in (('run', '%run monthly_params.py'),
                         ('time', "%time RERUN_FREQUENCY = 'monthly'"),
                         ('indented', 'if True:\n    %run monthly_params.py'),
                         ('cell_magic', "%%capture\nprint('quiet')"),
                         ('exec', "exec(\"RERUN_FREQUENCY = 'monthly'\")"),
                         ('eval', "eval('1 + 1')"),
                         ('globals_update', "globals().update(RERUN_FREQUENCY='monthly')"),
                         ('globals_item', "globals()['RERUN_FREQUENCY'] = 'monthly'"),
                         ('locals', "locals()['N_BOOT'] = 400"),
                         ('vars', 'vars().update(N_BOOT=400)'),
                         ('setattr', "import sys\nsetattr(sys.modules[__name__], 'N_BOOT', 400)"),
                         ('import', "__import__('settings')"),
                         ('get_ipython', "get_ipython().run_line_magic('run', 'monthly_params.py')"),
                         ('collect_exec', "config.collect(exec(\"N_BOOT = 400\"))"),
                         ('module_alias', 'import numpy as NP'),
                         ('main_attribute', 'import __main__\n__main__.N_BOOT = 400'),
                         ('modules_attribute', 'import sys\nsys.modules[__name__].N_BOOT = 400'),
                         ('del_attribute', 'import sys\ndel sys.modules[__name__].N_BOOT'),
                         ('main_dict', "import sys\nsys.modules['__main__'].__dict__.update(N_BOOT=400)"),
                         ('frame_globals', "import sys\nsys._getframe().f_globals['N_BOOT'] = 400"),
                         ('function_globals', "def f():\n    pass\nf.__globals__['N_BOOT'] = 400"),
                         ('dunder_setattr', "import sys\nsys.modules[__name__].__setattr__('N_BOOT', 400)"),
                         ('exec_alias', "run = exec\nrun('N_BOOT = 400')"),
                         ('exec_import_alias', "from builtins import exec as run\nrun('N_BOOT = 400')"),
                         ('builtins_getattr', "import builtins\ngetattr(builtins, 'exec')('N_BOOT = 400')"),
                         ('ipython_alias', "from IPython import get_ipython as ip\nip().user_ns['N_BOOT'] = 400")):
        assert read(name, source) is None, name


def test_notebook_show_says_where_the_outputs_are():
    """The notebook says '(also copied to latest/)' only when latest/ was replaced; a back-run says it was not, and
    so does a run that is not ready to distribute, which names its run folder instead."""
    from types import SimpleNamespace
    from ipa_trends import notebook as NB
    shown, real = [], NB._display
    NB._display = lambda: (shown.append, (lambda s: s), (lambda filename: filename), (lambda s: s))
    try:
        for latest, ready in (('/x/latest', True), (None, True), (None, False)):
            NB.show(SimpleNamespace(summary={'latest_label': '2025 Q2', 'frequency_name': 'quarterly'}, tables={},
                                    warnings=[], paths={'run_dir': '/x/runs/r', 'latest_dir': latest,
                                                        'distribution_ready': ready}))
    finally:
        NB._display = real
    assert 'also copied to `latest/`' in shown[0] and 'back-run' not in shown[0]
    assert 'a back-run: `latest/` was not changed' in shown[1] and 'also copied' not in shown[1]
    assert 'not ready to distribute: `latest/` was not changed; the files are in `runs/r/`' in shown[2], shown[2]
    assert 'back-run' not in shown[2] and 'also copied' not in shown[2] and 'Ready to distribute: **no**' in shown[2]


def test_notebook_says_where_the_failure_is_recorded():
    """Run All that stops prints where the failure record is (or why there is none) before the error itself."""
    import contextlib
    import io
    from ipa_trends import notebook as NB
    d = Path(tempfile.mkdtemp())
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        try:
            NB.run_and_show({'CASE_EXPORTS': str(d / 'missing' / '*.xlsx'), 'OUTPUT_DIR': str(d / 'out')})
        except InputError as e:
            assert e.code == 'E01' and e.failure_record[0].exists()
        else:
            raise AssertionError('no E01')
    assert said.getvalue().startswith(f"Failure record: {d / 'out' / 'failed'}")


# ------------------------------------------------------------------------------------------------ privacy
def test_privacy_scan_and_masking():
    real = PRIV.real_sets({'Fake Memorial Hospital 017'}, {'FT9000123', '90000042'}, {'90000042'},
                          {'text': {'Testville 05'}, 'digit': {'10098'}})
    clean = pd.DataFrame({'stratum': ['2026 Q2', 'FY2027', 'LVD-Remote-2.0'], 'run_id': ['2026-11-14_3M_a1b2c3d4'] * 3})
    assert PRIV.scan_frame(clean, real, 't') == {}
    leak = pd.DataFrame({'stratum': ['ok', 'fake memorial hospital 017 east'], 'note': ['zip 10098', '']})
    hits = PRIV.scan_frame(leak, real, 't')
    assert hits == {'t.stratum': 1, 't.note': 1}
    assert PRIV.scan_texts(['Customer at Testville 05 site'], real, 'r') == {'r': 1}
    assert '[redacted]' in PRIV.redact('ticket at Fake Memorial Hospital 017 today', real)


def test_privacy_allow_never_covers_an_identifier():
    """PRIVACY_ALLOW lets a genuine collision through, but never an account name or a serial (letters included)."""
    real = PRIV.real_sets(names={'Acme Clinic'}, ids={'AB1234'}, cases=set(), private={'text': {'Remote'}})
    vocab = PRIV.trusted_vocabulary(CFG.resolve())
    def hits(allow):
        return PRIV.scan_texts(['model AB1234', 'Acme Clinic', 'LVD Remote'], PRIV.for_outputs(real, vocab, allow),
                               'x').get('x', 0)
    assert hits([]) == 3, hits([])
    assert hits(['Remote']) == 2, hits(['Remote'])                       # the collision goes through
    assert hits(['AB1234', 'Acme Clinic', 'Remote']) == 2                # the serial and the account never do
    # a placeholder serial that is a trusted word ('UNKNOWN') must not stop every run on the 'Unknown' cohort label
    real = PRIV.real_sets(names={'Acme Clinic'}, ids={'UNKNOWN', 'AB1234'}, cases=set(), private={})
    assert PRIV.scan_texts(['install cohort Unknown', 'install date unknown'],
                           PRIV.for_outputs(real, vocab, []), 'x') == {}
    assert PRIV.scan_texts(['model AB1234'], PRIV.for_outputs(real, vocab, ['AB1234']), 'x') == {'x': 1}


def test_privacy_counts_short_and_numeric_account_names():
    """Account names count from one character: a three-letter account typed into REPORT_TITLE, or a fully numeric
    account name of five digits inside a label, stops publication (P01) with nothing published. Text accounts match
    whole words; numeric ones whole cells and tokens of four or more digits. Two kinds of short account name cannot be
    told apart from what the package writes, so they are left out and only counted in the manifest: a one-word name of
    one to three characters that is one of the package's exempt short words, the short words its outputs hold (an
    account named 'IPA', the client's own name, which the default title and the input file names hold, stopped every
    run), and a number of one to three digits (an Account Name cell holding 0 stopped every run on a chart's tick
    label). A short word that only the package's code, docstrings or console messages hold ('Abc', 'BH', and 'MIT'
    now that W09's fix names no team), or REQUEST_TYPES_LOCAL, is not one of them: such accounts are looked for.
    Cities, locations and notes keep the length and digit filters, and no other account is exempt, by the trusted words
    or by PRIVACY_ALLOW. A third kind, a name made only of generated formats ('2019'), is left out too:
    test_privacy_finds_names_holding_a_year."""
    import json
    from ipa_trends.errors import PrivacyError
    d = Path(tempfile.mkdtemp())
    real = PRIV.real_sets({'Fake Memorial Hospital 017', 'Zqx', '40917', '417', 'IPA', '0', '#12'}, {'FT9000123'},
                          set(), {'text': {'Zqx', 'Ada', 'Testville 05', '2207'}, 'digit': {'10098'}})

    def published(out, models, **params):
        P = CFG.resolve({'OUTPUT_DIR': str(d / out), 'MAKE_CHARTS': False, 'MAKE_REPORT': False, **params})
        try:
            return _published(P, real, models=models), None
        except PrivacyError as e:
            return None, e
    for out, what, models, params in (
            ('title', 'a 3-letter account typed into REPORT_TITLE', ['LVD-Remote-2.0'],
             {'REPORT_TITLE': 'Trends for Zqx'}),
            ('label', 'a numeric account name in a model label', ['LVD-Remote-2.0', 'LVD 40917'], {})):
        paths, e = published(out, models, **params)
        assert e is not None and e.code == 'P01' and e.exit_code == 1, f'{what} was published'
        assert not (d / out / 'runs').exists() and not (d / out / 'latest').exists(), what
    # the default title ('IPA service-ticket trends'), the input file names and whole cells '0' and '12' publish
    paths, e = published('clean', ['LVD-Remote-2.0', 'Zqxa 4091', '0', '12'])
    assert e is None and paths['latest_dir'].exists(), e
    text = (paths['run_dir'] / 'manifest.json').read_text()
    assert 'IPA service-ticket trends' in text and 'IPA_CaseHistory' in text
    assert json.loads(text)['privacy']['hits'] == 0
    assert json.loads(text)['privacy']['account_names_left_out'] == {'short_trusted_words': 1, 'short_numbers': 3,
                                                                     'like_generated_labels': 0}
    s = PRIV.output_strings(real, CFG.resolve({'PRIVACY_ALLOW': ['Zqx']}))
    assert 'zqx' in s['text'] and '40917' in s['digit'] and not {'ada', '2207'} & (s['text'] | s['digit'])
    assert not {'ipa', '417', '0', '12'} & (s['text'] | s['digit']), s
    hits = {t: PRIV.scan_texts([t], s, 'x') for t in ('Trends for Zqx', 'ZQX-2 site', 'zqxa', 'model LVD 40917',
                                                      '40917', '409170', '417', 'model 417', '2207 visits',
                                                      'IPA service-ticket trends', '0', '12', 'the previous 12 months')}
    assert {t for t, h in hits.items() if h} == {'Trends for Zqx', 'ZQX-2 site', 'model LVD 40917', '40917'}, hits
    # an account name of four or more characters counts even when it equals a trusted word, PRIVACY_ALLOW or not
    word = PRIV.real_sets({'Fleet', 'All'}, set(), set(), {'text': {'All'}})
    assert {'fleet', 'all'} <= PRIV.trusted_vocabulary(CFG.resolve())
    s = PRIV.output_strings(word, CFG.resolve({'PRIVACY_ALLOW': ['Fleet', 'All']}))
    assert 'fleet' in s['text'] and 'all' not in s['text'], s
    assert s['left_out'] == {'short_trusted_words': 1, 'short_numbers': 0, 'like_generated_labels': 0}, s['left_out']
    # only the package's exempt short words are left out: not a word that only its code, docstrings or console messages
    # hold (abc, bh, mit), nor a Category of REQUEST_TYPES_LOCAL, which the analyst copies from the export
    local = d / 'local.csv'
    local.write_text('trouble_code,category,group\nSoftware,Kyo,Software\n')
    P = CFG.resolve({'REQUEST_TYPES_LOCAL': str(local)})
    assert {'abc', 'bh', 'mit'} <= PRIV.package_words() and 'kyo' in PRIV.trusted_vocabulary(P)
    short = PRIV.real_sets({'Abc', 'BH', 'Zac', 'MIT', 'TD', 'Kyo', 'IPA', 'All', 'Q3', 'SAM', 'W04', '3M'}, set(),
                           set(), {})
    s = PRIV.output_strings(short, P)
    assert {'abc', 'bh', 'zac', 'mit', 'td', 'kyo'} <= s['text'], s['text']
    assert not {'ipa', 'all', 'q3', 'sam', 'w04', '3m'} & s['text'], s['text']
    assert s['left_out'] == {'short_trusted_words': 6, 'short_numbers': 0, 'like_generated_labels': 0}, s['left_out']
    hits = {t: PRIV.scan_texts([t], s, 'x') for t in ('Trends for Abc', 'Model LVD BH', 'MIT', 'Kyo: higher',
                                                      'IPA service-ticket trends', 'all tickets', '2026 Q3', 'SAM')}
    assert {t for t, h in hits.items() if h} == {'Trends for Abc', 'Model LVD BH', 'MIT', 'Kyo: higher'}, hits


def test_privacy_label_for_a_blank_account_is_not_a_name():
    """'[no account]', the package's own label for machines listed without an Account Name, is not a real name: W22
    quotes it in the manifest, and a list with a blank Account Name still publishes (it stopped with P01)."""
    from ipa_trends.errors import PrivacyError
    from ipa_trends.inputs import NO_ACCOUNT
    real = PRIV.real_sets({'Fake Memorial Hospital 017', NO_ACCOUNT}, set(), set(), {})
    P = CFG.resolve({'OUTPUT_DIR': str(Path(tempfile.mkdtemp()) / 'out'), 'MAKE_CHARTS': False, 'MAKE_REPORT': False})
    w22 = {'code': 'W22', 'message': f'equipment list: 3 machine(s) have no Account Name; grouped as {NO_ACCOUNT!r}',
           'fix': None, 'blocking': False}
    try:
        paths = _published(P, real, warnings=[w22], models=('LVD-Remote-2.0', NO_ACCOUNT))
    except PrivacyError as e:
        raise AssertionError(f'a list with a blank Account Name stopped: {e.code} {e.message}') from None
    assert paths['latest_dir'].exists() and 'no account' not in real['text'] | real['accounts']
    assert 'fake memorial hospital 017' in real['accounts']


def test_privacy_finds_names_holding_a_year():
    """Years and the other generated formats are masked only where digit identifiers are matched: a text name keeps
    them, so an account name holding a year-like number or a cadence code is found in a title, in a table cell and in
    REPORT_TITLE (P01, nothing published). They were masked out of every output, so such names were never found. A
    name made only of generated formats ('2019', '#2019', 'FY2026', '36M') cannot be told apart from the package's own
    labels: it is left out and counted under like_generated_labels ('3M', a cadence code, is a short trusted word).
    Digit identifiers still meet the masked text: a case number equal to a year is not a hit."""
    import json
    from ipa_trends.errors import PrivacyError
    P = CFG.resolve()
    names = ['Fake Memorial Hospital 2017', 'Fake Store #2045', 'Fake Vision 2020 Eye Center', '24M Fake Health Care']
    real = PRIV.real_sets(set(names) | {'2019', '#2019', 'FY2026', '36M', '3M'}, set(), {'2019', '90000042'},
                          {'text': {'FY2026', 'Room 2019'}, 'digit': set()})
    s = PRIV.output_strings(real, P)
    for name in names:
        assert PRIV.scan_texts([f'Trends for {name}'], s, 'title') == {'title': 1}, name
        table = pd.DataFrame({'issue': ['Door', f'{name} / Door'], 'tickets': [4, 3]})
        assert PRIV.scan_frame(table, s, 'changes') == {'changes.issue': 1}, name
    assert PRIV.scan_texts(['trends for FAKE STORE 2045'], s, 'x') == {'x': 1}
    assert s['left_out'] == {'short_trusted_words': 1, 'short_numbers': 0, 'like_generated_labels': 3}, s['left_out']
    assert not {'2019', 'fy2026', '36m', '3m'} & s['text'] and s['digit'] == {'2019', '90000042'}, s   # case numbers
    for text in ('2026 Q3 against FY2026', '36M of history', 'run 2026-11-14_3M_9987c8ce',
                 'generated 2026-11-14T10:22:33', '2019', 'Before 2019'):
        assert PRIV.scan_texts([text], s, 'x') == {}, text
    assert PRIV.scan_frame(pd.DataFrame({'note': ['2019', 'case 90000042']}), s, 't') == {'t.note': 1}
    assert 'room 2019' in s['text'] and PRIV.scan_texts(['seen in Room 2019'], s, 'x') == {'x': 1}
    # publish.publish: the name typed into REPORT_TITLE stops publication; '2019' alone is counted in the manifest
    d = Path(tempfile.mkdtemp())
    try:
        _published(CFG.resolve({'OUTPUT_DIR': str(d / 'title'), 'MAKE_CHARTS': False, 'MAKE_REPORT': False,
                                'REPORT_TITLE': 'Trends for Fake Memorial Hospital 2017'}), real)
        raise AssertionError('an account name ending in a year was published in REPORT_TITLE')
    except PrivacyError as e:
        assert e.code == 'P01' and not (d / 'title' / 'runs').exists() and not (d / 'title' / 'latest').exists()
    paths = _published(CFG.resolve({'OUTPUT_DIR': str(d / 'clean'), 'MAKE_CHARTS': False, 'MAKE_REPORT': False}),
                       PRIV.real_sets({'2019', 'Fake Memorial Hospital 2017'}, set(), set(), {}))
    left_out = json.loads((paths['run_dir'] / 'manifest.json').read_text())['privacy']['account_names_left_out']
    assert left_out == {'short_trusted_words': 0, 'short_numbers': 0, 'like_generated_labels': 1}, left_out


def test_privacy_plain_text_is_not_looked_for():
    """The equipment list's address, city, location and notes are not looked for when every word of them is a word the
    package can write, a number or a generated format: such a cell cannot be told apart from the dates, period and
    cohort labels and sentences of the outputs, which the scan reads with their years since names holding a year are
    matched whole. A word that only a docstring holds does not make a cell plain. Account names and identifiers are
    looked for all the same: a phone number made only of digits groups, an account named like a date (left out and
    counted), and an address holding a year. Strings made only of generated formats are not looked for either, in any
    order ('2026-01-01T09:30:00', where the year sits inside a timestamp)."""
    P = CFG.resolve()
    plain = ['2026-01-01', '2026-01-01T09:30:00', '2026 Q3', 'Q3 2025', 'Sep 2026', 'Jul-Sep 2026', '2026-11',
             'Training 2016', 'Before 2016', 'Main Floor', 'FY2027 Q1', '36M']
    docs_only = sorted(w for w in PRIV.package_words() - PRIV.written_words() - PRIV.account_safe_words()
                       - PRIV.request_type_words(PRIV.REQUEST_TYPES) if w.isalpha() and len(w) >= 4)[0]
    looked = ['2045 Fakewood Street', 'Room 2019', f'{docs_only.title()} 2016']
    real = PRIV.real_sets({'Fake Memorial Hospital 2017', '2026-01-01'}, {'617-555-0100', 'FY2031', 'FY2031A'}, set(),
                          {'text': set(plain) | set(looked), 'digit': set()})
    s = PRIV.output_strings(real, P)
    assert not {PRIV.name_key(x) for x in plain} & s['text'], sorted({PRIV.name_key(x) for x in plain} & s['text'])
    assert {PRIV.name_key(x) for x in looked} <= s['text'], (sorted(s['text']), looked)
    assert {'617 555 0100', 'fy2031a', 'fake memorial hospital 2017'} <= s['text'] and 'fy2031' not in s['text']
    assert s['left_out'] == {'short_trusted_words': 0, 'short_numbers': 0, 'like_generated_labels': 1}, s['left_out']
    assert PRIV.like_generated('2026-01-01T09:30:00') and PRIV.like_generated('2026-01-01')
    assert not PRIV.like_generated('Store 2026-01-01')
    out = pd.DataFrame({'period_start': ['2026-01-01', '2026-07-01'], 'label': ['2026 Q1', 'Jul-Sep 2026'],
                        'sentence': ['Training: 2016-18 installs stand out', 'Sep 2026 against Q3 2025'],
                        'run_id': ['2026-11-14_3M_9987c8ce', '2026-11-14_3M_9987c8ce']})
    assert PRIV.scan_frame(out, s, 'rates') == {}, PRIV.scan_frame(out, s, 'rates')
    for text in ('seen at 2045 Fakewood Street', 'Room 2019 call-outs', f'{docs_only} 2016 rates',
                 'call 617-555-0100', 'Trends for Fake Memorial Hospital 2017'):
        assert PRIV.scan_texts([text], s, 'x') == {'x': 1}, text


def test_privacy_folds_accents_width_and_case():
    """Real strings and outputs are folded the same way before they are compared (NFKC, accents dropped, case folded),
    so an accented name typed without its accents, stored decomposed (NFD), typed in fullwidth letters or with its
    sharp s written ss (casefold, which lower() does not do) is found. The
    one-to-three-character rule applies to the folded name ('Allé' has four letters; it is not the trusted word
    'all'), and a name in another script, which the verbatim normaliser would drop, is matched as a substring of the
    folded text, whitespace collapsed, in free text and table cells."""
    import unicodedata
    P = CFG.resolve()
    nfd = unicodedata.normalize('NFD', 'Lévis')
    for name, typed in (('Lévis', 'Trends for Levis'), ('Levis', 'Trends for Lévis'), (nfd, 'Trends for Lévis'),
                        ('Lévis', f'Trends for {nfd}'), ('ＢＨ', 'Trends for BH'), ('BH', 'Trends for ＢＨ'),
                        ('Allé', 'Trends for Alle'),
                        ('Hôtel-Dieu Fictif de Lévis', 'Trends for HOTEL-DIEU FICTIF DE LEVIS'),
                        ('Fake Łódź Clinic', 'Trends for Fake Lodz clinic'),
                        ('Fake Acme™ Clinic', 'Trends for Fake Acme Clinic'),
                        ('Fakestraße Klinik', 'Trends for FAKESTRASSE KLINIK'),
                        ('ВН', 'Trends for вн'), ('架空記念病院', 'Trends for 架空記念病院 East'),
                        ('Clinique Север', 'clinique  СЕВЕР: higher')):
        s = PRIV.output_strings(PRIV.real_sets({name}, set(), set(), {'text': set(), 'digit': set()}), P)
        assert PRIV.scan_texts([typed], s, 'title') == {'title': 1}, (name, typed)
        assert s['left_out'] == {'short_trusted_words': 0, 'short_numbers': 0, 'like_generated_labels': 0}, name
    s = PRIV.output_strings(PRIV.real_sets({'ВН', '架空記念病院', 'Ｑ３'}, set(), set(),
                                           {'text': {'架空市役所前', '東京'}, 'digit': set()}), P)
    assert s['script'] == {'вн', '架空記念病院', '架空市役所前'}, s['script']       # '東京': under four characters
    assert s['left_out'] == {'short_trusted_words': 1, 'short_numbers': 0, 'like_generated_labels': 0}, s['left_out']
    assert PRIV.scan_texts(['Trends for BH', 'Q3 call-outs'], s, 'x') == {}           # Latin BH is not Cyrillic ВН
    table = pd.DataFrame({'member': ['LVD-Remote-2.0', 'seen at 架空市役所前'], 'stratum': ['架空記念病院', 'ВН']})
    assert PRIV.scan_frame(table, s, 'strata') == {'strata.member': 1, 'strata.stratum': 2}
    assert PRIV.redact('ticket at 架空記念病院 today', s) == 'ticket at [redacted] today'


_HOLE = 'Zqzq9'                       # stands for a formatted value: a fragment that touches it is not taken for a word
_PASS_THROUGH = {'next', 'str', 'sorted', 'list', 'tuple', 'set'}
_TEXT_ARGS = (ast.Constant, ast.JoinedStr, ast.IfExp, ast.BinOp, ast.BoolOp)


def _assigned(node):
    """{name: [value nodes]} for the names assigned anywhere under `node`, including the targets of for loops and
    comprehensions (`for col, fill, label in (('account', NO_ACCOUNT, 'Account Name'), ...)` binds label to each
    row's third element, and `for x in names` binds x to what names holds) and what is added to a list or set
    (`parts.append(f'{where[span]}, ...')`)."""
    out = {}
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                and n.func.attr in ('append', 'extend', 'add', 'insert') and n.args:
            out.setdefault(n.func.value.id, []).append(n.args[-1])
            continue
        if isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            rows = n.iter.elts if isinstance(n.iter, (ast.Tuple, ast.List, ast.Set)) else [n.iter]
            for row in rows:
                if isinstance(n.target, ast.Name):
                    out.setdefault(n.target.id, []).append(row)
                elif isinstance(n.target, (ast.Tuple, ast.List)) and isinstance(row, (ast.Tuple, ast.List)) \
                        and len(row.elts) == len(n.target.elts):
                    for name, v in zip(n.target.elts, row.elts):
                        if isinstance(name, ast.Name):
                            out.setdefault(name.id, []).append(v)
            continue
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(
            n, (ast.AugAssign, ast.AnnAssign, ast.NamedExpr)) and getattr(n, 'value', None) is not None else []
        for t in targets:
            for name in [t] if isinstance(t, ast.Name) else getattr(t, 'elts', []):
                if isinstance(name, ast.Name):
                    out.setdefault(name.id, []).append(n.value)
    return out


def _texts(node, scope, mod, seen):
    """The texts an expression can produce, read statically: string constants, f-strings (each formatted value read
    on its own and replaced by _HOLE), + and % with text, conditional expressions, 'or' defaults, lists and
    comprehensions, dict values, joins, subscripts of a text list or dict, a few builtins that pass their argument
    through (next, str, sorted...), names assigned (or bound by a for loop) in the same function or at module level,
    and the module's own functions it calls (their text arguments and return values). Anything else (data, attributes,
    other calls) adds nothing."""
    def go(n, sc=scope):
        return _texts(n, sc, mod, seen)
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.JoinedStr):
        parts, inner = [], []
        for v in node.values:
            parts.append(v.value if isinstance(v, ast.Constant) else _HOLE)
            inner += [] if isinstance(v, ast.Constant) else go(v.value)
        return [''.join(parts)] + inner
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return go(node.left) + go(node.right)
    if isinstance(node, ast.IfExp):
        return go(node.body) + go(node.orelse)
    if isinstance(node, ast.BoolOp):
        return [t for v in node.values for t in go(v)]
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [t for v in node.elts for t in go(v)]
    if isinstance(node, ast.Dict):                     # W04's where = {'latest': f'in {latest_label}', ...}
        return [t for v in node.values for t in go(v)]
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
        return go(node.elt) + [t for g in node.generators for t in go(g.iter)]
    if isinstance(node, ast.Subscript):
        return go(node.value)
    if isinstance(node, ast.Name):
        sc = scope if node.id in scope else mod['names']
        if (id(sc), node.id) in seen:
            return []
        seen.add((id(sc), node.id))
        return [t for v in sc.get(node.id, []) for t in go(v, sc)]
    if isinstance(node, ast.Call):
        f, args = node.func, list(node.args) + [k.value for k in node.keywords]
        if isinstance(f, ast.Attribute) and f.attr in ('join', 'format'):
            return go(f.value) + [t for a in args for t in go(a)]
        if isinstance(f, ast.Name) and f.id in _PASS_THROUGH:
            return [t for a in args for t in go(a)]
        if isinstance(f, ast.Name) and f.id in mod['functions']:
            out = [t for a in args if isinstance(a, _TEXT_ARGS) for t in go(a)]
            if ('def', f.id) not in seen:
                seen.add(('def', f.id))
                fn = mod['functions'][f.id]
                sc = _assigned(fn)
                out += [t for r in ast.walk(fn) if isinstance(r, ast.Return) and r.value is not None
                        for t in go(r.value, sc)]
            return out
    return []


def test_privacy_short_words_the_package_writes_are_exempt():
    """Every short word (one to three characters, a letter among them, normalised as the scan normalises: folded, then
    fleet_exposure.norm) of these package texts is one that a one-word account name may equal without being looked for
    (privacy.account_safe_words); otherwise an account so named stops every run that writes the text (an account named
    MIT stopped every run where W09 fired, one named Six every 2-month run). What is read:
    - warnings: the message and fix of every Warnings.add call in the package's modules, and W04's rewrite of an
      earlier W04 (w.update), read statically (_texts): constants, f-string parts, conditional expressions, 'or'
      defaults, joins, names assigned in the same function or at module level (W13's inputs.DATE_FORMATS), and the
      module's own functions they call (W28's respelling_note);
    - cadence: the code, noun, plural, adjective and variation of every cadence of 1 to 24 months and of explicit
      edges, the report's kind ('Report every 5 months'), 'the previous N ...' for N up to 24, every baseline phrase
      (compare.baseline_phrase, report._baseline_phrase), and the period and install-cohort labels;
    - the notebook's own text that the filed copy keeps (notebook_text.INTRO, RUN and OUTRO), and the notes the filed
      copy writes in place of the parameters and of what it leaves out (cli).
    Values filled in at run time (counts, labels from the data, DATE_FORMAT as the analyst set it) and the report's,
    email's and charts' other sentences are not read here: run_tests.py publishes runs that write them and fails when
    one writes another short word of the package's."""
    from ipa_trends import cli
    from ipa_trends import notebook_text as NBT
    from ipa_trends import report as REP
    texts = []
    for p in sorted((TRENDS / 'ipa_trends').glob('*.py')):
        tree = ast.parse(p.read_text(encoding='utf-8'))
        top = ast.Module(body=[n for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))], type_ignores=[])
        mod = {'names': _assigned(top), 'functions': {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}}
        for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            scope = _assigned(fn)
            for node in ast.walk(fn):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                    continue
                if (node.func.attr == 'add' and node.args and isinstance(node.args[0], ast.Constant)
                        and re.fullmatch(r'W\d\d', str(node.args[0].value))):
                    where, args = node.args[0].value, node.args[1:] + [k.value for k in node.keywords
                                                                       if k.arg != 'blocking']
                elif node.func.attr == 'update' and {k.arg for k in node.keywords} & {'message', 'fix'}:
                    where, args = 'W04 rewrite', [k.value for k in node.keywords if k.arg in ('message', 'fix')]
                else:
                    continue
                texts += [(f'{p.name} {where}', t) for a in args for t in _texts(a, scope, mod, set())]
            if p.name == 'cli.py' and fn.name == '_prepare_filed_copy':
                texts += [('filed notebook', t) for n in ast.walk(fn) if isinstance(n, ast.Assign)
                          and any(isinstance(x, ast.Attribute) and x.attr == 'source' for x in n.targets)
                          for t in _texts(n.value, scope, mod, set())]
    codes = {w.split()[1] for w, _ in texts if w.split()[1].startswith('W')}
    assert len(codes) >= 25 and {'W04', 'W09', 'W13', 'W28'} <= codes, sorted(codes)
    assert any(w == 'filed notebook' for w, _ in texts) and any(w.endswith('W04 rewrite') for w, _ in texts)
    texts += [('notebook', t) for t in (NBT.INTRO, NBT.RUN, NBT.OUTRO, cli.LEFT_OUT, cli.ATTACHMENTS_LEFT_OUT,
                                        cli.SVG_LEFT_OUT)]
    for c in [CAD.Cadence(n) for n in range(1, 25)] + [
            CAD.CustomPeriods(3, edges=(T('2025-01-01'), T('2025-07-01'), T('2026-01-01')))]:
        where = f'cadence {c.months}' + (' edges' if isinstance(c, CAD.CustomPeriods) else '')
        texts += [(where, t) for t in (c.canonical, c.noun, c.plural, c.adjective, c.variation, REP._kind(c))]
        for k in range(1, 25):
            texts.append((where, c.previous(k)))
            texts += [(where, f(c, used, k)) for used in range(k + 1)
                      for f in (CMP.baseline_phrase, REP._baseline_phrase)]
        if not isinstance(c, CAD.CustomPeriods):
            for ysm, named, anchor in ((1, 'end', None), (4, 'end', None), (10, 'start', None),
                                       (1, 'end', '2025-02-15')):
                g = CAD.period_grid(c, T('2023-01-01'), T('2027-01-01'), ysm, named, anchor)
                texts += [(where, t) for t in set(g.label) | set(g.label_long)]
    g = CAD.period_grid(None, T('2025-08-01'), T('2026-09-01'),
                        explicit_edges=['2025-08-01', '2026-02-15', '2026-09-01'])
    texts += [('explicit edges', t) for t in set(g.label) | set(g.label_long)]
    for width in ('1 year', '6 months', 'quarterly', '2 years', 'monthly', '5 months'):
        texts += [('install cohorts', b[0]) for b in CAD.cohort_bins(CAD.parse_frequency(width), '2016-01-01',
                                                                     last_install=T('2026-05-01'))]
    short = {}
    for where, t in texts:
        for w in PRIV.name_key(t).split():
            if len(w) <= 3 and re.search('[a-z]', w):
                short.setdefault(w, set()).add(where)
    assert {'six', 'ten', 'm', 'y', 'dt', 'nor', 'us', 'way'} <= set(short), sorted(short)    # the reader sees them
    assert 'mit' not in short, short.get('mit')
    unsafe = {w: sorted(v)[:3] for w, v in short.items() if w not in PRIV.account_safe_words()}
    assert not unsafe, unsafe


def test_privacy_vocabulary_holds_trusted_words_only():
    """Only trusted words exempt a one-word real string: the package's own literals, the request-type labels and
    REQUEST_TYPES_LOCAL. A city typed into the Model column is a hit; a city or note equal to a package or request-type
    word (Normal, Badge) is not; PRIVACY_ALLOW lets a genuine collision through, never an account name."""
    P = CFG.resolve()
    real = PRIV.real_sets({'Fake Community Clinic 012', 'Zenith'}, {'FT9000123'}, set(),
                          {'text': {'Testville012', 'Normal', 'Badge', 'Remote'}, 'digit': set()})
    s = PRIV.output_strings(real, P)
    assert {'testville012', 'remote', 'zenith', 'fake community clinic 012'} <= s['text']
    assert not {'normal', 'badge'} & s['text']
    strata = pd.DataFrame({'stratum_dim': ['model', 'model'], 'stratum': ['Other models', 'LVD-Remote-2.0'],
                           'member': ['Testville012', 'LVD-Remote-2.0']})
    assert PRIV.scan_frame(strata, s, 'strata') == {'strata.stratum': 1, 'strata.member': 2}
    assert PRIV.scan_texts(['- Badge Reader: 12 tickets, in the normal range'], s, 'notebook') == {}
    allowed = PRIV.output_strings(real, CFG.resolve({'PRIVACY_ALLOW': ['Remote', 'Zenith']}))
    assert 'remote' not in allowed['text'] and 'zenith' in allowed['text']
    assert PRIV.scan_frame(strata, allowed, 'strata') == {'strata.member': 1}
    d = Path(tempfile.mkdtemp())
    (d / 'local.csv').write_text('trouble_code,category,group\nElectro/Mechanical,Latch Sensor,Door\n',
                                 encoding='utf-8')
    latch = PRIV.real_sets(set(), set(), set(), {'text': {'Latch'}, 'digit': set()})
    assert 'latch' in PRIV.output_strings(latch, P)['text']
    assert 'latch' not in PRIV.output_strings(latch, CFG.resolve({'REQUEST_TYPES_LOCAL': str(d / 'local.csv')}))['text']
    # every word of a generated period or install-cohort label is a package word, or a year or number (masked)
    labels = {'Unknown'}
    for n in (1, 2, 3, 4, 5, 6, 12, 24):
        for ysm, named, anchor in ((1, 'end', None), (4, 'end', None), (10, 'start', None), (1, 'end', '2025-02-15')):
            g = CAD.period_grid(CAD.Cadence(n), T('2023-01-01'), T('2027-01-01'), ysm, named, anchor)
            labels |= set(g.label) | set(g.label_long)
    g = CAD.period_grid(None, T('2025-08-01'), T('2026-09-01'),
                        explicit_edges=['2025-08-01', '2026-02-15', '2026-09-01'])
    labels |= set(g.label) | set(g.label_long)
    for width in ('1 year', '6 months', 'quarterly', '2 years'):
        bins = CAD.cohort_bins(CAD.parse_frequency(width), '2016-01-01', last_install=T('2026-05-01'))
        labels |= {b[0] for b in bins}
    words = {w for lab in labels for w in FX.norm(PRIV.mask(lab)).split() if len(w) >= 4 and not w.isdigit()}
    assert words and words <= PRIV.trusted_vocabulary(P), words - PRIV.trusted_vocabulary(P)


def test_notebook_scan_uses_the_publish_vocabulary():
    """The executed-notebook scan exempts exactly what the publish scan exempts: a 'Badge' credentialing note does not
    stop a notebook that shows the Badge Reader Category, a city does, and PRIVACY_ALLOW applies."""
    import nbformat
    from ipa_trends import engine
    real = PRIV.real_sets({'Fake Community Clinic 012'}, set(), set(),
                          {'text': {'Badge', 'Testville012', 'Remote'}, 'digit': set()})
    d = Path(tempfile.mkdtemp())

    def notebook(i, text):
        nb = nbformat.v4.new_notebook()
        cell = nbformat.v4.new_code_cell('result')
        cell.outputs = [nbformat.v4.new_output('display_data', data={'text/markdown': text})]
        nb.cells = [cell]
        nbformat.write(nb, str(d / f'{i}.ipynb'))
        return d / f'{i}.ipynb'
    saved = engine.real_strings
    engine.real_strings = lambda P: real
    try:
        P = CFG.resolve()
        assert engine.scan_notebook(P, notebook(1, '- Badge Reader: 12 tickets in the latest period')) == 0
        assert engine.scan_notebook(P, notebook(2, '- Model Testville012: 3 machines')) == 1
        assert engine.scan_notebook(P, notebook(3, '- LVD-Remote-2.0: higher')) == 1
        assert engine.scan_notebook(CFG.resolve({'PRIVACY_ALLOW': ['Remote']}), notebook(3, '- LVD-Remote-2.0')) == 0
    finally:
        engine.real_strings = saved


def test_notebook_scan_reads_every_retained_cell():
    """The executed-notebook scan reads what the filed copy keeps, not only outputs: a name typed into a Markdown
    or code cell, an error traceback, or metadata is found. The notebook's own wording is package text, so a
    one-word real string that equals one of its words (a city named Kernel, say) is not a hit."""
    import nbformat
    from ipa_trends import engine
    real = PRIV.real_sets({'Fake Community Clinic 012'}, set(), set(),
                          {'text': {'Kernel', 'Restart', 'Dashboard', 'Testville012'}, 'digit': set()})
    d = Path(tempfile.mkdtemp())
    committed = nbformat.read(str(TRENDS / 'ticket_trends.ipynb'), as_version=4)

    def scan(edit):
        nb = nbformat.read(str(TRENDS / 'ticket_trends.ipynb'), as_version=4)
        edit(nb)
        path = d / f'nb{len(list(d.iterdir()))}.ipynb'
        nbformat.write(nb, str(path))
        return engine.scan_notebook(P, path)
    saved = engine.real_strings
    engine.real_strings = lambda P: real
    try:
        P = CFG.resolve()
        assert scan(lambda nb: None) == 0                                     # its own wording only
        assert len(committed.cells) == 4
        assert scan(lambda nb: nb.cells.append(nbformat.v4.new_markdown_cell(
            'Notes: Fake Community Clinic 012 called twice'))) == 1
        assert scan(lambda nb: nb.cells.append(nbformat.v4.new_code_cell("site = 'Testville012'"))) == 1

        def traceback(nb):
            cell = nbformat.v4.new_code_cell('x')
            cell.outputs = [nbformat.v4.new_output('error', ename='ValueError', evalue='bad',
                                                   traceback=['\x1b[0;31mValueError\x1b[0m: Fake Community Clinic 012'])]
            nb.cells.append(cell)
        assert scan(traceback) == 1

        def metadata(nb):
            nb.metadata['papermill'] = {'default_parameters': {'REPORT_TITLE': 'Fake Community Clinic 012'}}
        assert scan(metadata) == 1
    finally:
        engine.real_strings = saved


def test_notebook_scan_reads_svg_and_attachments():
    """Belt and braces: the filed copy keeps no SVG and no attachment, but a notebook that still holds them is read:
    an SVG output's text, an SVG attachment (base64-encoded, as Jupyter stores it), an attachment's file name, an
    output's metadata and a JSON list (which used to stop the scan with a TypeError)."""
    import nbformat
    from ipa_trends import engine
    name = 'Fake Community Clinic 012'
    real = PRIV.real_sets({name}, set(), set(), {'text': set(), 'digit': set()})
    shown, svg64, _ = _shown_as_images(name)
    d = Path(tempfile.mkdtemp())

    def scan(cell):
        nb = nbformat.v4.new_notebook()
        nb.cells = [cell]
        path = d / f'nb{len(list(d.iterdir()))}.ipynb'
        nbformat.write(nb, str(path))
        return engine.scan_notebook(CFG.resolve(), path)

    def outputs(*outs):
        cell = nbformat.v4.new_code_cell('show()')
        cell.outputs = list(outs)
        return cell

    def attached(attachments):
        cell = nbformat.v4.new_markdown_cell('![a](attachment:a)')
        cell['attachments'] = attachments
        return cell
    saved = engine.real_strings
    engine.real_strings = lambda P: real
    try:
        assert scan(outputs(shown.cells[1].outputs[0])) == 1                           # an SVG output
        assert scan(attached({'note.svg': {'image/svg+xml': svg64}})) == 1               # an SVG attachment
        assert scan(attached({f'{name}.png': {'image/png': 'iVBORw0KGgo='}})) == 1       # its file name
        assert scan(outputs(nbformat.v4.new_output('display_data', data={'text/plain': 'x'},
                                                   metadata={'title': name}))) == 1
        assert scan(outputs(nbformat.v4.new_output('display_data', data={'application/json': [1, name]}))) == 1
        assert scan(attached({'chart.png': {'image/png': 'iVBORw0KGgo='}})) == 0
    finally:
        engine.real_strings = saved


def test_notebook_scan_reads_names_as_displayed():
    """The executed-notebook scan reads every text as it is displayed too: a name escaped in HTML or Markdown (&amp;,
    &#x27;, &#39;), split by a tag (<b> inside a word, a chart label wrapped with <br>) or by Markdown emphasis, or
    coloured with ANSI codes is found. A table's cells stay apart, so two numbers side by side are not read as one."""
    import html
    import nbformat
    from ipa_trends import engine
    amp, apos = 'Fake Smith & Jones Clinic 901', "Fake St. Mary's Hospital 902"
    real = PRIV.real_sets({amp, apos, 'Fake Regional Medical Center 001'}, set(), {'49912345'},
                          {'text': set(), 'digit': set()})
    d = Path(tempfile.mkdtemp())

    def scan(cell):
        nb = nbformat.v4.new_notebook()
        nb.cells = [cell]
        path = d / f'nb{len(list(d.iterdir()))}.ipynb'
        nbformat.write(nb, str(path))
        return engine.scan_notebook(CFG.resolve(), path)

    def shown(*outs):
        cell = nbformat.v4.new_code_cell('show()')
        cell.outputs = list(outs)
        return cell

    def display(data):
        return shown(nbformat.v4.new_output('display_data', data=data))
    label = 'Fake Regional<br>Medical Center<br>001'                      # a plotly label wrapped for its axis
    plot = {'data': [{'type': 'bar', 'x': [label, 'Door'], 'y': [3, 2]}], 'layout': {'title': {'text': 'Top sites'}}}
    saved = engine.real_strings
    engine.real_strings = lambda P: real
    try:
        for case, cell in (
                ('&amp;', display({'text/html': f'<td>{html.escape(amp)}</td>', 'text/plain': '<HTML object>'})),
                ('&#x27;', display({'text/html': f'<p>{html.escape(apos)}</p>'})),
                ('&#39;', display({'text/html': '<p>' + apos.replace("'", '&#39;') + '</p>'})),
                ('&amp; in Markdown', display({'text/markdown': f'- {html.escape(amp)}: higher'})),
                ('&amp; in a Markdown cell', nbformat.v4.new_markdown_cell(f'Site: {html.escape(amp)}')),
                ('<b> inside a word', display({'text/html': '<p>Fa<b>ke</b> Regional Medical Center 001</p>'})),
                ('<br> in a plotly label', display({'application/vnd.plotly.v1+json': plot, 'text/plain': 'Figure()'})),
                ('Markdown emphasis', nbformat.v4.new_markdown_cell('Fa**ke** Regional Medical Center 001')),
                ('ANSI colour', shown(nbformat.v4.new_output(
                    'stream', name='stdout', text='\x1b[1mFake\x1b[0m Regional Medical Center 001\n')))):
            assert scan(cell) == 1, case
        assert scan(display({'text/html': '<table><tr><td>499</td><td>12345</td></tr></table>'})) == 0
        assert scan(display({'text/markdown': '**Fleet:** 6.98 &nbsp; **Watch list:** 3 (`latest/report.pdf`)'})) == 0
    finally:
        engine.real_strings = saved


def test_repository_allowlist():
    """Only code, docs, tests, the empty notebook, example parameters and public aggregates are committed."""
    try:
        listed = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '.'],
                                cwd=TRENDS, capture_output=True, text=True, timeout=30).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return
    allowed = re.compile(r'(\.py|\.md|\.toml|\.txt|\.ipynb|\.example\.yaml|\.gitignore|\.mplstyle|'
                         r'reconcile_[\w-]+\.yaml|request_types_v0\.csv|reference/reconcile_[\w-]+\.json)$')
    bad = [f for f in listed if not allowed.search(f)]
    assert not bad, bad


def test_reconcile_report_names_the_compared_intervals():
    """Intervals are compared for R2 and R3 only (ag_band_rates has none; ag_install_pooled's were made with another
    rule), so the summary line names the targets whose intervals were compared."""
    from ipa_trends import reconcile as REC
    t = REC.Tally()
    t.add('R2 age_rates intervals', '<1 ci_lo', 1.0, 1.0, 'interval')
    t.add('R3 ag_type_rates intervals', 'Door Under 4 rate_lo', 2.0, 2.0, 'interval')
    t.add('R8 install_pooled (year)', '2015 Door rate', 0.0, 0.0)
    lines = []
    assert REC.report(t, out=lines.append)
    assert lines[-1] == ('Values (counts, machine-months, rates): all match; intervals compared (R2, R3): all match; '
                         '3/3 in all.'), lines[-1]
    t = REC.Tally()
    t.add('R8 install_pooled (cohort)', '2016-18 Door months', 5.0, 5.0)
    lines = []
    REC.report(t, out=lines.append)
    assert 'no intervals compared' in lines[-1]
    assert 'association.ci' in REC.__doc__ and 'every count, machine-month, rate and\ninterval' not in REC.__doc__


def test_rates_many_equals_group_rates():
    """The vectorised rates equal the copied fleet_exposure.group_rates for every key (the committed interval rule)."""
    from ipa_trends import rates as RT
    rng = np.random.default_rng(3)
    n = 600
    m = pd.DataFrame({'serial': [f'S{i}' for i in range(n)],
                      'customer': rng.choice([f'Customer {i:03d}' for i in range(1, 41)], n),
                      'grp': rng.choice(['a', 'b', 'c', 'tiny', None], n, p=[0.4, 0.3, 0.2, 0.05, 0.05]),
                      'months': np.where(rng.random(n) < 0.05, 0.0, rng.uniform(0.5, 3.0, n))})
    m.loc[m.grp == 'tiny', 'customer'] = 'Customer 001'          # a level in one account: not estimable
    for k in ('k1', 'k2', 'zero'):
        m[k] = rng.poisson(0.2 if k != 'zero' else 0.0, n) * (m.months > 0)
    clusters = sorted(m.customer.unique())
    W = FX.boot_weights(len(clusters), 300, 11)
    many = RT.rates_many(m, 'grp', ['k1', 'k2', 'zero'], W, clusters)
    for k in ('k1', 'k2', 'zero'):
        ref, _ = FX.group_rates(m, 'grp', W, clusters, tickets=k)
        mine = many[k]
        assert list(ref.grp) == list(mine.grp)
        for c in ('machines', 'machines_with_ticket', 'accounts', 'tickets'):
            assert (ref[c].to_numpy() == mine[c].to_numpy()).all(), (k, c)
        for c in ('months', 'rate_per_100', 'byar_lo', 'byar_hi', 'boot_lo', 'boot_hi', 'ratio_to_fleet', 'ci_lo',
                  'ci_hi', 'ratio_lo', 'ratio_hi'):
            assert np.allclose(ref[c].to_numpy(float), mine[c].to_numpy(float), rtol=1e-12, atol=1e-15,
                               equal_nan=True), (k, c)
        assert list(ref.ci_method) == list(mine.ci_method) and list(ref.vs_fleet) == list(mine.vs_fleet), k


TESTS = [v for k, v in sorted(globals().items()) if k.startswith('test_') and callable(v)]


def main():
    failed = 0
    for t in TESTS:
        try:
            t()
            print(f'  [PASS] {t.__name__}')
        except Exception as e:                      # noqa: BLE001
            failed += 1
            print(f'  [FAIL] {t.__name__}: {type(e).__name__}: {e}')
    print(f'{len(TESTS) - failed}/{len(TESTS)} unit tests pass')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
