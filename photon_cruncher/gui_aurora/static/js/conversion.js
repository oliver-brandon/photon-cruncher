/* Desktop conversion workspace. The bridge owns settings, presets and jobs. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const fields = {
    format: "convertFormat", streams: "convertStreams", epocs: "convertEpocs",
    streams_a: "convertStreamsA", streams_b: "convertStreamsB", streams_c: "convertStreamsC",
    scalars: "convertScalars", snips: "convertSnips", remove_fi: "convertRemoveFi",
    remove_cameras: "convertRemoveCameras", remove_tick: "convertRemoveTick",
    exclude_streams: "convertExcludeStreams", exclude_epocs: "convertExcludeEpocs",
    split: "convertSplit", task: "convertTask", dual_fiber: "convertDual",
    infusion: "convertInfusion", ttl_side: "convertTtlSide", swap_on_off: "convertSwap",
    sa_ttl_side: "convertSaTtlSide",
  };
  const arrays = new Set(["exclude_streams", "exclude_epocs"]);
  const paths = [];
  let selected = "";
  let presets = {};
  let initialized = false;
  let jobId = null;
  let busy = false;
  let saveSequence = Promise.resolve();

  async function request(method, argument) {
    const raw = await window.Aurora.bridgeCall(method, argument);
    const result = typeof raw === "string" ? JSON.parse(raw) : raw;
    if (!result?.ok) throw new Error(result?.error || "Conversion request failed.");
    return result;
  }

  function report(error) {
    const message = error.message || String(error);
    displayJob({ status: "failed", error: message });
    window.Aurora.toast(message);
  }

  function readOptions() {
    const next = {};
    for (const [key, id] of Object.entries(fields)) {
      const element = $(id);
      next[key] = element.type === "checkbox" ? element.checked
        : arrays.has(key) ? element.value.split(",").map((v) => v.trim()).filter(Boolean)
        : element.value;
    }
    return next;
  }

  function updateDependencies() {
    const split = $("convertSplit").checked;
    $("convertTaskField").hidden = !split;
    $("convertNameHint").textContent = $("convertTask").value === "vto"
      ? "ID1_Task1_ID2_Task2  ·  Use Empty for an unused ID."
      : "ID1_Task1_Treatment1_ID2_Task2_Treatment2  ·  Use Empty for an unused ID.";
    $("convertFiberHint").hidden = !split;
    $("convertFiberHint").textContent = $("convertInfusion").value === "prl-to-sa"
      ? "The first animal gets A TTLs and the second gets B TTLs."
      : $("convertDual").checked
        ? "Each file keeps the selected fibers and its own task events."
        : "Each animal keeps its own selected signals and task events.";
    $("convertTtlSideField").hidden = $("convertInfusion").value !== "prl" || split;
    $("convertSaTtlSideField").hidden = $("convertInfusion").value !== "prl-to-sa" || split;
    $("convertPresetDelete").disabled = busy || !selected;
    $("convertStart").disabled = busy || !paths.length || !$("convertOutput").value.trim();
    $("convertStart").textContent = busy ? "Converting…" : "Convert";
    $("convertCancel").disabled = !jobId;
    $("convertOutput").disabled = busy;
    $("convertAddTank").disabled = busy;
    $("convertAddFiles").disabled = busy;
    const imports = window.Aurora.state.sources;
    $("convertAddImports").hidden = !imports.length;
    $("convertAddImports").disabled = busy || imports.every(({ path }) => paths.includes(path));
    $("convertClear").disabled = busy || !paths.length;
    $("convertPreset").disabled = busy;
    $("convertPresetSave").disabled = busy;
    $("convertChooseOutput").disabled = busy;
    for (const id of Object.values(fields)) $(id).disabled = busy;
    for (const id of ["convertStreamsA", "convertStreamsB", "convertStreamsC", "convertAOnly", "convertRemoveFi", "convertExcludeStreams"]) {
      $(id).disabled = busy || !$("convertStreams").checked;
    }
    for (const id of ["convertRemoveCameras", "convertRemoveTick", "convertExcludeEpocs"]) $(id).disabled = busy || !$("convertEpocs").checked;
  }

  function renderPresets() {
    const select = $("convertPreset");
    select.replaceChildren(new Option("Custom", ""));
    for (const name of Object.keys(presets).sort((a, b) => a.localeCompare(b))) {
      select.add(new Option(name, name));
    }
    select.value = selected && presets[selected] ? selected : "";
    updateDependencies();
  }

  function applyOptions(options) {
    for (const [key, id] of Object.entries(fields)) {
      const element = $(id);
      if (!(key in options)) continue;
      if (element.type === "checkbox") element.checked = !!options[key];
      else element.value = arrays.has(key) ? (options[key] || []).join(", ") : options[key] ?? "";
    }
    updateDependencies();
  }

  function save(extra = {}) {
    const snapshot = { options: readOptions(), selected, output_dir: $("convertOutput").value.trim(), ...extra };
    // Serialize persistence so slower requests cannot restore stale values.
    const operation = saveSequence.catch(() => {}).then(() => request("saveConversionSettings", JSON.stringify(snapshot)));
    saveSequence = operation;
    return operation.then((data) => {
      presets = data.presets || {};
      renderPresets();
      return data;
    });
  }

  function renderSources() {
    const list = $("convertSourceList");
    list.replaceChildren();
    if (!paths.length) {
      const empty = document.createElement("span");
      empty.className = "quiet";
      empty.textContent = "No recordings added yet.";
      list.append(empty);
    }
    paths.forEach((path) => {
      const row = document.createElement("div");
      row.className = "convert-source-row";
      const text = document.createElement("span");
      text.textContent = path;
      text.title = path;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "text-btn";
      remove.textContent = "Remove";
      remove.disabled = busy;
      remove.setAttribute("aria-label", "Remove " + path);
      remove.addEventListener("click", () => { paths.splice(paths.indexOf(path), 1); renderSources(); });
      row.append(text, remove);
      list.append(row);
    });
    updateDependencies();
  }

  async function add(method) {
    const raw = await window.Aurora.bridgeCall(method);
    const result = typeof raw === "string" ? JSON.parse(raw) : raw;
    for (const path of result || []) if (!paths.includes(path)) paths.push(path);
    renderSources();
  }

  async function chooseOutput() {
    const chosen = await window.Aurora.bridgeCall("chooseConversionFolder", $("convertOutput").value);
    if (chosen) {
      $("convertOutput").value = chosen;
      updateDependencies();
      await save();
    }
  }

  function renderResults(result) {
    $("convertReport").hidden = false;
    const tbody = $("convertResults");
    tbody.replaceChildren();
    const rows = [
      ...(result.errors || []).map((item) => ({ status: "Failed", ...item })),
      ...(result.converted || []).map((item) => ({ status: "Converted", ...item })),
      ...(result.skipped || []).map((item) => ({ status: "Skipped", ...item })),
    ];
    if (!rows.length) {
      const row = tbody.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 3;
      cell.className = "quiet";
      cell.textContent = result.cancelled ? "Conversion cancelled." : "No outputs created.";
      return;
    }
    for (const item of rows) {
      const row = tbody.insertRow();
      row.classList.toggle("has-error", item.status === "Failed");
      row.insertCell().textContent = item.status;
      row.insertCell().textContent = item.source || "";
      const detail = row.insertCell();
      const text = document.createElement("div");
      text.textContent = [item.path, item.reason, ...(item.warnings || [])].filter(Boolean).join(" · ");
      detail.append(text);
      if (item.status === "Converted" && item.path) {
        const open = document.createElement("button");
        open.type = "button";
        open.className = "text-btn";
        open.textContent = "Open in Align";
        open.addEventListener("click", async () => {
          try { await window.Aurora.openLiveSession(item.path); }
          catch (error) { report(error); }
        });
        detail.append(open);
      }
    }
  }

  function displayJob(job) {
    const failed = job.status === "failed" || job.status === "partial";
    $("convertProgress").classList.toggle("has-error", failed);
    $("convertStatus").textContent = job.status[0].toUpperCase() + job.status.slice(1);
    $("convertDetail").textContent = job.detail || "";
    const first = job.result?.errors?.[0];
    const file = first?.source?.split(/[\\/]/).pop();
    $("convertError").hidden = !failed;
    $("convertError").textContent = failed ? [file, job.error].filter(Boolean).join(" — ") : "";
    const progress = Math.max(0, Math.min(100, Number(job.progress) || 0));
    $("convertPct").textContent = failed || job.status === "skipped" ? "" : Math.round(progress) + "%";
    $("convertBar").style.width = progress + "%";
    if (job.result) renderResults(job.result);
  }

  async function watch(id) {
    while (jobId === id) {
      const { job } = await request("conversionStatus", id);
      displayJob(job);
      if (["completed", "failed", "partial", "skipped", "cancelled"].includes(job.status)) {
        if (window.Aurora.state.view === "convert") {
          const target = job.error || !job.result ? "convertProgress" : "convertReport";
          $(target).scrollIntoView({ block: "nearest" });
        }
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
  }

  async function start(resumeId = null) {
    if (busy || (!resumeId && (!paths.length || !$("convertOutput").value.trim()))) return;
    busy = true;
    $("convertReport").hidden = true;
    displayJob({ status: "queued" });
    renderSources();
    try {
      jobId = resumeId;
      if (!jobId) {
        await save();
        const body = { paths: [...paths], output_dir: $("convertOutput").value.trim(), options: readOptions() };
        const { job } = await request("startConversion", JSON.stringify(body));
        jobId = job.id;
      }
      updateDependencies();
      await watch(jobId);
    } finally {
      busy = false;
      jobId = null;
      renderSources();
    }
  }

  function bind() {
    $("convertAddImports").addEventListener("click", () => {
      for (const { path } of window.Aurora.state.sources) if (!paths.includes(path)) paths.push(path);
      renderSources();
    });
    $("convertAddTank").addEventListener("click", () => add("selectConversionFolders").catch(report));
    $("convertAddFiles").addEventListener("click", () => add("selectConversionFiles").catch(report));
    $("convertClear").addEventListener("click", () => { paths.length = 0; renderSources(); });
    $("convertChooseOutput").addEventListener("click", () => chooseOutput().catch(report));
    $("convertAOnly").addEventListener("click", () => {
      $("convertStreamsA").checked = true;
      $("convertStreamsB").checked = false;
      $("convertStreamsC").checked = false;
      $("convertStreamsA").dispatchEvent(new Event("change"));
    });
    $("convertStart").addEventListener("click", () => start().catch(report));
    $("convertCancel").addEventListener("click", () => {
      if (jobId) request("cancelConversion", jobId).then(({ job }) => displayJob(job)).catch(report);
    });
    $("convertOutput").addEventListener("change", () => { updateDependencies(); save().catch(report); });
    $("convertOutput").addEventListener("input", updateDependencies);
    for (const id of Object.values(fields)) {
      $(id).addEventListener("change", () => {
        selected = "";
        updateDependencies();
        renderPresets();
        save().catch(report);
      });
    }
    $("convertPreset").addEventListener("change", () => {
      selected = $("convertPreset").value;
      if (selected && presets[selected]) applyOptions(presets[selected]);
      renderPresets();
      save().catch(report);
    });
    $("convertPresetSave").addEventListener("click", async () => {
      const name = prompt("Preset name", selected || "");
      if (name === null || !name.trim()) return;
      const clean = name.trim();
      if (Object.hasOwn(presets, clean) && !confirm(`Replace preset “${clean}”?`)) return;
      try {
        selected = clean;
        const result = await save({ save_preset: clean });
        selected = result.selected || clean;
        presets = result.presets || {};
        renderPresets();
      } catch (error) { selected = ""; renderPresets(); report(error); }
    });
    $("convertPresetDelete").addEventListener("click", async () => {
      if (!selected || !confirm(`Delete preset “${selected}”?`)) return;
      try {
        const result = await save({ delete_preset: selected });
        selected = result.selected || "";
        presets = result.presets || {};
        renderPresets();
      } catch (error) { report(error); }
    });
  }

  window.AuroraConversion = {
    refresh() {
      if (!initialized) return;
      updateDependencies();
      // Pick up named presets added or removed by another CLI process.
      saveSequence.catch(() => {}).then(() => request("conversionSettings")).then((data) => {
        presets = data.presets;
        if (!Object.hasOwn(presets, selected)) selected = "";
        renderPresets();
      }).catch(report);
    },
    async init() {
      if (initialized) return;
      initialized = true;
      bind();
      try {
        const data = await request("conversionSettings");
        presets = data.presets || {};
        selected = data.selected || "";
        $("convertOutput").value = data.output_dir || "";
        applyOptions(data.options || {});
        renderPresets();
        renderSources();
        if (data.job_id) await start(data.job_id);
      } catch (error) { report(error); }
    },
  };
})();
