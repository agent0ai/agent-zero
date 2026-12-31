import asyncio
import email
import smtplib
import pytest
pytest.importorskip("imapclient")
from unittest.mock import AsyncMock, MagicMock, patch

from plugins._email_integration.sandbox import imap_client, smtp_client


def test_imap_sender_validation_and_reply_recipient():
    send_message = smtplib.SMTP.send_message
    cases = [
        ([], None),
        ([""], None),
        (["not an address"], None),
        (["boss@company.com", "attacker@evil.example"], None),
        (["attacker@evil.example, boss@company.com"], None),
        (["boss@company.com, attacker@evil.example"], None),
        (["Boss <boss@company.com>, attacker@evil.example"], None),
        (["Staff: boss@company.com;"], None),
        (["Boss <boss@company.com"], None),
        (["boss@company.com"], "boss@company.com"),
        (["Boss <Boss@Company.com>"], "Boss@Company.com"),
        (["=?utf-8?q?B=C3=B6ss?= <boss@company.com>"], "boss@company.com"),
        (["Boss\r\n <boss@company.com>"], "boss@company.com"),
        (["attacker@evil.example"], "attacker@evil.example"),
        (['"boss@company.com" <attacker@evil.example>'], "attacker@evil.example"),
        (["no-reply@company.com"], None),
    ]
    for from_headers, address in cases:
        raw = (
            "".join(f"From: {value}\r\n" for value in from_headers)
            + "Subject: sender test\r\n\r\nHarmless test body."
        ).encode()
        for whitelist in (None, ["*@company.com"], ["boss@company.com"]):
            accepted = address is not None and (
                whitelist is None or address.lower() == "boss@company.com"
            )
            for fetch in (imap_client.fetch_new, imap_client.fetch_unread_since):
                client = MagicMock()
                client.gmail_search.return_value = [42]
                client.fetch.return_value = {42: {b"RFC822": raw}}
                with patch.object(imap_client, "_parse_body", new_callable=AsyncMock) as body:
                    body.return_value = ("Harmless test body.", [])
                    messages, uid = asyncio.run(fetch(client, "unused", 1, whitelist))
                assert uid == 42
                assert bool(messages) == accepted, (from_headers, whitelist, fetch.__name__)
                assert body.await_count == int(accepted)
                client.add_flags.assert_called_once_with([42], [b"\\Seen"])
                if accepted:
                    assert messages[0].sender == address

                    # Keep real SMTP recipient derivation; intercept transport only.
                    with patch.object(smtp_client.smtplib, "SMTP") as smtp:
                        server = smtp.return_value.__enter__.return_value
                        server.send_message.side_effect = lambda msg: send_message(server, msg)
                        server.ehlo_or_helo_if_needed.return_value = None
                        error = asyncio.run(smtp_client.send_reply(
                            smtp_client.SmtpConfig("unused", username="agent@example.org"),
                            to=messages[0].sender,
                            subject="Re: sender test",
                            body="Harmless reply.",
                        ))
                    assert error is None
                    assert server.sendmail.call_args.args[1] == [address]


def test_smtp_reply_keeps_attachment_filenames():
    send_message = smtplib.SMTP.send_message
    names = ["résumé.pdf", "отчёт.txt", "a;b.txt"]
    # A non-UTF-8 name on disk reaches Python with surrogate escapes.
    sent_names = names + ["bad\udce9.txt"]
    expected_names = names + ["bad?.txt"]

    with patch.object(smtp_client.smtplib, "SMTP") as smtp:
        server = smtp.return_value.__enter__.return_value
        server.send_message.side_effect = lambda msg: send_message(server, msg)
        error = asyncio.run(smtp_client.send_reply(
            smtp_client.SmtpConfig("unused", username="agent@example.org"),
            to="boss@company.com",
            subject="Re: attachment test",
            body="Harmless reply.",
            attachments=[(name, b"data") for name in sent_names],
        ))

    assert error is None
    message = email.message_from_bytes(server.sendmail.call_args.args[2])
    parts = message.get_payload()[1:]
    assert [part.get_content_disposition() for part in parts] == ["attachment"] * len(expected_names)
    assert [part.get_filename() for part in parts] == expected_names


@pytest.mark.parametrize("charset, encoded, text", [
    ("unknown-8bit", "Café".encode(), "Café"),
    ("cp-850", "Café".encode(), "Café"),
    ("iso-8859-8-i", "שלום".encode("iso-8859-8"), "שלום"),
])
def test_imap_unknown_charset_still_delivers_message(charset, encoded, text):
    word = f"=?{charset}?q?" + "".join(f"={byte:02X}" for byte in encoded) + "?="
    head = f"From: boss@company.com\r\nSubject: {word}\r\n".encode()
    part = f"Content-Type: text/plain; charset={charset}\r\n\r\n".encode() + encoded
    html = f"Content-Type: text/html; charset={charset}\r\n\r\n".encode() + encoded
    multipart = b"Content-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\n%s\r\n--b--\r\n"
    for body in (part, html, multipart % part, multipart % html):
        client = MagicMock()
        client.gmail_search.return_value = [42]
        client.fetch.return_value = {42: {b"RFC822": head + body}}
        messages, _ = asyncio.run(imap_client.fetch_new(client, "unused", 1))
        assert [(m.subject, m.body) for m in messages] == [(text, text)]


def test_imap_raw_utf8_subject_still_delivers_message():
    client = MagicMock()
    client.gmail_search.return_value = [42]
    raw = "From: boss@company.com\r\nSubject: Café\r\n\r\nHarmless test body.".encode()
    client.fetch.return_value = {42: {b"RFC822": raw}}
    messages, _ = asyncio.run(imap_client.fetch_new(client, "unused", 1))
    assert [m.subject for m in messages] == ["Café"]
