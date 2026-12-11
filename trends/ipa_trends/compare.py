"""Time-trend call-outs: the latest final period against its trailing baseline, cell by cell (conservative flags).

For each cell (stratum x issue) with latest period L and the pooled final baseline periods B:

  E_L    = rate_B x M_L x f_L / fbar_B           f: business-day factor (stats.day_factors); fbar_B weights the
                                                 baseline periods by the cell's machine-months
  ratio  = O_L / E_L                             the crude rate ratio (not standardised for age or model mix),
                                                 adjusted only for the mix of business days; when O_L = 0 the
                                                 continuity-corrected (O_L + 1/2) / (E_L + 1/2), the centre of its
                                                 interval (crude_ratio, the unadjusted ratio, follows); a cell with
                                                 nothing expected has neither
  Var(log ratio) = V_boot + tau^2 (1 + 1/K)      V_boot from the paired account bootstrap (the same draws reweight
                                                 L and B), tau^2 the between-period variance of the cell's family,
                                                 K the number of baseline periods

A cell is tested only when the latest period is final, the baseline has at least half its periods, E_L >= 10,
the baseline has >= 20 tickets from >= 10 accounts, the issue is a real issue (not 'Not categorised' or
'Unmapped'), and the data-quality gates pass for both L and B: Category labels complete enough, and no taxonomy
change (unmapped Trouble Code x Category combinations in L, or a Category that appeared or vanished between B and
L: see taxonomy_blocked; an all-ticket cell also needs its own unmapped tickets to stay within MAX_UNMAPPED_SHARE of
its unplanned tickets, in L and in its pooled baseline: see unmapped_guard). One Benjamini-Hochberg correction runs
over every tested cell in the run.

  higher / lower          q < Q_CUT and |ratio - 1| >= MIN_CHANGE; an increase must also survive putting back the
                          tickets on machines missing from the equipment list (survivorship check), else it is a
                          watch item
  watch_higher / _lower   q < WATCH_Q and |ratio - 1| >= MIN_CHANGE (report only)
  no_clear_change         tested, neither of the above
  not_tested              with the reason
"""
import warnings

import numpy as np
import pandas as pd

from . import stats
from .cadence import NUMBER_WORDS, baseline_positions
from .definitions import fleet_exposure_copy as FX
from .definitions import followups_copy as FU
from .exposure import UNKNOWN_CODE_COL, UNMAPPED_COL, category_mask, ticket_periods
from .inputs import NO_ACCOUNT, UNKNOWN, UNMAPPED
from .rates import DIM_COLUMN, DIM_LABEL

NOT_TESTED_ISSUES = (FU.NO_CAT, UNMAPPED)
NOT_TESTED_STRATA = (UNKNOWN, NO_ACCOUNT, 'nan', 'None')
MAX_UNDEFINED = 0.01


def _keys_for(dim, catalog, category_dims):
    lvl = dict(zip(catalog.issue_key, catalog.issue_level))
    return [k for k in catalog.issue_key if lvl[k] != 'category' or dim in category_dims]


def _levels(mp, col, positions):
    vals = mp.loc[mp.period_pos.isin(positions), col].dropna().astype(object)
    return sorted(set(vals), key=str)


def _period_months(mp, col, levels, positions):
    """Machine-months per level x period (for the business-day weighting of the baseline)."""
    sub = mp[mp.period_pos.isin(positions)]
    g = sub.groupby([sub[col].astype(object), 'period_pos']).months.sum().unstack(fill_value=0.0)
    return g.reindex(index=levels, columns=positions, fill_value=0.0).to_numpy(float)


def unlisted_frame(unl, grid, model_stratum, model_family):
    """Tickets on serials missing from every equipment list, with their period, issue keys, model stratum and
    family (from the ticket's Model #), and each serial's least possible exposure per period: from its first ticket
    day to the day after its last (fleet_exposure L622-623, clipped to each period)."""
    u = unl.copy()
    u['period_pos'] = ticket_periods(u, grid)
    u = u[u.period_pos >= 0]
    u['model_stratum'] = u.model_ticket.map(model_stratum)
    u['family'] = u.model_ticket.map(model_family)
    span = u.groupby('serial').agg(first=('ts', 'min'), last=('ts', 'max'), model=('model_ticket', 'first'))
    span['first'] = span['first'].dt.normalize()
    span['last'] = span['last'].dt.normalize() + pd.Timedelta(days=1)
    rows = []
    for p in range(len(grid)):
        a, b = grid.period_start[p], grid.period_end[p]
        mo = FX.months_between(span['first'].clip(lower=a), span['last'].clip(upper=b))
        rows.append(pd.DataFrame({'serial': span.index, 'period_pos': p, 'min_months': mo.to_numpy(),
                                  'model_stratum': span.model.map(model_stratum).to_numpy(),
                                  'family': span.model.map(model_family).to_numpy()}))
    months = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=['serial', 'period_pos', 'min_months', 'model_stratum', 'family'])
    return u, months[months.min_months > 0]


