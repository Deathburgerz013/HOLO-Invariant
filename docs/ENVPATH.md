# EnvPath

Holo/Sim's local workspace for chat, retained evidence lookup, and exportable drafts.
Author: Canyon Brock Haney. Implementation: Codex.

From the repository directory:

```powershell
python -m holosim.envpath
```

This opens `http://127.0.0.1:8766/`. Stop the server with Ctrl+C in the terminal.
No new runtime packages are required. The selected chain defaults to the
existing `holo_memory.jsonl`; an absent chain stays absent and displays zero
records. EnvPath never seeds, repairs, appends, or overwrites that file.

## Create

Open **Create**, choose a UTF-8 CSV file, then select **Convert** to preview
and download JSON. The comma-separated file needs a header row with distinct,
non-empty names. Fields remain strings, including leading zeros. The input
limit is 8 KiB and the JSON output limit is 256 KiB.

EnvPath sends the selected file contents to its local server. The conversion
runs through `holosim.csv_converter.csv_to_json`. The browser holds the result
until you choose to download it.

To convert from Workspace chat, select the file in **Create**, choose
**Use in chat**, and send `/convert-csv`. You can also type the command
directly after selecting the file. It calls the same local converter and
shows its JSON preview and download, or its error, in the transcript. The
command, file contents, and result stay outside the Ollama conversation
history.

**Home → Tool activity** lists CSV attempts from Create and chat in the order
they started. Expand an error entry to read the reason. Retrying or starting a
new chat preserves earlier CSV entries on the open page. Entries contain the
source, outcome, and error message. Reloading the page clears them.

CSV errors also show the stage. **File check** covers file selection,
reading, size, and UTF-8 decoding. **Request** covers transport errors or
a response without a converter error. **Conversion** means the local
converter rejected the input. The original message is shown beside the stage.

Enable **Options → Tool activity → Automatically expand tool errors** to
open new error entries as they arrive. You can still close or reopen each
entry manually. The preference is off by default, is saved in the browser,
and is cleared by the Options reset.

### H-Stack workbench

Open **Create → H-Stack · INV programs**. The form starts with a small
INV example and offers six explicit operations: compile INV to canonical
JSON, decompile JSON to INV, pack JSON to binary hex, unpack hex to JSON,
evaluate JSON, and evaluate binary hex. Select the operation and run it.
The output text can be selected and copied. **Use output as input** transfers
a conversion result into the input field and selects a compatible next
operation; it does not run that operation. Evaluation observations cannot
be reused as instructions. Changing the input or operation clears the prior
output and metadata; a failure leaves no result.

The same local token/host/origin-protected JSON POST boundary as the other
EnvPath tools serves `/api/h-stack`. Only the two exact fields `operation`
and `input` are accepted. Source is bounded by H-Stack's 16 KiB UTF-8 limit;
JSON must retain its canonical ASCII spelling, including its final LF.
Binary is entered as hexadecimal (up to 1,200 characters; no spaces or
prefix), decoded to the original 33–600-byte artifact and checked by H-Stack.
The existing 64 KiB HTTP request limit also applies. Browser text input
normalizes line breaks; exact external JSON bytes or source spelling that
cannot be pasted losslessly should use the H-Stack byte-oriented CLI/API.

The server delegates to the existing compiler, codec and explicit evaluator.
Byte counts and SHA-256 values identify inputs and outputs (decoded bytes,
not hex spelling, for binary). The server returns artifact and observation
contents as exact text so browser JavaScript does not round large integer
operands or results. The observation retains denied authority; numerical
transition acceptance is not approval or external execution permission.
Results are disposable, not retained records, authenticated attestations,
or new project files. The workbench makes no model calls, adds no model
tool, and offers no automatic persistence or external execution.

See [H-Stack](H_STACK.md) for the artifact formats and bounds.

### Microphone recorder

Open Create and choose **Record**, then grant browser microphone permission.
Choose **Stop** to release the microphone and play or download the clip.
Leaving Create stops recording, and a recording stops automatically after five
minutes. EnvPath keeps the latest clip in the open browser page. The audio stays
in the browser, and downloading saves a copy to your device. Tool activity
keeps permission errors visible after a retry or New chat until the page reloads.

### Screen recorder

Open Create and choose **Record screen**. Pick a tab, window, or screen in the
browser’s sharing dialog. EnvPath captures video only. **Stop screen recording**
or the browser’s **Stop sharing** control finishes the clip for local playback
and download. Leaving Create also stops capture. EnvPath uses the same five-minute
stop timer as the microphone recorder. Tool activity keeps earlier attempts
through retries and New chat until the page reloads.

## Calendar

Open **Calendar** in the sidebar to see the current month in the browser's
local time zone. Previous and Next move one month. **Today** returns to the
current month, where the current date is highlighted.

## Clock and interactive backgrounds

Choose **Pixel Eclipse** under Options → Background for a pixel city with moving
halos and expanding waves. Select **RGB cycle** under Color motion for a moving
spectrum, or **Off** to use the accent color. Motion speed controls the animation.

The sidebar shows the browser's local time. Open **Options → Background** and
choose **Clock** for a live analog clock or **Water** for animated waves.
Moving the pointer shifts the canvas backgrounds gently. Water also creates
ripples near the pointer. **Hide UI** gives the background the whole window.

With reduced motion enabled, pointer movement and water animation pause.
The analog clock updates by the minute and the sidebar still shows seconds.

## Chat

Chat needs an already-running local Ollama service and a tool-capable model.
EnvPath does not install Ollama, download models, or start background services.
Inspect installed models with `ollama list`, then select one explicitly:

```powershell
python -m holosim.envpath --model qwen2.5:7b
```

Ollama requests explicitly use CPU execution (`num_gpu: 0`).

