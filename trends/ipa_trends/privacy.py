"""Privacy scan of everything a run publishes.

Real strings (ticket and list account names, serials, case numbers, and the equipment list's address, city, zip, phone,
location and credentialing columns) are collected in memory during the run and compared with every output: tables, the
manifest, chart text, the report, the email text and an executed notebook. Both sides are folded the same way first
(fold: fullwidth and other compatibility forms to plain ones, accents dropped, case folded), so a name typed without
its accents is found. Text names are compared as normalised word n-grams of the folded text with the copied
fleet_exposure.text_leaks, years and other generated formats included, so a name holding a year keeps it
('Store #2045', 'Hospital 2017'). Digit identifiers are compared as whole cells and as 4+-digit tokens of the
text with the generated formats (years, cadence codes such as 36M, timestamps, hexadecimal hashes) masked, so these
cannot collide with a real number. A name that keeps letters of another script once folded is compared as a substring
of the folded text, whitespace collapsed. Account names count from one character (a fully numeric one as a digit
identifier), with three exceptions that the scan cannot tell apart from what the package writes itself: a number of one
to three digits, a one-word name of one to three characters (as folded) that is one of the package's exempt short words
(account_safe_words: a fixed list of the short words its outputs hold, OUTPUT_SHORT_WORDS, and sets derived from its
code; 'IPA', 'All', 'Q3'), and a name made only of generated formats ('2019', 'FY2026', '36M'). The manifest counts the
names each exception leaves out. Other text (cities, locations, notes, serials with letters) counts from four
characters, and not when it is only digits or only generated formats, so short words, plain numbers and dates do not
collide with ordinary text. The equipment list's address, city, location and notes do not count either when every word
of them is a trusted word, a number or a generated format ('Main Floor', '2026-01-01', 'Training 2016': plain_text),
as the package writes such words side by side in its dates, labels and sentences. A hit stops publication; only field
names and counts are reported.

A one-word real string that is also a trusted word (one the package writes itself, or a request-type label) is not
counted on its own. Trusted words never come from the data: models, families, Categories and trouble codes outside
the reference are scanned like any other text, so a city typed into the Model column stops publication.
"""
import ast
import collections
import functools
import hashlib
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

from .cadence import NUMBER_WORDS
from .definitions import fleet_exposure_copy as FX
from .inputs import DATE_FORMATS, NO_ACCOUNT

PACKAGE_DIR = Path(__file__).resolve().parent
REQUEST_TYPES = PACKAGE_DIR / 'definitions' / 'request_types_v0.csv'
REQUEST_TYPE_COLUMNS = ('trouble_code', 'category', 'group')
HEX = re.compile(r'\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{8,64}\b')
YEAR = re.compile(r'\b(?:FY)?(?:19|20)\d{2}\b')
TIMESTAMP = re.compile(r'\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\b')
CADENCE_CODE = re.compile(r'\b\d+M\b')
GENERATED = [HEX, YEAR, TIMESTAMP, CADENCE_CODE]
# A real string made of nothing but these, in any letter case ('2019', 'FY2026', '36m', '2026-01-01'), cannot be told
# apart from the years, dates, timestamps and cadence codes the package writes (like_generated): timestamps and ISO
# dates first, before the years inside them are masked. Hexadecimal hashes are not among them: the package's are
# digests, which a real string (a serial such as 'a1b2c3d4e5') equals only by leaking into an output.
LABEL_FORMATS = [TIMESTAMP, re.compile(r'\b\d{4}-\d{2}(?:-\d{2})?\b'), YEAR, CADENCE_CODE]
# A word of a generated format as fleet_exposure.norm leaves it: a number ('2026', the 01 of 2026-01-01), a fiscal year
# ('fy2026'), a cadence code ('36m') or a ratio ('25x')
GENERATED_WORD = re.compile(r'(?:fy)?\d+[mx]?')
# Latin letters that NFKD keeps whole, folded to the letters they are typed as when the marks are left out (Łódź, Lodz)
LATIN_LETTERS = str.maketrans({'æ': 'ae', 'œ': 'oe', 'ø': 'o', 'ð': 'd', 'þ': 'th', 'đ': 'd', 'ħ': 'h', 'ı': 'i',
                               'ł': 'l', 'ŧ': 't'})