def _unlisted_cells(u, um, dim, level, key, positions):
    """Unlisted tickets for a cell and their least exposure over the given periods (None if the dimension cannot be
    attributed from a ticket: install cohort and age need the machine's install date)."""
    if dim not in ('fleet', 'model', 'family'):
        return None
    uu = u[u.period_pos.isin(positions)]
    mm = um[um.period_pos.isin(positions)]
    if dim != 'fleet':
        col = DIM_COLUMN[dim] if dim == 'model' else 'family'
        uu, mm = uu[uu[col] == level], mm[mm[col] == level]
    if key == 'all':
        n = len(uu)
    elif key.startswith('group|'):
        n = int((uu.group == key.split('|', 1)[1]).sum())
    else:
        _, g, c = key.split('|', 2)
        n = int((category_mask(uu) & (uu.cgroup == g) & (uu.ctype == c)).sum())
    return float(n), float(mm.min_months.sum())


def taxonomy_blocked(t, grid, latest_pos, code_groups, max_share, base_pos=(), cells=None, min_expected=10):
    """Groups whose tests are unsafe because IPA's taxonomy changed (a split or renamed Category, say), judged on
    the latest period and the baseline periods `base_pos`. Three rules:

      unmapped   Trouble Code x Category combinations missing from the reference reach more than max_share of a
                 Trouble Code's tickets in the latest period. When the Trouble Code fixes the group (Electronics,
                 Network, Software, Operator Error), the new Category still lands in the right group, so only that
                 group's Category-level tests are unsafe; otherwise the group(s) the Trouble Code maps to are blocked
                 at every level.
      appeared   a Category holds more than max_share of its Trouble Code's tickets in the latest period but under
                 a fifth of max_share in a baseline period in which, at its latest share, it would have had at
                 least min_expected tickets. Mapped or not: a split Category whose new names were added to
                 REQUEST_TYPES_LOCAL has new names with little or no baseline and an old name that drops.
      vanished   a Category whose fleet cell (in `cells`, the comparison rows) expects at least min_expected tickets
                 in the latest period has none.

    An appeared or vanished Category suspends the Category-level tests of its Trouble Code's group(s) only: a
    split Category stays in its group, so the group totals and the groups' own tests are unaffected.
    Returns (groups blocked at every level, groups whose Category-level tests are blocked by unmapped
    combinations, groups whose Category-level tests are blocked by an appeared or vanished Category, facts).
    facts: 'appeared' ('Trouble Code / Category') and 'vanished' ('group / Category') for display, the same as pairs
    ('appeared_pairs', 'vanished_pairs'), and 'unmapped_pairs', the [group, Category] of the unmapped tickets under the
    Trouble Codes that block a group's Category level, in the latest period and the baseline. The install-cohort
    comparisons hold back those Categories (cohorts.taxonomy_reasons) and read the pairs, never the display text,
    since a Trouble Code or Category may hold ' / '."""
    pos = ticket_periods(t, grid)
    tc_all = t.trouble_code.fillna(FU.BLANK)
    all_levels, category_only, moved = set(), set(), set()
    facts = {'appeared': [], 'vanished': [], 'appeared_pairs': [], 'vanished_pairs': [], 'unmapped_pairs': []}
    tl = t[pos == latest_pos]
    if tl.empty:
        return all_levels, category_only, moved, facts
    share = tl.groupby(tl.trouble_code.fillna(FU.BLANK)).unmapped.mean()
    cat_codes = set()
    for tc, s in share.items():
        if s <= max_share:
            continue
        if tc in FU.BY_TROUBLE_CODE:
            category_only.add(FU.BY_TROUBLE_CODE[tc])
            cat_codes.add(tc)
        else:
            all_levels |= set(code_groups.get(tc, [])) | {'Other', FU.NO_CAT, UNMAPPED}
    base_pos = [int(p) for p in base_pos]
    if cat_codes:
        # the unmapped Categories themselves: their install-cohort rows are held back (a new name that takes over
        # step by step never 'appears', and its cohorts lived at different times under different names)
        near = (np.isin(pos, [latest_pos] + base_pos) & t.unmapped.to_numpy(bool) & tc_all.isin(cat_codes).to_numpy()
                & category_mask(t).to_numpy())
        facts['unmapped_pairs'] = [[g, k] for g, k in sorted(set(zip(t.cgroup[near], t.ctype[near])))]
    if base_pos:
        cols = [latest_pos] + base_pos
        win = np.isin(pos, cols)
        w = pd.DataFrame({'tc': tc_all.to_numpy()[win], 'cat': t.category.to_numpy()[win], 'p': pos[win],
                          'cgroup': t.cgroup.to_numpy()[win]})
        per_tc = w.groupby(['tc', 'p']).size().unstack(fill_value=0).reindex(columns=cols, fill_value=0)
        named = w[w.cat.notna()]
        per_cat = named.groupby(['tc', 'cat', 'p']).size().unstack(fill_value=0).reindex(columns=cols, fill_value=0)
        for (tc, cat), n in per_cat.iterrows():
            tot = per_tc.loc[tc]
            if tot[latest_pos] == 0 or n[latest_pos] / tot[latest_pos] <= max_share:
                continue
            s_l = n[latest_pos] / tot[latest_pos]
            if any(tot[p] * s_l >= min_expected and n[p] < tot[p] * max_share / 5 for p in base_pos):
                facts['appeared'].append(f'{tc} / {cat}')
                facts['appeared_pairs'].append([tc, cat])
                landed = named[(named.tc == tc) & (named.cat == cat) & (named.p == latest_pos)].cgroup
                moved |= set(code_groups.get(tc, [])) | set(landed.dropna())
    if cells is not None and len(cells) and base_pos:
        fc = cells[(cells.stratum_dim == 'fleet') & (cells.issue_level == 'category')]
        gone = fc[(fc.expected_latest >= min_expected) & (fc.tickets_latest == 0)]
        inb = np.isin(pos, base_pos) & category_mask(t).to_numpy()
        for g, k in zip(gone.issue_group, gone.issue):
            facts['vanished'].append(f'{g} / {k}')
            facts['vanished_pairs'].append([g, k])
            fed = set(tc_all[inb & (t.cgroup == g).to_numpy() & (t.ctype == k).to_numpy()])
            moved |= {g}.union(*(code_groups.get(x, []) for x in fed))
    moved &= set(FU.COMPONENT)                   # only groups with Categories under them have Category-level tests
    return all_levels, category_only - all_levels, moved - all_levels - category_only, facts


