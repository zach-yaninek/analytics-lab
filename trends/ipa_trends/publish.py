"""Publishing a run: tables, schema, manifest, charts, report and email text, after every check and the privacy scan.

Everything is first written to a private temporary folder outside OUTPUT_DIR (a OneDrive- or SharePoint-synced
OUTPUT_DIR would otherwise upload files before they are scanned). Only when the privacy scan passes are the files
copied, in a fixed order with os.replace and retries (Excel and OneDrive lock files), into OUTPUT_DIR/runs/<run_id>/
with manifest.json last. Then, for a run ready to distribute, OUTPUT_DIR/latest/ is replaced as a whole: the run is
copied to latest.new-<id>/ beside it and the folders are swapped by renaming, so a locked file leaves latest/ as it
was (E30) and latest/ never mixes two runs; its manifest.json is copied in last. A run that is not ready to
distribute (a blocking warning, or no final period) and a back-run (LATEST_PERIOD) leave latest/ alone, so latest/
keeps the last run that was ready to distribute (back-runs aside). One run at a time copies into an OUTPUT_DIR (an
OS lock on OUTPUT_DIR/.publish.lock). A failed run writes only failed/<stamp>/error.txt (code, stage and exit code;
see record_failure). Rerunning the same inputs with the same parameters reproduces the same run_id and files.
"""
import contextlib
import datetime as dt
import errno
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import stat
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

try:
    import fcntl                     # POSIX: the publication lock is flock
except ImportError:                  # Windows: msvcrt.locking
    fcntl = None
    import msvcrt

from . import __version__, METHOD_VERSION
from . import privacy as PRIV
from .errors import OutputError, PrivacyError, stage_for

SCHEMA_VERSION = '1.0'
DEFINITIONS_DIR = Path(__file__).resolve().parent / 'definitions'
TABLES = ('periods', 'rates', 'rates_final', 'changes', 'cohort_contrasts', 'data_quality', 'strata', 'unmapped')
BLOCKING = ('W09',)


def definitions_hash():
    """Hash of every copied definition and the request-type reference, plus the method version."""
    h = hashlib.sha256(METHOD_VERSION.encode())
    for p in sorted(DEFINITIONS_DIR.glob('*')):
        if p.suffix in ('.py', '.csv'):
            h.update(p.name.encode() + b'\0' + p.read_bytes())
    return h.hexdigest()[:12]


def slug(s):
    s = str(s)
    if s.startswith('Other models ('):
        return 'other_models'
    return re.sub(r'[^0-9a-z]+', '_', s.lower()).strip('_') or 'blank'


COLUMNS = {
    'periods': ['period_key', 'period_start', 'period_end', 'label', 'label_long', 'days', 'covered_days', 'status',
                'status_reason', 'role', 'unplanned_tickets_all_serials', 'open_tickets', 'open_share',
                'blank_category_share', 'label_ok'],
    'rates': ['period_key', 'period_start', 'period_end', 'period_label', 'status', 'stratum_dim', 'stratum',
              'stratum_key', 'issue_level', 'issue_group', 'issue', 'issue_key', 'tickets', 'machine_months',
              'avg_installed_machines', 'machines', 'machines_with_ticket', 'accounts', 'rate_per_100', 'ci_lo',
              'ci_hi', 'ci_method', 'ratio_to_fleet', 'ratio_lo', 'ratio_hi', 'vs_fleet', 'meets_min_exposure'],
    'changes': ['latest_period_key', 'latest_label', 'baseline_labels', 'baseline_periods_used', 'baseline_set',
                'stratum_dim',
                'stratum', 'stratum_key', 'issue_level', 'issue_group', 'issue', 'issue_key', 'tickets_latest',
                'months_latest', 'rate_latest', 'tickets_baseline', 'months_baseline', 'rate_baseline',
                'expected_latest', 'day_factor_latest', 'day_factor_baseline', 'change_ratio', 'ci_lo', 'ci_hi',
                'crude_ratio', 'sd_log', 'tau2', 'undefined_draws_share', 'accounts_with_tickets_baseline', 'z',
                'p_value', 'q_value', 'eligible', 'not_tested_reason', 'status', 'survivor_ratio', 'survivor_note',
                'sustained', 'previous_status', 'mdc_pct', 'sentence'],
    'cohort_contrasts': ['window_label', 'install_cohort', 'issue_level', 'issue_group', 'issue', 'issue_key',
                         'window_periods', 'machines', 'accounts', 'machine_months', 'tickets', 'rate_per_100',
                         'ci_lo', 'ci_hi', 'ci_method', 'rate_rest', 'crude_ratio', 'crude_lo', 'crude_hi',
                         'q_crude', 'p_call', 'q_call', 'expected_crude', 'position', 'expected_newer_side',
                         'newer_ratio', 'newer_lo', 'newer_hi',
                         'older_ratio', 'older_lo', 'older_hi', 'same_age_ratio', 'same_age_lo', 'same_age_hi',
                         'same_age_dropped_share', 'mean_age_years', 'top_models', 'eligible', 'not_tested_reason',
                         'status', 'basis', 'persisting', 'sentence'],
}