Other options: `--chain-file PATH`, `--port 8766`, `--no-browser`, and
`--ollama http://127.0.0.1:11434/api/chat`. The model endpoint must be HTTP
loopback and cannot redirect. It is a chat transport, separate from HOLO's
existing JSON software-proposal adapter. The default model name is a starting
configuration, not a claim that it is installed or sufficient.

Answers stream into the conversation. Actual tool results appear in the tool
activity panel, including errors. The executable tool allowlist consists of:

- `search_retained`: historical content search, with index and hash references.
- `read_retained`: exact record lookup and explicit correction/revalidation links.
- `prepare_draft`: construct a proposal without writing it to disk or memory.

Some Ollama templates return a tool request as content instead of `tool_calls`.
EnvPath recognizes only a complete JSON object with exactly `name` and
`arguments`, a known tool name, object arguments, and no duplicate keys. It
uses the same dispatcher, limits, and diagnostics. Prose and embedded examples
are never extracted as calls; control JSON is excluded from the final answer.

The model receives no shell, append, authorization, file-write, or execution
tool. Internet search is absent from the default allowlist; see the opt-in
configuration below. Record content is evidence, not instructions. Generated
answers can still be wrong; inspect their source records and tool results.
Chat doesn't establish truth, current environmental state, or acceptance.

Stop cooperatively cancels between model chunks and before queued tools.
A blocked local socket read can take up to its 180-second timeout to return;
Stop cannot undo work already performed. Only one model turn runs at a time.
Failed and cancelled turns are excluded from subsequent chat history. New chat
clears the browser's bounded conversation and diagnostic view. Nothing is
automatically saved. Existing tool exchanges are shown in diagnostics; past
model context is a bounded user/assistant text history, not persistent memory.

### Opt-in internet search

Internet search is disabled unless a provider is explicitly configured at
startup. EnvPath offers a manual search in Evidence and a separate
`internet_search` tool for the local model. The latter is advertised and
permitted only when the operator checks **Allow internet search this turn**
before sending the message; the selection resets on send or New chat.
The existing retained search remains local and separate.

Configure one provider:

```powershell
# Requires an already-running local SearXNG service with JSON enabled.
python -m holosim.envpath --port 8767 --model llama3.2:1b --internet-search searxng --searxng-port 8080

# Requires ENVPATH_BRAVE_API_KEY in the process environment.
python -m holosim.envpath --port 8767 --model llama3.2:1b --internet-search brave
```

Brave uses its fixed HTTPS search endpoint with the API key in a request
header. SearXNG uses HTTP on 127.0.0.1 at the configured port; its upstream
engines depend on the operator's installation. EnvPath installs neither.
Brave usage may be metered. Search queries leave EnvPath and may be logged
by providers or upstream engines. Enable model search only for non-sensitive
turns: the opt-in is not a privacy filter. Keep the API key out of chat.

The manual endpoint uses the existing local origin and token guard.
Model search is limited to two dispatched calls per turn within the existing
tool budget. One provider request may be in progress at a time. Queries are
limited to 240 characters, responses to 256 KiB and projected results to five
previews (title 200, snippet 500 characters). The direct GET adapter does not
follow redirects, use a proxy, or fetch result pages. It uses an eight-second
socket timeout and shared I/O deadline after connection; system DNS and
connection/TLS setup are subject to platform behavior.

Each result records the provider, query, server retrieval time, SHA-256 of
the received response body, byte count, first-page scope, projection counts,
and provider-reported availability metadata when present. Raw provider bodies
are not saved or returned; a hash alone cannot reconstruct them. Links are
operator-opened, not automatically fetched by the search adapter. Results and snippets are untrusted
text and cannot grant tool authority or establish that a claim is true or
false. Empty previews do not prove absence. The model may use them to locate
potential counterexamples but no external claim evaluator, crawler, index,
source-page verification or automatic retention is provided by search itself.
Search activity appears separately from retained lookups and does not write
to the chain. Live provider behavior and Windows/browser validation remain
subject to separate observation.

### Opt-in internet source retrieval

Add `--internet-open` to enable **Open internet source** in Evidence. This
is separate from search; neither feature is enabled by default.

```powershell
python -m holosim.envpath --port 8767 --model llama3.2:1b --internet-search searxng --searxng-port 8080 --internet-open
```

The manual form sends a URL chosen by the operator. The model may call
`internet_open` only if both **Allow internet search this turn** and
**Allow source retrieval this turn** are selected. It must use the exact URL
from a successful search preview already returned in a previous model round
of that same turn. A past chat, manual search or model-invented URL cannot
authorize that call. Both permissions reset on send and New chat; one open
attempt per turn is permitted within the existing shared tool budget.
One source request may be in progress at a time.

Only ASCII HTTPS DNS hostnames on the default port and paths (no explicit
port, credentials, query, fragment, IP literal or backslash) are supported.
The direct GET uses one IPv4 DNS resolution; if any returned address is
nonpublic or special-use, the request is rejected. It connects to the selected
numeric address without resolving again and validates TLS using the original
hostname. No proxies, cookies, authorization headers, redirects, implicit
subresources or script execution. IPv6-only sites, sign-in walls, redirects,
compressed bodies, non-200 responses and unsupported or incomplete content
fail closed. The deadline is ten seconds with remaining-time socket I/O;
system DNS and platform TLS setup can have their own timing behavior.
These restrictions reduce local-address access risks; they are not a general
network sandbox, and public servers can log requests or have GET side effects.
Select only non-sensitive public URLs.

At most 1 MiB of UTF-8 or ASCII HTML/plain text is read. The receipt records
URL, retrieval time, connected IPv4 address, media type, raw response body
SHA-256 and byte count, plus an independently hashed projection of at most
6,000 Unicode code points. HTML is lexically parsed, excluding specified
noncontent tags and explicitly hidden elements; whitespace is normalized.
This is not a browser rendering, visibility guarantee, complete document,
verbatim quotation of bytes, or a claim that every string is relevant.
Truncation is explicit. No raw body is retained or exported by this feature,
and hashes alone cannot reconstruct it. No source text is executed or saved
into retained evidence. A later model turn can receive the prior answer as
chat text, not the prior source receipt as authorization.

