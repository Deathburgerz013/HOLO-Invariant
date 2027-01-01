"""Bounded, read-only indexing and retrieval over supplied Spine bytes."""

from holosim.canonical import stable_hash
from holosim.spine_protocol import HEADING_PATTERN, SpineProtocolError, parse_spine_text
from holosim.evidence_bound_retrieval import observe_retrieval, verify_retrieval_observation

MAX_DOCUMENTS = 64
MAX_SOURCE_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_SECTIONS = 256
AUTHORITY = {"accepted":False,"truth_claimed":False,"write_authority":"NONE","execution_authority":"NONE"}


class LibraryError(ValueError):
    pass


def _valid_path(path):
    if type(path) is not str or not path or len(path) > 256:
        return False
    try:
        path.encode("utf-8")
    except UnicodeError:
        return False
    return not any(ord(ch) < 32 or ord(ch) == 127 or ch in "\\:" for ch in path) and all(part not in ("",".","..") for part in path.split("/"))


def _snapshot(sources):
    if type(sources) is not dict or len(sources) > MAX_DOCUMENTS:
        raise LibraryError("Expected a bounded mapping of paths to source bytes.")
    sources = sources.copy()
    if any(not _valid_path(path) or type(raw) is not bytes or not 0 < len(raw) <= MAX_SOURCE_BYTES for path,raw in sources.items()):
        raise LibraryError("Invalid source identity or size.")
    total = sum(map(len,sources.values()))
    if total > MAX_TOTAL_BYTES:
        raise LibraryError("Library source bytes exceed aggregate limit.")
    index_rows, search_rows = [], []
    for path,raw in sorted(sources.items()):
        try:
            text = raw.decode("utf-8")
            if "\x00" in text or sum(1 for _ in HEADING_PATTERN.finditer(text)) > MAX_SECTIONS:
                raise LibraryError("Source structure exceeds library bounds.")
            document = parse_spine_text(text,source_name=path)
        except (UnicodeError,SpineProtocolError) as exc:
            raise LibraryError("Source lacks a valid UTF-8 Spine recognition header.") from exc
        if document.raw_bytes != raw:
            raise LibraryError("Source byte reconstruction failed.")
        if any(len(section.title) > 512 for section in document.sections):
            raise LibraryError("Section title exceeds library limit.")
        index_rows.append({"path":path,"bytes":len(raw),"source_sha256":document.source_sha256,"header_span":document.header_span.to_dict(),"sections":[{"index":section.index,"title":section.title,"level":section.level,"sha256":section.sha256,"span":section.span.to_dict()} for section in document.sections],"warnings":list(document.warnings)})
        search_rows.append({"path":path,"name":path.rsplit("/",1)[-1],"content":text,"content_hash":document.source_sha256})
    index = {"type":"bounded_spine_library_index","version":1,"scope":"SUPPLIED_SPINE_BYTES","documents":index_rows,"document_count":len(index_rows),"total_source_bytes":total,"source_authenticity":"NOT_EVALUATED","admission_status":"NOT_EVALUATED",**AUTHORITY}
    index["index_sha256"] = stable_hash(index)
    return index,search_rows


def _same(expected,actual):
    if type(expected) is not type(actual):
        return False
    if type(expected) is dict:
        return expected.keys() == actual.keys() and all(_same(value,actual[key]) for key,value in expected.items())
    if type(expected) is list:
        return len(expected) == len(actual) and all(_same(a,b) for a,b in zip(expected,actual))
    return expected == actual


def build_library(sources):
    """Index explicitly supplied, exact UTF-8 Spine source bytes."""
    return _snapshot(sources)[0]


def check_library(sources,index):
    """Reconstruct and compare the entire index, not only its declared hash."""
    try:
        return _same(build_library(sources),index)
    except LibraryError:
        return False


class _LibrarySource:
    def __init__(self,documents):
        self.documents = documents

    def discover_documents(self,*,refresh=False):
        return list(self.documents)


def retrieve_library(sources,index,query,*,limit=5):
    """Retrieve against the exact reconstructed library snapshot."""
    if type(query) is not str or not query.strip() or len(query) > 200 or "\x00" in query:
        raise LibraryError("Expected a nonempty bounded query.")
    try:
        query.encode("utf-8")
    except UnicodeError as exc:
        raise LibraryError("Invalid query encoding.") from exc
    if type(limit) is not int or not 1 <= limit <= 12:
        raise LibraryError("Expected a retrieval limit from 1 through 12.")
    current,documents = _snapshot(sources)
    if not _same(current,index):
        raise LibraryError("Library index does not match supplied source bytes.")
    observation = observe_retrieval(_LibrarySource(documents),query,limit=limit,version=3)
    if not verify_retrieval_observation(observation):
        raise LibraryError("Retrieval observation failed integrity check.")
    result = {"type":"bounded_spine_library_retrieval","version":1,"index_sha256":current["index_sha256"],"observation":observation,**AUTHORITY}
    return {**result,"receipt_sha256":stable_hash(result)}