def unmapped_counts(mp, col, levels, positions):
    """Unmapped tickets, and those of them under a Trouble Code the reference does not know, per level of `col` over
    the periods at `positions`: summed from the machine x period counts (exposure.UNMAPPED_COL, UNKNOWN_CODE_COL) as
    the cells sum their tickets, so they cover the analysed population only (after MODEL_FILTER). Returns two arrays
    over `levels`."""
    cols = [UNMAPPED_COL, UNKNOWN_CODE_COL]
    sub = mp[mp.period_pos.isin(list(positions))]
    if not len(levels) or sub.empty or not set(cols) <= set(mp.columns):
        return np.zeros(len(levels)), np.zeros(len(levels))
    g = sub.groupby(sub[col].astype(object))[cols].sum().reindex(levels, fill_value=0)
    return g[UNMAPPED_COL].to_numpy(float), g[UNKNOWN_CODE_COL].to_numpy(float)


def period_span(grid, positions):
    """'2025 Q3 to 2026 Q2' (or one period's label) for the periods at `positions`."""
    if not len(positions):
        return ''
    first, last = grid.label[positions[0]], grid.label[positions[-1]]
    return first if len(positions) == 1 else f'{first} to {last}'


def unmapped_over(spans, max_share):
    """The spans (where, unmapped tickets, those of them under a Trouble Code the reference does not know, unplanned
    tickets) in which unmapped tickets exceed max_share of the unplanned tickets, counts as integers."""
    return [(w, int(u), int(k), int(o)) for w, u, k, o in spans
            if _finite(u) and _finite(k) and _finite(o) and o > 0 and u / o > max_share]


