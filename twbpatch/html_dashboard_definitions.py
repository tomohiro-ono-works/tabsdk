"""Reuse the normal/KPI editors for a selectable collection of definitions."""

DEFINITIONS_BODY = """
<div class="panel" id="dashboard-definitions">
  <div class="toolbar">
    <label for="dashboard-definition-select">ダッシュボード定義</label>
    <select id="dashboard-definition-select" aria-label="ダッシュボード定義"></select>
    <label for="dashboard-definition-type">新規作成の種類</label>
    <select id="dashboard-definition-type">
      <option value="dashboard">ダッシュボード</option>
      <option value="kpi_tree">KPIツリー</option>
    </select>
    <button class="act" id="dashboard-definition-add">新規作成</button>
    <button class="dl" id="yaml-download-definitions">設定YAMLをダウンロード</button>
  </div>
  <p class="note" id="dashboard-definition-empty">種類を選んで「新規作成」を押してください。全定義を1つのYAMLに保存します。</p>
</div>
"""

DEFINITIONS_STYLE = """
.definition-editor[hidden] { display: none !important; }
.definition-editor .tab-actions { display: none; }
#dashboard-definition-select { min-width: 220px; max-width: 100%; }
"""

DEFINITIONS_SCRIPT = r"""
/* A definition owns its UI snapshot; the existing two editors stay shared. */
(() => {
  const tab = document.getElementById("tab-dashboard");
  const controls = document.getElementById("dashboard-definitions");
  const select = document.getElementById("dashboard-definition-select");
  const normal = el("div", {id: "dashboard-normal-editor", class: "definition-editor"});
  Array.from(tab.children).filter(child => child !== controls).forEach(child => normal.appendChild(child));
  tab.appendChild(normal);
  const kpi = el("div", {id: "dashboard-kpi-editor", class: "definition-editor"});
  const oldKpi = document.getElementById("tab-kpi-tree");
  while (oldKpi.firstChild) kpi.appendChild(oldKpi.firstChild);
  oldKpi.remove();
  tab.appendChild(kpi);
  document.querySelector('nav button[data-tab="tab-kpi-tree"]').hidden = true;
  const definitions = (Array.isArray(CONFIG.dashboards) ? CONFIG.dashboards :
    [CONFIG.dashboard ? {...CONFIG.dashboard, type: "dashboard"} : null,
     CONFIG.kpi_tree ? {...CONFIG.kpi_tree, type: "kpi_tree"} : null].filter(Boolean))
    .map(data => ({type: data.type, data, snapshot: null}));
  let selected = -1;
  const fields = ["db-name", "db-width", "db-height", "h-title", "h-height"];
  const defaults = ["ダッシュボード", "1600", "900", "ダッシュボード", "43"];

  function capture() {
    if (selected < 0) return;
    const entry = definitions[selected];
    entry.snapshot = entry.type === "dashboard"
      ? {rows: structuredClone(DASH.rows), header: {...HEADER},
         fields: fields.map(id => document.getElementById(id).value)}
      : {root: structuredClone(KT.root), align: KT.align,
         name: document.getElementById("kt-name").value, datasource: ktDatasourceSelect.value};
  }
  function nameOf(entry) {
    return (entry.snapshot ? (entry.type === "dashboard" ? entry.snapshot.fields[0] : entry.snapshot.name)
      : entry.data.name) || "（未命名）";
  }
  function refreshOptions() {
    select.replaceChildren();
    if (!definitions.length) select.appendChild(el("option", {value: "", text: "定義がありません"}));
    definitions.forEach((entry, index) => select.appendChild(el("option", {value: String(index),
      text: nameOf(entry) + (entry.type === "dashboard" ? "（ダッシュボード）" : "（KPIツリー）")})));
    select.value = selected < 0 ? "" : String(selected);
    document.getElementById("dashboard-definition-empty").hidden = definitions.length > 0;
  }
  function load(index) {
    closeCombos();
    selected = index;
    DASH.rows = [];
    KT.root = null;
    KT.align = "top";
    fields.forEach((id, i) => { document.getElementById(id).value = defaults[i]; });
    HEADER.background = "@main_color"; HEADER.font = "@background_color";
    document.getElementById("kt-name").value = "KPI ツリー";
    ktDatasourceSelect.value = "0";
    const entry = definitions[index];
    normal.hidden = !entry || entry.type !== "dashboard";
    kpi.hidden = !entry || entry.type !== "kpi_tree";
    if (entry) {
      const state = entry.snapshot;
      if (entry.type === "dashboard") {
        if (state) {
          DASH.rows = structuredClone(state.rows);
          Object.assign(HEADER, state.header);
          fields.forEach((id, i) => { document.getElementById(id).value = state.fields[i]; });
        } else restoreDashboard(entry.data);
      } else if (state) {
        KT.root = structuredClone(state.root); KT.align = state.align;
        document.getElementById("kt-name").value = state.name;
        ktDatasourceSelect.value = state.datasource;
      } else restoreKpiTree(entry.data);
    }
    document.querySelectorAll("#kt-align button").forEach(button => {
      button.classList.toggle("on", button.dataset.align === KT.align);
    });
    document.getElementById("h-bg-mount").replaceChildren(
      colorControl(HEADER.background, value => { HEADER.background = value; }));
    document.getElementById("h-fg-mount").replaceChildren(
      colorControl(HEADER.font, value => { HEADER.font = value; }));
    renderRows(); renderKpiTree(); refreshOptions();
    if (!kpi.hidden) requestAnimationFrame(drawKpiEdges);
  }
  function sheetsOf(entry) {
    const names = [];
    const data = entry.snapshot || entry.data;
    if (entry.type === "dashboard") {
      (data.rows || []).forEach(row => (row.areas || []).forEach(area => {
        if (area.kind !== "filter" && area.sheet) names.push(area.sheet);
      }));
    } else {
      const walk = node => { if (!node) return; if (node.sheet) names.push(node.sheet);
        (node.children || []).forEach(walk); };
      walk(data.root);
    }
    return names;
  }
  window.__tabsdkOtherSheetNames = () => definitions.flatMap((entry, i) => i === selected ? [] : sheetsOf(entry));
  select.addEventListener("change", () => {
    const index = Number(select.value);
    if (!definitions[index]) return;
    capture(); load(index);
  });
  ["db-name", "kt-name"].forEach(id => document.getElementById(id).addEventListener("input", () => {
    capture(); refreshOptions();
  }));
  document.getElementById("dashboard-definition-add").addEventListener("click", () => {
    capture();
    const type = document.getElementById("dashboard-definition-type").value;
    const used = new Set([...(DATA.dashboards || []).map(item => item.name), ...definitions.map(nameOf)]);
    const name = uniqueName(type === "dashboard" ? "ダッシュボード" : "KPI ツリー", used);
    definitions.push({type, data: {type, name}, snapshot: null});
    load(definitions.length - 1);
  });

  function downloadAll(exportKind = '') {
    capture();
    const original = selected;
    const errors = datasourceErrors();
    const names = new Set();
    const sheets = new Set();
    let yaml = definitions.length ? "dashboards:\n" : "dashboards: []\n";
    if (!definitions.length && !exportKind) errors.push("ダッシュボード定義がありません");
    try {
      definitions.forEach((entry, index) => {
        load(index);
        const name = nameOf(entry).trim();
        if (names.has(name)) errors.push("ダッシュボード名「" + name + "」が定義間で重複");
        names.add(name);
        sheetsOf(entry).forEach(sheet => {
          if (sheets.has(sheet)) errors.push("シート名「" + sheet + "」が定義間で重複");
          sheets.add(sheet);
        });
        errors.push(...(entry.type === "dashboard" ? validateDashboard() : validateKpiTree())
          .map(error => name + ": " + error));
        const single = entry.type === "dashboard" ? dashboardYaml() : kpiTreeYaml();
        yaml += "  - type: " + entry.type + "\n" + single.slice(single.indexOf("\n") + 1)
          .trimEnd().split("\n").map(line => "  " + line).join("\n") + "\n";
      });
    } finally { load(original); }
    const text = yamlHeader(["design", "datasources", "dashboards"])
      + designYaml() + "\n" + datasourcesYaml() + "\n" + yaml;
    if (exportKind) window.__tabsdkExport(text, errors, exportKind);
    else downloadYaml("twbpatch_dashboard.yaml", errors, () => text);
  }
  ["yaml-download-dashboard", "yaml-download-kpi-tree", "yaml-download-definitions"].forEach(id => {
    document.getElementById(id).addEventListener("click", event => {
      event.stopImmediatePropagation(); downloadAll();
    }, {capture: true});
  });
  window.__tabsdkDownloadDefinitions = exportKind => {
    if (definitions.length || exportKind) downloadAll(exportKind);
    else document.getElementById("yaml-download-datasources").click();
  };
  document.querySelector('nav button[data-tab="tab-dashboard"]').addEventListener("click", () => {
    if (!kpi.hidden) requestAnimationFrame(drawKpiEdges);
  });
  load(definitions.length ? 0 : -1);
})();
"""