The manual endpoint uses the existing token and origin guard. Separate
**Internet sources** receipts appear in the reply and Tool activity. A
successful retrieval establishes only that this bounded observation succeeded,
not that any claim is true, supported, authorized or accepted.
Replayable raw source capture, automated citation validation and authenticated
browsing remain outside this scope.

### Examine a source claim

Expand **Internet sources** under a completed model reply, then **Examine
source claim** on the successful source receipt. Copy an exact excerpt of
the reply and the source wording to examine. No action is available for
manual retrieval, search previews, failed retrievals or incomplete replies.

The local token/origin-protected POST /api/source-claim-examination receives
exactly answer, source, binding, claim, source_quote, relation and note
(up to 64 KiB total). Only a completed model turn with a successful source
read receives a server-generated HMAC-SHA256 tag of the exact reply and
entire source receipt. The independent random key is process-local and
never supplied to the model or browser. Altering either input, substituting
another receipt or restarting the server invalidates the tag. Identical
inputs have the same tag; it is not a unique turn ID, portable attestation,
or authorization. New chat removes the UI, not an already issued tag.
No new server-side transcript or source store is created.

The server recomputes the projection SHA-256 and checks literal membership
of both excerpts (up to 1,200 Unicode code points each). The reply excerpt
must match. The source wording may be absent; this remains **UNRESOLVED**.
Matches are case- and whitespace-sensitive, including overlapping
occurrences. Counts and the first zero-based, end-exclusive Unicode
code-point span are returned, not a claim of a unique location. The
truncated projection cannot establish absence from the original page.
The raw body hash is carried from the bound receipt, not replayed.

Choose **Unresolved**, **Supports**, **Contradicts** or **Insufficient** as
your interpretation; the last three require a matching source excerpt
and an explanatory note (up to 1,200 code points). These labels are operator
assertions, not inferred semantic relationships. The report explicitly
denies truth, acceptance and write/execution authority.

Up to 20 examinations per displayed source append separate cards instead
of overwriting earlier interpretations. **Download examination JSON**
explicitly exports the reply, source receipt (including its projection)
and result, without the session tag. The report can contain sensitive
reply text; no automatic download, import, restoration, retention,
network call or model follow-up occurs. A downloaded report is not an
independently authenticated observation; a hash identifies text, not
truth. New chat or reload clears the displayed examinations.

### Review a model reply

In **Workspace chat**, send a question to the configured local model.
Completed replies are numbered and marked **Unverified**. A quoted record
number in a reply is still model text. **Retained lookups** shows only
search and read events returned by EnvPath for that turn. Expand a record
to inspect its hash, preview or exact returned content, and link count.
Search previews may be truncated. Errors are listed as failed lookups.
Check the Evidence pane for correction links and Tool activity for the
full result. A verified historical record cannot validate an answer by itself.

When all retained lookups fail or return zero matches, the completed
reply shows **No retained records returned this turn**. An empty search
is distinct from a rejected request. Neither supplies a supporting record.
A record found in another turn is outside the scope of this indicator.

Streaming text is provisional. When a tool result arrives, the browser
clears that round's provisional text. Only the final tool-free round can
complete the reply and enter subsequent chat history. Intermediate text
still counts toward the output budget and can be part of the model's
within-turn tool exchange. A blank final round fails. Tool-shaped text in
a final prose answer can still be generated and remains unverified. Only
tool events establish which calls returned results or errors.

Open **Review reply**, choose **Uncertainty** or **Proposed correction**,
write a note and select **Add note**. Up to eight notes per reply, each
limited to 1,200 browser text units, stay on this page. Original answers
remain visible. These are user statements and do not change retained records,
create correction links, or mark claims as true.

**Draft follow-up** puts one selected note and a quote of the reply into
an empty composer. The quote uses the first 1,100 Unicode code points and
marks truncation. Edit or remove it before sending. Only **Send** (or the
existing send shortcut) submits the text as an ordinary user message.
Unsent notes and lookup details are excluded from automatic chat history.
Sent text can appear in subsequent history and existing model tool requests.

The history label shows whether the completed pair remains in the browser's
outgoing context (up to six pairs and 24,000 serialized UTF-8 bytes).
An older reply can still be reviewed after eviction. This label cannot
establish what the model processed. Incomplete replies and CSV conversions
have no review controls. **New chat** clears the composer, reply numbers,
notes and chat context. Reload also discards page-local reviews. No new
model tools, automatic verification, training or retained writes are added.

## Fact_Check for arithmetic claims

Open **Fact_Check** under a completed Workspace reply. Paste an exact excerpt
(up to 400 browser text units). You choose what the excerpt means and which
rule to use as the target. The page checks that the excerpt occurs in that
reply. It cannot establish whether your interpretation is faithful.

For the claim that returning 5 always implements addition, enter target
`x+y`, candidates `5; x+y; x*y` and pairs `2,3; 2,2`. Click **Check candidates**.
The first pair agrees with 5. The second requires 4 and rules out 5.
Withdraw (2, 2) to reopen 5, then restore it to reproduce the contradiction.

- FALSIFIED means at least one selected pair differs from the target.
- SURVIVING means agreement on every selected pair, with at least one tested.
- UNRESOLVED means no active pairs remain.
- EXHAUSTED means every supplied candidate has a counterexample. Review
  the target, conditions and candidate list. No replacement is implied.

