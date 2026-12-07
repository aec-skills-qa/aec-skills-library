"""Secret-detection pattern tables for redact_secrets.py.

Data-only module: high-risk regex (JWT, AWS, GCP), the secret *value* patterns
(S2) and entropy thresholds. Split out so redact_secrets.py stays under the
120-line maintainability budget.

S2 (value-based redaction): earlier the module redacted the bare keyword
("token", "secret", ...) anywhere it appeared, so prose like "token refresh
flow" became "[REDACTED-token] refresh flow" — degraded reports with no real
leak. We now redact the VALUE bound to a secret key/header
(`token=<v>`, `"token": "<v>"`, `Authorization: Bearer <v>`), never the bare
conceptual mention. High-risk (JWT/AWS/GCP/entropy) detection is unchanged.
"""

import re

# Public advisory URLs the F3.8 itself emits, up to the advisory id: the id looks random
# but is not a secret. Anything glued after the id is still subject to redaction.
ADVISORY_URL: re.Pattern[str] = re.compile(
    r"https://(?:github\.com/advisories|osv\.dev/vulnerability|nvd\.nist\.gov/vuln/detail)/"
    r"(?:GHSA(?:-[a-z0-9]{4}){3}|CVE-\d{4}-\d{4,}|(?:PYSEC|GO|RUSTSEC)-\d{4}-\d+)(?![A-Za-z0-9])")

HIGH_RISK_PATTERNS: dict[str, re.Pattern[str]] = {
    "JWT": re.compile(r"ey[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    "AWS": re.compile(r"(AKIA|ASIA|AIDA)[A-Z0-9]{16}"),
    "GCP": re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
}

# Keys whose bound value is a secret. Longer keys come first so the alternation
# matches `access_token`/`client_secret` whole, never their `token`/`secret` tail.
_SECRET_KEYS: tuple[str, ...] = (
    "client_secret", "access_token", "refresh_token", "private_key",
    "password", "secret", "apikey", "api_key", "token",
)

# Each pattern keeps group 1 (key + separator + opening quote) and drops group 2
# (the value). The value class stops at whitespace, quotes, separators and
# brackets — the bracket exclusion also stops it from re-matching an existing
# `[REDACTED-...]` marker left by the high-risk/entropy passes.
SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r'(?i)("?(?:' + "|".join(_SECRET_KEYS) + r')"?\s*[:=]\s*"?)'
        r'([^\s"\'\[\]{};,]+)'
    ),
    re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)([^\s\[]\S*)"),
)

SECRET_VALUE_REPLACEMENT = r"\1[REDACTED-SECRET]"

# Entropy fallback scoped to secret-charset *runs*, not whitespace tokens. A real
# secret (base64/hex/token) is a contiguous run of [A-Za-z0-9+/=_-]; code punctuation
# (`. { } [ ] ( ) :`) is NOT in the class, so a snippet like
# `TestBed.configureTestingModule({imports:[LoginPage]})` splits into sub-runs that
# never reach the 32-char floor — fixing the false positive that flagged code as a
# secret. The 12-char `REDACTED-...` inside an existing marker also stays below 32.
ENTROPY_TOKEN: re.Pattern[str] = re.compile(r"[A-Za-z0-9+/=_-]{32,}")
ENTROPY_MIN_BITS = 4.5
ENTROPY_MIN_LEN = 32
