"""Local Tools workspace for supplied observations and membership sources."""

CSS = r"""
#tools-panel{position:relative;margin:20px 24px;padding:18px;border:1px solid var(--line);border-radius:16px;background:var(--surface);min-width:0}
#tools-panel[hidden]{display:none}
.tools-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.tools-header h2,.tools-pane h3{margin:0}
.tools-grid{display:grid;grid-template-columns:minmax(280px,0.8fr) minmax(0,1.2fr);gap:14px;align-items:start}
.tools-pane{display:flex;flex-direction:column;gap:12px;min-width:0;padding:16px;border:1px solid var(--line);border-radius:12px;background:var(--field)}
.tools-pane>*{min-width:0;max-width:100%;box-sizing:border-box}
.tools-pane p{margin:0;overflow-wrap:anywhere}
.tools-pane label{display:block}
#tools-discovery-source{box-sizing:border-box;width:100%;min-height:220px;resize:vertical;font:13px/1.6 monospace}
.tools-window{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:10px}
.tools-window input{box-sizing:border-box;width:100%;min-width:0}
.tools-result{display:flex;flex-direction:column;gap:10px}
.tools-result[hidden],#tools-discovery-output[hidden]{display:none}
#tools-discovery-proposal{padding:12px;border:1px solid var(--line);border-radius:8px;color:var(--accent);font-weight:600;overflow-wrap:anywhere}
#tools-discovery-survivors{max-height:160px;overflow:auto;font:12px/1.6 monospace}
#tools-discovery-output{max-height:420px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.5 monospace;margin:0}
#tools-discovery-view[hidden],#tools-set-records-view[hidden],#tools-set-records-output[hidden]{display:none}
.tools-tabs{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.tools-tabs button[aria-pressed="true"]{border-color:var(--accent);color:var(--accent)}
#tools-set-records-source{box-sizing:border-box;width:100%;min-height:260px;resize:vertical;font:13px/1.6 monospace}
.tools-membership-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.tools-membership-group{min-width:0;padding:10px;border:1px solid var(--line);border-radius:8px}
.tools-membership-group strong{display:block;margin-bottom:8px;font-size:12px;color:var(--accent)}
.tools-membership-list{white-space:pre-wrap;overflow-wrap:anywhere;max-height:180px;overflow:auto;font:12px/1.5 monospace}
#tools-set-records-output{max-height:420px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.5 monospace;margin:0}
@media(max-width:600px){.tools-membership-grid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:900px){#tools-panel{margin:12px;padding:12px}.tools-grid{grid-template-columns:minmax(0,1fr)}}
"""

