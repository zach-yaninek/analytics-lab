# Changelog

Any change to a definition (the copies in `ipa_trends/definitions/`, the request-type reference, the exposure or
interval rules) bumps the method version and must be followed by `ipa-trends reconcile` on the original files.

## 1.0.0 (2026-11, not yet released)

First release for IPA's Product & Customer Service analytics team.
- Unplanned tickets per 100 installed machine-months by request group and Category, per reporting period, by
  install cohort, product family and model.
- The rerun frequency is a free parameter: any whole number of months (quarterly by default, monthly as the
  alternative).
- Conservative time-trend call-outs (crude rate ratios adjusted for business days; account bootstrap plus
  between-period variance; one Benjamini-Hochberg correction; a 20% practical threshold; survivorship check;
  data-quality gates) and install-cohort contrasts. A cohort must form a peak against newer and older installs, also
  checked against machines of the same age once 24 months of history exist. The newest cohort with enough expected
  tickets is compared with the rest of the fleet and with machines of the same age, and newer, still-filling cohorts
  are shown but not compared.
- Outputs: CSV tables with a stable dashboard key, PNG charts, a self-contained HTML report, a PDF report, email
  text and a manifest; a privacy scan of everything before publication.
- Reconciliation against the committed analysis (fleet, age, family, model, request-type, band, halves, monthly,
  install-cohort and install-year numbers).

### Changes from the independent review (before release)

Nothing had been released, so the version stays 1.0.0. No copied definition, request-type reference, exposure rule
or rate-interval rule (group_rates) changed, so the method version stays 1.0, `rates.csv` is unchanged and the
reconciliation targets are unchanged. The change-ratio intervals in `changes.csv` do change, through the τ² estimate
below.

These method rules changed (`METHOD.md` gives each in full):
- **Install cohorts** (§5): positions are chosen per issue. The newest cohort is the newest with at least 10 expected
  tickets for the issue; the cohorts after it are 'too new' (shown, never compared). A cohort whose newer installs
  would expect fewer than 40 tickets is compared like the newest one (rest of the fleet and same age), so a problem
  on last year's installs is not lost when this year's cohort becomes testable. An interior cohort's peak must
  also be at least 1.25× machines of the same age in other cohorts once the final history spans 24 months (before,
  the same-age ratio decided only for the newest cohort). Each row is worded over its own window.
- **Taxonomy gate** (§6): a Category that appeared or vanished between the baseline and the latest period holds back
  the Category-level tests of its groups, which stay tested (new warning W27, which names them; when the new names
  are unmapped, W04 covers it). W04's fix now points to
  `CATEGORY_ALIASES`; `REQUEST_TYPES_LOCAL` is for genuinely new combinations only.
- **Between-period variance τ²** (§6): residuals are winsorised at ±3 total standard deviations (sampling plus
  between-period), iterated, instead of ±3 sampling standard deviations; series broken by a Category that appeared or
  vanished are left out.
- **Cells with no tickets in the latest period** (§6): the published ratio is the continuity-corrected one, inside
  its interval; a cell with nothing expected has no ratio.
