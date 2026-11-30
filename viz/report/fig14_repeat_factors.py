#!/usr/bin/env python3
"""Report figure for the last two sentences of the Results' Repeat-contact pairings paragraph: the repeat ratio is
0.89 times the fleet's after Door tickets and 1.28 times after Network tickets, and after SAM, Touchscreen, and Packer
tickets, a repeat is the same Category 1.2 to 1.4 times as often as the machine's other tickets would give. Its file
name says 14, but the Results cite it right after figure 11 (the same paragraph's earlier sentences) and before
figures 12 and 13, and the figures follow the Results in order (run_all.py), so it belongs right after fig11_pairings
in run_all.py's ORDER.

One computation draws two versions, so they can never disagree. plot(out_dir, handoff_dir) draws both, writes the
handoff's .tex, and returns the report's caption; run_all.py calls it with no arguments. Given out_dir alone, it puts
the handoff in out_dir's ipa_handoff/ folder, so a reviewer's run into a scratch folder leaves the repository alone.
  report   fig14_repeat_factors.pdf, .svg, and .png in out_dir (report/figures/), which run_all.py's ORDER and
           report/ipa_figures.tex use: (a) the request group and (b) the same problem, across the 6.5 in width with
           equal axis widths, 2.1 in high. Its panels are the handoff's (b) and (c), with the same data, rows, order,
           marks, colors, focal rule, value labels, and direct labels, plus a note on the gray lines, which the
           handoff's caption names instead; the extra width gives their titles and axis labels a few more words, and
           the label gaps take smaller factors on the wider log axes (VERSIONS).
  handoff  fig14_repeat_factors_full.pdf, .svg, and .png in handoff_dir (report/ipa_handoff/): the three-panel figure
           the report used until it left out machine age, with (a) machine age, (b) the request group, and (c) the
           same problem, 6.5 x 2.1 in, and its original caption. It runs the same drawing code in the same order with
           the original's titles, axis labels, and gaps, so it redraws that figure (commit f79e09d, ORIGINAL), byte
           for byte with the same libraries and fonts. Beside it, fig14_repeat_factors_full.tex holds its figure block
           as run_all.py writes one, with the report figure's label so it can replace that block in a handoff build,
           and as comments the text that goes with it: the Methods sentence with "by machine age" and the three
           Results sentences, rebuilt from the outputs. Checks hold both to that commit, read with git: the figure
           block, caption included, and the sentences word for word, and the drawing through its SVG, up to what
           redrawing elsewhere changes in every figure (ids hashed from float values, and numbers by up to 0.01 pt;
           NOISE).

The Methods call this a descriptive step outside the plan; it uses the plan's pairs, null, bootstrap, and test
(docs/09 §5-6). The tickets are the 6,665 eligible index tickets of rp_pairs.csv, and a repeat is the machine's next
unplanned ticket 0 to 30 days later (1,574). A group's repeat ratio is its repeats ÷ the repeats random timing gives
it, the sum of null_p30 (each ticket's chance of a repeat if its machine's unplanned tickets fell at random over the
machine's own time in the period; docs/09 B4 and §12 item 2), divided by the fleet's 1,574 ÷ 1,027.1 = 1.53.
Intervals are the protocol's: 95% percentile intervals from 2,000 draws of a cluster bootstrap over accounts (seed
15072), the 832 accounts of the unplanned-ticket population in sorted order (htm_machine_counts.csv's with
rp_pairs.csv's), every ratio recomputed in each draw, the fleet's too. That is how followups.py computes
rp_by_model.csv's srr_lo and srr_hi, and this script first reproduces them, with srr_p, for the 12 models and the
pooled row (to the file's 10 digits). p is two-sided, 2 x the smaller share of draws on either side of 1 (+1 in each
count); q is Benjamini-Hochberg's over the family named below. A group stands out when its interval excludes 1 and
q < 0.05 (the Definitions' test): it is cobalt and labeled, the rest are gray context. Among the rows drawn, q < 0.05
alone picks the same ones, so both captions say "labeled where q < 0.05".

Machine age (the handoff's (a); the report leaves it out, with its Results sentence):
    Each of the 7 age bands (years from install to the midpoint of the machine's installed time in the period, from
    fx_machine_flags.csv by serial; named as figure 4 names them): the share of its eligible tickets that repeat
    (filled) over the share random timing gives them (open), joined. The brackets give each side of the 4-year cut:
    the share that repeat and the repeat ratio to the fleet's, 25.3% (16.9% at random) and 0.98 (0.94-1.02) under 4
    years, 21.0% (13.3%) and 1.03 (0.98-1.09) at 4 or more. The ratio is labeled "0.98× fleet", as a bare "ratio 0.98"
    over the dumbbells would read as observed ÷ random timing: that is the repeat ratio itself, 25.3% ÷ 16.9% = 1.50
    under 4 years and 1.58 at 4 or more, against the fleet's 1.53. Random timing rises with a machine's tickets in its
    time, and young machines have more: 2.1 unplanned tickets per machine with an eligible ticket vs. 1.9, and 332 of
    them were installed during the period, so have fewer months in it (no older machine has). Left out: the 431
    eligible tickets (226 machines) with no age band, 428 on serials not on IPA's list, so with no install date, and 3
    on two MV-2.0 machines on the third-party (Vogeltronix) plan, which are listed but outside the fleet. fx_match.csv
    and fx_unlisted_by_model.csv show which: by model, the band-less tickets exceed the unlisted serials' tickets only
    by the third-party plan's 3, and every other listed machine's ticket is a fleet ticket.
Request group (the report's (a), the handoff's (b)):
    The repeat ratio to the fleet's by the first (index) ticket's request group, with its 95% interval, highest first,
    on a log axis; the dashed line is the fleet's 1. The points are rp_index_type.csv's srr. Benjamini-Hochberg runs
    over the 9 groups with 100 or more eligible tickets, the protocol's B5 bar: Software (88 tickets) is under it, so
    neither tested nor drawn. Monitoring is tested but not drawn: a monitoring ticket is the help-desk check right
    after another ticket (docs/10 item 8), so its place in a run of tickets sets its ratio, whatever its kind (0.61,
    q 0.009). Door (0.89; 0.83-0.96; q 0.009) and Network (1.28; 1.09-1.48; q 0.012) stand out. Electronics' and Not
    categorized's intervals exclude 1 (1.00-1.15 and 1.03-1.91), but their q's are 0.083 and 0.081.
Same problem (the report's (b), the handoff's (c)):
    For each index Category, the share of its 30-day repeats whose follow-up has the same Category (filled) vs. the
    share its machine's mix of Categories gives (open), joined. The pairs are rp_pairs.csv's repeats with a recorded
    Category on both tickets and neither a monitoring ticket (1,336, 38% the same Category; docs/10 item 9). The
    machine's mix for a pair is (k - 1) / (n - 1): the chance that a random other ticket of the machine has the first
    ticket's Category, over the machine's n tickets with a recorded, non-monitoring Category (No Trouble Found counts
    as one, docs/09 §12 item 4), k of them of that Category (the label-permutation null of docs/09 §12 item 1, given
    the first ticket's Category; 34% over the 1,336). The machine's tickets are its chain rebuilt from rp_pairs.csv:
    its eligible tickets, linked by next_case_id, and then its first ticket after the 2 Aug cut-off. The 49 tickets
    after that one (on 38 machines) have no row, so the rebuild has 6,802 of rp_same_by_gap.csv's 6,980 same-machine
    pairs; in every gap bin its pairs, same-Category pairs, and machines are at most the file's, and the 178 missing
    pairs are no more than those 49 tickets could add (226). The lift is a Category's same-Category repeats ÷ the sum
    of their machines' mix, with the same account bootstrap (each pair counted with its first ticket's account; the
    lift recomputed in each draw); Benjamini-Hochberg runs over the 15 Categories with 100 or more eligible index
    tickets (Not categorized and Monitoring are not Categories). Drawn: the 8 with 200 or more, highest machine's mix
    first. No Trouble Found (488) is left out of the drawing, as it records that no fault was found, so "the same
    problem again" does not apply (1.36, 0.99-1.83, q 0.165); the other 6 tested Categories have 21 to 44 repeats
    each. Of those, Network Settings also meets the rule, below 1: 4 of its 30 repeats are the same Category against
    5.0 from the mix (0.80; the interval runs from 0, the draws without a same-Category repeat, to 0.96; q 0.049); the
    report names only the three above 1. SAM (1.21; 1.11-1.32; q 0.007), Touchscreen (1.18; 1.08-1.31; q 0.015), and
    Packer (1.38; 1.16-1.66; q 0.007) stand out. Main Door's lift, 1.21, equals SAM's, but its interval (0.98-1.47)
    holds 1. The axis is logarithmic, so a row's two marks are its lift apart and read the same at every share (as
    figure 10 (a) draws rates); the line through each filled dot is the lift's 95% interval times the machine's mix,
    so it clears the open circle exactly when the interval excludes 1. The handoff's caption says so ("lines: their
    ratio's interval"), and the report's has no room for it, so a note at the panel's lower right does ("Gray lines:
    interval of observed ÷ mix", which says "Gray" because the cobalt joins are lines too). Both say it because the
    observed share's own interval, from the same draws, is wider and for Touchscreen (39-57%) and Packer (34-64%)
    holds the machine's mix, while the lift compares each draw's same-Category repeats with those same repeats' mix.
    Each open circle is a ring drawn over the filled dot, on a white disc under the dot that stops the lines, so both
    marks show where they meet: the machine's mix and the observed share are 61.3% and 64.0% for Curtain, 56.4% and
    55.6% for Deposit Door, and 32.7% and 32.8% for User Door. These three rows' marks meet in both versions (MEET):
    they overlap, except Curtain's in the report's wider panel, which touch, 0.001 in apart.
Labels that cross a grid line have a white backing, so the grid stops behind them, and no backing notches a line its
label clears (the request group's value labels sit 3% beyond their intervals on the handoff's log axis, which keeps
1.28 clear of the 2 line). Both versions run the same layout checks at their final layout: no two texts overlap, every
label is clear of every mark by 0.015 in and inside its panel, every text inside the figure, and nothing is clipped.

Inputs: verification/outputs/followups/rp_pairs.csv (one row per eligible ticket, with its machine's next ticket; its
customer column is read only as the bootstrap's cluster key, and no customer is drawn or printed), rp_index_type.csv,
rp_by_model.csv, rp_same_by_gap.csv, followups_summary.json; htm_machine_counts.csv (each machine's unplanned tickets
and account: the bootstrap's accounts and the chains' check); fleet/fx_machine_flags.csv (age bands; read without its
customer column), fx_summary.json, fx_match.csv, fx_unlisted_by_model.csv. The protocol (docs/09 §6) gives the
intervals' level, draws, and seed; docs/10 item 9 the repeats compared with the machine's mix. The report's two
sentences, rebuilt from these numbers, must be all that follows figure 11's citation in the Results' Repeat-contact
pairings paragraph of report/ipa_methods_results.tex, word for word, and the Methods sentence rebuilt for the report's
two panels must end the Methods' paragraph of that name; the Results' figure citations, with run_all.py's ORDER and
the figure scripts' LABELs, give this figure's place. The handoff's sentences are rebuilt by the same code, the age
sentence before those two and the Methods sentence with the age comparison; their numbers are checked against the
outputs, and the sentences against the report's text at f79e09d, word for word. The report's caption joins its two
sentences into one, in their numbers ("the machine's mix" names the open circles), and its key gives each panel one
word, as a longer key would take a fourth line. Each caption runs 3 lines in \\small (article 11pt, letterpaper,
1-inch margins, the PDF at \\linewidth), as the others were measured.
Both versions' drawn text, both captions, and the handoff's .tex pass the scans run_all.py runs over every figure (no
pseudonym or unit label; American spelling), and run_all.py scans both versions' drawn text again.
"""
import importlib
import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import patheffects as pe  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.text import Text  # noqa: E402
from matplotlib.ticker import NullLocator  # noqa: E402
from matplotlib.transforms import Bbox  # noqa: E402

