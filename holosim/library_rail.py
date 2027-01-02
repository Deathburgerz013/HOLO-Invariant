"""Bounded rail-compartment reconstruction over exact supplied Spine bytes."""

import hashlib
import re

from holosim.canonical import stable_hash
from holosim.library import AUTHORITY, LibraryError, _same, build_library
from holosim.spine_protocol import analyze_rail_structure, extract_compartment_frames

MAX_SOURCE_LINES = 16384
MAX_TOTAL_LINES = 65536
MAX_SOURCE_FRAMES = 1024
MAX_TOTAL_FRAMES = 4096


def _rail_snapshot(sources):
    if type(sources) is not dict:
        raise LibraryError("Expected supplied Spine bytes.")
    sources = sources.copy()
    parent = build_library(sources)
    documents,texts = [],{}
    total_lines = total_frames = 0
    for doc in parent["documents"]:
        path = doc["path"]
        text = sources[path].decode("utf-8")
        lines = text.splitlines(keepends=True)
        total_lines += len(lines)
        if len(lines) > MAX_SOURCE_LINES or total_lines > MAX_TOTAL_LINES:
            raise LibraryError("Rail source line bounds exceeded.")
        offsets = [0]
        byte_offsets = [0]
        for line in lines:
            offsets.append(offsets[-1]+len(line))
            byte_offsets.append(byte_offsets[-1]+len(line.encode("utf-8")))
        analysis = analyze_rail_structure(text)
        frames = extract_compartment_frames(text)
        total_frames += len(frames)
        if len(frames) > MAX_SOURCE_FRAMES or total_frames > MAX_TOTAL_FRAMES:
            raise LibraryError("Rail compartment bounds exceeded.")
        detached = set(analysis["unframed_lines_after_rail_start"])
        rows = []
        for i,frame in enumerate(frames):
            start,end = frame["source_start_line"],frame["source_end_line"]
            if not 1 <= start <= end <= len(lines):
                raise LibraryError("Invalid compartment source span.")
            content = text[offsets[start-1]:offsets[end]]
            if content.splitlines() != frame["source_lines"]:
                raise LibraryError("Compartment source reconstruction failed.")
            gaps = [n for n in range(start,end+1) if n in detached]
            span = {"start_offset":offsets[start-1],"end_offset":offsets[end],"start_byte":byte_offsets[start-1],"end_byte":byte_offsets[end],"start_line":start,"end_line":end}
            rows.append({"index":i,"frame_id":frame["frame_id"],"source_start_line":start,"source_end_line":end,"span":span,"raw_sha256":hashlib.sha256(content.encode("utf-8")).hexdigest(),"frame_status":"CONTAINS_DETACHED_TEXT" if gaps else "RAIL_ONLY","detached_lines":gaps,"rail_line_numbers":[row["line_number"] for row in frame["rail_lines"]]})
        documents.append({"path":path,"source_sha256":doc["source_sha256"],"bytes":doc["bytes"],"warnings":doc["warnings"],"rail_present":analysis["rail_present"],"rail_continuous":analysis["continuous"],"unframed_lines_after_rail_start":analysis["unframed_lines_after_rail_start"],"frames":rows})
        texts[path] = text
    index = {"type":"bounded_rail_library_index","version":1,"scope":"SUPPLIED_SPINE_COMPARTMENTS","library_index_sha256":parent["index_sha256"],"documents":documents,"document_count":len(documents),"frame_count":total_frames,"source_authenticity":"NOT_EVALUATED","rail_grammar_status":"NOT_EVALUATED","admission_status":"NOT_EVALUATED",**AUTHORITY}
    index["index_sha256"] = stable_hash(index)
    return index,texts


def build_rail_library(sources):
    """Build a separate index of parser-identified rail compartments."""
    return _rail_snapshot(sources)[0]


def check_rail_library(sources,index):
    """Reconstruct and compare every field of the rail index."""
    try:
        return _same(build_rail_library(sources),index)
    except LibraryError:
        return False