def prepare_tables(result, run_id, defs_hash):
    """Public tables with stable keys and the run columns on every row."""
    t = result.tables
    out = {}
    s = result.summary
    for name in ('periods', 'rates', 'changes', 'cohort_contrasts', 'data_quality', 'strata', 'unmapped'):
        df = t.get(name, pd.DataFrame())
        df = df.copy() if df is not None else pd.DataFrame()
        if name in ('rates', 'changes') and len(df):
            df['stratum_key'] = df.stratum.map(slug)
        if name == 'changes' and len(df):
            df['latest_period_key'] = s.get('latest_period_key')
            df['latest_label'] = s.get('latest_label')
            df['baseline_labels'] = '; '.join(s.get('baseline_labels', []))
            cmp_, plabels = (result.facts or {}).get('comparison') or {}, t.get('periods', pd.DataFrame())
            if 'baseline_set' in df and 'label' in plabels:        # each row's own baseline ('all' or 'labels')
                plabels = list(plabels.label)
                own = {k: '; '.join(str(plabels[p]) for p in cmp_.get(src) or [])
                       for k, src in (('all', 'baseline_positions'), ('labels', 'baseline_label_positions'))}
                df['baseline_labels'] = df.baseline_set.map(own).fillna(df.baseline_labels)
        if name == 'cohort_contrasts' and len(df):
            df['window_label'] = df['window_label'] if 'window_label' in df else s.get('cohort_window')
        if name in COLUMNS and len(df):
            df = df[[c for c in COLUMNS[name] if c in df.columns]]
        for c in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[c]):
                df[c] = df[c].dt.strftime('%Y-%m-%d')
        df.insert(0, 'definitions_hash', defs_hash)
        df.insert(0, 'method_version', METHOD_VERSION)
        df.insert(0, 'rerun_frequency', result.params['RERUN_FREQUENCY'])
        df.insert(0, 'run_id', run_id)
        df.insert(0, 'schema_version', SCHEMA_VERSION)
        out[name] = df.reset_index(drop=True)
    r = out['rates']
    out['rates_final'] = r[r.status == 'final'].reset_index(drop=True) if len(r) else r
    return out


def schema(tables):
    doc = {'schema_version': SCHEMA_VERSION,
           'dashboard_key': ['rerun_frequency', 'period_start', 'stratum_dim', 'stratum_key', 'issue_level',
                             'issue_group', 'issue'],
           'notes': 'Replace, never append: every run restates past periods (labels arrive late, lists change). '
                    'rates_final.csv holds final periods only and is the dashboard feed.',
           'tables': {}}
    for name, df in tables.items():
        doc['tables'][name] = {c: str(df[c].dtype) for c in df.columns}
    return doc


LOCATION_PARAMS = ('CASE_EXPORTS', 'EQUIPMENT_LISTS', 'OUTPUT_DIR', 'BASE_DIR')


def input_key(params_public, inputs):
    """Hash of everything that decides a run's numbers: --only-if-new skips a run whose key has been published.
    That is the parameters (not where files are read from or written to), the input files' bytes, each equipment
    list's resolved snapshot date (renaming a list to correct its date changes exposure, not its bytes), the
    REQUEST_TYPES_LOCAL contents (edited in place, its path stays the same) and the export date when only the file's
    modified time gives it. inputs.key_inputs() builds the same fields from the files alone."""
    analysis = {k: v for k, v in params_public.items() if k not in LOCATION_PARAMS}
    h = hashlib.sha256(json.dumps(analysis, sort_keys=True, default=str).encode())
    h.update(inputs['case_export']['sha256'].encode())
    for e in inputs['equipment_lists']:
        h.update(e['sha256'].encode())
        h.update(str(e.get('snapshot_date', '')).encode())
    h.update(str(inputs.get('request_types_local_sha256', '')).encode())
    h.update(str(inputs.get('export_date_from_mtime', '')).encode())
    h.update(__version__.encode())
    return h.hexdigest()[:16]


def make_run_id(result):
    key = input_key(result.params, result.facts['inputs'])
    return f"{result.facts['data_window'][1]}_{result.params['RERUN_FREQUENCY']}_{key[:8]}", key


def _write_csv(df, path):
    df.to_csv(path, index=False, float_format='%.10g', lineterminator='\n', encoding='utf-8')


RETRY_WAITS = (0.25, 0.5, 1, 2, 4)     # seconds between tries while Excel or OneDrive holds a file or folder
LOCKED = 'it is probably open in Excel, locked by OneDrive or read-only'
LOCKED_IN = 'a file in it is probably open in Excel, locked by OneDrive or read-only'
# what a shared OUTPUT_DIR on Linux or macOS needs, so that one user's run can replace what another user's run wrote
SHARED = ('everyone who publishes to one OUTPUT_DIR needs write access to it and to the folders runs create there (one '
          'group, with umask 002 or default ACLs: README, Outputs)')