import fig04_rates as F04  # noqa: E402  (the age bands' years and names, as figure 4 prints them)
import report_style as S  # noqa: E402

NAME = 'fig14_repeat_factors'
LABEL = 'fig:repeat-factors'
SHORT = 'What goes with repeat tickets'
FULL = f'{NAME}_full'         # the handoff version's stem: its own, so S.TEXTS keys and file names never collide
HANDOFF_DIR = S.ROOT / 'report' / 'ipa_handoff'
ORIGINAL = 'f79e09d'          # the commit whose figure, caption, and text the handoff keeps, read with git
NOISE = 0.02                  # pt: redrawing elsewhere moved no report figure's SVG number more than 0.01 pt
MEET = 0.005                  # in: a ring and a dot closer than this read as touching at print size

FU = S.OUT / 'followups'
FLEET = S.OUT / 'fleet'
PROTOCOL = S.ROOT / 'docs' / '09_followups_protocol.md'
RESULTS = S.ROOT / 'docs' / '10_followups_results.md'
REPORT = S.ROOT / 'report' / 'ipa_methods_results.tex'
WINDOW = 30                   # days, as the report's Definitions state
YOUNG = 4                     # years: the report's cut
MIN_DRAWN = 200               # same problem: the Categories drawn have 200 or more eligible index tickets
NO_CAT, MON, NTF = 'Not categorised', 'Monitoring', 'No Trouble Found'
SHOWN = {NO_CAT: 'Not categorized'}          # names as the report prints them
LEFT_OUT = ['Software', MON]                 # request group: left out of the drawing, tested or not (docstring)
PAIR_COLS = ['case_id', 'next_case_id', 'machine_id', 'customer', 'model', 'index_group', 'index_category',
             'next_category', 'index_monitoring', 'next_monitoring', 'gap_days', 'repeat_30', 'null_p30']
CASING = [pe.Stroke(linewidth=2.4, foreground=S.WHITE), pe.Normal()]   # so an interval reads on a cobalt line
BACKING = dict(facecolor=S.WHITE, edgecolor='none', pad=0.8)          # the light grid stops behind a label
HEAD = -0.62                  # request group, same problem: the header row above the first row (rows are 0, 1, ...)
TOP = -1.45                   # request group, same problem: the axis top (y runs down)
Y_BRACKET = 0.322             # machine age: the brackets, clear above the 30% grid line
COMPARED = {'age': 'by machine age', 'group': 'by the first ticket\'s request group'}   # the Methods' comparisons

# The two versions, drawn from one computation: each panel's kind and look. Labels sit beside their marks by factors
# on the log axes, so a gap's width in inches follows the panel's width: the report's wider panels take smaller
# factors. The handoff's looks are the original's, so it redraws the original's files byte for byte. Widths: the
# handoff's (a) keeps its seven band labels apart, (b) keeps 1.28 clear of the 2 line, and (c) takes the rest; the
# report's two panels take equal widths. Height: at 2.1 in with a 3-line caption, either version, figure 12, and
# figure 13 fit on one page with their captions (646 of 650 pt). In the report's (b), the × labels' 1.033 puts 1.38×'s
# extent a pixel over the 35% line, so its backing stops the line between the label and Packer's ring, 0.02 in past
# its ink; clearing the line would take 1.042 or more, which nearly doubles all three labels' gaps to their rings
# (0.020 in to 0.036 in)
VERSIONS = {
    'report': dict(stem=NAME, height=2.1, widths=[1.0, 1.0], meet=['Curtain', 'Deposit Door', 'User Door'], panels=[
        ('group', dict(title='By the first ticket’s request group', xlabel='Repeat ratio to the fleet (log scale)',
                       gap=1.015)),
        ('same', dict(title='Same problem again', xlabel='Same-Category share of repeats (log scale)', gap=1.033,
                      mix_shift=1.005, observed_gap=1.024, note=True))]),
    'handoff': dict(stem=FULL, height=2.1, widths=[1.85, 1.0, 1.04], meet=['Curtain', 'Deposit Door', 'User Door'],
                    panels=[
        ('age', dict(title='By machine age')),
        ('group', dict(title='By the first ticket’s group', xlabel='Ratio to the fleet (log scale)', gap=1.03)),
        ('same', dict(title='Same problem', xlabel='Same-Category repeats (log scale)', gap=1.07, mix_shift=1.01,
                      observed_gap=1.05, note=False))]),
}


# ----------------------------------------------------------------------------------------------------------------
# The protocol's bootstrap and tests (docs/09 §5-6, as followups.py runs them)
# ----------------------------------------------------------------------------------------------------------------
class Boot:
    """The cluster bootstrap over accounts as followups.py draws it for Part B: multinomial draws of the accounts in
    sorted order (fleet_exposure.boot_weights)."""

    def __init__(self, accounts, n_boot, seed):
        self.k = len(accounts)
        self.W = np.random.default_rng(seed).multinomial(self.k, np.full(self.k, 1 / self.k),
                                                         size=n_boot).astype(float)
        self.at = {a: i for i, a in enumerate(accounts)}

    def draws(self, accounts, values):
        """Each draw's total of values, each row counted as often as the draw takes its account."""
        idx = pd.Series(accounts).map(self.at).to_numpy()
        return self.W @ np.bincount(idx, weights=np.asarray(values, float), minlength=self.k)


def interval(reps, level):
    """Percentile interval over the draws (association.ci, as followups.py uses it): undefined (NaN) draws are left
    out and counted."""
    reps = np.asarray(reps, float)
    tail = (100 - level) / 2
    lo, hi = np.nanpercentile(reps, [tail, 100 - tail], method='inverted_cdf')
    return float(lo), float(hi), int(np.isnan(reps).sum())


def ratio_p(reps):
    """Two-sided bootstrap p for a ratio against 1 (followups.ratio_p): 2 x min(share <= 1, share >= 1), with +1 in
    each count."""
    reps = np.asarray(reps, float)
    reps = reps[~np.isnan(reps)]
    n = len(reps)
    return float(min(1.0, 2 * min((np.sum(reps <= 1) + 1) / (n + 1), (np.sum(reps >= 1) + 1) / (n + 1))))


def bh(p):
    """Benjamini-Hochberg q-values (high_ticket_machines.bh, as followups.py uses it)."""
    p = np.asarray(p, float)
    order = np.argsort(p, kind='mergesort')
    q = np.minimum.accumulate((p[order] * len(p) / np.arange(1, len(p) + 1))[::-1])[::-1]
    out = np.empty(len(p))
    out[order] = np.minimum(q, 1.0)
    return out


def repeat_ratio(boot, pairs, rows, fleet, fleet_draws):
    """The repeat ratio of the eligible tickets in rows relative to the fleet's, (repeats / random-timing repeats) /
    the fleet's, with its value in each draw."""
    g = pairs[rows]
    point = g.repeat_30.sum() / g.null_p30.sum() / fleet
    with np.errstate(divide='ignore', invalid='ignore'):
        draws = boot.draws(g.customer, g.repeat_30) / boot.draws(g.customer, g.null_p30) / fleet_draws
    return point, draws


# ----------------------------------------------------------------------------------------------------------------
# Each machine's tickets, rebuilt from rp_pairs.csv
# ----------------------------------------------------------------------------------------------------------------
def chains(pairs):
    """Each machine's unplanned tickets in order, as far as rp_pairs.csv holds them: its eligible tickets, linked by
    next_case_id from the one that is no ticket's next, then its first ticket after the cut-off (a next ticket that is
    not itself eligible). t is days from the machine's first eligible ticket."""
    nxt = dict(zip(pairs.case_id, pairs.next_case_id))
    gap = dict(zip(pairs.case_id, pairs.gap_days))
    own = pairs.set_index('case_id')[['index_category', 'index_monitoring']]
    after = pairs[pairs.next_case_id != ''].set_index('next_case_id')[['next_category', 'next_monitoring']]
    is_next = set(after.index)
    rows, bad = [], 0
    for machine, ids in pairs.groupby('machine_id', sort=True).case_id:
        ids = set(ids)
        starts = [c for c in ids if c not in is_next]
        bad += len(starts) != 1
        c, t, seen = starts[0], 0.0, 0
        while c in ids:
            rows.append((machine, c, t, True, own.at[c, 'index_category'], bool(own.at[c, 'index_monitoring'])))
            seen += 1
            if nxt[c] == '':
                break
            t += gap[c]
            c = nxt[c]
        else:                               # the chain left the eligible tickets: the first ticket after the cut-off
            rows.append((machine, c, t, False, after.at[c, 'next_category'], bool(after.at[c, 'next_monitoring'])))
        bad += seen != len(ids)
    S.check('fig14 same: every machine\'s eligible tickets form one chain in rp_pairs.csv', 0, bad)
    return pd.DataFrame(rows, columns=['machine_id', 'case_id', 't', 'eligible', 'category', 'monitoring'])