HTML = r"""
<section id="tools-panel" aria-labelledby="tools-heading" hidden>
  <div class="tools-header">
    <div><h2 id="tools-heading" tabindex="-1">Tools</h2><p class="small">Bounded examinations</p></div>
    <button id="tools-close" type="button">Close</button>
  </div>
  <div class="tools-tabs" role="group" aria-label="Tools examinations">
    <button id="tools-discovery-open" type="button" aria-pressed="true" aria-controls="tools-discovery-view">Invariant discovery</button>
    <button id="tools-set-records-open" type="button" aria-pressed="false" aria-controls="tools-set-records-view">Set_Records</button>
  </div>
  <div id="tools-discovery-view" class="tools-grid">
    <div class="tools-pane">
      <h3>Supplied observations</h3>
      <label for="tools-discovery-source">Observation JSON</label>
      <textarea id="tools-discovery-source" spellcheck="false" placeholder='{"observations":[{"x":0,"y":0,"result":0}]}'></textarea>
      <p class="small">Enter 1–12 distinct integer input pairs and their observed results. The placeholder is a format example, not evidence.</p>
      <h3>Next-condition window</h3>
      <div class="tools-window">
        <div><label for="tools-discovery-low">Low</label><input id="tools-discovery-low" type="number" min="-9999" max="9999" step="1" value="0"></div>
        <div><label for="tools-discovery-high">High</label><input id="tools-discovery-high" type="number" min="-9999" max="9999" step="1" value="2"></div>
      </div>
      <p class="small">At most 11 integer values on each axis.</p>
      <button id="tools-discovery-run" type="button">Examine observations</button>
      <div id="tools-discovery-status" role="status">Supply observations to begin.</div>
    </div>
    <div class="tools-pane">
      <h3>Examination result</h3>
      <p class="small">Bounded arithmetic candidates. No target expression, inferred ground truth, or automatically obtained outcome.</p>
      <div id="tools-discovery-result" class="tools-result" hidden>
        <p id="tools-discovery-summary"></p>
        <p id="tools-discovery-proposal"></p>
        <h3>Surviving expressions</h3>
        <p id="tools-discovery-survivors"></p>
        <p class="small">Predictions are not observations. Source premises are not validated; acceptance and authority remain denied.</p>
        <h3>Complete result JSON</h3>
        <pre id="tools-discovery-output" tabindex="0" hidden></pre>
      </div>
    </div>
  </div>
  <div id="tools-set-records-view" class="tools-grid" hidden>
    <div class="tools-pane">
      <h3>Supplied membership source</h3>
      <label for="tools-set-records-source">Membership JSON</label>
      <textarea id="tools-set-records-source" spellcheck="false" placeholder='{"observation_id":"control","universe":["A","B","C"],"prior_set":["A","B"],"subtract_receipts":[{"member":"B","evidence_receipt_hash":"e1"}],"evidence_receipt_hashes":["e1"]}'></textarea>
      <p class="small">Declare the universe, prior set, subtraction receipts and evidence references. Use empty lists if there are no subtractions or references. The placeholder is an example, not evidence.</p>
      <p class="small">At most 128 entries per list and 8192 UTF-8 source bytes.</p>
      <button id="tools-set-records-run" type="button">Examine membership</button>
      <div id="tools-set-records-status" role="status">Supply membership JSON to begin.</div>
    </div>
    <div class="tools-pane">
      <h3>Membership partition</h3>
      <p class="small">Membership is relative to the supplied scope. Evidence references are supplied, not independently authenticated.</p>
      <div id="tools-set-records-result" class="tools-result" hidden>
        <p id="tools-set-records-summary"></p>
        <div class="tools-membership-grid">
          <div class="tools-membership-group"><strong>MEMBER</strong><div id="tools-set-records-members" class="tools-membership-list"></div></div>
          <div class="tools-membership-group"><strong>NONMEMBER</strong><div id="tools-set-records-nonmembers" class="tools-membership-list"></div></div>
          <div class="tools-membership-group"><strong>UNRESOLVED</strong><div id="tools-set-records-unresolved" class="tools-membership-list"></div></div>
        </div>
        <p class="small">Absence from the prior set is unresolved, not exclusion. No acceptance, truth claim, persistence or execution authority.</p>
        <h3>Complete result JSON</h3>
        <pre id="tools-set-records-output" tabindex="0" hidden></pre>
      </div>
    </div>
  </div>
</section>
"""