LOCK_NAME = '.publish.lock'          # one publication at a time per OUTPUT_DIR: an OS lock on this file, never deleted
LOCK_WAIT_SECONDS = 600              # how long a run waits for another run's publication to finish
LOCK_POLL_SECONDS = 0.5


def _why(e, locked=LOCKED):
    """Why writing to OUTPUT_DIR failed, for an E30 message: a lock for PermissionError (Windows reports a file open in
    Excel that way), else the system's reason (e.g. no space left on device), never a path."""
    return locked if isinstance(e, PermissionError) else (getattr(e, 'strerror', None) or type(e).__name__)


_EUID = getattr(os, 'geteuid', None)          # this process's user account (POSIX); None on Windows


def _foreign(path, output_dir):
    """For an E30 message on Linux or macOS: when `path`, or the nearest folder above it that exists, belongs to
    another user account (on a shared OUTPUT_DIR, a folder another user's run created), its name relative to
    OUTPUT_DIR ('runs/', 'latest/', 'OUTPUT_DIR'); else None, and always None on Windows and for root."""
    if _EUID is None or _EUID() == 0:
        return None
    p = Path(path)
    while not os.path.lexists(p) and p.parent != p:
        p = p.parent
    try:
        if os.stat(p).st_uid == _EUID():               # through a symlink: an OUTPUT_DIR may be one, whose owner
            return None                                # is the account that made the link, not the folder's
        rel = p.relative_to(output_dir).as_posix()
    except OSError:
        return None
    except ValueError:
        return 'a folder above OUTPUT_DIR'
    return 'OUTPUT_DIR' if rel == '.' else rel + '/'


def _sticky(folder):
    """On Linux or macOS: True when `folder` (OUTPUT_DIR) has the sticky bit (chmod +t) and another user account owns
    it, so this account may move or delete only what it created there; always False on Windows and for root."""
    if _EUID is None or _EUID() == 0:
        return False
    try:
        st = os.stat(folder)
    except OSError:
        return False
    return bool(st.st_mode & stat.S_ISVTX) and st.st_uid != _EUID()


def _retry(action):
    """Run action(), trying again after each of RETRY_WAITS while it raises PermissionError (Windows reports a
    file open in Excel, or a folder holding one, that way); the last PermissionError is raised."""
    for wait in RETRY_WAITS:
        try:
            return action()
        except PermissionError:
            time.sleep(wait)
    return action()