# Signs that NFKC spells with letters, which would glue them to the name ('Acme™' to acmetm): read as a space
SPELT_SIGNS = str.maketrans({'™': ' ', '℠': ' '})
# The words of one to three characters the package itself writes into its outputs, as the scan reads them (tables,
# manifest, report, email, charts and the executed notebook): the words of its sentences and headings, period labels,
# file names, the manifest's keys and the notebook's code. A fixed list, measured on the synthetic fixture in the runs
# tests/run_tests.py publishes (sections 5 and 5a, and the notebook runs of section 7, read from their files; it fails
# when one of them writes another short word of the package's), with the words of texts found by reading the code:
# W04's nor, W12's US, W28's way, the png of a chart's file name, and the inf and nan that Python writes for a value
# that is not finite. account_safe_words adds sets derived from the code, and test_units reads every warning's text,
# the phrases of every cadence and the notebook's own text for any other short word. Neither covers a text that only a
# configuration no test runs writes, nor a short word in a value filled in at run time (DATE_FORMAT as the analyst set
# it). A one-word account name of one to three characters that is one of these is not looked for: the scan cannot tell
# it apart from the package's own text, and an account named IPA, All or Q3 would stop every run.
OUTPUT_SHORT_WORDS = frozenset('''
    a add age all an and any are as at be but by can cut day due end few fix for go had has if in is it its key lag
    log map max may min mix new no non nor not of old on one or out own per pos pre raw row run see set so the to too
    top two up us use vs was way yes yet d n p q s x
    jan feb mar apr may jun jul aug sep oct nov dec q1 q2 q3 q4 h1 h2 fy
    csv pdf png df dir id ipa tz md txt
    cwd how nb str sys you
    inf nan
'''.split())


def nfkc(text):
    """NFKC: fullwidth and other compatibility forms to plain ones (ＢＨ to BH, ４０９１７ to 40917), with the signs it
    would spell with letters read as a space (SPELT_SIGNS)."""
    return unicodedata.normalize('NFKC', str(text).translate(SPELT_SIGNS))


def fold(text):
    """A string as the scan compares it: NFKC (nfkc), then NFKD without its combining marks (accents dropped, whether
    the name is stored composed or decomposed), case-folded, with the Latin letters that NFKD keeps whole folded too
    (LATIN_LETTERS). Real strings and outputs are folded the same way before the verbatim fleet_exposure.norm reads
    them, which keeps only a-z and 0-9."""
    s = str(text)
    if s.isascii():
        return s.lower()
    s = unicodedata.normalize('NFKD', nfkc(s))
    return ''.join(c for c in s if not unicodedata.combining(c)).casefold().translate(LATIN_LETTERS)


def name_key(text):
    """The normalised words of a folded string, as text names are matched: letters a-z and digits, anything else read
    as a space ('Store #2045' reads store 2045)."""
    return FX.norm(fold(text))


def other_script(text):
    """True when a string keeps a letter outside a-z once folded (another script, alone or mixed with Latin letters:
    'ВН', '架空記念病院'). fleet_exposure.norm would drop such letters, so the name is matched as a substring of the
    folded text instead (collapsed)."""
    return any(unicodedata.category(c) in ('Lu', 'Ll', 'Lt', 'Lo') and not 'a' <= c <= 'z' for c in fold(text))


def collapsed(text):
    """A folded string with its whitespace collapsed: how a name in another script is matched."""
    return ' '.join(fold(text).split())


def like_generated(text):
    """True when nothing is left of a string once the generated formats are masked, in any letter case ('2019',
    'FY2026', '36m', '#2019', '2026-01-01'): the scan cannot tell it apart from a year, a date, a timestamp or a cadence
    code the package writes. A string with anything else ('Store #2045', 'Hospital 2017') keeps its year and is matched
    whole."""
    s = nfkc(text).upper()
    for pat in LABEL_FORMATS:
        s = pat.sub(' ', s)
    return not any(c.isalnum() for c in s)


def _texts(strings):
    """(normalised words, names in another script) of real strings that are not account names: four characters or
    more and not only digits, so short words and plain numbers do not collide with ordinary text. A string made only
    of generated formats (a location 'FY2026') is dropped without a count."""
    words, script = set(), set()
    for s in strings:
        if like_generated(s):
            continue
        n, into = (collapsed(s), script) if other_script(s) else (name_key(s), words)
        if len(n) >= 4 and not n.isdigit():
            into.add(n)
    return words, script