def all_pairs(tickets):
    """Every pair of a machine's tickets: days apart, and whether the two share a Category."""
    out = []
    for machine, g in tickets.groupby('machine_id', sort=True):
        if len(g) < 2:
            continue
        t, c = g.t.to_numpy(), g.category.to_numpy()
        i, j = np.triu_indices(len(g), 1)
        out.append(pd.DataFrame({'machine_id': machine, 'gap': t[j] - t[i], 'same': c[i] == c[j]}))
    return pd.concat(out, ignore_index=True)


def gap_bin(days, edges, labels):
    """followups.gap_bin: the first bin runs from 0 to its upper edge, each other bin from over its lower edge."""
    out = np.full(len(days), '', dtype=object)
    for lo, hi, lab in zip(edges, edges[1:], labels):
        out[((days > lo) if lo > 0 else (days >= 0)) & (days <= hi)] = lab
    return out


# ----------------------------------------------------------------------------------------------------------------
# The computation both versions draw, with its checks
# ----------------------------------------------------------------------------------------------------------------
def outputs():
    """Every number either version draws or its text states, recomputed from the outputs and checked."""
    summary = json.loads((FU / 'followups_summary.json').read_text())
    defs = summary['definitions']
    min_eligible, alpha = defs['min_eligible'], defs['alpha']
    conv = re.search(r'\*\*Intervals:\*\* (\d+)% percentile intervals from ([\d,]+) bootstrap draws over accounts '
                     r'\(`fleet_exposure\.boot_weights`,\s+seed (\d+)\)', PROTOCOL.read_text())
    level, n_boot, seed = int(conv.group(1)), int(conv.group(2).replace(',', '')), int(conv.group(3))
    S.check('fig14 intervals: 95% (docs/09 §6)', 95, level)
    S.check('fig14 bootstrap draws: the protocol\'s = the summary\'s', summary['n_boot'], n_boot)
    S.check('fig14 bootstrap seed: the protocol\'s = the summary\'s', summary['seeds']['bootstrap'], seed)
    S.check('fig14 the test\'s cut-off: q < 0.05 (Definitions)', 0.05, alpha)
    S.check('fig14 the bar for a test: 100 eligible tickets (docs/09 B5)', 100, min_eligible)

    pairs = pd.read_csv(FU / 'rp_pairs.csv', usecols=PAIR_COLS, dtype=str, keep_default_na=False)
    for col in ('index_monitoring', 'next_monitoring', 'repeat_30'):
        S.check(f'fig14 rp_pairs.csv {col} is True or False', 1, int(pairs[col].isin(['True', 'False']).all()))
        pairs[col] = pairs[col].eq('True')
    for col in ('gap_days', 'null_p30'):
        pairs[col] = pd.to_numeric(pairs[col].replace('', np.nan))
    facts = summary['facts']['part_b']
    n_eligible, n_repeats, n_random = len(pairs), int(pairs.repeat_30.sum()), float(pairs.null_p30.sum())
    fleet = n_repeats / n_random
    S.check('fig14 eligible tickets = followups_summary.json', facts['eligible'], n_eligible)
    S.check('fig14 repeats = followups_summary.json', facts['repeats_30'], n_repeats)
    S.check('fig14 random-timing repeats = the fleet\'s random-timing share x eligible tickets',
            facts['fleet_null_pct_30'] / 100 * n_eligible, n_random, 1e-3)
    S.check('fig14 the fleet\'s ratio = followups_summary.json', facts['fleet_observed_over_expected_30'], fleet, 1e-6)
    S.report_check('fig14 docstring: the fleet\'s 1,574 / 1,027.1 = 1.53', ('1,574', '1,027.1', '1.53'),
                   (S.num(n_repeats), S.num(n_random, 1), S.num(fleet, 2)))
    S.check(f'fig14 a repeat: the next ticket 0 to {WINDOW} days later', 0,
            int((pairs.gap_days.between(0, WINDOW) != pairs.repeat_30).sum()))

    # The bootstrap: the accounts of the unplanned-ticket population (htm_machine_counts.csv's, each machine's, with
    # each eligible ticket's own) in sorted order, as followups.py takes them. It must reproduce rp_by_model.csv
    counts = pd.read_csv(S.OUT / 'htm_machine_counts.csv', usecols=['machine_id', 'unplanned_tickets', 'customer'],
                         dtype=str, keep_default_na=False)
    accounts = sorted(set(counts.customer[counts.customer != '']) | set(pairs.customer))
    S.check('fig14 bootstrap: 832 accounts (docstring)', 832, len(accounts))
    boot = Boot(accounts, n_boot, seed)
    with np.errstate(divide='ignore', invalid='ignore'):
        fleet_draws = boot.draws(pairs.customer, pairs.repeat_30) / boot.draws(pairs.customer, pairs.null_p30)
    by_model = pd.read_csv(FU / 'rp_by_model.csv')
    n_model = pairs.groupby('model').size()
    unit = pairs.model.where(pairs.model.map(n_model) >= min_eligible, 'Other models')
    diffs = []
    for _, r in by_model.iterrows():
        point, draws = repeat_ratio(boot, pairs, unit.eq(r.model).to_numpy(), fleet, fleet_draws)
        lo, hi, undefined = interval(draws, level)
        diffs.append((abs(point - r.srr), abs(lo - r.srr_lo), abs(hi - r.srr_hi), abs(ratio_p(draws) - r.srr_p),
                      abs(undefined - r.srr_undefined_draws)))
    diffs = np.array(diffs)
    S.check('fig14 bootstrap: rp_by_model.csv\'s 12 models and pooled row, the same units', 1,
            int(len(by_model) == 13 and set(by_model.model) == set(unit)))
    S.check('fig14 bootstrap: every model\'s ratio = rp_by_model.csv\'s srr', 0, diffs[:, 0].max(), 1e-9)
    S.check('fig14 bootstrap: every model\'s interval = rp_by_model.csv\'s srr_lo (to its 10 digits)', 0,
            diffs[:, 1].max(), 1e-9)
    S.check('fig14 bootstrap: every model\'s interval = rp_by_model.csv\'s srr_hi (to its 10 digits)', 0,
            diffs[:, 2].max(), 1e-9)
    S.check('fig14 bootstrap: every model\'s p = rp_by_model.csv\'s srr_p', 0, diffs[:, 3].max(), 1e-9)
    S.check('fig14 bootstrap: every model\'s undefined draws = rp_by_model.csv\'s', 0, diffs[:, 4].max())
    point, _ = repeat_ratio(boot, pairs, np.ones(n_eligible, bool), fleet, fleet_draws)
    S.check('fig14 group: the fleet\'s own ratio is 1 (the dashed line)', 1, point, 1e-12)

    # ------------------------------------------------------------------------------------------------------------
    # Machine age (the handoff's (a)): the share that repeat, observed and at random, by age band
    # ------------------------------------------------------------------------------------------------------------
    fx = json.loads((FLEET / 'fx_summary.json').read_text())
    bands, young_bands = fx['definitions']['age_bands'], defs['young_bands']
    machines = pd.read_csv(FLEET / 'fx_machine_flags.csv', usecols=['serial_id', 'age_band', 'months', 'tickets'])
    S.check('fig14 age: one row per fleet machine with a ticket', 1, int(machines.serial_id.is_unique))
    S.check('fig14 age: the under-4 bands are the bands under 4 years', 1,
            int(young_bands == [b for b in bands if F04.band_years(b)[1] <= YOUNG]))
    band = pairs.machine_id.map(dict(zip(machines.serial_id, machines.age_band)))
    by_band = pd.DataFrame({b: {'eligible': int(band.eq(b).sum()), 'repeats': int(pairs.repeat_30[band.eq(b)].sum()),
                                'random': float(pairs.null_p30[band.eq(b)].sum())} for b in bands}).T
    by_band['observed_share'] = by_band.repeats / by_band.eligible
    by_band['random_share'] = by_band.random / by_band.eligible
    no_band = band.isna()
    S.check('fig14 age: every eligible ticket has one band or none', n_eligible,
            int(by_band.eligible.sum()) + int(no_band.sum()))
    # The band-less tickets: serials not on IPA's list, and the third-party (Vogeltronix) plan's machines, which are
    # listed but outside the fleet. By model, they exceed the unlisted serials' tickets only by the third-party
    # plan's, and every other listed machine's ticket is a fleet ticket (fx_match.csv)
    match = pd.read_csv(FLEET / 'fx_match.csv').set_index('measure').value
    unlisted = pd.read_csv(FLEET / 'fx_unlisted_by_model.csv').set_index('model')
    third_party = int(match['unplanned tickets on third-party machines (excluded)'])
    nb = pairs[no_band].groupby('model').agg(tickets=('case_id', 'size'), machines=('machine_id', 'nunique'))
    extra_tickets = (nb.tickets - unlisted.unlisted_tickets.reindex(nb.index, fill_value=0)).clip(lower=0)
    extra_machines = (nb.machines - unlisted.unlisted_serials.reindex(nb.index, fill_value=0)).clip(lower=0)
    S.check('fig14 age: band-less tickets beyond the unlisted serials\' = the third-party plan\'s tickets', third_party,
            int(extra_tickets.sum()))
    S.check('fig14 age: listed machines\' tickets less the third-party plan\'s = the fleet\'s', fx['fleet']['tickets'],
            int(match['unplanned tickets on listed machines']) - third_party)
    S.check('fig14 age: docstring: 431 band-less eligible tickets on 226 machines', (431, 226),
            (int(no_band.sum()), int(pairs.machine_id[no_band].nunique())))
    S.check('fig14 age: docstring: 428 on unlisted serials; 3 on two MV-2.0 machines of the third-party plan',
            (428, 3, 2, ['MV-2.0']), (int(no_band.sum()) - third_party, third_party, int(extra_machines.sum()),
                                      list(extra_tickets.index[extra_tickets > 0])))

    sides = {}
    full = machines.months.max()
    for side, rows in (('under 4', band.isin(young_bands).to_numpy()),
                       ('4+', (band.notna() & ~band.isin(young_bands)).to_numpy())):
        point, draws = repeat_ratio(boot, pairs, rows, fleet, fleet_draws)
        lo, hi, undefined = interval(draws, level)
        g = pairs[rows]
        on = machines.set_index('serial_id').loc[g.machine_id.unique()]
        sides[side] = dict(share=g.repeat_30.mean(), random=g.null_p30.sum() / len(g), ratio=point, lo=lo, hi=hi,
                           undefined=undefined, per_machine=float(on.tickets.mean()),
                           short=int((on.months < full - 1e-9).sum()))
    u4, o4 = sides['under 4'], sides['4+']
    S.check('fig14 age: the under-4 share = its bands\' together', by_band.repeats[young_bands].sum()
            / by_band.eligible[young_bands].sum(), u4['share'], 1e-12)
    S.report_check('fig14 age: docstring: random-timing shares, under 4 and 4+', ('16.9%', '13.3%'),
                   (S.pct(u4['random'], 1), S.pct(o4['random'], 1)))
    S.check('fig14 age: each side\'s ratio to the fleet\'s = (its share ÷ its random-timing share) ÷ the fleet\'s', 0,
            max(abs(v['share'] / v['random'] / fleet - v['ratio']) for v in sides.values()), 1e-12)
    S.report_check('fig14 age: docstring: the repeat ratios themselves, observed ÷ random timing (so the labels say '
                   '"× fleet")', ('1.50', '1.58'),
                   (S.num(u4['share'] / u4['random'], 2), S.num(o4['share'] / o4['random'], 2)))
    S.report_check('fig14 age: docstring: the two ratios\' intervals', ('0.94', '1.02', '0.98', '1.09'),
                   tuple(S.num(v, 2) for v in (u4['lo'], u4['hi'], o4['lo'], o4['hi'])))
    S.check('fig14 age: both intervals hold 1 (in line with the fleet), no undefined draws', 1,
            int(u4['lo'] < 1 < u4['hi'] and o4['lo'] < 1 < o4['hi'] and u4['undefined'] + o4['undefined'] == 0))
    S.report_check('fig14 age: docstring: unplanned tickets per machine with an eligible ticket', ('2.1', '1.9'),
                   (S.num(u4['per_machine'], 1), S.num(o4['per_machine'], 1)))
    S.report_check('fig14 age: docstring: machines installed during the period (fewer months)', ('332', '0'),
                   (S.num(u4['short']), S.num(o4['short'])))
    S.check('fig14 age: young machines\' tickets get the higher random-timing share', 1,
            int(u4['random'] > o4['random']))

    # ------------------------------------------------------------------------------------------------------------
    # Request group (the report's (a), the handoff's (b)): repeat ratio to the fleet's, interval, p, and BH q
    # ------------------------------------------------------------------------------------------------------------
    index_type = pd.read_csv(FU / 'rp_index_type.csv').set_index('index_group')
    S.check('fig14 group: rp_index_type.csv has the ten groups, in the protocol\'s order', 1,
            int(list(index_type.index) == defs['groups']))
    rows_b = []
    for g in defs['groups']:
        rows = pairs.index_group.eq(g).to_numpy()
        point, draws = repeat_ratio(boot, pairs, rows, fleet, fleet_draws)
        lo, hi, undefined = interval(draws, level)
        rows_b.append(dict(group=g, eligible=int(rows.sum()), repeats=int(pairs.repeat_30[rows].sum()), ratio=point,
                           lo=lo, hi=hi, undefined=undefined, p=ratio_p(draws)))
    groups = pd.DataFrame(rows_b).set_index('group')
    S.check('fig14 group: eligible tickets by group = rp_index_type.csv', 0,
            int((groups.eligible - index_type.eligible).abs().max()))
    S.check('fig14 group: repeats by group = rp_index_type.csv', 0,
            int((groups.repeats - index_type.repeats_30).abs().max()))
    S.check('fig14 group: the points = rp_index_type.csv\'s srr', 0, float((groups.ratio - index_type.srr).abs().max()),
            1e-9)
    groups['family'] = groups.eligible >= min_eligible
    groups['q'] = np.nan
    groups.loc[groups.family, 'q'] = bh(groups.p[groups.family])
    groups['stands_out'] = groups.family & ((groups.lo > 1) | (groups.hi < 1)) & (groups.q < alpha)
    S.check('fig14 group: the test family: the 9 groups with 100 or more eligible tickets (Monitoring in, Software '
            'out)', 1, int(groups.family.sum() == 9 and not groups.family['Software'] and groups.family[MON]))
    S.check('fig14 group: every interval holds its ratio, no undefined draws', 1,
            int(((groups.lo <= groups.ratio) & (groups.ratio <= groups.hi)).all() and groups.undefined.sum() == 0))
    shown_b = groups.drop(index=LEFT_OUT).sort_values('ratio', ascending=False)
    focal_b = list(shown_b.index[shown_b.stands_out].sort_values())
    S.check('fig14 group: the groups that stand out: Door and Network', "['Door', 'Network']", str(focal_b))
    S.check('fig14 group: among the groups drawn, q < 0.05 picks the same ones (the captions\' rule)', 1,
            int((shown_b.q < alpha).eq(shown_b.stands_out).all()))
    S.report_check('fig14 group: docstring: Software\'s eligible tickets', '88', S.num(groups.eligible['Software']))
    for g, text in (('Door', '0.89; 0.83–0.96; q 0.009'), ('Network', '1.28; 1.09–1.48; q 0.012'),
                    (MON, '0.61; q 0.009'), ('Electronics', '1.00–1.15; q 0.083'), (NO_CAT, '1.03–1.91; q 0.081')):
        r = groups.loc[g]
        full_text = f'{S.num(r.ratio, 2)}; {S.span(r.lo, r.hi, 2)}; q {S.num(r.q, 3)}'
        S.report_check(f'fig14 group: docstring: {g}', text, full_text if text.count(';') == 2 else
                       (f'{S.num(r.ratio, 2)}; q {S.num(r.q, 3)}' if g == MON else full_text.split('; ', 1)[1]))

    # ------------------------------------------------------------------------------------------------------------
    # Same problem (the report's (b), the handoff's (c)): the same-Category share of 30-day repeats vs. the machine's
    # mix, by index Category
    # ------------------------------------------------------------------------------------------------------------
    chain = chains(pairs)
    n_tickets = counts.set_index('machine_id').unplanned_tickets.astype(int)
    known = chain.groupby('machine_id').size()
    missing = n_tickets.reindex(known.index) - known
    S.check('fig14 same: the chains hold every eligible ticket once', n_eligible, int(chain.eligible.sum()))
    S.check('fig14 same: no chain holds more tickets than its machine has (htm_machine_counts.csv)', 0,
            int((missing < 0).sum()))
    recorded = chain[~chain.category.isin([NO_CAT, MON]) & ~chain.monitoring]
    by_gap = pd.read_csv(FU / 'rp_same_by_gap.csv')
    S.check('fig14 same: gap bins in the protocol\'s order', 1, int(by_gap.gap_bin.tolist() == defs['gap_bins']))
    edges = [0, 1, 7, 30, 90, 180, np.inf]
    bounds = [([0] if 'or less' in b else []) + [int(v) for v in re.findall(r'\d+', b)] for b in by_gap.gap_bin]
    S.check('fig14 same: the bins\' edges', 1,
            int(bounds == [[lo, hi] for lo, hi in zip(edges[:-2], edges[1:-1])] + [[edges[-2]]]))
    ap = all_pairs(recorded)
    ap['bin'] = gap_bin(ap.gap.to_numpy(), edges, by_gap.gap_bin.tolist())
    rebuilt = ap.groupby('bin').agg(pairs=('same', 'size'), same=('same', 'sum'),
                                    machines=('machine_id', 'nunique')).reindex(by_gap.gap_bin)
    committed = by_gap.set_index('gap_bin')
    S.check('fig14 same: rebuilt pairs: in every gap bin, pairs, same-Category pairs, and machines at most the file\'s',
            1,
            int((rebuilt.pairs <= committed.pairs).all() and (rebuilt.same <= committed.same_category_pairs).all()
                and (rebuilt.machines <= committed.machines).all()))
    recorded_on = recorded.groupby('machine_id').size().reindex(missing.index, fill_value=0)
    could_add = int((missing * recorded_on + missing * (missing - 1) // 2).sum())
    shortfall = int(committed.pairs.sum() - rebuilt.pairs.sum())
    S.check('fig14 same: rebuilt pairs: the shortfall is no more than the missing tickets could add', 1,
            int(0 <= shortfall <= could_add))
    S.report_check('fig14 same: docstring: missing tickets, their machines, rebuilt and committed pairs, shortfall, '
                   'bound',
                   ('49', '38', '6,802', '6,980', '178', '226'),
                   tuple(S.num(v) for v in (missing.sum(), (missing > 0).sum(), rebuilt.pairs.sum(),
                                            committed.pairs.sum(), shortfall, could_add)))

    near = pairs[pairs.repeat_30 & ~pairs.index_category.isin([NO_CAT, MON]) & ~pairs.next_category.isin([NO_CAT, MON])
                 & ~pairs.index_monitoring & ~pairs.next_monitoring].copy()
    near['same'] = near.index_category == near.next_category
    ids = set(recorded.case_id)
    S.check('fig14 same: both tickets of every repeat compared are among their machine\'s rebuilt tickets', 1,
            int(near.case_id.isin(ids).all() and near.next_case_id.isin(ids).all()))
    k_cat = recorded.groupby(['machine_id', 'category']).size()
    n_rec = recorded.groupby('machine_id').size()
    k = np.array([k_cat[(m, c)] for m, c in zip(near.machine_id, near.index_category)], float)
    n = near.machine_id.map(n_rec).to_numpy(float)
    near['mix'] = (k - 1) / (n - 1)          # the chance a random other ticket of the machine has the index's Category
    docs10 = re.search(r'Over all ([\d,]+) such repeats it is (\d+)%', RESULTS.read_text())
    S.report_check('fig14 same: the repeats compared = docs/10 item 9', docs10.group(1), S.num(len(near)))
    S.report_check('fig14 same: their same-Category share = docs/10 item 9', f'{docs10.group(2)}%',
                   S.pct(near.same.mean()))
    S.report_check('fig14 same: docstring: the machine\'s mix over the 1,336', '34%', S.pct(near.mix.mean()))

    eligible_cat = pairs.index_category.value_counts()
    family_c = [c for c in eligible_cat.index if eligible_cat[c] >= min_eligible and c not in (NO_CAT, MON)]
    rows_c = []
    for c in family_c:
        g = near[near.index_category == c]
        with np.errstate(divide='ignore', invalid='ignore'):
            same_draws = boot.draws(g.customer, g.same)
            lift_draws = same_draws / boot.draws(g.customer, g.mix)
            share_draws = same_draws / boot.draws(g.customer, np.ones(len(g)))   # the observed share on its own
        lo, hi, undefined = interval(lift_draws, level)
        share_lo, share_hi, _ = interval(share_draws, level)
        rows_c.append(dict(category=c, eligible=int(eligible_cat[c]), pairs=len(g), same=int(g.same.sum()),
                           expected=g.mix.sum(), observed=g.same.mean(), mix=g.mix.mean(),
                           lift=g.same.sum() / g.mix.sum(), lo=lo, hi=hi, undefined=undefined, p=ratio_p(lift_draws),
                           share_lo=share_lo, share_hi=share_hi))
    cats = pd.DataFrame(rows_c).set_index('category')
    cats['q'] = bh(cats.p)
    cats['stands_out'] = ((cats.lo > 1) | (cats.hi < 1)) & (cats.q < alpha)
    S.check('fig14 same: the test family: 15 Categories with 100 or more eligible index tickets', 15, len(cats))
    S.check('fig14 same: every interval holds its lift', 1,
            int(((cats.lo <= cats.lift) & (cats.lift <= cats.hi)).all()))
    S.check('fig14 same: observed / machine\'s mix = the lift, so the marks are the lift apart on the log axis', 0,
            float((cats.observed / cats.mix - cats.lift).abs().max()), 1e-12)
    drawn = [c for c in family_c if eligible_cat[c] >= MIN_DRAWN and c != NTF]
    S.check('fig14 same: the Categories drawn: 200 or more eligible index tickets, No Trouble Found aside', 1,
            int(sorted(drawn) == sorted(['Deposit Door', 'Computer Board', 'SAM', 'Main Door', 'Touchscreen', 'Curtain',
                                         'User Door', 'Packer'])))
    S.check('fig14 same: no undefined draws for the Categories drawn', 0, int(cats.undefined[drawn].sum()))
    shown_c = cats.loc[drawn].sort_values('mix', ascending=False)
    focal_c = list(shown_c.index[shown_c.stands_out])
    S.check('fig14 same: the Categories that stand out: SAM, Touchscreen, and Packer',
            "['Packer', 'SAM', 'Touchscreen']", str(sorted(focal_c)))
    S.check('fig14 same: among the Categories drawn, q < 0.05 picks the same ones (the captions\' rule)', 1,
            int((shown_c.q < alpha).eq(shown_c.stands_out).all()))
    others = sorted(set(cats.index[cats.stands_out]) - set(focal_c))
    S.check('fig14 same: docstring: of the tested Categories not drawn, only Network Settings meets the rule', 1,
            int(others == ['Network Settings'] and cats.hi['Network Settings'] < 1))
    rest = cats.drop(index=drawn + [NTF])
    S.report_check('fig14 same: docstring: No Trouble Found; the other 6 tested Categories\' repeats',
                   ('488', '1.36, 0.99–1.83, q 0.165', '6', '21 to 44'),
                   (S.num(eligible_cat[NTF]), f'{S.num(cats.lift[NTF], 2)}, {S.span(cats.lo[NTF], cats.hi[NTF], 2)}, '
                    f'q {S.num(cats.q[NTF], 3)}', S.num(len(rest)), f'{rest.pairs.min()} to {rest.pairs.max()}'))
    r = cats.loc['Network Settings']
    S.report_check('fig14 same: docstring: Network Settings', ('4', '30', '5.0', '0.80', '0', '0.96', '0.049'),
                   (S.num(r.same), S.num(r.pairs), S.num(r.expected, 1), S.num(r.lift, 2), S.num(r.lo, 0),
                    S.num(r.hi, 2), S.num(r.q, 3)))
    for c, text in (('SAM', '1.21; 1.11–1.32; q 0.007'), ('Touchscreen', '1.18; 1.08–1.31; q 0.015'),
                    ('Packer', '1.38; 1.16–1.66; q 0.007'), ('Main Door', '1.21; 0.98–1.47; q 0.184')):
        r = cats.loc[c]
        S.report_check(f'fig14 same: docstring: {c}', text,
                       f'{S.num(r.lift, 2)}; {S.span(r.lo, r.hi, 2)}; q {S.num(r.q, 3)}')
    # the worked analysis' numbers: observed, machine's mix, lift (Deposit Door's lift is 0.985, so 0.98)
    for c, obs, mix, lift in (('SAM', '61.3%', '50.7%', '1.21'), ('Touchscreen', '49.0%', '41.4%', '1.18'),
                              ('Packer', '50.0%', '36.2%', '1.38'), ('Deposit Door', '55.6%', '56.4%', '0.98')):
        r = cats.loc[c]
        S.report_check(f'fig14 same: {c}: observed, machine\'s mix, lift', (obs, mix, lift),
                       (S.pct(r.observed, 1), S.pct(r.mix, 1), S.num(r.lift, 2)))
    # The line through each filled dot is the lift's interval times the machine's mix. The observed share's own
    # interval is wider and for two of the three that stand out holds the mix, so the handoff's caption and the
    # report's note name the lines
    S.check('fig14 same: for every Category drawn, the observed share\'s own interval holds the line drawn', 1,
            int(all(cats.share_lo[c] <= cats.mix[c] * cats.lo[c] and cats.mix[c] * cats.hi[c] <= cats.share_hi[c]
                    for c in drawn)))
    holds_mix = sorted(c for c in focal_c if cats.share_lo[c] <= cats.mix[c] <= cats.share_hi[c])
    S.check('fig14 same: of those that stand out, the observed share\'s own interval holds the mix for Touchscreen and '
            'Packer (so the handoff\'s caption and the report\'s note say the lines are the ratio\'s interval)',
            "['Packer', 'Touchscreen']", str(holds_mix))
    S.report_check('fig14 same: docstring: the observed share\'s own intervals, Touchscreen and Packer',
                   ('39–57%', '34–64%'), tuple(f'{S.span(100 * cats.share_lo[c], 100 * cats.share_hi[c])}%'
                                               for c in ('Touchscreen', 'Packer')))
    S.report_check('fig14 same: docstring: machine\'s mix and observed share on the rows where the two marks meet',
                   ('61.3%', '64.0%', '56.4%', '55.6%', '32.7%', '32.8%'),
                   tuple(S.pct(cats[col][c], 1) for c in ('Curtain', 'Deposit Door', 'User Door')
                         for col in ('mix', 'observed')))

    below, above = sorted(focal_b, key=lambda g: groups.ratio[g])
    named = sorted(focal_c, key=lambda c: -eligible_cat[c])           # as the report lists them: most tickets first
    lifts = [round(cats.lift[c], 1) for c in named]
    S.check('fig14 same: the lifts named all above 1 (intervals)', 1, int((cats.lo[named] > 1).all()))
    return SimpleNamespace(level=level, alpha=alpha, min_eligible=min_eligible, bands=bands, young_bands=young_bands,
                           by_band=by_band, sides=sides, groups=groups, shown_b=shown_b, focal_b=focal_b, below=below,
                           above=above, cats=cats, shown_c=shown_c, focal_c=focal_c, named=named,
                           named_text=', '.join(named[:-1]) + ', and ' + named[-1],
                           lifts=f'{min(lifts):.1f} to {max(lifts):.1f}')


# ----------------------------------------------------------------------------------------------------------------
# The text: the Results' and Methods' sentences, rebuilt from the outputs, and the two captions
# ----------------------------------------------------------------------------------------------------------------
def tex_pct(share):
    """A share as the report's LaTeX prints it, to one decimal: 0.2534 -> '25.3\\%'."""
    return S.pct(share, 1).replace('%', chr(92) + '%')


def pairings(tex):
    """The Methods' and the Results' Repeat-contact pairings paragraphs of a report text, each on one line, and its
    Results section."""
    methods, results = tex.split('\\section{Results}')
    method = next(' '.join(p.split()) for p in methods.split('\\smallskip') if 'Repeat-contact pairings.' in p)
    result = next(' '.join(p.split()) for p in results.split('\\smallskip') if 'Repeat-contact pairings:' in p)
    return method, result, results


def cites_this(paragraph):
    """The Results paragraph's sentences after figure 11's citation (with its notebook's): those that cite this
    figure, which end the paragraph."""
    return re.split(r'\(Figure~\\ref\{[^}]+\}\)(?:~\\cite\{[^}]+\})?\. ', paragraph)[-1]


def methods_sentence(panels):
    """The Methods' sentence on this step, for a version's panels: the repeat ratios it compares, then the same
    problem."""
    by = [COMPARED[kind] for kind in panels if kind in COMPARED]
    return (f'As a descriptive step outside the plan, we compared repeat ratios {" and ".join(by)}'
            f'{"," if len(by) > 1 else ""} and compared the same-Category share of {WINDOW}-day repeats with each '
            f'machine\'s own mix of Categories [cluster bootstrap; Benjamini--Hochberg].')


def text(d):
    """Both versions' text from the outputs: the report's two Results sentences and Methods sentence (checked against
    report/ipa_methods_results.tex), the handoff's (the age sentence before the same two, and the Methods sentence
    with the age comparison), and both captions."""
    u4, o4 = d.sides['under 4'], d.sides['4+']
    S.report_check('fig14 text: the cut (years)', '4', S.num(YOUNG))
    S.report_check('fig14 text: under 4 years: share of eligible tickets that repeat', '25.3%', S.pct(u4['share'], 1))
    S.report_check('fig14 text: 4 years or more: share that repeat', '21.0%', S.pct(o4['share'], 1))
    S.report_check('fig14 text: under 4 years: repeat ratio to the fleet\'s', '0.98', S.num(u4['ratio'], 2))
    S.report_check('fig14 text: 4 years or more: repeat ratio to the fleet\'s', '1.03', S.num(o4['ratio'], 2))
    S.report_check('fig14 text: the group below the fleet', 'Door', d.below)
    S.report_check('fig14 text: repeat ratio after Door tickets', '0.89', S.num(d.groups.ratio['Door'], 2))
    S.report_check('fig14 text: the group above the fleet', 'Network', d.above)
    S.report_check('fig14 text: repeat ratio after Network tickets', '1.28', S.num(d.groups.ratio['Network'], 2))
    S.report_check('fig14 text: the Categories named: those that stand out', 'SAM, Touchscreen, and Packer',
                   d.named_text)
    S.report_check('fig14 text: their lifts, rounded', '1.2 to 1.4', d.lifts)

    young = (f'Machines under {YOUNG} years repeat on {tex_pct(u4["share"])} of tickets vs. {tex_pct(o4["share"])} at '
             f'{YOUNG} years or more, which their higher ticket counts explain')
    ratios = (f'The repeat ratio is {S.num(d.groups.ratio[d.below], 2)} times the fleet\'s after {d.below} tickets and '
              f'{S.num(d.groups.ratio[d.above], 2)} times after {d.above} tickets')
    after = f'{d.named_text} tickets, a repeat is the same Category {d.lifts} times as often as the machine\'s'
    kept = f'{ratios}. After {after} other tickets would give (Figure~\\ref{{{LABEL}}}).'
    t = SimpleNamespace(
        results=kept, methods=methods_sentence([kind for kind, _ in VERSIONS['report']['panels']]),
        results_full=f'{young}: their repeat ratios are {S.num(u4["ratio"], 2)} and {S.num(o4["ratio"], 2)} times the '
                     f'fleet\'s. {kept}',
        methods_full=methods_sentence([kind for kind, _ in VERSIONS['handoff']['panels']]),
        caption=f'{ratios}; after {after} mix gives. (a)~Group; (b)~Category; labeled where q~$<$~{S.num(d.alpha, 2)}; '
                f'{d.level}\\% intervals.',
        caption_full=f'{young}. (a)~By age; (b)~by the first ticket\'s group; (c)~same Category vs. the machine\'s mix '
                     f'(lines: their ratio\'s interval); labeled where q~$<$~{S.num(d.alpha, 2)}; {d.level}\\% '
                     f'intervals.')

    method, paragraph, t.results_section = pairings(REPORT.read_text())
    live = cites_this(paragraph)                  # the sentences that cite this figure, as printed
    S.check('fig14 report text: the Results\' sentences after figure 11\'s citation are the two rebuilt from the '
            'outputs, word for word, and end the Repeat-contact pairings paragraph', 1, int(live == t.results))
    S.check('fig14 report text: the Methods\' Repeat-contact pairings paragraph ends with the sentence rebuilt for the '
            'report\'s panels', 1, int(method.endswith(t.methods)))
    S.check('fig14 report text: that paragraph leaves out the age comparison, as the report\'s figure does', 0,
            int(COMPARED['age'] in method))
    tokens = re.compile(r'\d+\.\d+|\b(?:' + '|'.join(map(re.escape, [d.below, d.above] + d.named)) + r')\b')
    S.check('fig14 report caption: its first sentence has the numbers and names of the Results\' sentences that cite '
            'this figure, in order', str(tokens.findall(live)), str(tokens.findall(t.caption.split(' (a)~')[0])))
    return t


# ----------------------------------------------------------------------------------------------------------------
# Layout, and its checks at the final layout (as the other figures run them)
# ----------------------------------------------------------------------------------------------------------------
def center_under_panel(fig, ax):
    """Center the x-axis label under the whole panel, tick labels included, so a one-line label wider than the
    axis takes no room beside it (two passes, as the layout settles; as fig10 does)."""
    for _ in range(2):
        fig.draw_without_rendering()
        renderer = fig.canvas.get_renderer()
        box = ax.get_window_extent(renderer)
        left = min(t.get_window_extent(renderer).x0 for t in ax.get_yticklabels() if t.get_text())
        ax.xaxis.label.set_x(((left + box.x1) / 2 - box.x0) / box.width)


def extents(fig, artists):
    """Each artist's drawn extent in display units, at the final layout."""
    renderer = fig.canvas.get_renderer()
    return [a.get_window_extent(renderer) for a in artists]


def grid_strokes(fig, ax):
    """The drawn grid lines inside the panel (ticks beyond its limits are not drawn), each as its stroke's extent: the
    line widened by half its line width on each side."""
    box = extents(fig, [ax])[0]
    lines = [line for line in ax.xaxis.get_gridlines() + ax.yaxis.get_gridlines() if line.get_visible()]
    return [e.padded(line.get_linewidth() / 2 / 72 * fig.dpi) for line, e in zip(lines, extents(fig, lines))
            if box.x0 - 1 <= e.x0 and e.x1 <= box.x1 + 1 and box.y0 - 1 <= e.y0 and e.y1 <= box.y1 + 1]


def backed(ax, text):
    """Whether a label has a white backing drawn over the grid (which the axis draws), so the grid stops behind it."""
    patch = text.get_bbox_patch()
    return (patch is not None and tuple(patch.get_facecolor()[:3]) == (1.0, 1.0, 1.0)
            and text.get_zorder() > ax.xaxis.get_zorder())


def unbacked_crossings(fig, ax):
    """The labels in ax that a drawn grid line passes through without a white backing to stop it."""
    grid = grid_strokes(fig, ax)
    return [text.get_text() for text, e in zip(ax.texts, extents(fig, ax.texts))
            if not backed(ax, text) and any(g.overlaps(e) for g in grid)]


def notched_lines(fig, ax):
    """The labels in ax whose white backing cuts a grid line that the text itself clears, leaving a notch in the line
    beside the label."""
    renderer = fig.canvas.get_renderer()
    grid = grid_strokes(fig, ax)
    return [text.get_text() for text, e in zip(ax.texts, extents(fig, ax.texts)) if backed(ax, text)
            and any(g.overlaps(text.get_bbox_patch().get_window_extent(renderer)) and not g.overlaps(e)
                    for g in grid)]


def overlapping_texts(fig):
    """Pairs of drawn texts (labels, notes, ticks, titles) whose extents overlap."""
    texts = [t for t in fig.findobj(Text) if t.get_visible() and t.get_text().strip() and t.figure is fig]
    boxes = extents(fig, texts)
    return [(texts[i].get_text(), texts[j].get_text()) for i in range(len(texts)) for j in range(i + 1, len(texts))
            if boxes[i].overlaps(boxes[j])]


def outside_panel(fig, ax):
    """The labels in ax that reach beyond its panel's axes."""
    box = extents(fig, [ax])[0]
    return [t.get_text() for t, e in zip(ax.texts, extents(fig, ax.texts))
            if not (box.x0 <= e.x0 and e.x1 <= box.x1 and box.y0 <= e.y0 and e.y1 <= box.y1)]


def outside_figure(fig):
    """The drawn texts (titles, ticks, and axis labels too) that reach beyond the figure's edges."""
    texts = [t for t in fig.findobj(Text) if t.get_visible() and t.get_text().strip() and t.figure is fig]
    return [t.get_text() for t, e in zip(texts, extents(fig, texts))
            if not (0 <= e.x0 and e.x1 <= fig.bbox.width and 0 <= e.y0 and e.y1 <= fig.bbox.height)]


def touches(fig, ax, text, marks, pad=0.015):
    """Whether a label comes within pad inches of a mark: a dot (its marker), a line or interval (its stroke, cased
    or not), a bracket, or the dashed line."""
    box = extents(fig, [text])[0].padded(pad * fig.dpi)
    for mark in marks:
        if isinstance(mark, LineCollection):
            segs = [ax.transData.transform(s) for s in mark.get_segments()]
            half = mark.get_linewidth()[0] / 2 / 72 * fig.dpi
        elif mark.get_marker() not in ('None', None, '', ' '):
            segs = [np.array([p, p]) for p in ax.transData.transform(np.column_stack(mark.get_data()))]
            half = (mark.get_markersize() + mark.get_markeredgewidth()) / 2 / 72 * fig.dpi
        else:
            xy = ax.transData.transform(np.column_stack(mark.get_data()))
            segs = [xy[i:i + 2] for i in range(len(xy) - 1)]
            half = (2.4 if mark.get_path_effects() else mark.get_linewidth()) / 2 / 72 * fig.dpi
        for (x0, y0), (x1, y1) in ((s[0], s[-1]) for s in segs):
            if Bbox.from_extents(min(x0, x1) - half, min(y0, y1) - half, max(x0, x1) + half,
                                 max(y0, y1) + half).overlaps(box):
                return True
    return False


# ----------------------------------------------------------------------------------------------------------------
# The panels, shared by both versions: each draws into its axis, checks the numbers it draws, and returns its labels,
# its marks, and (same problem) its rings and dots
# ----------------------------------------------------------------------------------------------------------------
def draw_age(ax, d, tag, letter, look):
    """Machine age: each band's share that repeat (filled) over random timing's share (open), joined; each side of the
    4-year cut bracketed with its share and its repeat ratio to the fleet's."""
    xs = np.arange(len(d.bands))
    n_young = len(d.young_bands)
    marks, notes = [], []
    for x, b in zip(xs, d.bands):
        r = d.by_band.loc[b]
        marks += ax.plot([x, x], [r.random_share, r.observed_share], color=S.COBALT, lw=1.5, solid_capstyle='butt',
                         zorder=2)
        marks += ax.plot(x, r.random_share, 'o', mfc=S.WHITE, mec=S.GREY_DARK, mew=1.0, ms=4.5, zorder=3)
        marks += ax.plot(x, r.observed_share, 'o', color=S.COBALT, ms=4.5, zorder=4)
    for side, i0, i1 in (('under 4', 0, n_young - 1), ('4+', n_young, len(d.bands) - 1)):
        v = d.sides[side]
        x0, x1 = i0 - 0.3, i1 + 0.3
        marks += ax.plot([x0, x0, x1, x1], [Y_BRACKET - 0.011, Y_BRACKET, Y_BRACKET, Y_BRACKET - 0.011],
                         color=S.TEXT, lw=0.6, zorder=5)
        # the ratio to the fleet's reads as such ('0.98× fleet'): a bare 'ratio 0.98' over the dumbbells would read as
        # observed ÷ random timing, which is 1.50 (the docstring)
        share_text, ratio_text = S.pct(v['share'], 1), f'{S.num(v["ratio"], 2)}× fleet'
        S.check(f'{tag} label {side} {share_text}', round(100 * v['share'], 1), float(share_text.rstrip('%')))
        S.check(f'{tag} label {side} {ratio_text}', round(v['ratio'], 2), float(ratio_text.split('×')[0]))
        notes.append(S.label(ax, (i0 + i1) / 2, Y_BRACKET + 0.009, f'{share_text}\n{ratio_text}', ha='center',
                             va='bottom', linespacing=1.0))
    older = d.bands[n_young:]
    x_older = xs[n_young:].mean()                 # the direct labels: over the older bands' marks and under them
    notes.append(S.label(ax, x_older, d.by_band.observed_share[older].max() + 0.016, 'Observed', ha='center',
                         va='bottom'))
    notes.append(S.label(ax, x_older, d.by_band.random_share[older].min() - 0.024, 'Random timing', ha='center',
                         va='top'))
    names = [F04.band_name(b) for b in d.bands]
    S.check(f'{tag} band labels as figure 4 names them: 0–1, 1–2, 2–4, 4–6, 6–8, 8–10, and 10+',
            '0–1 1–2 2–4 4–6 6–8 8–10 10+', ' '.join(names))
    ax.set_xticks(xs, names)
    ax.tick_params(axis='x', length=0)
    ax.set_xlim(-0.55, len(d.bands) - 0.45)
    ax.set_ylim(0, 0.41)
    ax.set_yticks([0, 0.1, 0.2, 0.3])
    S.pct_axis(ax.yaxis)
    ax.set_xlabel('Machine age (years)')
    ax.set_ylabel('Tickets that repeat')
    S.clean(ax, grid='y', left=False)
    S.panel(ax, letter, look['title'])
    S.check(f'{tag} dots inside the axis, under the brackets', 1,          # nothing drawn is clipped
            int(0 < d.by_band.random_share.min() and d.by_band.observed_share.max() < Y_BRACKET - 0.011))
    return notes, marks, []


def draw_group(bx, d, tag, letter, look):
    """The first ticket's request group: the repeat ratio to the fleet's with its interval, highest first; the groups
    that stand out cobalt and labeled."""
    shown = d.shown_b
    ys = np.arange(len(shown))
    marks, notes = [], []
    for y, (g, r) in zip(ys, shown.iterrows()):
        focal = bool(r.stands_out)
        marks += bx.plot([r.lo, r.hi], [y, y], color=S.GREY_DARK, lw=1.0, solid_capstyle='butt', zorder=3)
        marks += bx.plot(r.ratio, y, 'o', color=S.COBALT if focal else S.GREY, ms=4.5 if focal else 3.6, zorder=4)
        if focal:
            text = S.num(r.ratio, 2)
            S.check(f'{tag} label {g} {text}', round(r.ratio, 2), float(text))
            x, ha = (r.hi * look['gap'], 'left') if r.ratio > 1 else (r.lo / look['gap'], 'right')
            notes.append(S.label(bx, x, y, text, ha=ha, bbox=BACKING, zorder=2.5))
    marks.append(bx.vlines(1, ys[-1] + 0.6, HEAD + 0.17, color=S.GREY_DARK, lw=0.8, linestyles=(0, (4, 2.5)),
                           zorder=2))
    notes.append(S.label(bx, 1, HEAD, 'Fleet', ha='center', va='bottom'))
    bx.set_xscale('log')
    bx.set_xlim(0.58, 2.05)
    bx.set_xticks([0.7, 1, 1.4, 2], ['0.7', '1', '1.4', '2'])
    bx.xaxis.set_minor_locator(NullLocator())
    bx.set_yticks(ys, [SHOWN.get(g, g) for g in shown.index])
    bx.tick_params(axis='y', length=0)
    bx.set_ylim(ys[-1] + 0.6, TOP)
    bx.set_xlabel(look['xlabel'])
    S.clean(bx, grid='x', left=False)
    for line, tick in zip(bx.xaxis.get_gridlines(), bx.get_xticks()):
        line.set_visible(tick != 1)          # the dashed line marks the fleet's 1
    S.panel(bx, letter, look['title'])
    S.check(f'{tag} intervals inside the axis', 1,                         # nothing drawn is clipped
            int(bx.get_xlim()[0] < shown.lo.min() and shown.hi.max() < bx.get_xlim()[1]))
    S.check(f'{tag} no grid line under the dashed line', 0,
            sum(line.get_visible() for line, tick in zip(bx.xaxis.get_gridlines(), bx.get_xticks()) if tick == 1))
    return notes, marks, []


def draw_same(cx, d, tag, letter, look):
    """Same problem: the share of the repeats whose follow-up has the first ticket's Category (filled) vs. the
    machine's mix (open), joined, highest machine's mix first; the line through each filled dot is the lift's interval
    times the machine's mix, so it clears the open circle exactly when the interval excludes 1."""
    shown = d.shown_c
    ys = np.arange(len(shown))
    marks, notes, rings = [], [], []
    for y, (c, r) in zip(ys, shown.iterrows()):
        focal = bool(r.stands_out)
        lo_s, hi_s = r.mix * r.lo, r.mix * r.hi
        marks += cx.plot([r.mix, r.observed], [y, y], color=S.COBALT if focal else S.GREY_FILL, lw=1.5,
                         solid_capstyle='butt', zorder=2)
        line, = cx.plot([lo_s, hi_s], [y, y], color=S.GREY_DARK, lw=1.0, solid_capstyle='butt', zorder=3)
        line.set_path_effects(CASING)
        marks.append(line)
        # the open circle: a white disc under the filled dot (it stops the lines, as the circle's fill does for machine
        # age), and its ring over the dot, so both marks show where they meet (User Door's are 0.002 in apart in the
        # handoff's panel and 0.004 in in the report's)
        marks += cx.plot(r.mix, y, 'o', mfc=S.WHITE, mec='none', ms=4.5, zorder=4)
        dot, = cx.plot(r.observed, y, 'o', color=S.COBALT if focal else S.GREY, ms=4.5, zorder=5)
        ring, = cx.plot(r.mix, y, 'o', mfc='none', mec=S.GREY_DARK, mew=1.0, ms=4.5, zorder=6)
        marks += [dot, ring]
        rings.append((c, ring, dot))
        if focal:
            text = f'{S.num(r.lift, 2)}×'
            S.check(f'{tag} label {c} {text}', round(r.lift, 2), float(text.rstrip('×')))
            notes.append(S.label(cx, min(lo_s, r.mix) / look['gap'], y, text, ha='right', bbox=BACKING, zorder=2.5))
    # the open circles named above the first row's, as the request group's panel names its dashed line there; the
    # filled dots beside the last row's, past its interval
    first, last = shown.iloc[0], shown.iloc[-1]
    notes.append(S.label(cx, first.mix * look['mix_shift'], HEAD, 'Machine’s mix', ha='right', va='bottom',
                         bbox=BACKING, zorder=2.5))
    notes.append(S.label(cx, max(last.mix * last.hi, last.observed) * look['observed_gap'], ys[-1], 'Observed',
                         ha='left', bbox=BACKING, zorder=2.5))
    if look['note']:        # the report's caption has no room to say what the lines are, so the panel says it, at its
        # right edge between the third and second to last rows, naming the ratio by the panel's own labels (the cobalt
        # joins are lines too, so it names the gray; the caption gives the intervals' level). Both of its lines cross
        # the 50% and 70% grid lines, so its one backing stops them only behind its text
        notes.append(S.label(cx, 0.985, ys[-2] - 0.5, 'Gray lines: interval\nof observed ÷ mix', ha='right',
                             linespacing=1.0, bbox=BACKING, zorder=2.5, transform=cx.get_yaxis_transform()))
    cx.set_xscale('log')
    cx.set_xlim(0.22, 0.76)
    cx.set_xticks([0.25, 0.35, 0.5, 0.7])
    cx.xaxis.set_minor_locator(NullLocator())
    S.pct_axis(cx.xaxis)
    cx.set_yticks(ys, list(shown.index))
    cx.tick_params(axis='y', length=0)
    cx.set_ylim(ys[-1] + 0.6, TOP)
    cx.set_xlabel(look['xlabel'])
    S.clean(cx, grid='x', left=False)
    S.panel(cx, letter, look['title'])
    S.check(f'{tag} intervals and dots inside the axis', 1,                # nothing drawn is clipped
            int(cx.get_xlim()[0] < (shown.mix * shown.lo).min() and (shown.mix * shown.hi).max() < cx.get_xlim()[1]))
    return notes, marks, rings


PANELS = {'age': draw_age, 'group': draw_group, 'same': draw_same}


def draw(d, version, out_dir):
    """One version: its panels left to right, its layout checks at the final layout, and its export."""
    v = VERSIONS[version]
    fig, axes = S.figure(v['height'], ncols=len(v['panels']), width_ratios=v['widths'])
    panels = []
    for letter, a, (kind, look) in zip('abc', axes, v['panels']):
        tag = f'fig14 {version} ({letter})'
        panels.append((tag, a, kind, *PANELS[kind](a, d, tag, letter, look)))

    # At the final layout: no label crosses a grid line unbacked, no two texts overlap, every label sits inside its
    # panel (and every text inside the figure), and every label is clear of every mark
    for _, a, kind, *_ in panels:
        if kind != 'age':                 # the panels with long row names
            center_under_panel(fig, a)
    fig.canvas.draw()
    for tag, a, _, notes, marks, _ in panels:
        S.check(f'{tag} labels that cross a grid line have a white backing', '[]', str(unbacked_crossings(fig, a)))
        S.check(f'{tag} no white backing notches a grid line beside a label that clears it', '[]',
                str(notched_lines(fig, a)))
        S.check(f'{tag} every label inside its panel', '[]', str(outside_panel(fig, a)))
        S.check(f'{tag} every label clear of every dot, line, and interval (by 0.015 in)', '[]',
                str([t.get_text() for t in notes if touches(fig, a, t, marks)]))
    S.check(f'fig14 {version}: no two texts overlap', '[]', str(overlapping_texts(fig)))
    S.check(f'fig14 {version}: every text inside the figure', '[]', str(outside_figure(fig)))
    for tag, a, _, _, _, rings in panels:
        if not rings:
            continue
        meet = []                 # same problem: the rows whose ring and dot overlap or touch at print size
        for c, ring, dot in rings:
            (x0, _), (x1, _) = (a.transData.transform(np.column_stack(m.get_data()))[0] for m in (ring, dot))
            reach = sum(m.get_markersize() + m.get_markeredgewidth() for m in (ring, dot)) / 2 / 72 * fig.dpi
            meet += [c] if abs(x1 - x0) - reach < MEET * fig.dpi else []
        S.check(f'{tag} the rows whose two marks meet at print size, overlapping or within {MEET} in (docstring)',
                str(v['meet']), str(sorted(meet)))
        S.check(f'{tag} every ring is drawn over its filled dot, so both marks show where they meet', 1,
                int(all(ring.get_zorder() > dot.get_zorder() for _, ring, dot in rings)))
    S.export(fig, v['stem'], out_dir)


# ----------------------------------------------------------------------------------------------------------------
# The handoff: its LaTeX, and both checked against the original (ORIGINAL)
# ----------------------------------------------------------------------------------------------------------------
def original(path):
    """A file of the repository as committed at ORIGINAL, read from its history (as fig13 reads its pins)."""
    return subprocess.run(['git', '-C', str(S.ROOT), 'show', f'{ORIGINAL}:{path}'], capture_output=True,
                          encoding='utf-8', check=True).stdout


def drawing_changes(svg, before):
    """Where a figure's SVG departs from an earlier one's beyond what redrawing it elsewhere changes (the ids of clip
    paths and markers, which hash float values, and numbers within NOISE pt): its drawn strings, its structure, or its
    numbers."""
    hashed, number = re.compile(r'\b([mp])[0-9a-f]{10}\b'), re.compile(r'-?\d+(?:\.\d+)?')
    strings = [re.findall(r'<!-- (.*?) -->', s) for s in (svg, before)]
    if strings[0] != strings[1]:
        return ['drawn strings: ' + ' | '.join(s for s in strings[0] if s not in strings[1])]
    svg, before = hashed.sub(r'\1', svg), hashed.sub(r'\1', before)
    if number.sub('#', svg) != number.sub('#', before):
        return ['structure']
    moved = np.abs(np.array(number.findall(svg), float) - np.array(number.findall(before), float))
    return [f'{int((moved > NOISE).sum())} numbers, by up to {moved.max():.3g} pt'] if moved.max() > NOISE else []


def handoff_tex(t, handoff_dir):
    """Write the handoff version's figure block, as run_all.py writes the report's, with the text that goes with it as
    comments, and check all three against the original's; return what it wrote."""
    from run_all import ENTRY  # noqa: E402  (the figure block exactly as run_all.py writes one)
    note = ('The IPA handoff\'s version of the report\'s figure fig:repeat-factors, with the machine-age panel that '
            'the report leaves out, and the text that goes with it (the comments below). Written by '
            'viz/report/fig14_repeat_factors.py on every run, from the computation that draws the report\'s figure; '
            f'edit the script and re-run it. Put {FULL}.pdf in figures/ beside the document, as with the report\'s '
            'figures. The block keeps the report figure\'s label, so it can replace that figure\'s block in a handoff '
            'build.')
    tex = (textwrap.fill(note, 118, initial_indent='% ', subsequent_indent='% ', break_long_words=False,
                         break_on_hyphens=False) + '\n'
           + ENTRY % {'name': FULL, 'short': SHORT, 'caption': t.caption_full.replace('vs. ', 'vs.~'), 'label': LABEL}
           + '\n% Methods, Repeat-contact pairings paragraph, in place of its last sentence:\n% ' + t.methods_full
           + '\n%\n% Results, Repeat-contact pairings paragraph, in place of its last two sentences:\n% '
           + t.results_full + '\n')
    path = Path(handoff_dir) / f'{FULL}.tex'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(tex, encoding='utf-8')
    written = path.read_text(encoding='utf-8')
    figures = original('report/ipa_figures.tex')
    block = next(b for b in re.findall(r'\\begin\{figure\}.*?\\end\{figure\}', figures, re.S)
                 if f'\\label{{{LABEL}}}' in b)
    method, paragraph, _ = pairings(original('report/ipa_methods_results.tex'))
    S.check(f'fig14 handoff .tex: the original\'s figure block ({ORIGINAL}\'s report/ipa_figures.tex, the PDF '
            'renamed), then the Methods\' and Results\' sentences as comments', 1,
            int(block.replace(f'figures/{NAME}.pdf', f'figures/{FULL}.pdf') in written
                and f'% {t.methods_full}\n' in written and f'% {t.results_full}\n' in written))
    S.check(f'fig14 handoff text: its Methods sentence = the original\'s, the last of {ORIGINAL}\'s Repeat-contact '
            'pairings paragraph', 1, int(method.endswith(t.methods_full)))
    S.check(f'fig14 handoff text: its Results sentences = the original\'s, word for word: all that followed figure '
            f'11\'s citation in {ORIGINAL}\'s Repeat-contact pairings paragraph (the age sentence, then the report\'s '
            'two)', 1,
            int(cites_this(paragraph) == t.results_full and t.results_full.endswith(f'fleet\'s. {t.results}')))
    return written


def handoff_drawing(handoff_dir):
    """The handoff's figure against the original's, as committed at ORIGINAL: compared as SVG, which holds every mark,
    style, and drawn string, and which redraws elsewhere only with renamed clip paths and numbers moved by up to
    0.01 pt."""
    svg = (Path(handoff_dir) / f'{FULL}.svg').read_text(encoding='utf-8')
    S.check(f'fig14 handoff drawing: its SVG = the original\'s ({ORIGINAL}\'s report/figures/{NAME}.svg), up to '
            f'hashed ids and {NOISE} pt', '[]', str(drawing_changes(svg, original(f'report/figures/{NAME}.svg'))))


# ----------------------------------------------------------------------------------------------------------------
# The figure's place in the report, and the scans
# ----------------------------------------------------------------------------------------------------------------
def its_place(results_section):
    """The figures follow the Results in order, and the Results cite this one right after figure 11, so it belongs
    right after fig11_pairings in run_all.py's ORDER, whatever its file name says."""
    from run_all import ORDER  # noqa: E402
    stem_of = {importlib.import_module(stem).LABEL: stem for stem in ORDER if stem != NAME} | {LABEL: NAME}
    cited = [ref for ref in re.findall(r'Figure~\\ref\{([^}]+)\}', results_section) if ref in stem_of]
    at = cited.index(LABEL)
    S.check('fig14 its place: the Results cite it right after fig11_pairings and before fig12_electronics',
            "['fig11_pairings', 'fig12_electronics']", str([stem_of[cited[at - 1]], stem_of[cited[at + 1]]]))
    S.check('fig14 its place: the Results cite the other figures once each, in run_all.py\'s order', 1,
            int([stem_of[ref] for ref in cited if ref != LABEL] == [stem for stem in ORDER if stem != NAME]))
    S.check('fig14 its place in run_all.py\'s ORDER, once listed there: right after fig11_pairings', 1,
            int(NAME not in ORDER or ORDER.index(NAME) == ORDER.index('fig11_pairings') + 1))
    S.check('fig14 its place: run_all.py\'s ORDER lists the report\'s version only', 0, int(FULL in ORDER))


def scans(t, tex):
    """The scans run_all.py runs over every figure, over both versions here: no pseudonym or unit label, and American
    spelling, in what each draws, its caption, and (the handoff's) its .tex."""
    from run_all import BRITISH, PSEUDONYM  # noqa: E402
    for version, texts in (('report', S.TEXTS[NAME] + [t.caption]),
                           ('handoff', S.TEXTS[FULL] + [t.caption_full, tex])):
        S.check(f'fig14 {version} privacy: no pseudonym or unit label drawn or written', '[]',
                str([s for s in texts if PSEUDONYM.search(s)]))
        S.check(f'fig14 {version} spelling: no British spelling drawn or written', '[]',
                str(sorted({m.group(0) for s in texts for m in BRITISH.finditer(s)})))


def plot(out_dir=S.FIG_DIR, handoff_dir=None):
    """Draw the report's version into out_dir and the handoff's into handoff_dir (with its .tex), from one computation;
    return the report's caption. Without handoff_dir, the handoff goes to report/ipa_handoff/ when out_dir is
    report/figures/ and to out_dir's ipa_handoff/ folder otherwise, so a run into a scratch folder stays there."""
    if handoff_dir is None:
        handoff_dir = HANDOFF_DIR if Path(out_dir).resolve() == S.FIG_DIR.resolve() else Path(out_dir) / 'ipa_handoff'
    d = outputs()
    t = text(d)
    draw(d, 'report', out_dir)
    draw(d, 'handoff', handoff_dir)
    handoff_drawing(handoff_dir)
    tex = handoff_tex(t, handoff_dir)
    its_place(t.results_section)
    scans(t, tex)
    return t.caption


if __name__ == '__main__':
    print(plot())
    sys.exit(1 if S.summary() else 0)