JS = r"""
const toolsWorkspace = (() => {
  const get = id => document.getElementById(id);
  const panel = get('tools-panel'), button = get('tools-open');
  const source = get('tools-discovery-source'), low = get('tools-discovery-low'), high = get('tools-discovery-high');
  const run = get('tools-discovery-run'), status = get('tools-discovery-status');
  const resultBox = get('tools-discovery-result'), output = get('tools-discovery-output');
  const summary = get('tools-discovery-summary'), proposal = get('tools-discovery-proposal');
  const survivors = get('tools-discovery-survivors');
  const discoveryView = get('tools-discovery-view'), setView = get('tools-set-records-view');
  const discoveryTab = get('tools-discovery-open'), setTab = get('tools-set-records-open');
  const setSource = get('tools-set-records-source'), setRun = get('tools-set-records-run');
  const setStatus = get('tools-set-records-status'), setResult = get('tools-set-records-result');
  const setSummary = get('tools-set-records-summary'), setOutput = get('tools-set-records-output');
  const groups = ['members','nonmembers','unresolved'];
  let setRevision = 0, setPending = false;
  function clearSetResult() {
    setResult.hidden = setOutput.hidden = true;
    setOutput.textContent = setSummary.textContent = '';
    for (const group of groups) get('tools-set-records-'+group).textContent = '';
  }
  function invalidateSet(message) {
    setRevision++;
    setPending = false;
    setRun.disabled = false;
    clearSetResult();
    setStatus.textContent = message;
  }
  function selectTool(membership) {
    if (membership === !setView.hidden) return;
    if (pending) invalidate('Examination canceled from the view. Run again to recompute.');
    if (setPending) invalidateSet('Examination canceled from the view. Run again to recompute.');
    discoveryView.hidden = membership;
    setView.hidden = !membership;
    discoveryTab.setAttribute('aria-pressed',String(!membership));
    setTab.setAttribute('aria-pressed',String(membership));
  }
  discoveryTab.onclick = () => selectTool(false);
  setTab.onclick = () => selectTool(true);
  setSource.addEventListener('input', () => invalidateSet('Input changed. Run to examine.'));
  setRun.onclick = async () => {
    if (panel.hidden || setView.hidden) return;
    const text = setSource.value;
    invalidateSet('');
    if (!text.trim() || new TextEncoder().encode(text).length > 8192) {
      setStatus.textContent = 'Supply membership JSON of at most 8192 UTF-8 bytes.';
      return;
    }
    const current = setRevision;
    setPending = setRun.disabled = true;
    setStatus.textContent = 'Examining supplied membership locally…';
    try {
      const report = await api('set-records', {source:text});
      if (current !== setRevision || panel.hidden || setView.hidden) return;
      const partition = report.partition;
      if (partition?.type !== 'bounded_interpretation_membership_partition' ||
          partition.version !== 1 || partition.accepted !== false || partition.truth_claimed !== false ||
          partition.write_authority !== 'NONE' || partition.execution_authority !== 'NONE' ||
          typeof report.input_sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(report.input_sha256) ||
          !groups.every(group => Array.isArray(partition[group]) &&
              partition[group].every(identity => typeof identity === 'string'))) {
        throw Error('Unexpected membership result');
      }
      setSummary.textContent = partition.members.length+' members · '+partition.nonmembers.length+
        ' nonmembers · '+partition.unresolved.length+' unresolved';
      for (const group of groups) {
        const box = get('tools-set-records-'+group);
        box.replaceChildren();
        for (const identity of partition[group]) {
          const row = document.createElement('div');
          row.textContent = identity;
          box.append(row);
        }
        if (!partition[group].length) box.textContent = 'None';
      }
      setOutput.textContent = JSON.stringify(report,null,2);
      setResult.hidden = setOutput.hidden = false;
      setStatus.textContent = 'Examination complete · not retained.';
    } catch (error) {
      if (current !== setRevision) return;
      clearSetResult();
      setStatus.textContent = 'Examination failed. ' + error.message;
    } finally {
      if (current === setRevision) {setPending=false;setRun.disabled=false;}
    }
  };
  let revision = 0, pending = false;
  function clearResult() {
    resultBox.hidden = output.hidden = true;
    output.textContent = summary.textContent = proposal.textContent = survivors.textContent = '';
  }
  function invalidate(message) {
    revision++;
    pending = false;
    run.disabled = false;
    clearResult();
    status.textContent = message;
  }
  function show(value) {
    panel.hidden = !value;
    button.setAttribute('aria-expanded', String(value));
    if (value) get('tools-heading').focus();
    else {
      if (pending) invalidate('Examination canceled from the view. Run again to recompute.');
      if (setPending) invalidateSet('Examination canceled from the view. Run again to recompute.');
    }
  }
  [source,low,high].forEach(input => input.addEventListener('input', () => invalidate('Input changed. Run to examine.')));
  run.onclick = async () => {
    if (panel.hidden || discoveryView.hidden) return;
    const text = source.value, lower = low.valueAsNumber, upper = high.valueAsNumber;
    invalidate('');
    if (!text.trim() || new TextEncoder().encode(text).length > 8192) {
      status.textContent = 'Supply observation JSON of at most 8192 UTF-8 bytes.';
      return;
    }
    if (!Number.isInteger(lower) || !Number.isInteger(upper) || lower < -9999 ||
        upper > 9999 || upper < lower || upper-lower > 10) {
      status.textContent = 'Choose an integer window of at most 11 values from -9999 through 9999.';
      return;
    }
    const current = revision;
    pending = run.disabled = true;
    status.textContent = 'Examining supplied observations locally…';
    try {
      const report = await api('observation-discovery', {source:text,window:{low:lower,high:upper}});
      if(current !== revision || panel.hidden || discoveryView.hidden) return;
      if (report.type !== 'bounded_observation_condition_proposal' ||
          report.accepted !== false || report.truth_claimed !== false ||
          report.write_authority !== 'NONE' || report.execution_authority !== 'NONE' ||
          !Array.isArray(report.proposal?.survivors)) {
        throw Error('Unexpected examination result');
      }
      const ranked = report.proposal, choice = ranked.choice;
      summary.textContent = report.candidate_count + ' candidates · ' + ranked.survivors.length +
        ' surviving · ' + ranked.ranked + ' unobserved inputs ranked';
      proposal.textContent = choice ?
        'Proposed input (' + choice.x + ', ' + choice.y + ') · ' + choice.separated +
        ' expression-pair disagreements. Outcome not observed.' :
        'No input proposed: ' + ranked.reason + '.';
      survivors.textContent = ranked.survivors.join(', ') || 'No surviving candidates in the bounded grammar.';
      output.textContent = JSON.stringify(report,null,2);
      resultBox.hidden = output.hidden = false;
      status.textContent = 'Examination complete · not retained.';
    } catch (error) {
      if(current !== revision) return;
      clearResult();
      status.textContent = 'Examination failed. ' + error.message;
    } finally {
      if(current === revision){pending=false;run.disabled=false;}
    }
  };
  return {panel,button,show};
})();
"""
