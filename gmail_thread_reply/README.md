Code used for Zibly AI (https://www.zibly.ai)

Gmail Threaded Reply Helper (with EML fallback)

Overview
- Send true threaded replies via Gmail API that look like a human reply.
- Sets In‑Reply‑To and References headers and includes a quoted original.
- Robust fallback: if Gmail headers are unavailable, extract Message‑ID from a provided .eml file or bytes.
- Preserves your HTML (if you pass HTML); also generates a clean text/plain alternative.

Why this matters
- Many API samples forget In‑Reply‑To/References or mishandle quoting — replies land as new threads or show raw HTML.
- This helper gets threading and UX right across clients, with a graceful fallback path.

Install
  pip install google-api-python-client google-auth google-auth-oauthlib google-auth-httplib2

Quick Start
1) Create/obtain an authorized Gmail API client (service). If you already have one, skip to step 2.

   from google.oauth2.credentials import Credentials
   from googleapiclient.discovery import build

   creds = Credentials.from_authorized_user_file("token.json", scopes=[
       "https://www.googleapis.com/auth/gmail.send",
       "https://www.googleapis.com/auth/gmail.modify",
       "https://www.googleapis.com/auth/gmail.readonly",
   ])
   service = build("gmail", "v1", credentials=creds)

2) Build an OriginalMessage and send a reply:

   from gmail_thread_reply import OriginalMessage, send_thread_reply

   original = OriginalMessage(
       id="<message_id>",
       thread_id="<thread_id>",
       from_email="user@example.com",
       subject="Your subject",
       received_at="Sun, 21 Sep 2025 10:10:10 -0400",
       body="Original plain text body here",
   )

   html = """
   <p>Hi — thanks for your note.</p>
   <p>Here's a concise reply.</p>
   """

   sent = send_thread_reply(service, original, reply_html=html)
   print("Sent reply id:", sent.get("id"))

3) If you don’t have API header access but do have an archived .eml, you can supply it as a fallback to set In‑Reply‑To:

   sent = send_thread_reply(
       service,
       original,
       reply_html=html,
       eml_fallback_path="/path/to/original.eml",
   )

API
- OriginalMessage: lightweight container for original email metadata.
- send_thread_reply(service, original, reply_html=None, reply_text=None, attachments=None, eml_fallback_path=None, eml_bytes=None) -> dict
  - reply_html or reply_text: pass one (HTML preferred). If only text provided, a minimal HTML is generated.
  - attachments: list of local file paths to attach (optional).
  - eml_fallback_path/eml_bytes: supply one to enable Message‑ID fallback when headers cannot be fetched.
  - Returns the Gmail API send result dict (includes id, threadId, etc.).

Notes
- The helper builds a plaintext alternative even if you pass HTML, for better client compatibility.
- Quoting format matches common clients: “On <Date>, <From> wrote:” + quoted body.
- You can customize quote styling by editing the helper.

License
- MIT (add your preferred license here before publishing).