def unmapped_reason(spans, max_share, whose='the'):
    """Why an all-ticket cell or cohort row is held back by its own unmapped tickets ('' where it is not). spans:
    (where, unmapped tickets, those of them under a Trouble Code the reference does not know, unplanned tickets), for
    example ('in 2026 Q3', ...) and ('in the baseline (2025 Q3 to 2026 Q2)', ...); the cell is held back when its
    unmapped tickets exceed max_share of its unplanned tickets in any of them. Every unmapped ticket counts: it may
    be planned, cancelled or duplicate work under a renamed Trouble Code, or recoded under a known Trouble Code with
    a new Category, and the run cannot tell until the new names are classified. The reason names the span and the
    counts ("of the fleet's ..." with whose="the fleet's"), and says whether the tickets have new Categories under
    Trouble Codes the reference knows or (some of them) a Trouble Code it does not know."""
    over = unmapped_over(spans, max_share)
    if not over:
        return ''
    counts = ' and '.join(f'{w}, {u:,} of {whose} {o:,} unplanned tickets ({_pct_over(u / o, max_share)})'
                          for w, u, _, o in over)
    unknown, total = sum(x[2] for x in over), sum(x[1] for x in over)
    one = len(over) == 1 and total == 1                    # '1 of the 19 unplanned tickets (5.3%) has ...'
    verb = 'has' if one else 'have'
    what = (f'{verb} a new Category under a Trouble Code the reference knows' if not unknown else
            f'{verb} a Trouble Code x Category missing from the reference, '
            + ('' if one else 'all ' if unknown == total else f'{unknown:,} of them ')
            + 'under a Trouble Code it does not know')
    return f'possible taxonomy change: {counts} {what}'


def unmapped_codes(t, serials, grid, positions):
    """The Trouble Codes of the unmapped tickets on the analysed machines (`serials`) in the periods at `positions`,
    most tickets first: (codes the reference knows, codes it does not know)."""
    if not len(t) or 'unmapped' not in t:
        return [], []
    keep = t.unmapped.to_numpy(bool) & t.serial.isin(serials).to_numpy() & np.isin(ticket_periods(t, grid),
                                                                                    list(positions))
    tt = t[keep]
    tc = tt.trouble_code.fillna(FU.BLANK).astype(str)
    n = sorted(tc.value_counts().items(), key=lambda kv: (-kv[1], kv[0]))
    unknown = set(tc[tt.unknown_code.to_numpy(bool)]) if 'unknown_code' in tt else set()
    return [k for k, _ in n if k not in unknown], [k for k, _ in n if k in unknown]


def _pct(share):
    return f'{100 * share:.1f}%' if share < 0.1 else f'{100 * share:.0f}%'


def _pct_over(share, limit, text=None):
    """A share above `limit` written as `text` (_pct by default), or with as many more decimals (up to three) as it
    takes not to read as the limit or below it: '5.04%', not '5.0%', against a 5% limit."""
    for text in [text or _pct(share)] + [f'{100 * share:.{d}f}%' for d in (1, 2, 3)]:
        if float(text[:-1]) > 100 * limit:
            return text
    return f'just over {100 * limit:g}%'


