#!/usr/bin/env python3
"""Regenerate trends/ticket_trends.ipynb from config.DEFAULTS and config.COMMENTS (developer tool).

The notebook's parameters cell must hold exactly DEFAULTS (test_units checks it), so whenever a parameter is added
or a default changes, run:  python3 -I trends/tests/make_notebook.py
"""
import sys
from pathlib import Path

TRENDS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TRENDS))

import nbformat  # noqa: E402

from ipa_trends import config  # noqa: E402
from ipa_trends.notebook_text import GROUPS, INTRO, OUTRO, PARAMETERS_HEADER, RUN  # noqa: E402


def parameters_source():
    names = [n for _, ns in GROUPS for n in ns]
    assert sorted(names) == sorted(config.DEFAULTS), set(config.DEFAULTS) ^ set(names)
    lines = [PARAMETERS_HEADER]
    for title, ns in GROUPS:
        lines.append(f'\n# ---- {title}')
        for n in ns:
            lines.append(f'{n} = {config.DEFAULTS[n]!r}  # {config.COMMENTS[n]}')
    return '\n'.join(lines)


def build():
    nb = nbformat.v4.new_notebook()
    nb.metadata['kernelspec'] = {'display_name': 'Python 3', 'language': 'python', 'name': 'python3'}
    nb.metadata['language_info'] = {'name': 'python'}
    params = nbformat.v4.new_code_cell(parameters_source())
    params.metadata['tags'] = ['parameters']
    nb.cells = [nbformat.v4.new_markdown_cell(INTRO), params, nbformat.v4.new_code_cell(RUN),
                nbformat.v4.new_markdown_cell(OUTRO)]
    for i, c in enumerate(nb.cells):
        c['id'] = f'cell-{i}'
    return nb


if __name__ == '__main__':
    out = TRENDS / 'ticket_trends.ipynb'
    nbformat.write(build(), str(out))
    print(f'wrote {out}')
