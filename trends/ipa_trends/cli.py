"""Command line: ipa-trends (or python -m ipa_trends) run / reconcile / inspect / next-runs / selftest / make-fixture.

Exit codes (errors.exit_code_for): 0 = OK or skipped; 1 = a runtime check (C01) or the privacy scan (P01) failed;
2 = an input, parameter or output-folder problem (E01-E31); 3 = unexpected (E99: its traceback goes to a private log
on this computer, never to the console). A `run` that stops also leaves OUTPUT_DIR/failed/<stamp>/error.txt (code,
stage, exit code) when OUTPUT_DIR is known, except inside a git repository that does not ignore it.
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from . import config as CFG
from .errors import CODE_RE, NotebookError, PrivacyError, TrendsError, stage_for

HERE = Path(__file__).resolve().parent
TRENDS = HERE.parent
NOTEBOOK = TRENDS / 'ticket_trends.ipynb'
BACK_RUN = 'a back-run: latest/ was not changed'     # when a run reports no latest_note (publish.latest_note)
# --only-if-new with --engine notebook (_cell_parameters): the magics that set no notebook variable (any other, such as
# %run or %time, can run code that sets a parameter), the functions that can set a name without naming it, and the
# handles on a namespace (__main__ is the notebook's own: __main__.N_BOOT = 400 sets a parameter)
KEPT_MAGICS = ('matplotlib', 'load_ext', 'autoreload', 'config')
DYNAMIC_CALLS = ('exec', 'eval', 'globals', 'locals', 'vars', 'setattr', '__import__', 'get_ipython', '__setattr__')
NAMESPACES = ('__main__', 'builtins', '__builtins__', '__dict__', '__globals__', 'f_globals', 'f_locals')

# The filed copy of an executed notebook keeps only what the privacy scan reads (engine.scan_notebook): these output
# formats and JSON. Images (SVG included: it can draw a name as shapes), PDFs, JavaScript and widget views are left out.
TEXT_FORMATS = ('text/plain', 'text/markdown', 'text/html')
WIDGET_VIEW = 'application/vnd.jupyter.widget-view+json'
LEFT_OUT = ("[An image or other output that the privacy scan cannot read was left out of this copy of the notebook. "
            "A published run's charts are in the charts/ folder of its run folder.]")
ATTACHMENTS_LEFT_OUT = '[The attachments of this cell were left out of this copy of the notebook.]'
SVG_LEFT_OUT = '[drawing left out of this copy of the notebook]'
# a data: URI (an image inside Markdown or HTML: <img src="data:...">, ![](data:...), url(data:...)), up to its end
DATA_URI = re.compile(r'\bdata:\s*(?:[\w.+-]+/[\w.+-]+)?\s*(?:;[^,"\'<>()]*)?,[^\s"\'<>()]*', re.IGNORECASE)
# an inline SVG drawing; of one that is not closed, only its start tag: what follows is then not inside an <svg>
# element, and only shapes inside one are drawn
INLINE_SVG = re.compile(r'<svg\b(?:(?!<svg\b).)*?</svg\s*>|<svg\b(?:[^<>]*>)?', re.IGNORECASE | re.DOTALL)
# an HTML tag (a quoted attribute value may hold < > or `), an attribute value and a Markdown link target, where a
# browser decodes character references: src="&#100;ata:..." is a data: URI too, and srcdoc="&lt;svg ..." a drawing
HTML_TAG = r'''<[A-Za-z][^<>"']*(?:(?:"[^"]*"|'[^']*')[^<>"']*)*>'''
ATTRIBUTE_VALUE = re.compile(r'''(=\s*)("[^"]*"|'[^']*'|[^\s"'<>=`]+)''')
LINK_TARGET = re.compile(r'(\]\(\s*|^ {0,3}\[[^\]\n]+\]:\s*)(<[^<>\n]*>|[^\s()<>]+)', re.MULTILINE)
# Code in Markdown is shown as written, where nothing is drawn: a fenced code block that no line inside could close,
# or a code span on one line. It is taken for code only while nothing before it is markup that can change how it
# is read (HTML, a link, emphasis, a table, math, an escape, braces, an autolink, a backtick left unpaired), as
# renderers differ there: a GFM autolink or an older parser's emphasis can take a backtick, and MyST or Pandoc turn
# {raw} and {=html} code into HTML. From the first such markup on, code is read like the rest of the text.
MD_CODE = re.compile(r'^ {0,3}(?P<fence>(?P<fc>[`~])(?P=fc){2,})[^`{\n]*\n(?:(?! {0,3}[`~]{3})[^\n]*\n)*? {0,3}'
                     r'(?P=fence)(?P=fc)* *$|(?<![`\\])(?P<ticks>`+)(?!`)[^\n|]+?(?<!`)(?P=ticks)(?![`{])'
                     r'|(?P<unpaired>`+)', re.MULTILINE)
MARKUP = re.compile(r'[<\[\]`\\$~|*_{]')
AUTOLINK = re.compile(r'www\.|://', re.IGNORECASE)       # runs on to the next space (an ASCII one, for cmark-gfm)
PLACEHOLDER = re.compile(r'<[^<>\n]*>')       # an object's default text: <Figure size 640x480 with 1 Axes>


def _overrides(args):
    overrides, sources = {}, {}
    if getattr(args, 'params', None):
        f = CFG.load_file(args.params)
        overrides.update(f)
        sources.update({k: f'file {Path(args.params).name}' for k in f})
    s = CFG.parse_sets(getattr(args, 'set', None))
    overrides.update(s)
    sources.update({k: '--set' for k in s})
    return overrides, sources


def _params(args):
    overrides, sources = _overrides(args)
    return CFG.resolve(overrides, sources=sources)


def cmd_run(args):
    P = _params(args)
    args.resolved = P                                # for the failure record (main)
    if args.only_if_new and _already_published(_notebook_run_params(P) if args.engine == 'notebook' else P):
        print('Nothing new: the latest published run used these inputs and parameters (--only-if-new).')
        return 0
    if args.engine == 'notebook':
        return run_notebook(P, args)
    from .engine import run
    r = run(P, publish=True, verbose=not args.quiet)
    _print_result(r)
    return 0


def _already_published(P):
    """--only-if-new: the latest published run in P's OUTPUT_DIR has P's rerun key (False when P is None: the
    parameters the run will use are not known before it runs)."""
    from . import inputs as INP
    from .publish import input_key
    if P is None:
        return False
    latest = P.output_dir / 'latest' / 'manifest.json'
    if not os.path.exists(latest):            # Path.exists raises below a folder this account may not search
        return False
    try:
        old = json.loads(latest.read_text(encoding='utf-8'))
        warn = INP.Warnings()
        case, snaps = INP.find_inputs(P, warn)
        return old.get('input_key') == input_key(P.public(), INP.key_inputs(P, case, snaps))
    except (OSError, ValueError, TrendsError):
        return False


def _print_result(r):
    s = r.summary
    print()
    if s.get('latest_label'):
        print(f"Latest final {s.get('period_noun', 'period')}: {s['latest_label']} "
              f"(baseline: {len(s.get('baseline_labels', []))} of {s.get('baseline_intended')} periods)")
        if 'fleet_rate_latest' in s:
            print(f"Fleet: {s['fleet_rate_latest']:.2f} unplanned tickets per 100 installed machine-months "
                  f"(baseline {s['fleet_rate_baseline']:.2f}; {s['fleet_status'].replace('_', ' ')})")
        print(f"Flags: {s.get('flags', 0)}   watch list: {s.get('watch', 0)}   cohort call-outs: "
              f"{s.get('cohort_call_outs', 0)}")
    else:
        print('No reporting period is final yet; rates only.')
    for w in r.warnings:
        print(f"  {w['code']}: {w['message']}" + (f"  [{w['fix']}]" if w.get('fix') else ''))
    if r.paths:
        print(f"Outputs: {r.paths.get('run_dir')}" + ('' if r.paths.get('latest_dir') else
                                                      f" ({r.paths.get('latest_note') or BACK_RUN})"))
        print(f"distribution_ready: {r.paths.get('distribution_ready')}")
    from .notebook import next_run_lines
    for line in next_run_lines(s, bold=False):
        print(line)


def run_notebook(P, args):
    """Execute ticket_trends.ipynb headless with these parameters (papermill if installed, else nbclient).

    The notebook reports its own run through IPA_TRENDS_RESULT (notebook.run_and_show) and only stages it. This
    scans the executed notebook (the copy that keeps only what the scan reads, _prepare_filed_copy) and then
    publishes the run, with that copy saved in the run's folder; if the scan finds a real identifier, nothing is
    published (P01). When the notebook stops, its code gives the exit code, and the failure record keeps the copy if
    it passes the scan."""
    import tempfile
    from . import notebook as NB
    params = _injected(P)
    tmp = Path(tempfile.mkdtemp(prefix='ipa_trends_nb_'))
    out_nb, handoff = tmp / 'executed.ipynb', tmp / 'result.json'
    keep = False
    try:
        try:
            import papermill as pm
        except ImportError:
            pm = None
        before = os.environ.get(NB.RESULT_ENV)
        os.environ[NB.RESULT_ENV] = str(handoff)                 # the kernel inherits it
        failure = None
        try:
            if pm is not None:
                pm.execute_notebook(str(NOTEBOOK), str(out_nb), parameters=params, cwd=str(TRENDS),
                                    progress_bar=False, kernel_name=args.kernel)
            else:
                from . import nbexec
                nbexec.execute(NOTEBOOK, out_nb, params, cwd=TRENDS, kernel_name=args.kernel)
        except Exception as e:                    # noqa: BLE001 - the executor wraps the cell's exception
            failure = e
        finally:
            if before is None:
                os.environ.pop(NB.RESULT_ENV, None)
            else:
                os.environ[NB.RESULT_ENV] = before
        try:
            reported = json.loads(handoff.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            reported = {}
        if out_nb.exists():                       # before anything scans or files it
            _prepare_filed_copy(out_nb, published=failure is None and bool(reported.get('ok')))
        # the notebook's own parameters (its cell plus what was injected) decide what is scanned and where it goes
        PN = _notebook_params(reported, P)
        if failure is not None or not reported.get('ok'):
            err = _notebook_error(failure, reported, executed=out_nb.exists())
            keep = _file_failure(PN, err, out_nb, _scan(PN, out_nb) if out_nb.exists() else -1)
            raise err from None
        from . import engine
        try:
            hits = int(engine.scan_notebook(PN, out_nb))
        except TrendsError as e:
            keep = _file_failure(PN, e, out_nb, None)
            raise
        if hits:
            err = PrivacyError('P01', f'the executed notebook would show real identifiers in {hits} place(s), so '
                                      'nothing was published', 'tell the MIT team (the number of places, not what '
                                                               'they show)', stage='notebook privacy scan')
            keep = _file_failure(PN, err, out_nb, hits)
            raise err
        latest = bool(reported.get('latest_dir'))
        try:
            from .publish import place_run
            run_dir = place_run(Path(reported['staged']), PN.output_dir, reported['run_id'], latest=latest)
        except TrendsError as e:
            keep = _file_failure(PN, e, out_nb, hits)
            raise
        saved, keep = _save_notebook(out_nb, run_dir)
        if not args.quiet:
            print(f"Published run {reported['run_id']} to {run_dir}"
                  + (' and latest/' if latest else f" ({reported.get('latest_note') or BACK_RUN})"))
        _print_result(SimpleNamespace(summary=reported.get('summary') or {}, warnings=reported.get('warnings') or [],
                                      paths={'run_dir': run_dir, 'latest_dir': reported.get('latest_dir'),
                                             'distribution_ready': reported.get('distribution_ready'),
                                             'latest_note': reported.get('latest_note')}))
        print(saved)
        return 0
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)


def _injected(P):
    """The parameters `run --engine notebook` passes to the notebook: those set in the parameter file or with --set
    (the notebook keeps its own values for the others), and BASE_DIR always, so that relative paths name the same
    folders as here."""
    params = {k: v for k, v in P.public().items() if P.sources.get(k, 'default') != 'default'}
    params['BASE_DIR'] = str(P.base_dir)
    return params


def _notebook_params(reported, P):
    """The parameters the notebook ran with (its cell plus what was injected), from what it reported; P when it
    reported none (it stopped before resolving them, so it read no input)."""
    if reported.get('params'):
        try:
            return CFG.resolve(reported['params'], base_dir=P.base_dir)
        except Exception:                        # noqa: BLE001
            pass
    return P


def _notebook_run_params(P):
    """The parameters the notebook will run with, before it runs (for --only-if-new): the literal values of its
    parameters cell overlaid with the injected ones, read and resolved as the notebook does. None when they cannot be
    known without running it (the cell cannot be read, or they do not resolve: the run then says why)."""
    cell = _cell_parameters(NOTEBOOK)
    if cell is None:
        return None
    try:
        return CFG.resolve(CFG.collect({**cell, **_injected(P)}), base_dir=P.base_dir)
    except Exception:                            # noqa: BLE001 - e.g. a misspelt name in the cell
        return None


def _cell_parameters(path):
    """{name: value} for the literal values that the notebook's cell tagged 'parameters' gives to parameter names
    (ALL-CAPS names, and parameters written in another case, which config.collect reads too). None when the values
    the notebook will run with cannot be read without running it: no such cell, a cell that is not Python, a
    parameter given a value that is not a literal (N_BOOT = 2 * 1000), a parameter set anywhere else (in another
    cell, in a loop, ...), a magic other than KEPT_MAGICS (%run params.py, %time N_BOOT = 400) or code that can set
    a name without naming it (exec, eval, globals().update, setattr, __main__.N_BOOT = 400, ...;
    config.collect(globals()) only reads).
    Other lines (comments, imports, other names) are ignored."""
    import ast
    import nbformat
    try:
        nb = nbformat.read(str(path), as_version=4)
        code = [c for c in nb.cells if c.get('cell_type') == 'code']
        cell = next(c for c in code if 'parameters' in c.get('metadata', {}).get('tags', []))
        trees = [(c is cell, ast.parse(c.source if c is cell else _without_magics(c.source))) for c in code]
    except Exception:                            # noqa: BLE001 - unreadable, so the run is not skipped
        return None
    values = {}
    for in_cell, tree in trees:
        for stmt in tree.body:
            target = stmt.targets[0] if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 else None
            if in_cell and isinstance(target, ast.Name) and _is_parameter(target.id):
                try:
                    values[target.id] = ast.literal_eval(stmt.value)
                except (ValueError, TypeError, MemoryError, RecursionError):
                    return None
            elif _sets_parameter(stmt):
                return None
    return values


def _is_parameter(name):
    """A name whose value config.collect reads as a parameter (or rejects as a misspelt one)."""
    return bool(name) and (bool(CFG.NAME_RE.match(name)) or name.upper() in CFG.DEFAULTS)


def _sets_parameter(stmt):
    """Whether a statement can set a parameter, at any depth: a value bound to a parameter-like name (assignments,
    loops, with ... as) or attribute (__main__.N_BOOT, sys.modules[__name__].N_BOOT), a parameter's own name bound by
    an import or a definition, or any use or import of what can set a name without naming it (DYNAMIC_CALLS and
    NAMESPACES: run = exec counts as well as exec(...)), except globals(), locals() or vars() handed to
    config.collect, which only reads them. Other imported or defined names (HTML, SVG) are classes or functions,
    which config.collect leaves alone; a star import can bind any name, and a module imported under an ALL-CAPS name
    stops the run (E22)."""
    import ast

    def called(call):
        return getattr(call.func, 'id', None) or getattr(call.func, 'attr', None)
    reads = {id(a.func) for n in ast.walk(stmt) if isinstance(n, ast.Call) and called(n) == 'collect' for a in n.args
             if isinstance(a, ast.Call) and called(a) in ('globals', 'locals', 'vars') and not (a.args or a.keywords)}
    for node in ast.walk(stmt):
        load = isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        used = node.attr if isinstance(node, ast.Attribute) else node.id if load else None
        if used in DYNAMIC_CALLS + NAMESPACES and id(node) not in reads:
            return True
        if isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Load) and _is_parameter(node.attr):
            return True
        if isinstance(node, ast.Import) and any(CFG.NAME_RE.match(a.asname or a.name.split('.')[0])
                                                for a in node.names):
            return True
        if isinstance(node, ast.alias):
            name = node.asname or node.name.split('.')[0]
            if name == '*' or name.upper() in CFG.DEFAULTS or set(node.name.split('.')) & {*DYNAMIC_CALLS, *NAMESPACES}:
                return True
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name.upper() in CFG.DEFAULTS:
                return True
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            if _is_parameter(node.id):
                return True
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar, ast.MatchMapping)):
            if _is_parameter(getattr(node, 'rest' if isinstance(node, ast.MatchMapping) else 'name', None)):
                return True
    return False


def _without_magics(source):
    """A code cell's source without IPython's !shell lines and the magics in KEPT_MAGICS, which are not Python and set
    no variable. Any other magic (%run, %time, %%capture, ...) can run code that sets a parameter: ValueError."""
    lines = source.splitlines()
    for line in lines:
        magic = re.match(r'\s*%{1,2}(\w*)', line)
        if magic and magic.group(1) not in KEPT_MAGICS:
            raise ValueError(f'the magic %{magic.group(1)} can set a parameter')
    return '\n'.join('' if line.lstrip().startswith(('%', '!')) else line for line in lines)


def _coded():
    """Names of TrendsError and its subclasses: the notebook stopped on a coded error when its exception is one."""
    names, todo = set(), [TrendsError]
    while todo:
        cls = todo.pop()
        names.add(cls.__name__)
        todo += cls.__subclasses__()
    return names


def _notebook_error(failure, reported, executed=True):
    """The notebook's failure as a NotebookError: the whole code in its error text, that text itself, and the stage
    the notebook reported. Anything but a coded error is E99, its traceback in a private log and only its type shown
    (its message can quote a cell value). `executed`: there is an executed notebook to look at."""
    ename = getattr(failure, 'ename', None)
    evalue = str(getattr(failure, 'evalue', '') or '')
    m = CODE_RE.search(evalue) if ename in _coded() else None
    if m:
        code, text = m.group(1), evalue.strip()
    elif failure is None:
        code, text = 'E99', 'E99: the notebook ran to the end without reporting a run (does it still call ' \
                            'notebook.run_and_show?)'
    else:
        from .engine import _private_log
        try:
            saved = f'the full traceback is in a private log on this computer: {_private_log(failure)}'
        except Exception:                        # noqa: BLE001 - never fall back to showing the exception
            saved = 'its traceback could not be saved to a private log on this computer'
        what = ename or type(failure).__name__
        head = (f'the notebook stopped on an unexpected {what}; the executed notebook shows where, and ' if executed
                else f'the notebook could not be run (unexpected {what}); ')
        code, text = 'E99', f'E99: {head}{saved}\n  Fix: send the error code and stage (not the log) to the MIT team'
    stage = reported.get('stage') if reported.get('code') == code else None
    return NotebookError(code, text, stage=stage or stage_for(code, 'notebook'))


def _prepare_filed_copy(path, published=True):
    """Turn the executed notebook into the copy that is scanned and filed, which keeps only what the privacy scan
    reads (engine.scan_notebook reads every text that remains):
    - the parameter values are left out: the injected cell, the notebook's own parameters cell (values may have been
      typed into it) and papermill's metadata (which repeats both, with the input and output paths). They can hold
      absolute paths (with a user name) or whatever was typed into a text parameter. A published run's
      manifest.json lists the parameters it used; a failure record keeps none;
    - so is everything the scan cannot read, as an image can show a name that is not in any text (an SVG can draw its
      words as shapes): every cell's attachments; every output format but text/plain, text/markdown, text/html and
      JSON, each output losing one getting a short note (LEFT_OUT); the saved widget state; data: URIs; inline
      SVG drawings in Markdown and HTML. The run's charts are in its charts/ folder. Text shown as written is kept
      as it is: console output, error messages and code in Markdown (a code span, a fenced block) that no markup
      before it can turn into HTML."""
    import nbformat
    try:
        nb = nbformat.read(str(path), as_version=4)
    except Exception:                            # noqa: BLE001 - an unreadable notebook is never filed as clean
        return
    where = ("# The run's manifest.json lists the parameters it used." if published else
             '# A failed run keeps no record of them; error.txt gives the code and the stage.')
    for cell in nb.cells:
        tags = cell.get('metadata', {}).get('tags', [])
        if 'injected-parameters' in tags or 'parameters' in tags:
            what = 'injected by ipa-trends run --engine notebook' if 'injected-parameters' in tags else 'cell'
            cell.source = f'# Parameters {what}: their values are left out of this copy.\n{where}'
        if cell.pop('attachments', None):
            cell.source = f"{cell.source.rstrip()}\n\n{ATTACHMENTS_LEFT_OUT}"
        cell.source = _text_only(cell.source, {'markdown': 'markdown', 'raw': 'html'}.get(cell.get('cell_type')))
        for o in cell.get('outputs', []):
            _keep_text_formats(o)
    nb.metadata.pop('papermill', None)          # its parameters, default_parameters (the cell's values) and paths
    nb.metadata.pop('widgets', None)            # the widgets' saved state (an image widget holds its picture)
    nbformat.write(nb, str(path))


def _keep_text_formats(output):
    """Keep only the formats the privacy scan reads in one output (see _prepare_filed_copy), data: URIs removed. An
    output that loses one says so (LEFT_OUT) in its text/plain: in place of an object's default text ('<Figure size
    640x480 with 1 Axes>'), or after any other text, which is kept ('Eq(x, 2)'). Stream text, error messages and
    tracebacks are shown as plain text, never as HTML, so they are kept as they are."""
    data, meta = output.get('data'), output.get('metadata')
    if isinstance(data, dict):
        left_out = [m for m in data if not (m in TEXT_FORMATS or (m.startswith('application/') and m.endswith('json')
                                                                  and m != WIDGET_VIEW))]
        for m in left_out:
            del data[m]
            if isinstance(meta, dict):
                meta.pop(m, None)
        for m in data:
            data[m] = _text_only(data[m], {'text/html': 'html', 'text/markdown': 'markdown'}.get(m))
        if left_out:
            plain = data.get('text/plain')
            plain = ''.join(plain) if isinstance(plain, list) else plain
            readable = isinstance(plain, str) and plain.strip() and not PLACEHOLDER.fullmatch(plain.strip())
            data['text/plain'] = f'{plain.rstrip()}\n{LEFT_OUT}' if readable else LEFT_OUT
    if isinstance(meta, dict):
        output['metadata'] = _text_only(meta)


def _text_only(v, shown=None):
    """v (text, lines, or a JSON value) without data: URIs and, where it is shown as Markdown or HTML (`shown`:
    'markdown' or 'html'), without inline SVG drawings or a data: URI written with character references. Code in
    Markdown (a code span, a fenced block) is shown as written, so it is kept as it is, unless markup before it can
    change how it is read (MD_CODE)."""
    if isinstance(v, dict):
        return {k: _text_only(x) for k, x in v.items()}
    if isinstance(v, list):
        if shown and all(isinstance(x, str) for x in v):
            v = ''.join(v)                       # a drawing can span lines
        else:
            return [_text_only(x) for x in v]
    if not isinstance(v, str):
        return v
    if not shown:
        return DATA_URI.sub('', v)
    kept, at = [], 0
    for m in MD_CODE.finditer(v) if shown == 'markdown' else ():
        gap = v[at:m.start()]
        if m.group('unpaired') or MARKUP.search(gap) or AUTOLINK.search(re.split(r'[ \t\n\r\f\v]', gap)[-1]):
            break
        kept += [_drawn(gap), m.group()]
        at = m.end()
    return ''.join(kept) + _drawn(v[at:])


def _drawn(s):
    """HTML or Markdown without what draws a picture the privacy scan cannot read: inline SVG and data: URIs, also
    those written with character references in an attribute value or a link target (src="&#100;ata:...", an
    iframe's srcdoc="&lt;svg ..."), which a browser decodes."""
    def decoded(m, empty):
        value = re.sub(r'[\t\n\r]', '', html.unescape(m.group(2)))
        drawn = DATA_URI.search(value) or re.search(r'<svg\b', value, re.IGNORECASE)
        return m.group(1) + empty if drawn else m.group(0)
    s = INLINE_SVG.sub(SVG_LEFT_OUT, s)
    s = re.sub(HTML_TAG, lambda t: ATTRIBUTE_VALUE.sub(lambda m: decoded(m, '""'), t.group(0)), s)
    return DATA_URI.sub('', LINK_TARGET.sub(lambda m: decoded(m, ''), s))


def _scan(P, path):
    """Places in the executed notebook's outputs that show a real identifier (None when it cannot be scanned)."""
    from . import engine
    try:
        return int(engine.scan_notebook(P, path))
    except Exception:                            # noqa: BLE001 - e.g. the inputs that stopped the run
        return None


def _file_failure(P, err, out_nb, hits):
    """Record a notebook run that stopped (err.failure_record). The executed notebook goes beside error.txt only if
    its outputs passed the privacy scan (hits == 0) and the run did not stop on the privacy scan (P01: the leak can
    sit in its parameters cell, which the scan does not read); otherwise it is deleted with the temporary folder.
    When it could not be scanned (None) or has no record to go with, it stays in the temporary folder, which the note
    names. -1: there is no executed notebook. Returns True when the temporary folder must be kept."""
    from .publish import record_failure
    clean = hits == 0 and err.code != 'P01'
    path, note = record_failure(P.output_dir, err, files={'executed_notebook.ipynb': out_nb} if clean else None)
    keep = hits is None or (clean and path is None)
    if keep:
        why = 'could not be checked for real identifiers' if hits is None else 'has no failure record to go with'
        note += f'. The executed notebook {why}, so it stays outside OUTPUT_DIR: {out_nb}'
    elif hits > 0:
        note += f'. The executed notebook would show real identifiers in {hits} place(s), so it was deleted'
    elif hits == 0 and not clean:
        note += '. The executed notebook may hold what the privacy scan found, so it was deleted'
    err.failure_record = (path, note)
    return keep


def _save_notebook(out_nb, run_dir):
    """(the line to print, keep the temporary folder) after copying the executed notebook into its run folder."""
    from .publish import _atomic_copy
    dest = Path(run_dir) / 'executed_notebook.ipynb'
    try:
        _atomic_copy(out_nb, dest)
        return f'Executed notebook saved to {dest}', False
    except OSError as e:
        return f'The executed notebook could not be saved in {run_dir} ({type(e).__name__}); it is at {out_nb}', True


def cmd_reconcile(args):
    from . import reconcile
    return reconcile.main(args)


def cmd_inspect(args):
    from . import inputs as INP
    P = _params(args)
    warn = INP.Warnings()
    paths = []
    if args.case:
        paths.append(('case', Path(args.case)))
    if args.equipment:
        paths.append(('equipment', Path(args.equipment)))
    if not paths:
        case, snaps = INP.find_inputs(P, warn)
        paths = [('case', case)] + [('equipment', p) for _, p in snaps]
    for kind, p in paths:
        known = INP.CASE_KNOWN if kind == 'case' else INP.EQUIP_KNOWN
        sheet = P.CASE_SHEET if kind == 'case' else P.EQUIPMENT_SHEET
        print(json.dumps(INP.inspect(p, sheet, known, P.COLUMN_ALIASES), indent=2, default=str))
    return 0


def cmd_next_runs(args):
    import pandas as pd
    from .cadence import next_runs
    P = _params(args)
    after = pd.Timestamp(args.after) if args.after else pd.Timestamp.today().normalize()
    runs, cron = next_runs(P.cadence, after - pd.Timedelta(days=P.LABEL_LAG_DAYS), P.LABEL_LAG_DAYS, args.n,
                           P.YEAR_START_MONTH, P.FISCAL_YEAR_NAMED_BY, P.ANCHOR_DATE)
    print(f'Rerun frequency: {P.cadence.adjective} ({P.cadence.canonical}); a run is due {P.LABEL_LAG_DAYS} days '
          'after each period ends, once its labels have settled.')
    for r in runs:
        print(f"  {r['label']:<22} {r['period_start']} to {r['period_end']} (exclusive)  due {r['due']}")
    if cron:
        print(f'cron (07:00 on the due days): {cron}')
    else:
        print('No single cron line fits this frequency: schedule a daily run with --only-if-new.')
    return 0


def cmd_selftest(args):
    tests = TRENDS / 'tests' / 'run_tests.py'
    if not tests.exists():
        print('trends/tests/run_tests.py not found', file=sys.stderr)
        return 2
    cmd = [sys.executable, '-I', str(tests)] + (['--quick'] if args.quick else [])
    return subprocess.call(cmd, cwd=str(TRENDS))


def cmd_make_fixture(args):
    sys.path.insert(0, str(TRENDS / 'tests'))
    import make_trend_fixture as MF
    truth = MF.build(args.out, seed=args.seed, null=args.null, variant=args.variant, snapshots=args.snapshots,
                     scale=args.scale)
    print(f"Synthetic exports written to {args.out} ({truth['counts']['case_rows']} case rows)")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog='ipa-trends', description='IPA service-ticket trends (installed machine-months).')
    sub = p.add_subparsers(dest='command', required=True)

    def with_params(sp):
        sp.add_argument('--params', help='YAML or JSON parameter file (see trends/params/)')
        sp.add_argument('--set', action='append', metavar='NAME=VALUE', help='override one parameter (repeatable)')

    r = sub.add_parser('run', help='run the analysis and publish the outputs')
    with_params(r)
    r.add_argument('--engine', choices=('direct', 'notebook'), default='direct',
                   help='direct (default) or execute ticket_trends.ipynb headless')
    r.add_argument('--kernel', default='python3', help='Jupyter kernel for --engine notebook')
    r.add_argument('--only-if-new', action='store_true',
                   help='skip when the latest published run used the same inputs and parameters')
    r.add_argument('--quiet', action='store_true')
    r.set_defaults(func=cmd_run)
    c = sub.add_parser('reconcile', help='check the engine against the numbers already shown to IPA')
    with_params(c)
    c.add_argument('--deep', action='store_true', help='also compare machine by machine with verification/ (MIT)')
    c.set_defaults(func=cmd_reconcile)
    i = sub.add_parser('inspect', help='describe input files without printing any values')
    with_params(i)
    i.add_argument('--case')
    i.add_argument('--equipment')
    i.set_defaults(func=cmd_inspect)
    n = sub.add_parser('next-runs', help='when the next runs are due for this frequency')
    with_params(n)
    n.add_argument('--n', type=int, default=4)
    n.add_argument('--after', help='YYYY-MM-DD (default today)')
    n.set_defaults(func=cmd_next_runs)
    s = sub.add_parser('selftest', help='run the test suite on synthetic data')
    s.add_argument('--quick', action='store_true')
    s.set_defaults(func=cmd_selftest)
    m = sub.add_parser('make-fixture', help='write synthetic exports for testing')
    m.add_argument('--out', required=True)
    m.add_argument('--seed', type=int, default=7)
    m.add_argument('--null', action='store_true')
    m.add_argument('--variant')
    m.add_argument('--snapshots', type=int, default=1)
    m.add_argument('--scale', type=float, default=1.0)
    m.set_defaults(func=cmd_make_fixture)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except TrendsError as e:
        print(e.text(), file=sys.stderr)
        _failure_note(args, e)
        return e.exit_code
    except Exception as e:                       # noqa: BLE001
        from .engine import unexpected
        err = unexpected(e, f'the {args.command} command')
        print(err.text(), file=sys.stderr)
        _failure_note(args, err)
        return err.exit_code


def _failure_note(args, e):
    """For `run`: record the failure in OUTPUT_DIR/failed/ unless the engine or the notebook runner already did (or
    deliberately did not), and say where, or why there is no record."""
    if args.command != 'run':
        return
    if e.failure_record is None:
        out_dir = _failure_output_dir(args)
        if out_dir is None:
            e.failure_record = (None, 'no failure record was written: OUTPUT_DIR could not be read from the '
                                      'parameters')
        else:
            from .publish import record_failure
            e.failure_record = record_failure(out_dir, e)
    print(e.failure_record[1], file=sys.stderr)


def _failure_output_dir(args):
    """OUTPUT_DIR for the failure record: from the resolved parameters, or, when they did not resolve, from
    OUTPUT_DIR and BASE_DIR in the parameter file and --set values (None when those cannot be read)."""
    P = getattr(args, 'resolved', None)
    if P is not None:
        return P.output_dir
    try:
        overrides, _ = _overrides(args)
    except Exception:                            # noqa: BLE001 - the parameter file itself is the problem
        return None
    from .engine import output_dir_of
    return output_dir_of(overrides)


if __name__ == '__main__':
    sys.exit(main())