def comparison(ctx, latest_pos, tau2=None):
    """One row per cell for latest period `latest_pos`. ctx carries the run's frames (see engine.Context).
    Returns (DataFrame, info dict). tau2: {'head': x, 'category': y}; estimated here when None."""
    P, grid, mp = ctx.params, ctx.grid, ctx.mp
    base_all, intended, enough_all = baseline_positions(grid, latest_pos, P.baseline_months, ctx.cadence)
    base_lab, _, enough_lab = baseline_positions(grid, latest_pos, P.baseline_months, ctx.cadence,
                                                 mask=pd.Series(ctx.label_ok, index=grid.index))
    f, w_day, dfacts = stats.day_factors(ctx.t, grid, base_all if base_all else [latest_pos])
    level_of = dict(zip(ctx.catalog.issue_key, ctx.catalog.issue_level))
    cells = []
    for dim in ['fleet'] + list(ctx.dims):
        col = DIM_COLUMN[dim]
        keys = _keys_for(dim, ctx.catalog, ctx.category_dims)
        levels = _levels(mp, col, [latest_pos] + base_all)
        if not levels:
            continue
        UL, KL = unmapped_counts(mp, col, levels, [latest_pos])         # the all-ticket cells' own unmapped tickets
        UB, KB = unmapped_counts(mp, col, levels, base_all)
        TL, ML = stats.cluster_arrays(mp, col, keys, [latest_pos], ctx.clusters, levels)
        TLb, MLb = stats.boot_sums(ctx.W, TL, ML)
        per_set = {}
        for name, pos in (('all', base_all), ('labels', base_lab)):
            TB, MB = stats.cluster_arrays(mp, col, keys, pos, ctx.clusters, levels)
            TBb, MBb = stats.boot_sums(ctx.W, TB, MB)
            pm = _period_months(mp, col, levels, pos) if pos else np.zeros((len(levels), 0))
            with np.errstate(invalid='ignore', divide='ignore'):
                fbar = (pm @ f[pos]) / pm.sum(1) if pos else np.full(len(levels), np.nan)
            per_set[name] = (pos, TB, MB, TBb, MBb, fbar)
        for ki, key in enumerate(keys):
            name = 'all' if level_of[key] == 'all' else 'labels'
            pos, TB, MB, TBb, MBb, fbar = per_set[name]
            O_L, M_L = TL[:, :, ki].sum(1), ML.sum(1)
            O_B, M_B = TB[:, :, ki].sum(1), MB.sum(1)
            with np.errstate(invalid='ignore', divide='ignore'):
                ratio_f = f[latest_pos] / fbar
                E_L = O_B / M_B * M_L * ratio_f
                Eb = TBb[:, :, ki] / MBb * MLb * ratio_f[None, :]
            logs = stats.log_cc(TLb[:, :, ki], Eb)
            undefined = np.isnan(logs).mean(0)
            with np.errstate(invalid='ignore'), warnings.catch_warnings():
                warnings.simplefilter('ignore', RuntimeWarning)   # cells undefined in every draw: reported below
                v_boot = np.nanvar(logs, axis=0, ddof=1)
            acc_b = (TB[:, :, ki] > 0).sum(1)
            for li, lev in enumerate(levels):
                cells.append({'stratum_dim': dim, 'stratum': str(lev), 'issue_key': key, 'tickets_latest': O_L[li],
                              'months_latest': M_L[li], 'tickets_baseline': O_B[li], 'months_baseline': M_B[li],
                              'expected_latest': E_L[li], 'day_factor_latest': f[latest_pos],
                              'day_factor_baseline': fbar[li], 'v_boot': v_boot[li],
                              'undefined_draws_share': undefined[li], 'accounts_with_tickets_baseline': int(acc_b[li]),
                              'baseline_periods_used': len(pos), 'baseline_set': name,
                              **({'unmapped_latest': UL[li], 'unknown_code_latest': KL[li],
                                  'unmapped_baseline': UB[li], 'unknown_code_baseline': KB[li]} if key == 'all'
                                 else {})})
    c = pd.DataFrame(cells)
    c = c.merge(ctx.catalog[['issue_key', 'issue_level', 'issue_group', 'issue', 'order']], on='issue_key',
                how='left')
    with np.errstate(invalid='ignore', divide='ignore'):
        v_pois = 1 / (c.tickets_latest + 0.5) + 1 / (c.tickets_baseline + 0.5)
        c['deff'] = np.maximum(1.0, (c.v_boot / v_pois).fillna(1.0))
    c['tau_family'] = np.where(c.issue_level == 'category', 'category', 'head')
    if tau2 is None:
        tau2, tau_facts = ctx.estimate_tau2(latest_pos, c)
    else:
        tau_facts = {}
    c['tau2'] = c.tau_family.map(tau2)
    K = c.baseline_periods_used.clip(lower=1)
    c['sd_log'] = np.sqrt(c.v_boot + c.tau2 * (1 + 1 / K))
    with np.errstate(invalid='ignore', divide='ignore'):
        c['change_ratio'] = c.tickets_latest / c.expected_latest
        c['crude_ratio'] = (c.tickets_latest / c.months_latest) / (c.tickets_baseline / c.months_baseline)
        c['rate_latest'] = 100 * c.tickets_latest / c.months_latest
        c['rate_baseline'] = 100 * c.tickets_baseline / c.months_baseline
    lr = stats.log_cc(c.tickets_latest, c.expected_latest)
    # no tickets in L: O / E = 0 would lie outside its interval (built on the continuity-corrected log ratio), so
    # publish the continuity-corrected ratio, the centre of that interval; the unadjusted ratio follows, keeping
    # crude_ratio = change_ratio x f_L / fbar_B as on every other row
    zero = (c.tickets_latest == 0) & (c.expected_latest > 0)
    c.loc[zero, 'change_ratio'] = np.exp(lr[zero])
    c.loc[zero, 'crude_ratio'] = c.change_ratio[zero] * c.day_factor_latest[zero] / c.day_factor_baseline[zero]
    c['z'] = lr / c.sd_log
    c['p_value'] = stats.two_sided_p(c.z)
    c['ci_lo'] = np.exp(lr - stats.Z95 * c.sd_log)
    c['ci_hi'] = np.exp(lr + stats.Z95 * c.sd_log)
    c['mdc_pct'] = 100 * (np.exp(stats.Z_POWER80 * c.sd_log) - 1)

    # eligibility
    blocked, blocked_cat, blocked_moved, tax = taxonomy_blocked(ctx.t, grid, latest_pos, ctx.code_groups,
                                                                P.MAX_UNMAPPED_SHARE, base_lab, c, P.MIN_EXPECTED)
    held_own, guard = unmapped_guard(ctx, c, latest_pos, base_all)
    reason = pd.Series('', index=c.index, dtype=object)

    def block(mask, why):
        m = (reason == '') & mask
        reason[m] = why[m] if isinstance(why, pd.Series) else why
    issue_level_cell = c.issue_level != 'all'
    block(pd.Series(not enough_all, index=c.index),
          f'not enough history: {len(base_all)} of {intended} baseline periods are final')
    block(issue_level_cell & (not bool(ctx.label_ok[latest_pos])), 'Category labels incomplete in the latest period')
    block(issue_level_cell & (not enough_lab), 'not enough baseline periods with complete Category labels')
    block(c.issue.isin(NOT_TESTED_ISSUES), 'not an issue (no Category / unmapped)')
    block(c.stratum.isin(NOT_TESTED_STRATA), 'unknown stratum')
    block(c.issue_group.isin(blocked) & (c.issue_level != 'all'), 'possible taxonomy change (unmapped Categories)')
    block(c.issue_group.isin(blocked_cat) & (c.issue_level == 'category'),
          'possible taxonomy change (new Categories in this group)')
    block(c.issue_group.isin(blocked_moved) & (c.issue_level == 'category'),
          'possible taxonomy change (a Category in this group appeared or disappeared)')
    block(c.expected_latest.fillna(0) < P.MIN_EXPECTED, f'fewer than {P.MIN_EXPECTED:g} tickets expected')
    block(c.tickets_baseline < P.MIN_BASELINE_TICKETS, f'fewer than {P.MIN_BASELINE_TICKETS:g} baseline tickets')
    block(c.accounts_with_tickets_baseline < P.MIN_ACCOUNTS,
          f'baseline tickets come from fewer than {P.MIN_ACCOUNTS} accounts')
    block(held_own != '', held_own)
    block(c.undefined_draws_share > MAX_UNDEFINED, 'unstable bootstrap (stratum missing from some resamples)')
    block(~np.isfinite(c.sd_log) | ~np.isfinite(c.change_ratio), 'not estimable')
    c['eligible'] = reason == ''
    c['not_tested_reason'] = reason
    no_basis = ~(c.expected_latest > 0)            # nothing expected: the ratio and its interval mean nothing
    c.loc[no_basis, ['change_ratio', 'crude_ratio', 'ci_lo', 'ci_hi', 'z', 'p_value', 'mdc_pct']] = np.nan
    q = np.full(len(c), np.nan)
    if c.eligible.any():
        q[c.eligible.to_numpy()] = FX.bh_q(c.p_value[c.eligible].to_numpy())
    c['q_value'] = q

    # survivorship check for increases
    surv, note = [], []
    lp = [latest_pos]
    for r in c.itertuples():
        if not (r.eligible and r.change_ratio >= 1 + P.MIN_CHANGE):
            surv.append(np.nan)
            note.append('')
            continue
        pos = per_pos(base_all, base_lab, r.baseline_set)
        uL = _unlisted_cells(ctx.unlisted, ctx.unlisted_months, r.stratum_dim, _level(r), r.issue_key, lp)
        uB = _unlisted_cells(ctx.unlisted, ctx.unlisted_months, r.stratum_dim, _level(r), r.issue_key, pos)
        if uL is None:   # not attributable: apply the fleet's relative change for the same issue
            fl = c[(c.stratum_dim == 'fleet') & (c.issue_key == r.issue_key)]
            if fl.empty:
                surv.append(np.nan)
                note.append('')
                continue
            fl = fl.iloc[0]
            ufL = _unlisted_cells(ctx.unlisted, ctx.unlisted_months, 'fleet', None, r.issue_key, lp)
            ufB = _unlisted_cells(ctx.unlisted, ctx.unlisted_months, 'fleet', None, r.issue_key, pos)
            upl = _uplift(fl.tickets_latest, fl.months_latest, *ufL) / _uplift(fl.tickets_baseline,
                                                                               fl.months_baseline, *ufB)
            s = r.change_ratio * upl
        else:
            with np.errstate(invalid='ignore', divide='ignore'):
                s = ((r.tickets_latest + uL[0]) / (r.months_latest + uL[1])) / \
                    ((r.tickets_baseline + uB[0]) / (r.months_baseline + uB[1])) * \
                    (r.day_factor_baseline / r.day_factor_latest)
        surv.append(s)
        ok = np.isfinite(s) and np.exp(np.log(s) - stats.Z95 * r.sd_log) > 1 and s - 1 >= P.MIN_CHANGE
        note.append('' if ok else 'may reflect machines missing from the equipment list')
    c['survivor_ratio'], c['survivor_note'] = surv, note

    up = c.change_ratio >= 1 + P.MIN_CHANGE
    down = c.change_ratio <= 1 - P.MIN_CHANGE
    flag = c.eligible & (c.q_value < P.Q_CUT)
    watch = c.eligible & (c.q_value < P.WATCH_Q)
    status = np.select([flag & up & (c.survivor_note == ''), flag & down, watch & up, watch & down, c.eligible],
                       ['higher', 'lower', 'watch_higher', 'watch_lower', 'no_clear_change'], 'not_tested')
    c['status'] = status
    c.loc[(c.status == 'watch_higher') & (c.survivor_note != ''), 'not_tested_reason'] = c.survivor_note
    info = {'latest_pos': latest_pos, 'baseline_positions': base_all, 'baseline_label_positions': base_lab,
            'baseline_intended': intended, 'enough': enough_all, 'day_factor': dfacts, 'tau2': tau2,
            'tau2_facts': tau_facts, 'taxonomy_blocked_groups': sorted(blocked),
            'taxonomy_blocked_category_groups': sorted(blocked_cat | blocked_moved),
            'taxonomy_moved_groups': sorted(set(blocked_moved) - set(blocked)),
            'taxonomy_appeared': tax['appeared'], 'taxonomy_vanished': tax['vanished'],
            'taxonomy_appeared_pairs': tax['appeared_pairs'], 'taxonomy_vanished_pairs': tax['vanished_pairs'],
            'taxonomy_unmapped_pairs': tax['unmapped_pairs'],
            **guard}
    return c, info