- **Baselines with incomplete Category labels** (§6): each change is worded from its own baseline ('three of the
  previous four quarters (those with complete Category labels)'), and `changes.csv` names each row's baseline
  periods (`baseline_labels`, `baseline_set`). An untested cell's sentence gives only its rate and the reason.
- **Explicit periods** (§2): with `PERIOD_EDGES` the wording says 'period', and the baseline counts the explicit
  periods that start in `BASELINE_MONTHS`.
- **Next runs** (§2) are counted from the export date, never on or before it; a period already due but still
  provisional is listed as needing a newer export; a back-run names no next run.
- **W26** (§7, closed-only export) looks at the tickets opened in the 14 days before the export date, over every case
  row whatever `DATA_END` says, and is not judged with fewer than 30 of them.
- **Privacy scan** (§11): only trusted words (the package's own and the request-type labels) exempt a one-word real
  string; labels from the data are scanned, so a city typed into the Model column stops publication. New parameter
  `PRIVACY_ALLOW` for genuine collisions (never an account name or an identifier, letters included). The
  executed-notebook scan uses the same words, and the notebook `--engine notebook` files (in `runs/` or beside a
  failure record) leaves out the injected parameter values.

Fixes from the reconciliation on the original files and its review:
- **Unmapped tickets (R7):** with nothing unmapped, as in IPA's reference export, every unplanned ticket was counted
  as unmapped (W04 fired and reconciliation item R7 failed, 1,611 of 1,612). The count now comes from the unmapped
  rows only.
- **Missing months (W03):** a month with no case rows inside the export's window now counts as incomplete; before,
  only months with some rows were checked, so a missing month could be published as final with no tickets.
- **One publication at a time:** runs publishing into one `OUTPUT_DIR` take turns (`.publish.lock`), and the folders
  used while `latest/` is replaced have names of their own (`latest.new-<id>/`, `latest.old-<id>/`).
- **Rerun key:** `--only-if-new` also reruns when an equipment list's snapshot date, the contents of
  `REQUEST_TYPES_LOCAL`, or (without a workbook 'created' stamp) the export file's date changes.
- **Export date:** the workbook's 'created' stamp is read from the file itself; openpyxl reported the current time
  for a workbook without one, so the run's own date became the export date instead of the file's date.
- **Executed notebook:** its scan reads every cell, output and metadata value the filed copy keeps, and the copy
  drops papermill's metadata (which repeats the parameter values).

Fixes from the second pull-request review:
- **Renamed planned-work codes:** a planned-work Trouble Code written another way ('Preventive Maintenance' for
  'Preventative Maintenance', or another case, spacing or punctuation) is read as that code before the copied views
  run, and W28 counts the rows. Before, such tickets counted as unplanned: with planned work as common as unplanned
  tickets, the fleet ratio went from 1.08 to 2.06, a false flag in a run marked ready to distribute. New parameter
  `TROUBLE_CODE_ALIASES` maps any other renamed code. When the fleet's own unmapped tickets exceed
  `MAX_UNMAPPED_SHARE` of its unplanned tickets, in the latest period or in its baseline, W04 is blocking and neither
  the fleet's all-ticket change nor any cohort difference in all tickets is tested. Reconciliation item R7 counts the
  respelt planned-work codes, which must be 0 for the original files (the original analysis read codes as written).
- **Unmapped tickets, cell by cell:** an all-ticket cell (the fleet's or a breakdown's) whose own unmapped tickets
  exceed `MAX_UNMAPPED_SHARE` of its unplanned tickets in the latest period, or in its baseline, is not tested, nor is
  a cohort's all-ticket comparison whose own unmapped tickets exceed it over its window. They are counted on the
  analysed population, after `MODEL_FILTER`. Before, one share of the latest period over every serial in the export
  decided, so a planned-work code renamed on one model only, or in the baseline year only, held nothing back: on a
  null fixture, that model was flagged 1.74x higher (with `MODEL_FILTER` on it), or the 2019 installs 0.38x lower,
  each in a run marked ready. W04 names the period and the counts, and says whether the unmapped tickets are under a
  Trouble Code the reference knows (new Categories: its fix starts with `CATEGORY_ALIASES`) or under one it does not
  know (`TROUBLE_CODE_ALIASES` first). It used to blame a renamed Trouble Code for a split Category.
- **Cancelled and duplicate cases written another way:** the Categories 'Cancelled Request' and 'Duplicate Case',
  which the copied views leave out, are read through the same spelling rule as the planned-work codes ('Canceled
  Request', 'Duplicate case'), so such cases no longer count as unplanned tickets; W28 counts them with their Trouble
  Codes. W28 shows each written form with the characters that do not show (a non-breaking or doubled space) written
  out, and counts rows that `TROUBLE_CODE_ALIASES` or `CATEGORY_ALIASES` mapped apart from respelt ones.
- **Edge months (W03):** the first or last month of the window is checked when the window covers it whole
  (`DATA_START` on its first day, `DATA_END` on its last). Before, both were skipped, so a declared full quarter
  without its last month went out final, with a false fall of about 30%.
- **Gaps at the window's ends (W03):** W03 also blocks when the case rows stop well before `DATA_END` (or start well
  after `DATA_START`): when the business days in between take at least 5% of a period the window covers whole and
  would hold at least 30 rows at the recent usual rate, so a day or two missing from a quarter does not block.
  Weekends and US federal holidays count for nothing. Before, a quarter cut after September 9 (about a quarter of a
  usual month's rows, over the 20% bar) went out ready with a false fleet fall of 20%, and so did an empty, partly
  covered last month (monthly periods from the 15th, or 4-4-5 edges ending on the 26th: false falls of 53% and 24%).
- **Cohort taxonomy gate:** cohort comparisons are held back where the taxonomy may have changed: every level of a
  group that unmapped combinations block, the Categories the time-trend gate names (one that appeared or vanished),
  the unmapped Categories themselves where they block a group's Category level (a new name that takes over step by
  step never appears), and a Category whose fleet series starts or stops within the history. Before, a renamed
  Category called out 2026 installs at 17.5 times machines of the same age. Unlike the time trend, the gate does not
  hold back the other Categories of a named Category's group: doing so hid the planted Touchscreen 2022-23 call-out
  whenever another Electronics Category was split. The window before is held back by its own comparison's gate, so
  'also last window' agrees with the run that published it. W27 names the Categories held back, the cohort chart gives
  a possible taxonomy change among the reasons a cohort was not tested, and the report names the broken series.
- **Runs not ready to distribute** (a blocking warning, such as a missing month, or no final period) are published
  to `runs/<run_id>/` only, and `latest/`, which the dashboard and a Power Automate flow read, keeps the last ready
  run; before, such a run replaced `latest/rates_final.csv`. The manifest (`replaces_latest`, `latest_note`), the
  console, the notebook and the email say so. `--only-if-new` compares with `latest/`, so such a run runs again.
  A run with no final period stopped with E99 when the report was on (the default); it is now published this way.
- **Account names in the privacy scan:** account names count from one character (a three-letter name typed into the
  title was published), and one made only of digits is compared as a number. Three kinds are left out, as the scan
  cannot tell them apart from the package's own text: a one-word name of one to three characters that is one of the
  package's exempt short words (an account named IPA, which the default title and file patterns hold; not a word that
  only its code holds, so an account named Abc or BH is looked for), a number of one to three digits (an Account Name
  cell holding 0, which charts show as an axis value), and a name made only of a year or another generated format
  (2019); the manifest counts each kind, never the names. The exempt short words are a fixed list,
  `privacy.OUTPUT_SHORT_WORDS`, measured in the outputs of the runs the tests publish, plus sets derived from the code
  (warning codes, cadence codes, ratios, the number words of the cadence phrases, the letters of the date formats).
  `[no account]`, the label for machines listed without an Account Name, is not taken for a name (such a list always
  stopped with P01).
- **Names that hold a year:** names are matched on the text as written, so a name that holds a year or another
  generated number keeps it ('Fake Memorial Hospital 2017', 'Store #2045', '24M Fake Health Care'). Before, years,
  cadence codes and timestamps were masked out of every output before matching, so such a name typed into the title
  or shown in a table cell was published with no hit, and an account named 2019 was dropped without being counted.
  Digit identifiers (serials, case numbers, numeric account names) are still matched with those formats masked.
  Cities, locations and notes made only of words the package writes, numbers and dates (a notes cell 2026-01-01,
  2026 Q3 or Training 2016) are not looked for, as they would match the outputs' dates, labels and sentences now
  that years are kept; an account named like a date (2026-01-01) is left out like 2019 and counted.
- **Accents, character width and other scripts:** names and outputs are folded the same way before matching:
  compatibility forms to plain ones (full-width ＢＨ to BH), accents removed and letter case folded. Before, an account
  named Lévis shown as Levis, a name stored in decomposed form or ＢＨ was published with no hit, and Allé was left out
  as the short word all. The rule for names of one to three characters now applies to the folded name. A name in
  another script (Cyrillic, Chinese) is matched as a substring of the folded text; before, a Chinese name was dropped
  from the scan.
- **Short words the package writes:** an account named like a short word that some runs write stopped those runs with
  P01, as the exempt list missed it: an account named MIT stopped every run where W09 fired (its fix named the MIT
  team), one named Six every 2-month run ('the previous six two-month periods'), and accounts named Ten, Off, Way or
  Nor stopped the runs that write those words. W09's fix no longer names a team, and two report sentences say 'charts
  are disabled' and 'for example' instead. The number words of the cadence phrases and the letters of the date
  formats W13 names are now derived from the code, and nor, us, way, png, inf and nan were added to the list. A unit
  test reads every warning's text, every cadence's phrases and the notebook's own text, and fails on a short word
  that is not exempt.
- **Short-word check in the test suite:** `tests/run_tests.py` checks every run that its sections 5 and 5a publish.
  Before, it checked section 5's first run only (and a monthly one without `--quick`), so the runs that write 'off'
  (the report without charts) passed. Section 5a publishes runs at 2 months, monthly with `BASELINE_MONTHS` 6 and 10,
  with `STRATIFY_BY` without `install_cohort`, and on an export that fires W09, W13, W27 and W28. The notebook runs
  are also checked on the tables, manifest and report they publish, which the kernel scans in another process that
  the check could not see.
- **Publication lock:** an operating-system lock on `.publish.lock`, released when the run ends, replaces a lock file
  that was deleted once it looked stale: two runs that found an old one could both delete it and publish at the same
  time. The file is never deleted. It is created writable by everyone the umask allows, and a run that may only read
  it (another user created it) still takes the lock.
- **Shared output folders** (Linux, macOS): a copy of `latest/` left by an earlier run that this run cannot delete (a
  file in it is open, or another user account owns it) is named in a note and left for a later run; before, every later
  run stopped with E30 while it was there, and `latest/` stayed as it was. The note judges each copy by its own owner
  while the publication lock is held, and leaves out a copy that the next run has deleted by then. A folder that another
  account owns and this one may not write stops the run with an E30 that names it, instead of blaming Excel or OneDrive.
  This now covers `OUTPUT_DIR` itself, when the lock file (the first thing a run writes there) cannot be created, and
  the folder above a missing `OUTPUT_DIR`, which until now still blamed Excel or OneDrive (or, when this account may not
  even open that folder, stopped the run with E99); an `OUTPUT_DIR` below a folder this account may not open says so,
  and an `OUTPUT_DIR` that is a symlink is judged by the owner of the folder it points to, not of the link, which also
  blamed Excel or OneDrive. With `--only-if-new`, the check of the latest run stopped such a run with E99 too; it now
  runs, and publishing stops it with that E30. Everyone who publishes to one `OUTPUT_DIR` needs to open every folder
  above it and write access to what the others' runs create (one group with umask 002, a scheduled job's included, or
  default ACLs: README, Outputs and Scheduling).