def plain_text(t, generic):
    """True when every word of a normalised real string is a trusted word the package can write (`generic`: the
    trusted vocabulary without the words only docstrings hold, and the exempt short words), a number or a generated
    format ('main floor', '2026 01 01', 'training 2016', 'sep 2026'). The package writes such words side by side in its
    dates, period and cohort labels and sentences, so for_outputs does not look for the equipment list's address, city,
    location or notes when they are plain text; account names and identifiers are looked for all the same."""
    return all(w in generic or GENERATED_WORD.fullmatch(w) for w in t.split())


def real_sets(names, ids, cases, private):
    """followups.real_sets for the run's own inputs: {'text', 'digit', 'script', 'max_words', 'accounts', 'ids',
    'labels', 'short_numbers'} (never written). `names` are account names; private['text'] adds the equipment list's
    address, city, location and notes. Strings are compared folded (fold).

    Account names count from one character: a fully numeric one is a digit identifier (whole cells, and tokens of four
    or more digits), a name that keeps letters of another script once folded is matched as a substring ('script'), any
    other one a text name matched on whole normalised words (so 'Abc' matches the word abc only), a year or any other
    number in it included ('Store #2045'). An account name that is a number of one to three digits ('0', '12', '#12')
    is left out and only counted in 'short_numbers' (distinct numbers): counts, tick labels and axis values hold such
    numbers anyway, so the scan cannot tell it apart from them. An account name made only of generated formats ('2019',
    'FY2026', '36M': like_generated) is left out too, and 'labels' keeps its normalised form for for_outputs to count.
    for_outputs leaves out a one-word name of one to three characters (as folded) that is one of the package's exempt
    short words (account_safe_words). The other strings keep the filters that stop short words and plain numbers
    colliding with ordinary text: four characters or more, not only digits (nor only generated formats: _texts). The
    package's own label for a blank Account Name ('[no account]') is not a name."""
    names = {nfkc(n).strip() for n in names if pd.notna(n) and n and str(n) != NO_ACCOUNT} - {''}
    script = {n for n in names if other_script(n)}
    short_numbers = {a for a in map(name_key, names - script) if a.isdigit() and len(a) <= 3}
    names = {n for n in names - script if name_key(n) not in short_numbers}
    labels = {n for n in names if like_generated(n)}
    numeric = {n for n in names - labels if n.isdigit()}
    accounts = {a for a in map(name_key, names - labels - numeric) if a}
    script = set(map(collapsed, script))
    ids = {nfkc(i) for i in [*ids, *cases] if i} | set(map(nfkc, private.get('digit', set())))
    serials, serial_script = _texts({i for i in ids if not i.isdigit()})
    others, other_script_names = _texts(set(private.get('text', set())))
    text = accounts | others | serials
    digit = numeric | {i for i in ids if i.isdigit()} | {re.sub(r'\D', '', i) for i in ids
                                                         if len(re.sub(r'\D', '', i)) >= 7}
    return {'text': text, 'digit': digit, 'script': script | serial_script | other_script_names,
            'max_words': max((len(t.split()) for t in text), default=1), 'accounts': accounts | numeric | script,
            'ids': serials | serial_script, 'labels': set(map(name_key, labels)), 'short_numbers': len(short_numbers)}


# package_words reads docstrings too, and its words are trusted (trusted_vocabulary): the example names in this
# module's docstrings use words the package holds anyway, so that none of them exempts a one-word city or location.
@functools.lru_cache(maxsize=1)
def package_words():
    """Every word of every string literal in the package's modules (definitions/ included), folded and normalised as
    the scan reads outputs. Generated period and install-cohort labels are made of these words (the month names, FY,
    Q, H, Before, From, Unknown) and of years and numbers, which the scan masks or never holds as names."""
    words = set()
    for p in sorted(PACKAGE_DIR.rglob('*.py')):
        for node in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                words.update(name_key(node.value).split())
    return frozenset(words)


@functools.lru_cache(maxsize=1)
def written_words():
    """package_words without docstrings: the words of the string literals the package can write into an output (its
    labels, sentences, file names and keys). plain_text uses these, so a word that only a docstring holds (one in an
    example) never makes a real string plain text."""
    words = set()
    for p in sorted(PACKAGE_DIR.rglob('*.py')):
        tree = ast.parse(p.read_text(encoding='utf-8'))
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)
                and isinstance(n.body[0].value.value, str)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                words.update(name_key(node.value).split())
    return frozenset(words)