def unmapped_guard(ctx, c, latest_pos, base_all):
    """The unmapped-share guard of the all-ticket cells (unmapped_reason): each cell's own unmapped tickets in L
    and in its pooled baseline, from its rows' unmapped_latest / _baseline (summed from the machine x period counts
    like the cell's tickets, so after MODEL_FILTER). Returns (the reason each row is held back, '' elsewhere; facts
    for W04 from the fleet's cell, the analysed population: its counts, the spans that exceeded MAX_UNMAPPED_SHARE,
    the Trouble Codes of those unmapped tickets, and all_tickets_held_back, the fleet's reason, which also holds back
    every cohort's all-ticket row)."""
    P, grid = ctx.params, ctx.grid
    where = (f'in {grid.label[latest_pos]}', f'in the baseline ({period_span(grid, base_all)})')
    fleet = (c.stratum_dim == 'fleet') & (c.issue_key == 'all')
    held = pd.Series('', index=c.index, dtype=object)
    for i, r in c[c.issue_key == 'all'].iterrows():
        held[i] = unmapped_reason(((where[0], r.unmapped_latest, r.unknown_code_latest, r.tickets_latest),
                                   (where[1], r.unmapped_baseline, r.unknown_code_baseline, r.tickets_baseline)),
                                  P.MAX_UNMAPPED_SHARE, "the fleet's" if fleet[i] else 'the')
    fl = c[fleet].iloc[0] if fleet.any() else pd.Series(dtype=object)

    def n(col):
        return int(fl[col]) if col in fl and _finite(fl[col]) else 0
    facts = {'unmapped_baseline_label': period_span(grid, base_all)}
    for span in ('latest', 'baseline'):
        facts.update({f'unmapped_tickets_{span}': n(f'unmapped_{span}'),
                      f'unknown_code_tickets_{span}': n(f'unknown_code_{span}'),
                      f'unplanned_tickets_{span}': n(f'tickets_{span}')})
    over = [span for span in ('latest', 'baseline') if unmapped_over(
        [('', facts[f'unmapped_tickets_{span}'], 0, facts[f'unplanned_tickets_{span}'])], P.MAX_UNMAPPED_SHARE)]
    positions = ([latest_pos] if 'latest' in over else []) + (list(base_all) if 'baseline' in over else [])
    known, unknown = unmapped_codes(ctx.t, set(ctx.mp.serial), grid, positions) if over else ([], [])
    facts.update(unmapped_exceeded=over, unmapped_codes_known=known, unmapped_codes_unknown=unknown,
                 all_tickets_held_back=str(held[fleet].iloc[0]) if fleet.any() else '')
    return held, facts