def retrieve_rail_library(sources,index,query,*,limit=5):
    """Return first literal match per compartment in source order."""
    if type(query) is not str or not query.strip() or len(query) > 200 or "\x00" in query:
        raise LibraryError("Expected a nonempty bounded query.")
    try:
        query.encode("utf-8")
    except UnicodeError as exc:
        raise LibraryError("Invalid query encoding.") from exc
    if type(limit) is not int or not 1 <= limit <= 12:
        raise LibraryError("Expected a retrieval limit from 1 through 12.")
    current,texts = _rail_snapshot(sources)
    if not _same(current,index):
        raise LibraryError("Rail index does not match supplied source bytes.")
    query = query.strip()
    pattern = re.compile(re.escape(query),re.IGNORECASE)
    matches = []
    total = 0
    for doc in current["documents"]:
        text = texts[doc["path"]]
        for frame in doc["frames"]:
            span = frame["span"]
            start,end = span["start_offset"],span["end_offset"]
            content = text[start:end]
            found = pattern.search(content)
            if found is None:
                continue
            total += 1
            if len(matches) >= limit:
                continue
            lo,hi = max(0,found.start()-200),min(len(content),found.end()+200)
            match_span = {"start_offset":start+found.start(),"end_offset":start+found.end(),"start_byte":span["start_byte"]+len(content[:found.start()].encode("utf-8")),"end_byte":span["start_byte"]+len(content[:found.end()].encode("utf-8"))}
            matches.append({"path":doc["path"],"source_sha256":doc["source_sha256"],"frame":frame,"match_span":match_span,"excerpt_span":{"start_offset":start+lo,"end_offset":start+hi},"excerpt":content[lo:hi]})
    result = {"type":"bounded_rail_library_retrieval","version":1,"rail_index_sha256":current["index_sha256"],"query":query,"limit":limit,"match_rule":"FIRST_CASE_INSENSITIVE_LITERAL_PER_FRAME","total_matches":total,"returned_matches":len(matches),"truncated":total>len(matches),"matches":matches,"semantic_completeness_claimed":False,**AUTHORITY}
    return {**result,"receipt_sha256":stable_hash(result)}


def _committed_rail_snapshot(repository,commit,paths):
    from holosim.library_git import _committed_snapshot
    parent,sources = _committed_snapshot(repository,commit,paths)
    index = build_rail_library(sources)
    if index["library_index_sha256"] != parent["index"]["index_sha256"]:
        raise LibraryError("Rail index does not match the committed parent Library.")
    receipt = {"type":"bounded_committed_rail_library","version":1,"scope":"EXPLICIT_COMMITTED_COMPARTMENTS","commit":commit,"objects":parent["objects"],"library_sha256":parent["receipt_sha256"],"rail_index":index,**AUTHORITY}
    receipt["receipt_sha256"] = stable_hash(receipt)
    return receipt,sources


def build_committed_rail_library(repository,commit,paths):
    """Bind the rail index to exact selected committed objects."""
    return _committed_rail_snapshot(repository,commit,paths)[0]


def check_committed_rail_library(repository,commit,paths,receipt):
    """Reconstruct the committed rail receipt from independently supplied scope."""
    try:
        return _same(build_committed_rail_library(repository,commit,paths),receipt)
    except LibraryError:
        return False


def retrieve_committed_rail_library(repository,commit,paths,receipt,query,*,limit=5):
    """Retrieve exact compartment excerpts after full receipt reconstruction."""
    current,sources = _committed_rail_snapshot(repository,commit,paths)
    if not _same(current,receipt):
        raise LibraryError("Committed rail receipt does not match reconstruction.")
    retrieval = retrieve_rail_library(sources,current["rail_index"],query,limit=limit)
    result = {"type":"bounded_committed_rail_library_retrieval","version":1,"commit":commit,"rail_library_sha256":current["receipt_sha256"],"retrieval":retrieval,**AUTHORITY}
    return {**result,"receipt_sha256":stable_hash(result)}