- **Sticky bit on a shared output folder:** with the sticky bit (`chmod +t`), only the account that created `latest/`
  (or the folder's owner) may move it. The E30 now names the sticky bit and says to clear it (`chmod -t`), and so does
  the note for a copy of `latest/` that the bit keeps. Before, the E30 gave the group and umask advice that these
  users already followed, and once a manual run had published first, every scheduled run stopped.
- **Copies of `latest/` made by hand** (`latest.old/`, `latest.new_backup/`) are kept: only the package's own
  copies (`latest.new-<id>/`, `latest.old-<id>/`) are deleted or named in a note. Before, every folder whose name
  began with latest.new or latest.old was deleted.
- **`PERIOD_EDGES` inside the data window:** edges that start after the data begin, or end before the export's last
  ticket, leave out the tickets and the machine-months outside them, and W25 now says so and how to keep them. Before,
  the runtime check compared the months inside the periods with the whole window's and stopped the run with C01 ('report
  this to the MIT team'). Without `PERIOD_EDGES` the check still compares with the whole window, so a grid that misses a
  day of it stops the run. With `PERIOD_EDGES`, W15 (too few baseline periods) says to add edges before the first one.
  W07 for an equipment list much newer than the case data says to use the list dated nearest the end of the case data
  (`DATA_END`, when it is set), not the one from the export date.
- **Images in the executed notebook:** the copy `--engine notebook` files keeps only what its privacy scan reads.
  Cell attachments, images (SVG included), PDFs, JavaScript, widget views and their saved state, `data:` URIs and
  inline SVG drawings are left out, each output that loses one showing a short note; the run's charts are in its
  `charts/` folder. Before, an account name shown in a Markdown attachment or an SVG output was published with no
  scan hit. The scan also reads SVG text, attachments and output metadata, should a notebook still hold them.
- **Names as displayed in the executed notebook:** its scan also reads each text as it is displayed: character
  references decoded (`&amp;`, `&#39;`), tags replaced by a space or, for inline tags and Markdown emphasis,
  removed, and ANSI colour codes stripped. Before, an account name with '&' shown with `HTML(df.to_html())`, or
  account names as chart labels wrapped with `<br>`, were filed and published with no scan hit.
- **Ordinary text in the executed notebook's copy:** an `<svg>` mentioned in Markdown code, console output or an
  error message is kept (Markdown code where no markup before it in the cell could make a renderer read it as
  HTML), and an `<svg>` that is not closed loses only its start tag; before, the rest of the cell
  or output went with it, and a `data:` URI in an error message was cut out. An output that loses an image keeps
  its readable plain text (`Eq(x, 2)`), with the note after it. A `data:` URI or SVG written with character
  references in an attribute (`src="&#100;ata:..."`, an iframe's `srcdoc`), which a browser decodes, is now
  left out too.
- **Parameters set by a magic or by `exec`:** with `--engine notebook`, `--only-if-new` never skips a notebook with
  another cell that runs a magic other than `%matplotlib`, `%load_ext`, `%autoreload` and `%config`, or uses
  `exec`, `eval`, `globals`, `locals`, `vars`, `setattr`, `__import__` or `get_ipython` (also under another name:
  `run = exec`; `config.collect(globals())` only reads), or reaches the notebook's namespace through `__main__`
  (`__main__.N_BOOT = 400`), `builtins`, a `__dict__` or a frame's globals. Before, after a quarterly run, a cell
  with `%run monthly_params.py` was skipped and the quarterly result kept. A module imported under an ALL-CAPS
  name, which stops the notebook (E22), is not skipped either.
- **`--only-if-new` with `--engine notebook`** compares the parameters the notebook will run with: its parameters
  cell, overlaid with the parameter file and `--set`. Before, it compared the command line's parameters only, so
  after a quarterly run, a cell edited to monthly was skipped and the quarterly result kept. A cell whose values
  cannot be read without running it (a value that is not a literal, a parameter set in another cell) is never
  skipped.

Other changes:
- **Failure handling:** a run that stops leaves `OUTPUT_DIR/failed/<stamp>/error.txt` (code, stage, exit code),
  except inside a git repository that does not ignore `OUTPUT_DIR`; exit codes follow the error class (1 C01/P01,
  2 E01-E31, 3 E99); an unexpected error's traceback goes to a private log only you can read; `latest/` is replaced
  as a whole, so a locked file (E30) leaves it as it was. The tests simulate Windows file locks; the swap has not yet
  been tried on Windows or on a SharePoint-synced folder.
- **Notebook engine:** `ipa-trends run --engine notebook` passes `BASE_DIR` to the notebook, scans the executed
  notebook before publishing, files it under its own run, and exits with the code of the error the notebook stopped
  on. Back-runs leave `latest/` unchanged with either engine, and the notebook says so.
- **Parameters:** a name in the wrong case stops the run (E22) with the right spelling; a name left from an earlier
  Run All gets a Restart & Run All hint; a relative `--params` path is also looked for in the trends folder; a
  malformed YAML or JSON file is E22 with the line and column (was E99); `LATEST_PERIOD` accepts a start date;
  `--set` keeps text values as typed.
- **Report:** `HISTORY_MONTHS` now limits the time charts. `data_quality.png` uses the run's blank-Category limit.
  `changes.png` lists fleet-level flags first and keeps each flagged direction. 'Not flagged' replaces 'No clear
  change', and titles say when changes with intervals excluding no change could still be chance. The cohort rule text
  matches the rule above and says whether the run's history is long enough. Sustained watch items read 'also on the
  watch list last quarter'. The request-group definition and the Category scope are corrected.
- **Reconciliation:** `reconcile --deep` compares missing age bands (machines without exposure) as equal; the
  summary names the targets whose intervals were compared (R2, R3), and the docs say that `ag_install_pooled.csv`'s
  intervals were made with another rule and are not compared.
- **Docs:** setup and scheduling commands that work as written on Windows and on macOS and Linux; `.gitignore` covers
  executed notebooks, `.venv/` and logs.