def per_pos(base_all, base_lab, name):
    return base_all if name == 'all' else base_lab


def _level(r):
    return None if r.stratum_dim == 'fleet' else r.stratum


def _uplift(o, m, u, um):
    with np.errstate(invalid='ignore', divide='ignore'):
        return ((o + u) / (m + um)) / (o / m) if o > 0 and m > 0 else 1.0


def add_sustained(c, prev):
    """Mark cells whose previous period was flagged (or on watch) in the same direction."""
    if prev is None or prev.empty:
        c['sustained'] = False
        c['previous_status'] = ''
        return c
    p = prev.set_index(['stratum_dim', 'stratum', 'issue_key']).status
    key = list(zip(c.stratum_dim, c.stratum, c.issue_key))
    c['previous_status'] = [p.get(k, '') for k in key]
    same_up = c.status.isin(['higher', 'watch_higher']) & c.previous_status.isin(['higher', 'watch_higher'])
    same_dn = c.status.isin(['lower', 'watch_lower']) & c.previous_status.isin(['lower', 'watch_lower'])
    c['sustained'] = same_up | same_dn
    return c


def baseline_phrase(cadence, used, intended):
    """'the previous four quarters', or 'three of the previous four quarters (those with complete Category labels)'."""
    used, intended = int(used), int(intended)
    if used <= 0:
        return 'no baseline'
    if used >= intended:
        return cadence.previous(used)
    word = NUMBER_WORDS[used] if used < len(NUMBER_WORDS) else str(used)
    return f'{word} of {cadence.previous(intended)} (those with complete Category labels)'