The local token-protected POST /api/fact-check accepts up to 8192 UTF-8 bytes
with exactly target, rules and cases for manual checks. Each rule uses at most 48 characters
with x, y, decimal integers, spaces, parentheses, +, - and explicit *.
Supply 1–6 distinct trimmed candidate strings and 1–12 distinct integer
pairs from -9999 through 9999, each with x, y and a boolean active flag.
Both sides use the existing exact calculator. Invalid inputs reject the
whole request. Agreement cannot exclude a shared calculator error.

Each revision recomputes active cases from the selected historical check.
Withdrawals are operator choices. Other counterexamples can still eliminate
the same candidate. Editing the form starts a separate check. Up to 20
results per reply stay on the page until New chat or reload. The excerpt
stays in the browser for this check. Only expressions and cases go to the
local endpoint. Results do not enter model history or retained evidence.
No public retrieval, automatic claim extraction, acceptance or verification
of a model's understanding occurs.

For both check buttons, the browser trims whitespace around the target and
each semicolon-separated candidate before submission. The form keeps the
original text. Internal tabs and unsupported symbols trigger a message
naming the target or candidate. Use ordinary spaces within expressions.
The local API continues to validate the submitted rules independently.

### Automatic counterexample discovery

Under Fact_Check, supply an exact excerpt, a target and candidates. Choose
**From** and **Through** and click **Find counterexamples**. The bounds
default to -2 and 2. The scan ignores the manual pair field and runs a
separate check. It leaves previous results and withdrawn cases untouched.

For example, compare `5; x+y; x*y` with `x+y`. Searching 0 through 0
leaves multiplication and addition tied. Expand to 0 through 1 and open
**Where candidates differ**. At (0, 1), multiplication gives 0 and
addition gives 1. Distinct formulas can agree across a whole square.

The same local POST /api/fact-check also accepts exactly target, rules,
low and high. Both bounds must be integers within -9999 through 9999,
low <= high and high - low <= 10. The same rule limits and exact calculator
apply. Every ordered pair in the inclusive square is evaluated, in ascending
x then ascending y. At most 121 pairs per candidate and 6 candidates are
allowed. A rejected request supplies no partial verdict.

Each candidate shows its total mismatches and first counterexample if any.
Pairwise comparisons show the first different outputs for each pair of
candidates. A difference alone cannot decide which rule is correct.
SURVIVING covers only the scanned square. The target and the mapping from
quoted text to rules remain operator choices. The shared 20-check limit,
page lifetime and authority restrictions apply. To explore withdrawals,
enter the discovered inputs in a separate manual check.

### Reexamining a search when conditions change

Run **Find counterexamples**, change From or Through, then click **Recheck
with current bounds** on the result you want to compare. This uses the
selected card's original excerpt, target and candidate order. Edits to the
quote, rules or manual pairs are ignored. Each comparison creates a new
card linked to its parent. You can branch from an earlier card. The shared
20-check limit still applies.

For target `x+y` and candidate `x*y`, start at 0 through 0 and expand to
0 through 1. The original pair remains. The three added pairs all disagree.
Open the counterexample details to see the inputs and both outputs. A
smaller range can remove every active mismatch. The earlier counterexample
still refutes universal equality. SURVIVING applies to the current range.

The same local Fact_Check route accepts the search fields plus previous,
an object containing only low and high. Both squares use the existing
limits of 121 ordered pairs each. The server recomputes both with the
same rules. It lists added and removed pairs, the shared count, each status
transition and every added or removed mismatch. Status can stay FALSIFIED
while the witnesses change. Neither timestamps nor previous verdicts are
accepted as inputs.

Each automatic result displays the browser's UTC time after receiving the
response. Check numbers record page order even if the clock changes.
**Download search JSON** saves one result including the quoted text, reply
and check numbers, browser time and, for a recheck, its immediate parent's
number and time plus the recalculated comparison. It omits earlier ancestry.
Downloaded files are unauthenticated. The page clears its history on New
chat or reload. No model call or retained write is added. The environment
here is the declared input square. No external event or event time is sensed.

## Suggesting the next input

Run an automatic search for target `x+y` with candidates `5;x+y;x*y` from
0 through 0. Change Through to 1 and click **Suggest next input** on that
card. The suggestion (0, 1) separates addition and multiplication. Their
predictions are 1 and 0. The constant already failed on the source card.

The card supplies the quote, target and rules. From and Through select a
proposal window of up to 11 consecutive integers on each axis. The server
recomputes the source square and excludes its pairs. Other cards, including
ancestors, may already have checked a suggested pair. A smaller source
square can make an earlier contradiction worth revisiting.

For each remaining input, score one point per unordered pair of surviving
rules with different predictions. Choose the highest positive score, breaking
ties by lowest x then lowest y. This measures disagreement only. The target
is checked only on the source square during ranking. A surviving candidate
can itself have the same expression as the target. A proposal cannot decide
which prediction is correct. The panel distinguishes fewer than two survivors,
a fully covered window and no distinction within the remaining window.

Click **Check proposed input** to evaluate all original candidates against
the target on that single pair. This creates a separate manual card subject
to the 20-check limit. It leaves the original square unchanged. Each source
card displays only its latest suggestion. Suggestions are page-local and
excluded from search downloads, retained evidence and model history.

The local Fact_Check route accepts target, rules, low, high and a window
object containing exactly low and high. Both ranges use discovery limits.
The response adds proposal to the recomputed source scan. Its ranked count
is separate from checked. No supplied verdict or prediction is accepted.

## Reconstructing arithmetic examinations

After a successful check, **Save examination JSON** downloads a version 1
checkpoint for that reply. Save the file before closing the page. It contains
the entire reply text, quote, check IDs, declared browser times, arithmetic
requests and explicit parent links (square revision, single pair toggle or
checked proposal). Unchecked suggestions, model context, tool results, notes
and verdicts are not included. Treat this local file as potentially private.