def _atomic_copy(src, dst):
    """Copy src over dst through dst.partial and os.replace, so dst is never half-written; the .partial file is
    removed whatever happens. Raises OSError: PermissionError when dst stays locked."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + '.partial')

    def copy():
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    try:
        _retry(copy)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _staged_files(stage):
    """A staged run's files in a fixed order (sorted by path), manifest.json last: a folder holding manifest.json
    holds the whole run."""
    def key(p):
        rel = p.relative_to(stage).as_posix()
        return rel == 'manifest.json', rel
    return sorted((p for p in Path(stage).rglob('*') if p.is_file()), key=key)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def publish(result, private, P, out=print, staging=None):
    """Write and publish a run; returns {'run_dir', 'latest_dir', 'files', 'run_id', 'distribution_ready',
    'latest_note', ...}: latest_dir is None, and latest_note says why, when the run leaves latest/ alone.

    With `staging` (a folder), the run is only staged there, scanned and complete with its manifest, and nothing is
    written to OUTPUT_DIR: the caller publishes it with place_run(). `ipa-trends run --engine notebook` does this, so
    that the executed notebook is scanned before anything is published. The result then also holds 'staged'."""
    t0 = time.time()
    real = private['real']
    run_id, ikey = make_run_id(result)
    defs = definitions_hash()
    stage = Path(tempfile.mkdtemp(prefix='ipa_trends_')) if staging is None else Path(staging)
    stage.mkdir(parents=True, exist_ok=True)
    try:
        tables = prepare_tables(result, run_id, defs)
        for name, df in tables.items():
            _write_csv(df, stage / f'{name}.csv')
        (stage / 'schema.json').write_text(json.dumps(schema(tables), indent=2), encoding='utf-8')
        # only a run ready to distribute replaces latest/ (the dashboard feed, and what a flow watches); a back-run
        # and a run that is not ready go to runs/<run_id>/ only, and latest/ keeps the last ready run
        ready = distribution_ready(result)
        latest = ready and P.LATEST_PERIOD is None
        note = latest_note(latest, ready, run_id)
        texts = []
        report_files = {}
        if P.MAKE_REPORT or P.MAKE_CHARTS:
            from . import report as REP
            built = REP.build(result, tables, P, stage, run_id, ready=ready)
            texts += built.get('texts', [])
            report_files = built.get('files', {})
        manifest = {
            'schema_version': SCHEMA_VERSION, 'run_id': run_id, 'input_key': ikey,
            'generated_at': f'{dt.datetime.now():%Y-%m-%dT%H:%M:%S}', 'package_version': __version__,
            'method_version': METHOD_VERSION, 'definitions_hash': defs, 'parameters': _public_params(result.params),
            'parameter_sources': P.sources, 'inputs': _public_inputs(result.facts['inputs']),
            'data_window': result.facts['data_window'], 'extracted_at': result.facts['extracted_at'],
            'extracted_at_source': result.facts['extracted_at_source'], 'summary': result.summary,
            'facts': {k: v for k, v in result.facts.items() if k not in ('inputs',)},
            'warnings': result.warnings, 'checks': {'passed': len(result.checks), 'failed': 0},
            'distribution_ready': bool(ready), 'replaces_latest': bool(latest), 'latest_note': note,
            'next_run_after': next_run_after(result.summary, P),
            'environment': _environment()}
        # privacy scan of everything that will be published: only trusted words (the package's own, the request-type
        # labels) and PRIVACY_ALLOW exempt a one-word real string; labels from the data (models, Categories) are scanned
        real = PRIV.output_strings(real, P)
        hits = {}
        for name, df in tables.items():
            hits.update(PRIV.scan_frame(df, real, name))
        from .definitions import fleet_exposure_copy as FX
        hits.update(PRIV.scan_texts(FX.json_strings(manifest), real, 'manifest'))
        hits.update(PRIV.scan_texts(texts, real, 'report and charts'))
        manifest['privacy'] = {'tables_scanned': len(tables), 'texts_scanned': len(texts),
                               'hits': int(sum(hits.values())), 'account_names_left_out': real.get('left_out', {})}
        if hits:
            raise PrivacyError('P01', f'the privacy scan found real identifiers in {len(hits)} output field(s): '
                                      f'{sorted(hits)}; nothing was published',
                               'tell the MIT team which fields were named (not their contents)')
        files = sorted(p for p in stage.rglob('*') if p.is_file())
        manifest['outputs'] = {str(p.relative_to(stage)).replace(os.sep, '/'): _sha(p) for p in files}
        manifest['elapsed_s'] = round(time.time() - t0, 1)
        (stage / 'manifest.json').write_text(json.dumps(manifest, indent=2, default=str), encoding='utf-8')

        run_dir = P.output_dir / 'runs' / run_id
        paths = {'run_dir': run_dir, 'latest_dir': P.output_dir / 'latest' if latest else None,
                 'files': [str(p.relative_to(stage)) for p in files] + ['manifest.json'], 'run_id': run_id,
                 'distribution_ready': bool(ready), 'latest_note': note,
                 **{k: run_dir / v for k, v in report_files.items()}}
        if staging is not None:
            _guard_git(P.output_dir)                      # fail early: place_run checks again
            out(f'Prepared run {run_id}; it is published to {run_dir}' + (' and latest/' if latest else '')
                + ' once the executed notebook has passed the privacy scan')
            return {**paths, 'staged': stage}
        place_run(stage, P.output_dir, run_id, latest=latest, out=out)
        out(f'Published run {run_id} to {run_dir}' + (' and latest/' if latest else f' ({note})'))
        return paths
    finally:
        if staging is None:
            shutil.rmtree(stage, ignore_errors=True)


def distribution_ready(result):
    """manifest.json's distribution_ready: a final period was compared and no warning blocks distribution."""
    return result.summary.get('latest_label') is not None and not any(w.get('blocking') for w in result.warnings)


def latest_note(latest, ready, run_id):
    """Why a run leaves latest/ as it was, or None when it replaces latest/ (the manifest, the console and the
    notebook engine show it). Not being ready to distribute is named first: it matters more than a back-run."""
    if latest:
        return None
    if not ready:
        return f'not ready to distribute: latest/ was not changed; the files are in runs/{run_id}/'
    return 'a back-run: latest/ was not changed'


def next_run_after(summary, P):
    """manifest.json's next_run_after: when the next run is due (YYYY-MM-DD), or None for a back-run
    (LATEST_PERIOD), which is not part of the schedule, and when no due date is known (explicit PERIOD_EDGES)."""
    if P.LATEST_PERIOD is not None:
        return None
    return (summary.get('next_runs') or [{}])[0].get('due')