def _finite(v):
    try:
        return bool(np.isfinite(float(v)))
    except (TypeError, ValueError):
        return False


def sentence(r, latest_label, cadence, k):
    """Executive wording for one cell; nouns follow the cadence; never 'significant'.

    k is the number of periods in the full ('all') baseline; the row's own baseline (baseline_periods_used) can be
    smaller, because issue-level cells leave out periods whose Category labels are incomplete. A cell that was not
    tested gets its rate and the reason only, never a ratio."""
    where = '' if r.stratum_dim == 'fleet' else f' ({DIM_LABEL[r.stratum_dim].lower()} {r.stratum})'
    rate = (f'{r.rate_latest:.2f} per 100 installed machine-months in {latest_label}' if _finite(r.rate_latest)
            else f'no installed machine-months in {latest_label}')
    if r.status == 'not_tested' or not all(_finite(v) for v in (r.change_ratio, r.ci_lo, r.ci_hi)):
        why = r.not_tested_reason if isinstance(r.not_tested_reason, str) and r.not_tested_reason else 'not estimable'
        return f'{r.issue}{where}: {rate}; not tested ({why}).'
    previous = baseline_phrase(cadence, getattr(r, 'baseline_periods_used', k), k)
    pct = 100 * (r.change_ratio - 1)
    lo, hi = 100 * (r.ci_lo - 1), 100 * (r.ci_hi - 1)
    vs = f'level with {previous}' if round(abs(pct)) == 0 else \
        f'{abs(pct):.0f}% {"above" if pct > 0 else "below"} {previous}'
    interval = f'95% interval {lo:+.0f}% to {hi:+.0f}%'
    vs = f'{vs[:-1]}; {interval})' if vs.endswith(')') else f'{vs} ({interval})'    # one bracket, not two
    text = f'{r.issue}{where}: {rate}, {vs}'
    if r.status in ('higher', 'lower'):
        text += f', beyond normal {cadence.variation}: a screening flag for follow-up, not proof of a problem'
    elif r.status.startswith('watch'):
        text += ': could still be chance'
    if getattr(r, 'sustained', False):
        on_watch = str(getattr(r, 'previous_status', '')).startswith('watch')
        text += f'; also on the watch list last {cadence.noun}' if on_watch else f'; also flagged last {cadence.noun}'
    return text + '.'