def request_type_words(path):
    """Words of the trouble codes, Categories and request groups of a request-type file (the v0 reference or
    REQUEST_TYPES_LOCAL). A file that cannot be read adds nothing, which only makes the scan stricter."""
    try:
        ref = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (OSError, ValueError):
        return set()
    return {w for c in REQUEST_TYPE_COLUMNS if c in ref.columns for v in ref[c] for w in name_key(v).split()}


@functools.lru_cache(maxsize=1)
def account_safe_words():
    """The words a one-word account name of one to three characters may equal without being looked for: a fixed list of
    the short words the package writes into its outputs (OUTPUT_SHORT_WORDS) and sets derived from its code: the
    warning and error codes it defines (W04), cadence codes (3M), the ratios of its sentences (the 5x of 2.5x), the
    number words of its cadence phrases (the six of 'the previous six two-month periods'), the words of the date
    formats W13 names (the m, d and y of %m/%d/%Y) and the words of the v0 request-type reference. Never the other
    words of its docstrings, patterns, identifiers and console messages, which no output holds (an account named 'Abc'
    or 'BH' is looked for), nor the words of REQUEST_TYPES_LOCAL, whose Categories the analyst copies from the export
    and may name a customer."""
    codes = {w for w in package_words() if re.fullmatch(r'[wep]\d\d', w)}
    cadence = {f'{n}m' for n in range(1, 25)}
    ratios = {f'{n}x' for n in range(100)}
    numbers = {w for w in NUMBER_WORDS if len(w) <= 3}
    date_formats = {w for f in DATE_FORMATS for w in name_key(f).split()}
    return frozenset(OUTPUT_SHORT_WORDS | codes | cadence | ratios | numbers | date_formats
                     | request_type_words(REQUEST_TYPES))


def trusted_vocabulary(params=None):
    """The words a one-word real string may equal without counting as a hit on its own, from trusted sources only:
    the package's own literals (and with them the words of generated period and cohort labels), the request-type
    reference and REQUEST_TYPES_LOCAL. Labels taken from the data (models, families, Categories and trouble codes
    outside the reference, service statuses, countries) never add words."""
    words = set(package_words()) | request_type_words(REQUEST_TYPES)
    local = getattr(params, 'REQUEST_TYPES_LOCAL', None)
    if local:
        words |= request_type_words(params.path(local))
    return words


def for_outputs(real, vocab, allow=()):
    """The real strings to scan generated outputs for. A one-word real string that is a trusted word (a hospital city
    named Normal or Orange, say) is not counted on its own, and every multi-word name (an account, an address) is
    matched in full. Account names count unless they are a one-word name of one to three characters that is one of the
    package's exempt short words (account_safe_words: an account named IPA, All or Q3), or a name made only of generated
    formats ('2019', 'FY2026', '36M'): the scan cannot tell either apart from the package's own text. Any other account
    name counts, however short ('Abc', 'BH'), and so does one in another script. `allow` (PRIVACY_ALLOW) names
    strings that may be published although a real field holds them too, such as a model named like a city; it never
    covers an account name or an identifier (a serial or case number, letters included). A one-word identifier that is
    itself a trusted word (a placeholder serial 'UNKNOWN') is exempt like any other trusted word: the labels hold that
    word anyway. The equipment list's address, city, location and notes are not looked for when every word of them is a
    trusted word that the package can write (not one only its docstrings hold), a number or a generated format
    (plain_text: a notes cell '2026-01-01' or 'Training 2016' cannot be told apart from the dates, labels and sentences
    the package writes). 'left_out' counts the account names the scan does not look for (never the names): short
    trusted words, the numbers of one to three digits real_sets left out, and the names like generated labels."""
    accounts, ids, labels = real.get('accounts', set()), real.get('ids', set()), real.get('labels', set())
    words = {a for a in accounts | labels if len(a) <= 3 and ' ' not in a and a in account_safe_words()}
    allow = ({name_key(a) for a in allow or ()} | {collapsed(a) for a in allow or ()}) - accounts - ids
    vocab = set(vocab)                 # for plain_text: of the package's words, only those it can write
    generic = (vocab - package_words()) | (vocab & written_words()) | account_safe_words()

    def counted(t):
        if t in accounts:
            return True
        if t in allow:
            return False
        if t in ids:                   # a serial, zip or phone: only a one-word trusted word is exempt
            return ' ' in t or t not in vocab
        return not plain_text(t, generic)
    text = {t for t in real['text'] - words if counted(t)}
    script = {t for t in real.get('script', set()) if t in accounts or t not in allow}
    return {'text': text, 'digit': real['digit'], 'script': script,
            'max_words': max((len(t.split()) for t in text), default=1),
            'left_out': {'short_trusted_words': len(words), 'short_numbers': real.get('short_numbers', 0),
                         'like_generated_labels': len(labels - words)}}