def place_run(stage, output_dir, run_id, latest=True, out=print):
    """Publish a staged run: copy it into OUTPUT_DIR/runs/<run_id>/ (fixed order, manifest last) and, unless it is
    a back-run (latest=False), replace OUTPUT_DIR/latest/ with it as a whole. Returns the run folder. An earlier
    run's copy of latest/ that cannot be deleted (latest.old-<id>/, latest.new-<id>/) is left in place and named in a
    note through out(), unless another run has deleted it by then. Raises OutputError E31 (OUTPUT_DIR inside a git work
    tree that does not ignore it) or E30 (a locked file or folder, or a folder this account may not write), whose
    message says what was and was not changed."""
    output_dir = Path(output_dir)
    _guard_git(output_dir)
    run_dir = output_dir / 'runs' / run_id
    with _publish_lock(output_dir):            # two runs at once would interleave their copies into latest/
        _place(stage, run_dir, f'runs/{run_id}', output_dir)
        left = _swap_in(stage, output_dir / 'latest', run_id) if latest else []
    for name, kind in left:                    # judged while the lock was held; the lock is released now
        if not os.path.lexists(output_dir / name):       # a run that came after has deleted it
            continue
        if kind == 'sticky':
            out(f"Note: {name}/, an earlier run's copy of latest/, could not be deleted: it belongs to another user "
                "account, and OUTPUT_DIR has the sticky bit (chmod +t), so only that account (or OUTPUT_DIR's owner) "
                'may delete it. latest/ was updated all the same. That account (or an administrator) can delete it; '
                'so that runs can clean up after each other, clear the sticky bit (chmod -t OUTPUT_DIR; README, '
                'Outputs).')
        elif kind == 'foreign':
            out(f"Note: {name}/, an earlier run's copy of latest/, could not be deleted: it belongs to another user "
                f'account. latest/ was updated all the same. That account (or an administrator) can delete it; so '
                f'that runs can clean up after each other, {SHARED}.')
        else:
            out(f"Note: {name}/, an earlier run's copy of latest/, could not be deleted ({LOCKED_IN}). latest/ was "
                'updated all the same; a later run deletes it once it is free.')
    return run_dir


@contextlib.contextmanager
def _publish_lock(output_dir):
    """Hold an OS lock on OUTPUT_DIR/.publish.lock while a run is copied in, so publications into one OUTPUT_DIR never
    overlap (a scheduled run and a manual one, say). A run that finds the lock held tries again every
    LOCK_POLL_SECONDS for up to LOCK_WAIT_SECONDS, then stops with E30 without writing anything. The OS releases the
    lock when the run ends, however it ends, so a lock file left behind never blocks a later run, and the file itself
    is never deleted: two runs that each found a lock file left by a run that stopped could otherwise both delete it,
    one of them after the other had taken it, and publish at the same time. The lock belongs to the open file, so two
    runs in one process (two threads) exclude each other too. Since the file stays, it is created readable and
    writable by everyone the umask allows, and a run that may not write it (another user created it) opens it
    read-only, which the OS lock accepts: users who share an OUTPUT_DIR take turns like one user's runs. An OUTPUT_DIR
    that another user account owns and this one may not write, or a folder above it that this one may not open (or,
    when OUTPUT_DIR is missing, write), stops the run with an E30 that names it, never Excel."""
    lock = output_dir / LOCK_NAME
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        fd, writable = _retry(lambda: _open_lock(lock))
    except OSError as e:
        if isinstance(e, PermissionError) and os.path.lexists(lock):      # there, but this run may not even read it
            raise OutputError('E30', f'could not open {LOCK_NAME} in OUTPUT_DIR: it may belong to another user. '
                                     'This run was not published and latest/ was not changed',
                              f'everyone who publishes to this OUTPUT_DIR needs read access to {LOCK_NAME}: ask its '
                              'owner to give it, then run again') from None
        made = os.path.isdir(output_dir)               # else creating OUTPUT_DIR itself failed (never raises)
        what = f'{LOCK_NAME} in OUTPUT_DIR' if made else 'OUTPUT_DIR'
        owner = _foreign(lock, output_dir) if isinstance(e, PermissionError) else None
        if owner == 'a folder above OUTPUT_DIR':      # missing, or below a folder this account may not open
            raise OutputError('E30', 'could not reach or create OUTPUT_DIR: a folder above OUTPUT_DIR belongs to '
                                     'another user account, and this one may not open it or write to it. This run '
                                     'was not published and latest/ was not changed',
                              'everyone who publishes to one OUTPUT_DIR needs to open every folder above it, and '
                              'write access to OUTPUT_DIR and to the folders runs create there (one group, with umask '
                              '002 or default ACLs: README, Outputs); or publish from that account, or use an '
                              'OUTPUT_DIR of your own; then run again') from None
        if owner:                                      # Linux, macOS: OUTPUT_DIR is another account's
            raise OutputError('E30', f'could not create {what}: {owner} belongs to another user account, and this one '
                                     'may not write to it. This run was not published and latest/ was not changed',
                              f'{SHARED}; or publish from that account, or use an OUTPUT_DIR of your own; then run '
                              'again') from None
        raise OutputError('E30', f'could not create {what}: {_why(e, LOCKED if made else "permission denied")}. This '
                                 'run was not published and latest/ was not changed',
                          'check that OUTPUT_DIR can be written (free space, permissions) and run again') from None
    try:
        start = time.monotonic()
        while True:
            try:
                if _os_lock(fd):
                    break
            except OSError as e:                       # the file system offers no locks (some network shares)
                ro = '' if writable else (' (this run may only read it, perhaps because another user created it, '
                                          'and some network drives lock only a file that a run may write)')
                raise OutputError('E30', f'could not lock {LOCK_NAME} in OUTPUT_DIR: {_why(e)}{ro}. This run was not '
                                         'published and latest/ was not changed',
                                  'set OUTPUT_DIR to a folder on a local or network drive that supports file locks'
                                  + ('' if writable else f', or give everyone who publishes there write access to '
                                                         f'{LOCK_NAME}') + ', and run again') from None
            if time.monotonic() - start >= LOCK_WAIT_SECONDS:
                raise OutputError('E30', f'another run is still publishing to OUTPUT_DIR: this run waited '
                                         f'{LOCK_WAIT_SECONDS / 60:g} minutes for its lock ({LOCK_NAME}), so it was '
                                         'not published and latest/ was not changed',
                                  'wait for the other run to finish and run again; its lock ends with it, so there is '
                                  'nothing to delete') from None
            time.sleep(LOCK_POLL_SECONDS)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                _os_unlock(fd)
    finally:
        os.close(fd)


