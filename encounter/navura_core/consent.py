"""Consent for living guests (owner rule 2026-12-15).

A living person's voice or likeness is never generated without their written approval. The owner
uploads the approval email as a .eml file (Gmail: open the mail, ⋮ → "Download message"). This
module runs the hard checks that need no judgement. A Claude review then reads the email for meaning
(who granted it, under what conditions). The episode goes on only when every hard check passes AND
the review approves.

Hard checks:
- the file is a real email (.eml with From, Date and a body);
- the receiving server's Authentication-Results header (the topmost one) says dkim=pass, for a
  domain that matches the From address (a forged or edited sender fails here);
- it names the guest;
- it grants approval in plain words, and has no refusal or withdrawal;
- it covers AI-generated use, the voice and the likeness;
- it is dated within the last year and not in the future.

What this cannot prove: that the sender really speaks for the guest (the review judges that from the
signature, the domain and the wording), or that the owner did not edit the file by hand. It is a
process control, not forensics.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr, parsedate_to_datetime
from html import unescape
from pathlib import Path

MAX_AGE_DAYS = 365
FREE_MAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com",
             "icloud.com", "me.com", "proton.me", "protonmail.com", "rediffmail.com", "aol.com", "zoho.com"}

GRANT = re.compile(
    r"\b(?:i|we)\b[^.!?\n]{0,60}?\b(?:approve|consent|authori[sz]e|agree|permit|allow|grant)\b"
    r"|\b(?:i|we)\b[^.!?\n]{0,40}?\bgive\s+(?:my|our|full)\s+(?:\w+\s+)?(?:consent|permission|approval)\b"
    r"|\b(?:permission|consent|approval)\s+(?:is\s+)?(?:hereby\s+)?(?:granted|given)\b"
    r"|\byou\s+(?:have|has)\s+(?:my|our)\s+(?:\w+\s+)?(?:consent|permission|approval)\b",
    re.I)
NEGATION = re.compile(r"\b(?:not|never|no|cannot)\b|n't\b", re.I)
REFUSE = re.compile(
    r"\b(?:do|does|did|will|would|can|could)\s*(?:not|n't)\s+(?:approve|consent|authori[sz]e|agree|permit|allow|give|grant)\b"
    r"|\bnot\s+(?:approved|authori[sz]ed|permitted|allowed|granted)\b"
    r"|\b(?:i|we)\s+(?:hereby\s+)?(?:decline|refuse|withdraw|revoke|reject)\b|\bdenied\b"
    r"|\bno\s+(?:consent|permission)\b",
    re.I)
VOICE = re.compile(r"\bvoices?\b", re.I)
LIKENESS = re.compile(r"\b(?:likeness|face|faces|image|images|appearance|video|videos|visual|portrait|photo\w*)\b", re.I)
AI = re.compile(r"\b(?:ai|a\.i\.|artificial\s+intelligence|synthetic|ai-generated|generated|generate|clon\w*|"
                r"digital\s+(?:replica|double|twin|avatar))\b", re.I)
QUOTE_START = re.compile(r"^\s*(?:On .{5,200}wrote:|-{2,}\s*Original Message\s*-{2,}|From: .+)$", re.M | re.I)


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    hard: bool = True


@dataclass
class EmailReport:
    file: str
    sha256: str
    sender: str = ""
    sender_domain: str = ""
    subject: str = ""
    date: str = ""
    body: str = ""
    scope: list[str] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks if c.hard)

    @property
    def reasons(self) -> list[str]:
        return [c.detail for c in self.checks if c.hard and not c.ok]

    def to_dict(self, body_chars: int = 4000) -> dict:
        d = asdict(self)
        d["body"] = self.body[:body_chars]
        d["passed"], d["reasons"] = self.passed, self.reasons
        return d


def _text(msg) -> str:
    plain, html = [], []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        try:
            payload = part.get_content()
        except (LookupError, KeyError, ValueError):
            payload = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        if not isinstance(payload, str):
            continue
        (plain if ctype == "text/plain" else html if ctype == "text/html" else []).append(payload)
    if plain:
        return "\n".join(plain)
    raw = "\n".join(html)
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", raw)
    return unescape(re.sub(r"<[^>]+>", " ", raw))


def own_words(body: str) -> str:
    """The sender's own text: quoted replies (the owner's request) are cut off so they can't count."""
    m = QUOTE_START.search(body)
    text = body[:m.start()] if m else body
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith(">")).strip()


def _aligned(a: str, b: str) -> bool:
    a, b = a.lower().strip("."), b.lower().strip(".")
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def auth_results(msg) -> tuple[str, dict[str, tuple[str, str]]]:
    """(authserv-id, {method: (result, domain)}) from the topmost Authentication-Results header."""
    headers = msg.get_all("Authentication-Results") or []
    if not headers:
        return "", {}
    h = re.sub(r"\s+", " ", str(headers[0]))
    serv, _, rest = h.partition(";")
    out: dict[str, tuple[str, str]] = {}
    for m in re.finditer(r"\b(dkim|spf|dmarc)=(\w+)([^;]*)", rest, re.I):
        method, result, tail = m.group(1).lower(), m.group(2).lower(), m.group(3)
        dm = re.search(r"header\.(?:d|i)=@?([\w.-]+)|header\.from=([\w.-]+)|smtp\.mailfrom=(?:[^@\s]*@)?([\w.-]+)", tail, re.I)
        dom = next((g for g in (dm.groups() if dm else ()) if g), "")
        if method not in out or (result == "pass" and out[method][0] != "pass"):
            out[method] = (result, dom.lower())
    return serv.strip(), out