def output_strings(real, params):
    """The real strings every output scan looks for: the published files and an executed notebook use this one
    builder, so both exempt exactly the same words (the trusted vocabulary and PRIVACY_ALLOW)."""
    return for_outputs(real, trusted_vocabulary(params), getattr(params, 'PRIVACY_ALLOW', None) or ())


def mask(text):
    s = str(text)
    for pat in GENERATED:
        s = pat.sub(' ', s)
    return s


def leaks(txt, real):
    """{column: hits} for the text columns of `txt`: how many distinct real strings each column holds, with the copied
    fleet_exposure.text_leaks read twice. Text names are matched on the whole words of the folded text, generated
    formats included (a name holding a year keeps it); digit identifiers on the text with the generated formats masked
    (whole cells, and tokens of four or more digits), so a year, a cadence code or a run id's hash is never read as
    one. Names in another script are matched as substrings of the folded text, whitespace collapsed."""
    def each(f):
        return pd.DataFrame({c: txt[c].map(lambda v: f(v) if isinstance(v, str) else v) for c in txt.columns})
    found = collections.Counter(FX.text_leaks(each(fold), {'text': real['text'], 'digit': set(),
                                                           'max_words': real['max_words']}))
    found.update(FX.text_leaks(each(lambda v: mask(nfkc(v))),
                               {'text': set(), 'digit': real['digit'], 'max_words': 1}))
    script = real.get('script') or set()
    if script:
        for c in txt.columns:
            shown = {collapsed(v) for v in txt[c].dropna().astype(str).unique()}
            found[c] += sum(any(s in t for t in shown) for s in script)
    return {c: n for c, n in found.items() if n}


def scan_frame(df, real, name):
    """{f'{name}.{column}': hits} for the text columns of a table (leaks)."""
    if df is None or len(df) == 0:
        return {}
    txt = pd.DataFrame({c: df[c] for c in df.columns if not (pd.api.types.is_numeric_dtype(df[c])
                                                            or pd.api.types.is_bool_dtype(df[c]))})
    if txt.empty:
        return {}
    return {f'{name}.{k}': v for k, v in leaks(txt, real).items()}


def scan_texts(texts, real, name):
    """Hits in free text (report, email, chart labels, manifest strings): see leaks."""
    texts = [t for t in texts if isinstance(t, str) and t.strip()]
    if not texts:
        return {}
    hits = leaks(pd.DataFrame({'text': texts}), real)
    return {name: hits['text']} if hits else {}


def redact(text, real):
    """The message with any real identifier replaced, phrases compared folded. A run does not call it: the messages it
    prints hold codes, counts, column names and row numbers, never a value, and the scan, not this, guards what is
    published. It splits on whitespace, so it can miss a name that the scan finds across a double or no-break
    space."""
    if not real or not isinstance(text, str):
        return text
    words = text.split()
    out = text
    for k in range(min(real['max_words'], len(words)), 0, -1):
        for i in range(len(words) - k + 1):
            phrase = ' '.join(words[i:i + k])
            if name_key(phrase) in real['text']:
                out = out.replace(phrase, '[redacted]')
    for name in real.get('script') or ():                # a name in another script: as a substring, as leaks reads it
        k = len(name.split())
        for i in range(len(words) - k + 1):
            phrase = ' '.join(words[i:i + k])
            if name in collapsed(phrase):
                out = out.replace(phrase, '[redacted]')
    for tok in re.findall(r'\d{4,}', out):
        if tok in real['digit']:
            out = out.replace(tok, '[redacted]')
    return out


def weights_fingerprint(W):
    """A short fingerprint of the bootstrap weight matrix (clusters, draws, seed), so a reconciliation can tell a
    definition difference from a random-stream difference."""
    h = hashlib.sha256(np.asarray(W, np.int16).tobytes() + str(W.shape).encode())
    return h.hexdigest()[:16]