def _open_lock(lock):
    """Open the lock file, creating it readable and writable by everyone the umask allows (mode 0o666): read-write,
    or read-only when read-write is refused, as for a file another user created (flock, and msvcrt.locking on
    Windows, need read access only). Returns (fd, writable). Raises OSError: PermissionError when the file cannot be
    created (OUTPUT_DIR cannot be written) or read."""
    binary = getattr(os, 'O_BINARY', 0)
    try:
        return os.open(lock, os.O_RDWR | os.O_CREAT | binary, 0o666), True
    except PermissionError as e:
        try:
            return os.open(lock, os.O_RDONLY | binary), False
        except FileNotFoundError:                      # not there, and OUTPUT_DIR cannot be written: say so
            raise e from None


def _os_lock(fd):
    """Take the OS lock on the open file `fd` without waiting: True when taken, False when another open file holds it
    (in this process or another). POSIX: flock, on the whole file; Windows: msvcrt.locking, on its first byte. Raises
    OSError when the file system cannot lock at all."""
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError as e:
        if isinstance(e, (BlockingIOError, PermissionError)) or e.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            return False                               # held: POSIX says EWOULDBLOCK, Windows EACCES
        raise
    return True


def _os_unlock(fd):
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
    else:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


def _place(stage, target, label, output_dir):
    """Copy a staged run into `target` file by file (fixed order, manifest last), keeping files that are not part
    of it (an executed notebook saved there by an earlier run with the same run_id, which holds the same numbers).
    On a shared OUTPUT_DIR, a folder that another user account owns and this one may not write (runs/, or the run
    folder of that account's run with the same id) stops the run with an E30 that names it, never Excel."""
    try:
        _retry(lambda: target.mkdir(parents=True, exist_ok=True))
    except OSError as e:
        owner = _foreign(target, output_dir) if isinstance(e, PermissionError) else None
        raise OutputError('E30', f'could not create {label}/: '
                          + (f'{owner} belongs to another user account, and this one may not write to it' if owner
                             else _why(e, 'permission denied'))
                          + '. This run was not published and latest/ was not changed',
                          f'{SHARED}; or publish from that account, or use an OUTPUT_DIR of your own; then run again'
                          if owner else 'check that OUTPUT_DIR can be written (free space, permissions) and run '
                                        'again') from None
    for p in _staged_files(stage):
        rel = p.relative_to(stage)
        try:
            _atomic_copy(p, target / rel)
        except OSError as e:
            owner = _foreign((target / rel).parent, output_dir) if isinstance(e, PermissionError) else None
            if owner:
                raise OutputError('E30', f'could not replace {label}/{rel.as_posix()}: {owner} belongs to another user '
                                         'account (whose run had the same id: the same inputs and parameters), and '
                                         'this one may not change it. latest/ was not updated',
                                  f'{SHARED}; or publish from that account; then run again') from None
            raise OutputError('E30', f'could not replace {label}/{rel.as_posix()}: {_why(e)}. latest/ was not '
                                     f'updated, and {label}/ is incomplete until a run succeeds',
                              'close the file and run again' if isinstance(e, PermissionError) else
                              'check that OUTPUT_DIR can be written (free space, permissions) and run again') from None


def _copies(target, *kinds):
    """Earlier runs' copies of `target` (latest/) beside it, of the given kinds ('new', 'old'): only the names this
    package writes (latest.new-<pid>-<6 hex digits>/, latest.old-...), never a folder named otherwise, such as a copy
    of latest/ kept by hand (latest.old/, latest.new_backup/)."""
    own = re.compile(re.escape(target.name) + r'\.(' + '|'.join(kinds) + r')-\d+-[0-9a-f]{6}')
    return sorted(d for d in target.parent.glob(target.name + '.*') if own.fullmatch(d.name) and d.is_dir())


def _left_kind(folder):
    """Why an earlier run's copy of latest/ that is still there could not be deleted, from its own owner, judged while
    the publication lock is held (no other run can delete it meanwhile): 'sticky' when another user account owns it,
    nothing is left in it and OUTPUT_DIR has the sticky bit (only removing the folder itself was refused), 'foreign'
    when another account owns it, else 'locked' (a file in it is open, or read-only). None when it is gone."""
    try:
        uid = folder.lstat().st_uid
    except OSError:
        return None
    if _EUID is None or _EUID() == 0 or uid == _EUID():
        return 'locked'
    try:
        empty = not any(folder.iterdir())
    except OSError:
        empty = False
    return 'sticky' if empty and _sticky(folder.parent) else 'foreign'