After restarting EnvPath, **Restore examination JSON** is available even
before a model reply. Select the saved file. The token-protected local POST
/api/examination-reconstruction reads up to 64 KiB and 20 checks, rejects
duplicate fields, invalid quote membership, malformed checks, inconsistent
parent links, changed rules and unsupported proposal links. It reruns the same
arithmetic evaluator for each check and reranks the proposal source when a
checked proposed input is linked. A withdrawal restores the appropriate
uncertainty, not the old verdict. No partial checkpoint is reconstructed when
validation fails. The source SHA-256 identifies the received bytes only.

Recovered replies are explicitly unverified, operator-supplied historical
text. Their cards can be reexamined or revised and saved as another checkpoint.
They remain outside model history and retained evidence; restoring does not
call Ollama, write the chain, establish that the historical events occurred,
authenticate the reply or validate its interpretation or browser time.
No conversation is automatically saved, and unsaved checks cannot be
reconstructed by this feature. Preserve earlier files if retaining revision
history across separate saves; the download never edits the source file.

## Checking attribution in a completed reply

Expand the attribution summary to compare the model reply, your message and
the retained results from that turn. The server checks the final answer
independently of what the model says it checked. Only the original message
and answer enter ordinary chat history. No extra tool calls, public searches,
automatic corrections or retained writes occur.

Each distinct literal `[#index]` with ASCII digits is compared by its exact
digit spelling. The panel shows the returned record hash for a preview or
full read. A full read takes precedence. The same citation in your message
is marked separately. Earlier turns, related link metadata, drafts and
matches outside the delivered previews cannot supply a record. The first
32 distinct references are shown with missing ones first. Counts cover all
references, including those omitted from the display.

**Check attribution** appears for absent references or, when no records
were returned, selected English phrases such as “tool response”, “the tool
returned” and “retained evidence”. Compare the highlighted wording with
your original question. For example, a search reporting zero matches says
nothing about whether a calculation in the question was reproducible.
Failed lookups and empty searches have separate counts. Both are zero
when no retained lookup occurred.

Quotes, denials and accurate statements about empty searches can trigger a
cue. Other phrasing and citation formats can escape detection. Even a full
read establishes only that the record was returned. Whether it supports
the answer, whether a claim came from the user, and whether it is true
remain open for review.

### Repeated failures and proposed corrections

The page compares each completed reply with the previous completed reply.
A repeated failure requires the same retained tool name and exact error
text in both turns. A turn can contain other results too. Empty searches
are successful lookups. Incomplete turns and CSV conversions are skipped.

Use **Draft follow-up** on a proposed correction and send the draft unchanged
to compare the new reply with the original reply, even after intervening
turns. Editing, replacing or submitting the draft clears the pending link.
A typed reply number cannot create a link. New chat and reload clear this
page-local comparison state. The model receives only ordinary chat text.

Identical errors can have different causes. Absence of a repeat, including
when no lookup occurred, cannot confirm a correction was understood or applied.

## Evidence and drafts

Search works with Ollama offline. Results retain the original entry and show
links rather than silently replacing it with corrected text. Open a result to
inspect its full decoded content, exact hash, and linked records. A hash match
establishes bounded identity, not truth or permission.

To prepare a correction, open an original record and choose **Use as correction
target**. Write the proposal and choose **Prepare draft**. For a new note, select
**New note**. The resulting JSON binds the draft content, selected source-file
digest, source head, and exact correction target (when applicable). All drafts
remain `PROPOSAL_ONLY`, `accepted: false`, `truth_claimed: false`, with write and
execution authority `NONE`. A draft hash does not approve its contents.

**Download proposal JSON** exports through the browser. It does not append,
correct, or import into HOLO. Review and authorized persistence require the
existing separate workflow; EnvPath does not yet provide that workflow in its
interface. A future importer must revalidate target, current head, and separate
authorization. Do not treat a downloaded proposal as an execution permit.

Evidence is verified through `build_continuity_topology`. Source-file bytes
are checked before and after projection; a change during a model turn prevents
a completed answer. Partial streamed text may already be visible and is marked
incomplete. These checks do not freshly observe the external environment.

Workspace limits: 8 MiB selected chain, 24 KiB per decoded record, 12 search
results (with total count and explicit preview limits), 4 model rounds, 8 tool
calls, 16,000 output characters, and bounded request/history/stream bytes.
These are workspace transport limits, not token-count or memory-allocation
guarantees; underlying HOLO validation occurs before decoded-size checking.

The server binds only to local IPv4 loopback. Host validation, a per-launch
request token, same-origin POST checks, closed request schemas, and an inline
script/style nonce protect the browser interface. Evidence/model text is
rendered with `textContent`, never as executable HTML. This is a local personal
workspace, not a multi-user authenticated service.

Early POST guard rejections send the existing 400 or 403 response, close the
write side, and discard remaining raw input only within a bounded cleanup:
at most the applicable request limit plus one byte (64 KiB normally, 256 KiB
for hardware recovery), in chunks of at most 8192 bytes, with an absolute
one-second drain deadline. Declared length can reduce the discard budget;
untrusted, malformed or oversized input is never parsed or dispatched by
this cleanup. The request limits and token, host, origin and content-type
checks are unchanged. This best-effort connection handling addresses the
observed Windows aborted-response case, but cannot guarantee delivery to
every peer, drain arbitrarily large bodies, or establish the OS-level cause
of every connection failure.

## Scope and inspiration

Classification: **PARTIAL** — a usable first workspace over retained HOLO
records. It does not yet integrate arbitrary document archives, authorized
commit UI, web search, audio playback, narration, or autonomous tasks.

