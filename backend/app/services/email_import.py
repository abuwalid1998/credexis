"""Read e-mail messages (.eml and Outlook .msg) so analysts can embed them in the credit study.

Only plain text is kept: HTML bodies are converted to text and never rendered,
so a message cannot inject markup or scripts into the application.
"""
from __future__ import annotations

import email
import email.policy
import io
import re
import struct
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

MAX_BODY_CHARS = 100_000


class EmailParseError(ValueError):
    pass


@dataclass
class ParsedEmail:
    subject: str = ""
    sender: str | None = None
    recipients: str | None = None
    cc: str | None = None
    sent_at: datetime | None = None
    body_text: str = ""
    attachments: list[tuple[str, bytes]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "blockquote", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag == "td":
            self.parts.append("\t")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self._skip:
            self._skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML: fall back to stripping tags
        return re.sub(r"<[^>]+>", " ", html)
    return "".join(parser.parts)


def tidy(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_BODY_CHARS]


def _addresses(value: str | None) -> str | None:
    if not value:
        return None
    out = []
    for name, addr in getaddresses([value]):
        if name and addr and name.strip("'\" ").lower() != addr.lower():
            out.append(f"{name} <{addr}>")
        elif addr or name:
            out.append(addr or name.strip("'\" "))
    return ", ".join(out) or None


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


# -------------------------------------------------------------------- .eml ---

def parse_eml(data: bytes) -> ParsedEmail:
    try:
        msg = email.message_from_bytes(data, policy=email.policy.default)
    except Exception as exc:  # noqa: BLE001
        raise EmailParseError(f"Could not read the e-mail: {exc}") from exc
    if not (msg.get("From") or msg.get("Subject") or msg.get("Date")):
        raise EmailParseError("The file is not an e-mail message (no From, Subject or Date header)")
    out = ParsedEmail(subject=str(msg.get("Subject") or "").strip(), sender=_addresses(str(msg.get("From") or "")),
                      recipients=_addresses(str(msg.get("To") or "")), cc=_addresses(str(msg.get("Cc") or "")),
                      sent_at=_date(str(msg.get("Date") or "")))
    body = msg.get_body(preferencelist=("plain", "html"))
    if body is not None:
        try:
            content = body.get_content()
        except (LookupError, ValueError):
            content = (body.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
        out.body_text = tidy(html_to_text(content) if body.get_content_type() == "text/html" else content)
    for part in msg.iter_attachments():
        name = part.get_filename()
        payload = part.get_payload(decode=True)
        if name and payload:
            out.attachments.append((name, payload))
        elif name:
            out.skipped.append(name)
    return out


# -------------------------------------------------------------------- .msg ---

_PT_UNICODE, _PT_STRING8, _PT_BINARY = "001F", "001E", "0102"


def _msg_prop(ole, prefix: str, prop: str, codepage: str = "cp1252") -> str | None:
    for kind in (_PT_UNICODE, _PT_STRING8):
        path = f"{prefix}__substg1.0_{prop}{kind}"
        if ole.exists(path):
            raw = ole.openstream(path).read()
            text = raw.decode("utf-16-le", errors="replace") if kind == _PT_UNICODE else raw.decode(codepage, "replace")
            return text.rstrip("\x00").strip() or None
    return None


def _msg_binary(ole, prefix: str, prop: str) -> bytes | None:
    path = f"{prefix}__substg1.0_{prop}{_PT_BINARY}"
    return ole.openstream(path).read() if ole.exists(path) else None


def _msg_time(ole) -> datetime | None:
    """PidTagClientSubmitTime / PidTagMessageDeliveryTime from the fixed-length property stream."""
    if not ole.exists("__properties_version1.0"):
        return None
    raw = ole.openstream("__properties_version1.0").read()
    found: dict[int, int] = {}
    for off in range(32, len(raw) - 15, 16):
        tag, = struct.unpack_from("<I", raw, off)
        if tag in (0x00390040, 0x0E060040):
            found[tag], = struct.unpack_from("<Q", raw, off + 8)
    value = found.get(0x00390040) or found.get(0x0E060040)
    if not value:
        return None
    return datetime(1601, 1, 1, tzinfo=UTC) + timedelta(microseconds=value // 10)


def parse_msg(data: bytes) -> ParsedEmail:
    import olefile

    if not olefile.isOleFile(io.BytesIO(data)):
        raise EmailParseError("The file is not an Outlook message (.msg)")
    try:
        ole = olefile.OleFileIO(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise EmailParseError(f"Could not read the Outlook message: {exc}") from exc
    try:
        headers = _msg_prop(ole, "", "007D")
        hdr = email.message_from_string(headers, policy=email.policy.default) if headers else None
        sender_name, sender_addr = _msg_prop(ole, "", "0C1A"), _msg_prop(ole, "", "5D01") or _msg_prop(ole, "", "0C1F")
        sender = (_addresses(str(hdr.get("From"))) if hdr is not None and hdr.get("From") else None) or (
            f"{sender_name} <{sender_addr}>" if sender_name and sender_addr and "@" in sender_addr
            else sender_name or sender_addr)
        out = ParsedEmail(
            subject=_msg_prop(ole, "", "0037") or "",
            sender=sender,
            recipients=(_addresses(str(hdr.get("To"))) if hdr is not None and hdr.get("To") else None)
            or _msg_prop(ole, "", "0E04"),
            cc=(_addresses(str(hdr.get("Cc"))) if hdr is not None and hdr.get("Cc") else None) or _msg_prop(ole, "", "0E03"),
            sent_at=(_date(str(hdr.get("Date"))) if hdr is not None and hdr.get("Date") else None) or _msg_time(ole),
        )
        body = _msg_prop(ole, "", "1000")
        if not body:
            html = _msg_binary(ole, "", "1013")
            if html:
                body = html_to_text(html.decode("utf-8", errors="replace"))
        out.body_text = tidy(body or "")
        storages = {"/".join(e[:1]) for e in ole.listdir(streams=False, storages=True)
                    if e and e[0].startswith("__attach_version1.0_")}
        for storage in sorted(storages):
            prefix = f"{storage}/"
            name = _msg_prop(ole, prefix, "3707") or _msg_prop(ole, prefix, "3704") or _msg_prop(ole, prefix, "3001")
            payload = _msg_binary(ole, prefix, "3701")
            if name and payload:
                out.attachments.append((name, payload))
            elif name:
                out.skipped.append(name)  # embedded message or OLE object
        return out
    finally:
        ole.close()


def parse_email_file(filename: str, data: bytes) -> ParsedEmail:
    ext = Path(filename or "").suffix.lower()
    if ext == ".eml":
        return parse_eml(data)
    if ext == ".msg":
        return parse_msg(data)
    raise EmailParseError("Upload an e-mail saved as .eml or Outlook .msg")


def render_text(subject: str, sender: str | None, recipients: str | None, cc: str | None, sent_at: datetime | None,
                body: str) -> str:
    """Plain-text rendering used for search, AI context and the audit copy of the message."""
    lines = [f"Subject: {subject}", f"From: {sender or ''}", f"To: {recipients or ''}"]
    if cc:
        lines.append(f"Cc: {cc}")
    if sent_at:
        lines.append(f"Date: {sent_at.isoformat()}")
    return "\n".join(lines) + "\n\n" + (body or "")