def _swap_in(stage, target, run_id):
    """Replace the folder `target` (latest/) as a whole by a copy of the staged run, so it never mixes two runs.

    The copy, all but manifest.json, goes to latest.new-<id>/ beside it (a name of this run's own; the caller holds
    the publication lock). os.replace onto an existing folder fails on Windows, so latest/ is first renamed aside to
    latest.old-<id>/, then latest.new-<id>/ is renamed to latest/ and the old copy deleted. manifest.json is copied
    in last, as a new file, so a flow watching latest/manifest.json starts only once the whole run is in place (a
    OneDrive or SharePoint folder rename keeps the files' modified times). On Windows a file open in Excel (or held
    by OneDrive) makes renaming its folder fail: after the retries latest/ is put back as it was and E30 says latest/
    was not updated. Returns (name, why) for each earlier run's copy (latest.new-*/, latest.old-*/: only the names
    this package writes) that could not be deleted, with why ('locked', 'foreign' or 'sticky': see _left_kind) judged
    while the caller still holds the lock: a file in one is open, or, on a shared OUTPUT_DIR, another user account
    owns it. They are left in place (their names never clash with this run's), and a later run deletes them once it
    can."""
    token = f'{os.getpid()}-{secrets.token_hex(3)}'          # this run's own staging names
    new = target.with_name(f'{target.name}.new-{token}')
    old = target.with_name(f'{target.name}.old-{token}')
    had = target.exists()
    files = _staged_files(stage)
    manifest = files.pop() if files and files[-1].relative_to(stage).as_posix() == 'manifest.json' else None
    kept = ('latest/ was not updated (it still holds the previous run)' if had else 'latest/ was not created') + \
        f'; this run is in runs/{run_id}/'
    # earlier runs' leftovers (the publication lock is held, so no other run is using them); without latest/, a
    # latest.old-.../ may be the only copy of the previous run, so it stays until this run's latest/ is in place
    for leftover in _copies(target, 'new', 'old') if had else _copies(target, 'new'):
        shutil.rmtree(leftover, ignore_errors=True)            # one that stays is reported once latest/ is replaced
    try:
        new.mkdir(parents=True, exist_ok=True)
        for p in files:
            _atomic_copy(p, new / p.relative_to(stage))
    except OSError as e:
        shutil.rmtree(new, ignore_errors=True)
        owner = _foreign(target.parent, target.parent) if isinstance(e, PermissionError) else None
        if owner:
            raise OutputError('E30', f'could not write {new.name}/ beside latest/: OUTPUT_DIR belongs to another user '
                                     f'account, and this one may not write to it. {kept}',
                              f'{SHARED}; or publish from that account, or use an OUTPUT_DIR of your own; then run '
                              'again') from None
        raise OutputError('E30', f'could not write {new.name}/ beside latest/: {_why(e)}. {kept}',
                          'check that OUTPUT_DIR can be written (free space, permissions) and run again') from None
    moved = False
    try:
        if had:
            _retry(lambda: os.replace(target, old))
            moved = True
        _retry(lambda: os.replace(new, target))
    except OSError as e:
        restored = not moved
        if moved:
            try:
                _retry(lambda: os.replace(old, target))
                restored = True
            except OSError:
                pass
        shutil.rmtree(new, ignore_errors=True)
        if not restored:
            raise OutputError('E30', f'could not replace latest/: {_why(e, LOCKED_IN)}. latest/ is missing: the '
                                     f'previous run is in {old.name}/ and this run in runs/{run_id}/',
                              f'close the files, rename {old.name}/ to latest/ (or run again)') from None
        if isinstance(e, PermissionError) and had and not moved and _foreign(target, target.parent) and \
                _sticky(target.parent):              # renaming latest/ aside was refused: it is another account's
            raise OutputError('E30', 'could not replace latest/: OUTPUT_DIR has the sticky bit (chmod +t), so only the '
                                     "account that created latest/ (or OUTPUT_DIR's owner) may move it. " + kept,
                              'clear the sticky bit (chmod -t OUTPUT_DIR; README, Outputs), or publish from that '
                              'account; then run again') from None
        if isinstance(e, PermissionError) and _foreign(target, target.parent):
            raise OutputError('E30', f'could not replace latest/: it belongs to another user account, and this one may '
                                     f'not move it. {kept}', f'{SHARED}; or publish from that account; then run '
                                                             'again') from None
        raise OutputError('E30', f'could not replace latest/: {_why(e, LOCKED_IN)}. {kept}',
                          'close the files in latest/ and run again') from None
    for previous in _copies(target, 'old'):                    # superseded by this run's latest/
        shutil.rmtree(previous, ignore_errors=True)            # a locked leftover goes next time
    left = [(d.name, _left_kind(d)) for d in _copies(target, 'new', 'old')]
    left = [(name, kind) for name, kind in left if kind]
    if manifest is not None:
        try:
            _atomic_copy(manifest, target / 'manifest.json')
        except OSError as e:
            raise OutputError('E30', f'could not write latest/manifest.json: {_why(e)}. latest/ holds this run '
                                     f'without its manifest until a run succeeds; runs/{run_id}/ holds all of it',
                              'close the file and run again') from None
    return left