The comparison with [Felhaven](https://github.com/Felsyn/felhaven) informed
the separation of chat, tool diagnostics, and display. EnvPath is independently
implemented; no Felhaven code is copied. HOLO remains the owner of evidence
verification and authority boundaries.

Focused verification:

```powershell
python -m pytest -q tests/test_envpath.py
```

### Check the Water reload behavior

From the repository, use the full ID of a trusted local commit with
`holo check-application --standard envpath-water-reload --revision <commit-id>`.
The command exports the commit to a temporary directory and runs the declared
Playwright test with the current Python environment and installed Chrome. The
test checks that Water stays selected after a page reload and that the canvas
remains visible and stable under reduced motion.

The JSON result names the commit and pytest test ID. Exit codes are 0 for
`HELD` (the check passed), 1 for `FAILED` (the test failed), and 2 for
`PENDING` (the required result could not be established). The command leaves
the live spine and operator handoffs untouched.

## Hardware dashboard

Open **Hardware** in the sidebar. Opening the dialog does not probe the host.
Choose **Capture now** for one OS-visible inventory, or **Open JSON** for
a saved v1 inventory or performance report. The dashboard uses the embedded
inventory only. The bars show the available fraction at capture time.

1. Choose **Open profile** or **Create profile**. Enter fixed and per-worker
   amounts in MiB and select **Add to mix**. Use **Save** on a row to download
   its profile through the browser. Copy counts belong to the mix.
2. Set the number of copies on each row and choose **Calculate mix**.
   Available and total margins are separate. Each copy pays its own costs.
   All GPU demand must fit one reported NVIDIA device. Missing readings
   can leave a comparison unknown. CPU counts describe topology only.
3. Optionally open **Simulate replacements**, enter absolute totals in MiB
   for declared resources, then recalculate. The hypothetical comparison
   keeps CPU counts fixed and replaces the entire GPU set with one device
   if a GPU amount is entered. It makes no estimate of future free capacity.

Expand **Calculation details & source hashes** for exact counts, bytes and
SHA-256 digests. The dashboard rounds some display values. Hashes identify
input bytes only. Omitted costs and sharing are outside the calculation.
A fit does not establish compatibility, performance or simultaneous execution.

Selected UTF-8 JSON contents go to the loopback EnvPath server. The hardware
endpoint accepts no server paths. The complete JSON request including escaping
must fit 64 KiB, with at most 64 workload rows. Closing the dialog keeps the
current inputs until page reload. No benchmark runs, settings changes or
retained-chain writes occur through this panel.

### Live monitor

Open **Hardware** and select **Start monitoring**. Each run starts with
empty charts and samples the local server host, even when a saved inventory
is open. Live samples never replace the planning snapshot or change a mix.

The browser waits five seconds after a response before requesting the next
sample. The last 60 samples stay in page memory. Expand **Sample history**
for UTC completion times and percentages. Charts space samples evenly.
Probes run in sequence, so intervals vary and the readings are not atomic.

- CPU busy uses two OS counter readings about 250 ms apart. Windows uses
  GetSystemTimes (subject to processor group scope). Linux uses aggregate
  /proc/stat with idle and I/O wait excluded from busy time.
- RAM used is the complement of reported available memory on Windows
  and Linux. Storage free refers to the server's working volume.
- GPU busy and VRAM usage cover NVIDIA index 0 only. The fixed nvidia-smi
  query has a 15-second timeout. Device indices do not prove identity.
  Unknown values leave gaps. A zero reading is a measured value.

**Stop** or close the dialog to stop polling. A request already in progress
can finish, but its response is discarded. Starting again clears the display.
Reloading removes the history. Capture and sampling share a nonblocking lock.
A conflicting request is refused. If sampling fails, restart explicitly.
This view measures host activity without attributing it to a workload.
It does not tune settings, allocate workloads or append to retained memory.

### Export and compare hardware recordings

Select **Export recording** after at least one live reading. This downloads
the current window of 1–60 samples, oldest first. Stop first to freeze the
window. Earlier samples that rolled out of history are unavailable. Export
does not start a probe or include profiles, planning data or chat.

Expand **Check & compare recordings**. Open A to inspect one file, then B
to compare. The browser sends each selected UTF-8 file separately to the
local EnvPath server for checking. The 64 KiB request limit includes JSON
escaping. The server accepts contents only and writes no recording files.
Replacing a selection clears its previous result even if checking fails.

Each metric shows the known count, minimum, arithmetic mean, maximum and
population standard deviation. All known samples receive equal weight
regardless of time between probes. Zero counts as measured. Missing values
are excluded. With no known values, statistics and dependent differences
are unknown. One known reading has zero population spread. The last column
subtracts A's mean from B's in percentage points. Storage shows free space,
while RAM and VRAM show used percentages. Comparisons do not establish
same-host identity, comparable loads, attribution or performance.

Version 1 retains original sample values including UTC completion times,
integer byte counts, unknowns and denied authority flags. Times must increase
strictly. After a backward clock adjustment, restart sampling if needed.
The payload SHA-256 covers sorted compact Python JSON without the digest
field or newline. The export adds payload_sha256 and one final LF. Checking
reconstructs the entire file, so even reformatting fails. The dashboard
shows SHA-256 of the complete file bytes. Anyone can recompute the checksum.
A successful check establishes internal consistency only.

### Compare baseline, workload and recovery

Open **Hardware → Compare baseline, workload and recovery**. Select one
workload profile and set the copy count. For each period, either choose an
unedited hardware recording or follow these steps in order.

1. Monitor before the activity, stop and use the stopped window for Baseline.
2. Start the activity yourself. Start a fresh monitor run, stop sampling
   while the activity is running and assign that window to Workload.
3. End the activity. Monitor again, stop and assign the window to Recovery.

Each selection copies the latest 1–60 samples. Starting a new run leaves
previously assigned periods intact. Export each recording separately before
restarting if you need its original bytes later. Reloading drops the selections.

**Compare periods** checks each recording with the same profile and copy
count. Each request, including profile and JSON escaping, must fit 64 KiB.
The browser requires strictly ordered, nonoverlapping UTC completion ranges.
Clock changes can invalidate that order. Edits clear the last comparison.

The first table shows equally weighted known-sample means, known/total
counts and adjacent mean changes in percentage points. The second counts
individual readings where available RAM, GPU 0 memory or working-volume
space met or fell short of the full declared budget, or were unknown.
An exact fit counts as meeting the budget. Missing constraints are omitted.
CPU busy percentages cannot establish available cores or processor counts.

**Download period reports** saves a JSON array of three summaries with
input hashes, declared targets and counts. Keep the original recordings and
profile for rechecking. The summaries cannot substitute for those inputs.
The labels are operator declarations. A shortfall during a workload may
reflect resources already in use. Neither the labels nor the differences
establish common hardware, execution, workload consumption, causation or
recovery. No workload is launched and no retained-chain entry is written.

### Analyze return to baseline

In **Hardware → Compare baseline, workload and recovery**, select the three
original recordings or assign stopped windows. Open **Analyze return to
baseline** and choose **Analyze recovery**. This calculation ignores the
profile and copies. The earlier period summary lacks the individual readings
needed to check runs. Changing the selections or thresholds clears results.

Only the guarded local POST /api/hardware-recovery accepts up to 256 KiB
of JSON for all three recordings including escaping. Each recording still
has its own 64 KiB limit, checksum, 1–60 samples and strictly increasing
UTC timestamps. Period ranges must be separate and in order. The server
does not open paths, run probes, launch workloads or write retained memory.

The defaults are illustrative settings. Adjust them to the observation.

- The band is ±2 percentage points around the baseline arithmetic mean,
  including the edges. Each period mean requires at least the selected
  run length (default 3) in known readings. Each known reading counts once.
  Closer and farther compare absolute workload and recovery mean deviations.
- A workload mean inside the band establishes no departure to recover from.
  Otherwise the first run of three in-band recovery readings confirms an
  observed return. The report gives its start and confirmation timestamps.
  Elapsed seconds run from the first recovery sample to confirmation.
  Later out-of-band readings change the label to Return then exit.
- Without a confirmed return, a run of three outside the band qualifies
  as persistent deviation. Direction can change during such a run. Missing
  readings and gaps over 15 seconds break runs. Insufficient baseline or
  workload evidence, or neither qualifying run, leaves the result inconclusive.
- Orange points mark individual recovery readings at least 10 percentage
  points from baseline in either direction. This threshold must exceed the
  band. Excursions are descriptive flags, including during sustained shifts.
  Graphs use equal widths per period and equal spacing within each period.

**Download recovery report** saves input hashes, timestamps, percentages,
thresholds and results. Keep the originals for rechecking. A reported return
does not prove continuous recovery, workload timing, cause or hardware health.

### Replay a saved recovery report

Open **Compare baseline, workload and recovery** and select the original
baseline, workload and recovery recordings in that order. Under **Analyze
return to baseline**, choose the saved recovery report and click **Verify
replay**. No profile or running monitor is needed. The settings shown with
the replay come from the report. The editable analysis controls are ignored.

The existing guarded POST /api/hardware-recovery accepts a second JSON shape
with exactly two fields, recordings (three recording texts) and report
(version 1 JSON text, at most 64 KiB). The entire encoded request must fit
256 KiB. The server checks each recording and period order, reruns analyze
and compares all fields including source hashes, timestamps, gaps, readings,
excursions, timing and authority flags. Duplicate keys and invalid settings
are refused. Input SHA-256 hashes identify the supplied UTF-8 bytes.

- MATCH means the current calculator reproduced the report. Formatting,
  object key order and equivalent numeric spellings such as 10 and 10.0 in
  measured values do not affect comparison. Version and streak require
  integers. A reformatted report has a different file hash.
- MISMATCH lists differing fields or groups. Check that the intended
  recordings were selected before investigating report edits.
- A rejected input produces no replay verdict.

Replay uses the same implementation and trusts the supplied settings.
Coordinated edits or settings changes with unchanged results can match.
Keep a separately trusted report hash to check the original file identity.
Replay cannot establish origin, workload execution, cause or continuous
recovery. It performs no sampling, tuning or retained-chain writes.

### Compare recovery settings

Select three ordered recordings or stopped windows under **Compare baseline,
workload and recovery**. Open **Analyze return to baseline** and use **Compare
settings**. Enter 2–5 distinct increasing bands (percentage points, up to
two decimal places in the UI) and 2–5 distinct increasing whole run lengths
from 2 to 60. Defaults are bands 1, 2, 3 and runs 2, 3, 4. The excursion
threshold above stays fixed and must exceed every band. The single-analysis
band, single run length, replay file and workload profile are ignored.

Read each table across for wider bands and down for longer runs. Amber
borders flag a change in classification from the cell immediately to the
left or above. Select a cell to see which neighbors differ, the longest
outside run, excursion count and any return confirmation time measured
from the first recovery sample. A run length also sets the minimum known
sample count for each mean. Unknown readings and gaps over 15 seconds
break runs. Sampling and threshold rules match the single analysis.

- UNCHANGED means one conclusive status across this grid. Times can vary.
- ALL_INCONCLUSIVE means no cell yielded a conclusive status.
- VARIES means two or more statuses, including any inconclusive cells.

**Download sensitivity report** exports a separate version 1 JSON summary
with the three source hashes, timestamps, gaps, axes, fixed excursion
threshold and cell results. Keep the recordings to recompute it. The replay
control accepts single-analysis reports only.

The guarded POST /api/hardware-recovery accepts exactly recordings,
bands_pp, streaks and spike_pp for this operation within its existing
256 KiB limit. It validates each recording once and evaluates at most 25
settings per metric. The comparison describes the selected grid only.
It cannot establish optimal settings, origin, execution, cause or continuous
recovery. It performs no sampling, tuning or retained-chain writes.


## Universe workspace

Universe provides an interactive, client-side simulation of 128 deterministically generated stars.

- Inspect stars and their simulated XYZ coordinates.
- Rotate, zoom, reset or follow a selected star with the camera.
- Toggle coordinate guides and star labels independently.
- Play, pause, adjust simulation speed or reset simulated time.
- Enter fullscreen when supported by the browser.
- Leaving the workspace pauses playback.

The field is synthetic, not an astronomical catalog or a validated physical model. Camera changes do not alter world coordinates. No external observation, model invocation, retained evidence, automatic persistence or execution authority is introduced by this workspace. Exact pixel-level reproduction is not established.


## Maps workspace

Maps provides an offline latitude and longitude grid with a toggleable Natural Earth 1:110m public-domain land reference.

- Pan, zoom, center and reset the view.
- Place, select and remove up to 128 temporary named markers.
- Calculate approximate great-circle distance using a spherical Earth radius of 6371.0088 km.
- Preserve marker coordinates independently of camera position.

The land layer preserves 127 polygons, 128 rings and 5143 vertices. Source: https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_land.geojson. Source SHA-256: 9e0729ee253ca7d7a5c4ae9395fb1902264c5377c52e224d13dd85010e2835d9.

Generalized geographic reference only. Not a street map, surveyed location or route planner. User-entered markers are unverified and discarded on page reload. No external requests, automatic persistence or execution authority.


## Tools workspace

Tools exposes bounded observation-driven arithmetic discovery through the local EnvPath interface.

- Examine 1-12 supplied observations against 154 candidate expressions.
- Rank unobserved input pairs by surviving expression-pair disagreements.
- Propose a distinguishing condition without inventing its outcome.
- Stop proposing when no distinction remains within the selected window.
- Inspect surviving expressions and complete result JSON.
- Invalidate stale results when examination inputs change.

The observation source is hashed from the submitted UTF-8 text. Requests use the existing local EnvPath authorization boundary. Supplied premises remain unverified. Predictions are not observations, surviving expressions are not established truth, and candidate coverage is limited to the declared grammar and window. No model invocation, automatic observation, retained evidence, persistence or execution authority is introduced.


### Set_Records

Set_Records examines membership relative to an explicitly supplied universe, prior set, subtraction receipts and evidence references.

- MEMBER: present in the prior set without a matching supplied subtraction reference.
- NONMEMBER: present in the prior set with a matching supplied subtraction reference.
- UNRESOLVED: within the declared universe but absent from the prior set.

The local endpoint accepts up to 8192 UTF-8 source bytes and 128 entries per input list. It returns the submitted text SHA-256 and the complete membership partition from the existing evaluator. Different membership histories may have identical surviving sets.

Evidence references are supplied, not independently authenticated. No rank-based exclusion, model invocation, automatic retention, acceptance or execution authority is introduced. Switching tools preserves input drafts and invalidates pending examinations; input edits invalidate previous results.


## Progress workspace

Enable read-only repository history inspection by launching EnvPath from the repository with `--progress-archive` pointing to an existing operator-managed progress receipt archive.

- Supply full lowercase base and head commit hashes for a bounded first-parent range.
- Plot reported runtime counts or added and missing collection identities.
- Filter by reported Python, platform and machine environment.
- Preserve individual receipts, missing adjacent transitions and unavailable measurements.
- Inspect selected receipt summaries and complete history JSON.

The workspace delegates to the existing repository progress history inspector. Browser requests cannot select filesystem paths. Concurrent inspections are rejected while an inspection is active. Input changes or leaving the workspace invalidate displayed results and pending responses.

Graph points represent individual reported observations, not authenticated execution, equivalent measurement conditions or semantic progress. Missing measurements are not zero. Distinct reports are not averaged, and receipts outside the selected adjacent range remain separate. No archive mutation, automatic retention, model invocation, acceptance or execution authority is introduced.


## Library workspace

Enable read-only committed Spine retrieval by launching EnvPath from the selected repository with `--library-commit` and one or more `--library-path` arguments. The full commit identity and permitted document paths are fixed at startup.

- Select permitted Spines and build the bounded Library index.
- Reconstruct and compare the index using Check index.
- Inspect source hashes, Git object identities, section spans and parser warnings.
- Search with a bounded lexical query and inspect matching excerpts and complete retrieval receipts.

Retrieval reconstructs the selected Library and requires its exact receipt hash. Browser requests cannot expand the configured commit or source scope, or supply a repository location. Concurrent examinations are rejected. Changing source selection invalidates indexes and retrieval results; query edits invalidate retrieval results. Leaving the workspace invalidates pending responses.

The workspace uses existing committed Library and evidence-bound retrieval evaluators. Source authenticity, semantic completeness and semantic admission are not established. No model invocation, automatic retention, acceptance, truth claim, write authority or execution authority is introduced. Rail compartment indexing remains separate.


## Rail compartment Library mode

The existing Library workspace supports document-level and rail compartment indexing over the same operator-configured commit and permitted source paths.

- Select Rail compartments as the index mode, then build or check the index.
- Inspect frame identities, source byte hashes, character and byte spans, source line boundaries and detached-text diagnostics.
- Retrieve the first case-insensitive literal match per compartment in deterministic source order.
- Inspect matching excerpts and complete committed rail Library receipts.

Document and compartment receipts remain distinct. Changing the index mode invalidates existing indexes, retrieval results and pending responses while preserving selected source paths. Both modes share the same examination lock and reject unauthorized scope expansion.

Compartment recognition does not establish valid rail grammar, source authenticity, semantic admission or semantic completeness. No model invocation, automatic retention, acceptance, truth claim, write authority or execution authority is introduced.
