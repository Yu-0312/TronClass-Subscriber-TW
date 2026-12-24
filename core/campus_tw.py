"""A single, validated TronClass origin per task. No browser or DNS access here."""
from contextlib import contextmanager
from contextvars import ContextVar
import re
from urllib.parse import urlsplit

# v0.9.1 and earlier used the application root for this campus.
LEGACY = "https://elearn2.fju.edu.tw"
_current = ContextVar("tronclass_origin", default=LEGACY)
_BAD = "請輸入學校的 TronClass HTTPS 網址，例如 https://learn.example.edu.tw，請勿貼上驗證或轉址連結。"
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def normalize(value):
    """Accept a pasted course URL or hostname. Never persist a path, query or hash."""
    if not isinstance(value, str):
        raise ValueError(_BAD)
    raw = value.strip()
    if not 1 <= len(raw) <= 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", raw):
        raise ValueError(_BAD)
    try:
        url = urlsplit(raw if "://" in raw else "https://" + raw)
        host = url.hostname or ""
        authority = url.netloc.lower()
    except ValueError:
        raise ValueError(_BAD) from None
    labels = host.split(".")
    if (url.scheme != "https" or authority not in (host, host + ":443")
            or not host.isascii() or len(host) > 253 or len(labels) < 2
            or not all(_LABEL.fullmatch(label) for label in labels)
            or not re.fullmatch(r"[a-z]{2,63}", labels[-1])
            or labels[-1] in ("localhost", "local", "internal", "lan", "home", "arpa", "onion")
            or re.search(r"(?:^|/)(?:cas|sso|oauth2?|login|signin|callback|saml2?)(?:/|$)", url.path, re.I)
            or re.search(r"(?:^|[?&#])(?:ticket|code|access_token|id_token|token|SAMLResponse)=", raw, re.I)):
        raise ValueError(_BAD)
    return "https://" + host


@contextmanager
def use(value):
    token = _current.set(normalize(value))
    try:
        yield
    finally:
        _current.reset(token)


def origin():
    return _current.get()


def courses_url():
    return origin() + "/user/courses#/?pageIndex=1"


def matches(url, *, _origin=None):
    """Navigation is stricter than user input. No relative URLs, credentials or aliases."""
    if not isinstance(url, str) or re.search(r"[\s\\\x00-\x1f\x7f]", url):
        return False
    try:
        u = urlsplit(url)
        host = (_origin or origin()).removeprefix("https://")
        return u.scheme == "https" and u.netloc.lower() in (host, host + ":443")
    except ValueError:
        return False


def download_allowed(url):
    return matches(url) or (origin() == LEGACY and matches(url, _origin="https://mediaelearn2.fju.edu.tw"))


def activity_match(url):
    return re.fullmatch(re.escape(origin()) +
                        r"/course/([0-9]{1,12})/learning-activity(?:/full-screen)?#/([0-9]{1,12})", url)