def record_failure(output_dir, error, files=None):
    """Write OUTPUT_DIR/failed/<stamp>/error.txt for a run that stopped: its code, stage and exit code only (never
    the message, which can name local paths, and never a cell value). `files` ({name: path}) are copied beside it,
    e.g. the executed notebook once it has passed the privacy scan. Never raises.

    Returns (path, note): note is the line to show the analyst; path is None when nothing was written: for E31,
    for an OUTPUT_DIR inside a git work tree that does not ignore it (the record would sit in the repository), and
    when the folder cannot be written."""
    code = getattr(error, 'code', None) or 'E99'
    stage = getattr(error, 'stage', None) or stage_for(code)
    exit_code = getattr(error, 'exit_code', 3)
    in_git = 'no failure record was written: OUTPUT_DIR is inside a git repository that does not ignore it'
    if code == 'E31':
        return None, in_git
    try:
        root = Path(output_dir) / 'failed'
        if _git_exposed(root / 'error.txt'):
            return None, in_git
        stamp = f'{dt.datetime.now():%Y%m%dT%H%M%S}'
        for n in range(1, 100):
            d = root / (stamp if n == 1 else f'{stamp}_{n}')
            try:
                d.mkdir(parents=True)
                break
            except FileExistsError:
                continue
        else:
            raise FileExistsError(str(root))
        (d / 'error.txt').write_text(f'code: {code}\nstage: {stage}\nexit_code: {exit_code}\n'
                                     f'package_version: {__version__}\n', encoding='utf-8')
    except Exception as e:                       # noqa: BLE001 - a failure record must never hide the error itself
        return None, f'no failure record was written: {type(e).__name__} while writing to OUTPUT_DIR/failed/'
    copied = []
    for name, src in (files or {}).items():
        try:
            shutil.copyfile(src, d / name)
            copied.append(name)
        except OSError:
            pass
    return d / 'error.txt', f'Failure record: {d / "error.txt"}' + (f' (with {", ".join(copied)})' if copied else '')


def _git_exposed(path):
    """True when `path` lies inside a git work tree and git does not ignore it (False when git is not installed)."""
    import subprocess
    cwd = _existing_parent(Path(path).parent)
    try:
        top = subprocess.run(['git', 'rev-parse', '--show-toplevel'], cwd=cwd, capture_output=True, text=True,
                             timeout=10)
        if top.returncode != 0:
            return False                         # not in a git work tree
        ign = subprocess.run(['git', 'check-ignore', '-q', str(path)], cwd=cwd, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return ign.returncode != 0


def _guard_git(output_dir):
    """Refuse to write outputs into a git work tree unless git ignores the folder (they hold IPA's data)."""
    if _git_exposed(Path(output_dir) / 'manifest.json'):
        raise OutputError('E31', 'OUTPUT_DIR is inside a git repository and not ignored by git, so outputs could be '
                                 'committed', 'set OUTPUT_DIR to a folder outside the repository, or under data/')


def _existing_parent(p):
    p = Path(p)
    while not os.path.exists(p) and p != p.parent:    # Path.exists raises below a folder this account may not search
        p = p.parent
    return p


def _public_params(params):
    """Parameters for the manifest: an absolute path is shown by its last part only (it can hold a user name)."""
    def show(v):
        if isinstance(v, list):
            return [show(x) for x in v]
        if isinstance(v, str) and (v.startswith(('/', '\\', '~')) or re.match(r'^[A-Za-z]:[\\/]', v)):
            return '.../' + re.split(r'[\\/]', v.rstrip('/\\'))[-1]
        return v
    return {k: show(v) if k in LOCATION_PARAMS + ('REQUEST_TYPES_LOCAL',) else v for k, v in params.items()}


def _public_inputs(inputs):
    keep = ('file', 'bytes', 'sha256', 'content_fingerprint', 'sheet', 'header_row', 'rows', 'blank_rows',
            'non_data_rows', 'columns_missing_optional', 'created', 'snapshot_date')
    return {'case_export': {k: inputs['case_export'].get(k) for k in keep},
            'equipment_lists': [{k: e.get(k) for k in keep} for e in inputs['equipment_lists']]}


def _environment():
    import openpyxl
    env = {'python': platform.python_version(), 'pandas': pd.__version__, 'numpy': np.__version__,
           'openpyxl': openpyxl.__version__}
    try:
        import matplotlib
        env['matplotlib'] = matplotlib.__version__
    except ImportError:
        env['matplotlib'] = None
    return env