def name_tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[A-Za-z][A-Za-z.'-]+", name) if len(t.strip(".")) > 1]


def analyze_eml(path: Path | str, guest_name: str, *, now: datetime | None = None) -> EmailReport:
    p = Path(path)
    data = p.read_bytes()
    rep = EmailReport(file=p.name, sha256=hashlib.sha256(data).hexdigest())
    add = rep.checks.append
    if p.suffix.lower() != ".eml":
        add(Check("email_file", False, f"{p.name} is not an .eml file: download the email itself "
                                       "(Gmail: open it, ⋮ → Download message), not a screenshot or PDF"))
        return rep
    msg = email.message_from_bytes(data, policy=email.policy.default)
    name, addr = parseaddr(str(msg.get("From") or ""))
    rep.sender = f"{name} <{addr}>" if name else addr
    rep.sender_domain = addr.rpartition("@")[2].lower()
    rep.subject = str(msg.get("Subject") or "")
    rep.body = own_words(_text(msg))
    if not (addr and msg.get("Date") and rep.body):
        add(Check("email_file", False, "the file is not a complete email (From, Date or body missing)"))
        return rep
    add(Check("email_file", True, f"email from {rep.sender}"))

    serv, res = auth_results(msg)
    dkim, dkim_dom = res.get("dkim", ("none", ""))
    if dkim == "pass" and _aligned(dkim_dom, rep.sender_domain):
        add(Check("sender_verified", True, f"DKIM pass for {dkim_dom} (checked by {serv or 'the receiving server'})"))
    elif dkim == "pass":
        add(Check("sender_verified", False, f"DKIM passed for {dkim_dom}, which does not match the sender "
                                            f"{rep.sender_domain}: the From address may be forged"))
    elif not res:
        add(Check("sender_verified", False, "no Authentication-Results header: download the original message "
                                            "from the inbox that received it so the sender can be verified"))
    else:
        add(Check("sender_verified", False, f"DKIM is '{dkim}': the sender could not be verified"))
    if "dmarc" in res:
        add(Check("dmarc", res["dmarc"][0] == "pass", f"DMARC {res['dmarc'][0]}", hard=False))
    if rep.sender_domain in FREE_MAIL:
        add(Check("sender_domain", False, f"{rep.sender_domain} is a free mail domain: the review must confirm "
                                          "the sender is the guest or their representative", hard=False))

    text = f"{rep.subject}\n{rep.body}\n{name}"
    toks = name_tokens(guest_name)
    missing = [t for t in toks if not re.search(rf"\b{re.escape(t)}\b", text, re.I)]
    add(Check("names_guest", bool(toks) and not missing,
              f"names {guest_name}" if not missing else f"does not name the guest ({', '.join(missing)} missing)"))

    refusal = REFUSE.search(rep.body)
    grant = next((m for m in GRANT.finditer(rep.body) if not NEGATION.search(m.group(0))), None)
    if refusal and not grant:
        add(Check("grants_approval", False, f"refusal or withdrawal in the email: \"{refusal.group(0)}\""))
    elif grant:
        add(Check("grants_approval", True, f"grants approval: \"{grant.group(0)}\""))
        if refusal:
            add(Check("restriction", False, f"also limits or refuses something: \"{refusal.group(0)}\"; "
                                            "the review decides if this use is allowed", hard=False))
    else:
        add(Check("grants_approval", False, "no clear approval sentence (for example \"I approve…\" or "
                                            "\"I give my consent…\")"))

    rep.scope = [s for s, rx in (("voice", VOICE), ("likeness", LIKENESS)) if rx.search(rep.body)]
    add(Check("covers_ai", bool(AI.search(rep.body)), "covers AI-generated use" if AI.search(rep.body)
              else "does not say the approval covers AI-generated voice or video"))
    add(Check("covers_voice", "voice" in rep.scope, "covers the voice" if "voice" in rep.scope
              else "does not cover the voice"))
    add(Check("covers_likeness", "likeness" in rep.scope, "covers the likeness" if "likeness" in rep.scope
              else "does not cover the face / likeness"))

    now = now or datetime.now(timezone.utc)
    try:
        dt = parsedate_to_datetime(str(msg["Date"]))
        dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        rep.date = dt.isoformat()
        if dt > now + timedelta(days=1):
            add(Check("date", False, f"dated in the future ({dt.date()})"))
        elif now - dt > timedelta(days=MAX_AGE_DAYS):
            add(Check("date", False, f"older than {MAX_AGE_DAYS} days ({dt.date()}): ask for a fresh approval"))
        else:
            add(Check("date", True, f"dated {dt.date()}"))
    except (TypeError, ValueError):
        add(Check("date", False, "the Date header cannot be read"))
    return rep
