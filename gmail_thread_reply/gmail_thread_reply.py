from __future__ import annotations

import base64
import io
import mimetypes
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage as Eml
from email.parser import BytesParser
from typing import Dict, List, Optional


@dataclass
class OriginalMessage:
    id: str
    thread_id: str
    from_email: str
    subject: str = ""
    received_at: str = ""
    body: str = ""  # plain text if available


def _get_message_headers(service, message_id: str) -> Dict[str, str]:
    """Fetch headers for a Gmail message (best‑effort)."""
    try:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
        headers = msg.get("payload", {}).get("headers", [])
        out: Dict[str, str] = {}
        for h in headers:
            name = h.get("name", "")
            value = h.get("value", "")
            if name:
                out[name] = value
        return out
    except Exception:
        return {}


def _extract_message_id_from_eml(eml_bytes: bytes) -> Dict[str, str]:
    """Extract minimal header info from raw EML bytes."""
    try:
        msg = BytesParser(policy=policy.default).parse(io.BytesIO(eml_bytes))
        mid = msg.get("Message-ID") or msg.get("Message-Id") or ""
        date = msg.get("Date", "")
        from_ = msg.get("From", "")
        body = None
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype == "text/plain" and body is None:
                try:
                    body = part.get_content()
                except Exception:
                    body = None
                break
        return {"message_id": mid, "date": date, "from": from_, "body": body or ""}
    except Exception:
        return {"message_id": "", "date": "", "from": "", "body": ""}


def send_thread_reply(
    service,
    original: OriginalMessage,
    *,
    reply_html: Optional[str] = None,
    reply_text: Optional[str] = None,
    attachments: Optional[List[str]] = None,
    eml_fallback_path: Optional[str] = None,
    eml_bytes: Optional[bytes] = None,
) -> Dict:
    """Send a threaded reply that looks like a human reply.

    - Sets In‑Reply‑To and References (using Gmail headers or EML fallback).
    - Preserves your HTML if provided; otherwise builds minimal HTML from text.
    - Adds a plaintext alternative and quoted original (common style).
    - Uses Gmail's raw send with threadId so the message threads on the sender side as well.
    """
    if not reply_html and not reply_text:
        raise ValueError("Provide reply_html or reply_text")

    # 1) Fetch headers and compute In‑Reply‑To
    headers = _get_message_headers(service, original.id)
    orig_mid = headers.get("Message-ID") or headers.get("Message-Id") or ""
    orig_refs = headers.get("References", "")
    orig_date = headers.get("Date", original.received_at or "")
    orig_from = headers.get("From", original.from_email or "")

    # Fallback: parse EML for Message‑ID if API headers aren't available
    if not orig_mid and (eml_fallback_path or eml_bytes):
        try:
            data = None
            if eml_bytes:
                data = eml_bytes
            elif eml_fallback_path:
                with open(eml_fallback_path, "rb") as f:
                    data = f.read()
            if data:
                mini = _extract_message_id_from_eml(data)
                orig_mid = mini.get("message_id", "") or orig_mid
                orig_date = mini.get("date", "") or orig_date
                orig_from = mini.get("from", "") or orig_from
                original_body_for_quote = mini.get("body", "") or original.body
            else:
                original_body_for_quote = original.body
        except Exception:
            original_body_for_quote = original.body
    else:
        original_body_for_quote = original.body

    # 2) Build quoted original (plaintext and HTML)
    def _quote_text(t: str) -> str:
        t = t or ""
        return "\n".join(["> " + line for line in t.splitlines()])

    quoted_intro = (
        f"On {orig_date}, {orig_from} wrote:\n" if (orig_date or orig_from) else ""
    )
    reply_text_full = (
        (reply_text or "").strip()
        + ("\n\n" if reply_text else "")
        + f"{quoted_intro}{_quote_text(original_body_for_quote or original.body or '')}"
    )

    def _looks_like_html(s: str) -> bool:
        if not s:
            return False
        lower = s.strip().lower()
        return (
            lower.startswith("<!doctype html")
            or "<html" in lower
            or "<body" in lower
            or "</p>" in lower
            or "</div>" in lower
        )

    def _escape_html(s: str) -> str:
        return (
            s.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    newline_to_br = lambda text: text.replace("\n", "<br>")
    quote_block = (
        '<br><div style="margin-top:12px;color:#555">'
        + (
            f"On { _escape_html(orig_date) }, { _escape_html(orig_from) } wrote:"
            if (orig_date or orig_from)
            else ""
        )
        + '<blockquote style="margin:8px 0 0 12px;border-left:2px solid #ddd;padding-left:10px;">'
        + newline_to_br(_escape_html(original.body or original_body_for_quote or ""))
        + "</blockquote></div>"
    )

    if reply_html and _looks_like_html(reply_html):
        rb = reply_html
        insert_point = rb.lower().rfind("</body>")
        if insert_point != -1:
            reply_html_full = rb[:insert_point] + quote_block + rb[insert_point:]
        else:
            reply_html_full = rb + quote_block
        # plain alt by stripping tags
        try:
            import re as _re

            text_alt = _re.sub(r"<br\s*/?>", "\n", rb, flags=_re.I)
            text_alt = _re.sub(r"<[^>]+>", "", text_alt)
        except Exception:
            text_alt = reply_text or ""
    else:
        # Escape text form into HTML and append quoted block
        base_text = reply_text or reply_html or ""
        reply_html_full = (
            f"<div>{newline_to_br(_escape_html(base_text))}</div>" + quote_block
        )
        text_alt = base_text

    # 3) RFC822 message with headers
    em = Eml()
    em["To"] = original.from_email
    subj = original.subject or ""
    em["Subject"] = f"Re: {subj}" if not subj.startswith("Re:") else subj
    if orig_mid:
        em["In-Reply-To"] = orig_mid
        em["References"] = f"{orig_refs} {orig_mid}".strip() if orig_refs else orig_mid

    em.set_content(text_alt)
    em.add_alternative(reply_html_full, subtype="html")

    # 4) Attachments
    for path in (attachments or []):
        try:
            ctype, enc = mimetypes.guess_type(path)
            if ctype is None:
                ctype = "application/octet-stream"
            maintype, subtype = ctype.split("/", 1)
            with open(path, "rb") as fh:
                em.add_attachment(fh.read(), maintype=maintype, subtype=subtype, filename=path.split("/")[-1])
        except Exception:
            continue

    # 5) Gmail raw send with threadId
    raw_bytes = em.as_bytes()
    raw_base64url = base64.urlsafe_b64encode(raw_bytes).decode()
    message = {"raw": raw_base64url, "threadId": original.thread_id}
    return service.users().messages().send(userId="me", body=message).execute()

