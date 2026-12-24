"""Exact membership examination of a completed reply and its observed projection.

The server-session tag binds the inputs; it is not portable provenance or authority.
"""
from __future__ import annotations

import hashlib
import hmac
import json

from holosim.envpath_internet import AUTHORITY, strict_json_object

MAX_REQUEST = 64 * 1024
RELATIONS = ("UNRESOLVED", "SUPPORTS", "CONTRADICTS", "INSUFFICIENT")


class SourceClaimError(ValueError):
    """An invalid examination request, with a safe operator-facing reason."""


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def source_binding(key, answer, source):
    """Called on a completed server turn, never on client-supplied observations."""
    return hmac.new(key, _canonical(["envpath-source-claim-v1", answer, source]),
                    hashlib.sha256).hexdigest()


def _text(value, limit):
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise SourceClaimError("Invalid examination text.")
    value.encode("utf-8")
    return value


def _membership(text, quote):
    # Include overlapping occurrences; offsets are Unicode code points.
    first = text.find(quote)
    count = 0
    pos = first
    while pos != -1:
        count += 1
        pos = text.find(quote, pos + 1)
    return {"quote": quote, "status": "FOUND" if count else "NOT_FOUND",
            "occurrences": count, "first_start": first if count else None,
            "first_end": first + len(quote) if count else None}


def examine_source_claim(raw, key):
    """Verify session binding and literal membership; never evaluate entailment."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_REQUEST:
        raise SourceClaimError("Invalid examination request size.")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=strict_json_object)
    if type(data) is not dict or set(data) != {
        "answer", "source", "binding", "claim", "source_quote", "relation", "note"
    }:
        raise SourceClaimError("Invalid examination fields.")
    answer = _text(data["answer"], 16000)
    claim = _text(data["claim"], 1200)
    quote = _text(data["source_quote"], 1200)
    relation, note, source, binding = (data[k] for k in ("relation", "note", "source", "binding"))
    if (type(relation) is not str or relation not in RELATIONS
            or type(note) is not str or len(note) > 1200
            or (relation != "UNRESOLVED" and not note.strip())):
        raise SourceClaimError("Invalid operator interpretation.")
    note.encode("utf-8")
    if (type(source) is not dict or type(binding) is not str or len(binding) != 64
            or not binding.isascii()
            or not hmac.compare_digest(binding, source_binding(key, answer, source))):
        raise SourceClaimError("Reply/source binding not recognized by this server session.")
    # Only authenticated successful observations from this process reach this check.
    if (source.get("type") != "internet_source_observation"
            or source.get("source_pages_read") is not True):
        raise SourceClaimError("A successful source observation is required.")
    projection = _text(source.get("text"), 6000)
    if _sha(projection) != source.get("projection_sha256"):
        raise SourceClaimError("Source projection hash mismatch.")
    claim_match = _membership(answer, claim)
    if claim_match["status"] != "FOUND":
        raise SourceClaimError("Claim is not an exact excerpt of the completed reply.")
    source_match = _membership(projection, quote)
    if source_match["status"] != "FOUND" and relation != "UNRESOLVED":
        raise SourceClaimError("Unmatched source wording must remain unresolved.")
    return {
        "type": "internet_source_claim_examination", "version": 1,
        "binding_status": "MATCHED_SERVER_SESSION",
        "reply_sha256": _sha(answer),
        "source_url": source["url"], "retrieved_at": source["retrieved_at"],
        "response_sha256": source["response_sha256"],
        "projection_sha256": source["projection_sha256"],
        "projection": source["projection"], "text_truncated": source["text_truncated"],
        "offset_units": "UNICODE_CODE_POINTS_ZERO_BASED_END_EXCLUSIVE",
        "claim": claim_match, "source_quote": source_match,
        "operator_interpretation": relation, "operator_note": note,
        "semantic_status": "NOT_EVALUATED", "source_body_replayed": False,
        "premise_status": "NOT_VALIDATED", **AUTHORITY,
    }
