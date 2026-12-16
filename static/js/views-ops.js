"use strict";
/* Écrans opérationnels : tableau de bord, véhicules, interventions, entretien, carte. */
(function (F) {
  const { $, esc } = F;
  const LB = F.L;
  const num = v => (v === "" || v == null ? null : Number(v));

  // =============================================================== tableau de bord
  const dash = { from: "", to: "", depot_id: "", page: 1 };

  function monthChart(items) {
    if (!items.length) return F.empty("Aucune donnée pour la période.");
    const max = Math.max(...items.map(m => m.total), 1);
    return `<div class="chart" role="img" aria-label="Coûts mensuels">${items.map(m =>
      `<div class="col" title="${esc(m.month)} : ${esc(F.money(m.total))} (${m.repair_count} interventions)">
       <div class="bar" style="height:${Math.max(1, (m.total / max) * 100)}%"></div></div>`).join("")}</div>
      <div class="chart-axis">${items.map(m => `<span>${esc(m.month.slice(2))}</span>`).join("")}</div>`;
  }

  function costTables(c) {
    const maxV = Math.max(1, ...c.by_vehicle.map(v => v.total));
    const maxW = Math.max(1, ...c.by_worker.map(v => v.total));
    return `
    <div class="grid">
      <div class="kpi"><div class="label">Investi (période)</div><div class="value">${F.money(c.totals.total)}</div><div class="note">${F.int(c.totals.repair_count)} interventions</div></div>
      <div class="kpi"><div class="label">Main-d'oeuvre</div><div class="value">${F.money(c.totals.labor)}</div></div>
      <div class="kpi"><div class="label">Pièces</div><div class="value">${F.money(c.totals.parts)}</div></div>
      ${c.by_kind.map(k => `<div class="kpi"><div class="label">${esc(F.label("kind", k.kind))}</div><div class="value">${F.money(k.total)}</div><div class="note">${F.int(k.repair_count)} interventions</div></div>`).join("")}
    </div>
    <div class="card"><header><h2>Coûts mensuels</h2></header><div class="body">${monthChart(c.by_month)}</div></div>
    <div class="card"><header><h2>Coûts par véhicule</h2><span class="muted small">${F.int(c.total)} véhicule(s) avec interventions</span></header>
      <div class="table-wrap"><table><thead><tr><th>Unité</th><th>Véhicule</th><th class="num">Interventions</th><th class="num">Main-d'oeuvre</th><th class="num">Pièces</th><th class="num">Total</th></tr></thead><tbody>
      ${c.by_vehicle.map(v => `<tr><td><a href="#/vehicles/${v.id}">${esc(v.unit)}</a></td>
        <td>${esc([v.make, v.model].filter(Boolean).join(" ") || F.label("vKind", v.kind))}</td>
        <td class="num">${v.repair_count}</td><td class="num">${F.money(v.labor)}</td><td class="num">${F.money(v.parts)}</td>
        <td class="num"><b>${F.money(v.total)}</b><div class="hbar"><i style="width:${(v.total / maxV) * 100}%"></i></div></td></tr>`).join("") || `<tr><td colspan="6">${F.empty("Aucune intervention.")}</td></tr>`}
      </tbody></table></div>${F.pager(c, "dash-page")}</div>
    <div class="card"><header><h2>Par intervenant</h2><span class="muted small">Mécaniciens internes et garages externes</span></header>
      <div class="table-wrap"><table><thead><tr><th>Intervenant</th><th class="num">Interventions</th><th class="num">Main-d'oeuvre</th><th class="num">Pièces</th><th class="num">Total</th></tr></thead><tbody>
      ${c.by_worker.map(w => `<tr><td>${esc(w.worker)}</td><td class="num">${w.repair_count}</td><td class="num">${F.money(w.labor)}</td><td class="num">${F.money(w.parts)}</td>
        <td class="num"><b>${F.money(w.total)}</b><div class="hbar"><i style="width:${(w.total / maxW) * 100}%"></i></div></td></tr>`).join("") || `<tr><td colspan="5">${F.empty("Aucune intervention.")}</td></tr>`}
      </tbody></table></div></div>`;
  }

  F.views.dashboard = async function (el) {
    const t = F.token;
    const canCosts = F.can("cost.view_all");
    const [sum, depots, costs, due] = await Promise.all([
      F.api("/reports/summary"),
      F.api("/depots"),
      canCosts ? F.api("/reports/costs" + F.qs({ from: dash.from, to: dash.to, depot_id: dash.depot_id, page: dash.page, per_page: 15 })) : null,
      F.can("maintenance.view") ? F.api("/maintenance/due" + F.qs({ per_page: 8, depot_id: dash.depot_id })) : null,
    ]);
    if (t !== F.token) return;
    const v = sum.vehicles, r = sum.open_repairs;
    el.innerHTML = `
      <div class="page-head"><div><h1>Tableau de bord</h1><div class="sub">Situation de la flotte${F.state.me.depot_id ? " pour votre dépôt" : ""}</div></div></div>
      <div class="grid">
        <div class="kpi"><div class="label">Véhicules</div><div class="value">${F.int(v.total)}</div><div class="note">${F.int(v.active || 0)} actifs, ${F.int(v.in_repair || 0)} en réparation</div></div>
        <div class="kpi"><div class="label">Interventions ouvertes</div><div class="value">${F.int(r.total)}</div><div class="note">${F.int(r.reported || 0)} signalées</div></div>
        <div class="kpi ${sum.awaiting_validation ? "alert" : ""}"><div class="label">À valider</div><div class="value">${F.int(sum.awaiting_validation)}</div><div class="note">Terminées, en attente de validation</div></div>
        <div class="kpi ${sum.maintenance.overdue ? "alert" : ""}"><div class="label">Entretiens en retard</div><div class="value">${F.int(sum.maintenance.overdue)}</div><div class="note">${F.int(sum.maintenance.soon)} à venir</div></div>
      </div>
      ${due ? `<div class="card"><header><h2>Entretiens à traiter</h2><a href="#/maintenance">Tout voir</a></header>${dueTable(due.items, false)}</div>` : ""}
      ${canCosts ? `
      <div class="card"><header><h2>Analyse des coûts</h2>
        <div class="actions"><a class="btn secondary sm" href="/api/v1/reports/export/repairs.csv${F.qs({ from: dash.from, to: dash.to, depot_id: dash.depot_id })}">Exporter (CSV)</a></div></header>
        <div class="filters">
          <label>Dépôt<select data-dash="depot_id">${`<option value="">Tous</option>` + depots.items.map(d => `<option value="${d.id}" ${String(d.id) === String(dash.depot_id) ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select></label>
          <label>Du<input type="date" data-dash="from" value="${esc(dash.from)}"></label>
          <label>Au<input type="date" data-dash="to" value="${esc(dash.to)}"></label>
        </div></div>
      <div id="costs">${costTables(costs)}</div>` : ""}`;
    el.querySelectorAll("[data-dash]").forEach(i => i.addEventListener("change", () => {
      dash[i.dataset.dash] = i.value; dash.page = 1; F.refresh();
    }));
  };
  F.acts["dash-page"] = t => { dash.page = Number(t.dataset.page); F.refresh(); };


  // ================================================ importation CSV (véhicules, employés)
  F.importDialog = function ({ title, intro, path, template, noun, after }) {
    let file = null, ready = false;
    const send = async dry => {
      const fd = new FormData();
      fd.append("file", file);
      if (dry) fd.append("dry_run", "1");
      return F.api(path, "POST", fd);
    };
    const res = html => { const r = $("#impres"); if (r) r.innerHTML = html; };
    const btn = () => $("#mform button[type=submit]");
    F.modal.open({ title, wide: true, submit: "Vérifier le fichier", body: `
      <p>${intro}</p>
      <p><a href="/api/v1/import/template/${template}">Télécharger le modèle (CSV)</a>. Fichiers Excel : utilisez « Enregistrer sous » puis « CSV ».</p>
      <label>Fichier CSV<input type="file" id="impfile" accept=".csv,text/csv,text/plain"></label>
      <div id="impres" aria-live="polite"></div>`, onSubmit: async () => {
      const input = $("#impfile");
      if (!ready) {
        if (!input.files.length) throw new Error("Choisissez un fichier CSV.");
        file = input.files[0];
        try {
          const r = await send(true);
          const n = r.vehicles ?? r.users;
          const extra = r.depots_created.length ? `<p>Dépôts qui seront créés : <b>${esc(r.depots_created.join(", "))}</b>.</p>` : "";
          res(`<div class="notice"><b>${F.int(n)} ${noun}</b> prêt(s) à importer. Aucune erreur détectée.</div>${extra}`);
          ready = true; btn().textContent = `Importer ${F.int(n)} ${noun}`;
        } catch (e) {
          const list = e.data && e.data.errors;
          res(`<div class="error">${esc(e.message)}</div>` + (list ? `<div class="table-wrap" style="max-height:260px;overflow:auto"><table><thead><tr><th>Ligne</th><th>Problème</th></tr></thead><tbody>${list.map(x => `<tr><td>${x.line}</td><td>${esc(x.message)}</td></tr>`).join("")}</tbody></table></div>${e.data.error_count > list.length ? `<p class="muted small">${e.data.error_count - list.length} autre(s) erreur(s) non affichée(s).</p>` : ""}` : ""));
          ready = false;
        }
        return false;
      }
      const r = await send(false);
      F.modal.close();
      F.toast(`${F.int(r.vehicles ?? r.users)} ${noun} importé(s).`);
      if (after) after(r);
      return false;
    } });
    setTimeout(() => { const i = $("#impfile"); if (i) i.addEventListener("change", () => { ready = false; res(""); const b = btn(); if (b) b.textContent = "Vérifier le fichier"; }); }, 0);
  };

  F.acts["veh-import"] = () => F.importDialog({
    title: "Importer des véhicules", noun: "véhicule(s)", path: "/vehicles/import", template: "vehicles",
    intro: "Chargez votre liste de véhicules en une fois. Colonnes : unité (obligatoire), type, marque, modèle, année, plaque, NIV, dépôt, statut, kilométrage, identifiant Geotab. Les dépôts manquants sont créés. Tout est vérifié avant l'importation : si une ligne est invalide, rien n'est enregistré.",
    after: () => F.refresh(),
  });

  // ================================================================== véhicules
  const vs = { q: "", status: "", kind: "", depot_id: "", sort: "unit", dir: "asc", page: 1 };
  let vToken = 0;

  F.views.vehicles = async function (el) {
    const t = F.token;
    const depots = (await F.api("/depots")).items;
    if (t !== F.token) return;
    el.innerHTML = `
      <div class="page-head"><div><h1>Véhicules et équipements</h1><div class="sub">Parc, kilométrage et dernière position connue</div></div>
        <div class="actions">${F.can("vehicle.create") ? `<button class="btn secondary" data-act="veh-import">Importer (CSV)</button><button class="btn" data-act="veh-new">Ajouter un véhicule</button>` : ""}</div></div>
      <div class="card">
        <div class="filters">
          <label style="flex:1;min-width:200px">Recherche<input type="search" data-vf="q" placeholder="Unité, plaque, NIV, marque, modèle" value="${esc(vs.q)}"></label>
          <label>Statut<select data-vf="status">${F.opts(LB.vStatus, vs.status, "Tous")}</select></label>
          <label>Type<select data-vf="kind">${F.opts(LB.vKind, vs.kind, "Tous")}</select></label>
          <label>Dépôt<select data-vf="depot_id"><option value="">Tous</option>${depots.map(d => `<option value="${d.id}" ${String(d.id) === String(vs.depot_id) ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select></label>
        </div>
        <div id="vlist"></div>
      </div>`;
    const reload = F.debounce(() => { vs.page = 1; loadVehicles(); }, 300);
    el.querySelectorAll("[data-vf]").forEach(i => i.addEventListener(i.tagName === "INPUT" ? "input" : "change", () => { vs[i.dataset.vf] = i.value; reload(); }));
    await loadVehicles();
  };

  async function loadVehicles() {
    const box = $("#vlist");
    if (!box) return;
    const my = ++vToken;
    const r = await F.api("/vehicles" + F.qs({ ...vs, per_page: 50 }));
    if (my !== vToken || !$("#vlist")) return;
    const costs = F.can("cost.view_all");
    const th = (key, label, cls = "") => `<th class="sortable ${cls} ${vs.sort === key ? "sorted " + vs.dir : ""}" data-act="veh-sort" data-sort="${key}">${label}</th>`;
    box.innerHTML = r.items.length ? `<div class="table-wrap"><table><thead><tr>
      ${th("unit", "Unité")}${th("kind", "Type")}<th>Véhicule</th><th>Dépôt</th>${th("status", "Statut")}${th("odometer", "Kilométrage", "num")}${th("last_seen", "Dernière position")}${costs ? `<th class="num">Coût cumulé</th>` : ""}</tr></thead><tbody>
      ${r.items.map(v => `<tr class="clickable" data-href="#/vehicles/${v.id}">
        <td><a href="#/vehicles/${v.id}">${v.photo_thumb_url ? `<img class="mini-thumb" alt="" src="${v.photo_thumb_url}">` : ""}<b>${esc(v.unit)}</b></a></td><td>${esc(F.label("vKind", v.kind))}</td>
        <td>${esc([v.make, v.model, v.year].filter(Boolean).join(" ") || "—")}<div class="sub">${esc(v.plate || "")}</div></td>
        <td>${esc(v.depot_name || "—")}</td><td>${F.badge(F.label("vStatus", v.status), LB.vTone[v.status])}</td>
        <td class="num">${F.km(v.odometer_km)}</td><td>${v.last_seen ? F.datetime(v.last_seen) : "—"}</td>
        ${costs ? `<td class="num">${F.money(v.total_cost)}</td>` : ""}</tr>`).join("")}
      </tbody></table></div>${F.pager(r, "veh-page")}` : F.empty("Aucun véhicule ne correspond à ces critères.");
  }
  F.acts["veh-page"] = t => { vs.page = Number(t.dataset.page); loadVehicles(); };
  F.acts["veh-sort"] = t => {
    const k = t.dataset.sort;
    vs.dir = vs.sort === k && vs.dir === "asc" ? "desc" : "asc"; vs.sort = k; vs.page = 1; loadVehicles();
  };

  function vehicleForm(v = {}, depots, canOdo = true) {
    return `<div class="fields">
      <label>Numéro d'unité<input name="unit" required maxlength="40" value="${esc(v.unit)}"></label>
      <label>Type<select name="kind">${F.opts(LB.vKind, v.kind || "truck")}</select></label>
      <label>Marque<input name="make" maxlength="60" value="${esc(v.make)}"></label>
      <label>Modèle<input name="model" maxlength="60" value="${esc(v.model)}"></label>
      <label>Année<input name="year" type="number" min="1900" max="2100" value="${esc(v.year)}"></label>
      <label>Plaque<input name="plate" maxlength="20" value="${esc(v.plate)}"></label>
      <label>NIV<input name="vin" maxlength="30" value="${esc(v.vin)}"></label>
      <label>Dépôt<select name="depot_id"><option value="">Aucun</option>${depots.map(d => `<option value="${d.id}" ${d.id === v.depot_id ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select></label>
      <label>Statut<select name="status">${F.opts(LB.vStatus, v.status || "active")}</select></label>
      <label>Kilométrage<input name="odometer_km" type="number" min="0" step="0.1" value="${esc(v.odometer_km ?? 0)}" ${canOdo ? "" : "disabled"}></label>
      <label>Identifiant d'appareil Geotab<input name="geotab_device_id" maxlength="60" placeholder="ex. b12" value="${esc(v.geotab_device_id)}"></label>
      <label class="full">Photo du véhicule (facultatif)<input type="file" id="vphoto" accept="image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif"></label>
      <label class="full">Notes<textarea name="notes" maxlength="1000">${esc(v.notes)}</textarea></label></div>`;
  }
  const vehPayload = d => {
    const o = { ...d, year: num(d.year), odometer_km: num(d.odometer_km), depot_id: num(d.depot_id) };
    if (d.odometer_km === undefined) delete o.odometer_km;
    return o;
  };
  async function uploadVehiclePhoto(id) {
    const input = $("#vphoto");
    if (!input || !input.files.length) return;
    const fd = new FormData(); fd.append("file", input.files[0]);
    try { await F.api(`/vehicles/${id}/photo`, "POST", fd); F.toast("Photo du véhicule ajoutée."); }
    catch (e) { F.toast(`Photo : ${e.message}`, true); }
  }

  F.acts["veh-new"] = F.guard(async () => {
    const depots = (await F.api("/depots")).items;
    F.modal.open({ title: "Nouveau véhicule", body: vehicleForm({}, depots), wide: true, submit: "Créer", onSubmit: async d => {
      const r = await F.api("/vehicles", "POST", vehPayload(d));
      await uploadVehiclePhoto(r.id);
      F.toast("Véhicule créé.");
      location.hash = "#/vehicles/" + r.id;
    } });
  });

  // ------------------------------------------------------------ fiche véhicule
  let cur = null, vtab = "history", lastVeh = null;

  F.views.vehicle = async function (el, ctx) {
    const t = F.token, id = ctx.id;
    if (lastVeh !== id) { vtab = "history"; lastVeh = id; }
    const seeRepairs = F.canAny("repair.view", "repair.report");
    const [veh, repairs, plans] = await Promise.all([
      F.api("/vehicles/" + id),
      seeRepairs ? F.api(`/vehicles/${id}/repairs`) : { items: [] },
      F.can("maintenance.view") ? F.api(`/vehicles/${id}/plans`) : { items: [] },
    ]);
    if (t !== F.token) return;
    cur = { veh, repairs: repairs.items, plans: plans.items, ctx };
    drawVehicle(el);
  };

  function drawVehicle(el = $("#content")) {
    const { veh: v, repairs, plans } = cur;
    const tabs = [["history", "Interventions"], ...(F.can("maintenance.view") ? [["plans", "Entretien préventif"]] : []), ...(F.can("pep.view") ? [["pep", "Inspections PEP"]] : []), ["info", "Informations"]];
    if (!tabs.some(([k]) => k === vtab)) vtab = "history";
    const back = F.can("vehicle.view") ? `<a href="#/vehicles">Véhicules</a> / ` : "";
    el.innerHTML = `
      <div class="page-head"><div><div class="muted small">${back}${esc(v.unit)}</div>
        <h1>${esc(v.unit)} ${F.badge(F.label("vStatus", v.status), LB.vTone[v.status])}</h1>
        <div class="sub">${esc([F.label("vKind", v.kind), v.make, v.model, v.year].filter(Boolean).join(" · "))}</div></div>
        <div class="actions">
          ${F.can("repair.report") ? `<button class="btn" data-act="repair-report">Signaler un problème</button>` : ""}
          ${F.can("pep.create") ? `<button class="btn" data-act="pep-new" data-vehicle="${v.id}">Nouvelle inspection PEP</button>` : ""}
          ${F.can("repair.create") ? `<button class="btn" data-act="repair-new" data-vehicle="${v.id}">Nouvelle intervention</button>` : ""}
          ${F.can("vehicle.edit") ? `<button class="btn secondary" data-act="veh-edit">Modifier la fiche</button>` : ""}</div></div>
      ${v.photo_url ? `<div class="card"><div class="body"><img class="veh-photo" alt="Photo de ${esc(v.unit)}" src="${v.photo_url}"></div></div>` : ""}
      <div class="grid">
        <div class="kpi"><div class="label">Kilométrage</div><div class="value">${F.km(v.odometer_km)}</div></div>
        <div class="kpi"><div class="label">Dernière position</div><div class="value" style="font-size:1.05rem">${v.last_lat != null ? `<a target="_blank" rel="noopener" href="https://www.openstreetmap.org/?mlat=${v.last_lat}&mlon=${v.last_lon}#map=14/${v.last_lat}/${v.last_lon}">${v.last_lat.toFixed(4)}, ${v.last_lon.toFixed(4)}</a>` : "Inconnue"}</div><div class="note">${v.last_seen ? F.datetime(v.last_seen) : ""}${v.last_speed != null ? " · " + Math.round(v.last_speed) + " km/h" : ""}</div></div>
        ${v.total_cost !== undefined ? `<div class="kpi"><div class="label">Coût cumulé</div><div class="value">${F.money(v.total_cost)}</div></div>` : ""}
        ${F.can("maintenance.view") ? `<div class="kpi ${plans.some(p => p.state === "overdue") ? "alert" : ""}"><div class="label">Entretiens en retard</div><div class="value">${plans.filter(p => p.state === "overdue").length}</div></div>` : ""}
      </div>
      <div class="tabs">${tabs.map(([k, l]) => `<button data-act="veh-tab" data-tab="${k}" class="${vtab === k ? "active" : ""}">${l}</button>`).join("")}</div>
      <div id="vtab"></div>`;
    const box = $("#vtab");
    if (vtab === "pep") { box.innerHTML = `<div class="empty">Chargement...</div>`; loadPepTab(); }
    else box.innerHTML = vtab === "history" ? historyTab(repairs) : vtab === "plans" ? plansTab(plans) : infoTab(v);
  }
  F.acts["veh-tab"] = t => { vtab = t.dataset.tab; drawVehicle(); };

  async function loadPepTab() {
    const box = $("#vtab");
    if (!box || vtab !== "pep") return;
    try {
      const r = await F.api(`/vehicles/${cur.veh.id}/pep`);
      if (!$("#vtab") || vtab !== "pep") return;
      box.innerHTML = pepTab(r.items);
    } catch (e) { box.innerHTML = `<div class="card"><div class="body"><div class="error">${esc(e.message)}</div></div></div>`; }
  }
  function pepTab(items) {
    if (!items.length) return `<div class="card">${F.empty("Aucune inspection PEP pour ce véhicule.")}</div>`;
    return `<div class="card"><div class="table-wrap"><table><thead><tr><th>Date</th><th>Catégorie</th><th>Mécanicien</th><th>Résultat</th><th class="num">Points non conformes</th><th></th></tr></thead><tbody>
      ${items.map(p => `<tr class="clickable" data-act="pep-open" data-id="${p.id}">
        <td class="nowrap">${F.date(p.inspection_date)}</td><td>${esc(F.label("pepCategory", p.category))}</td>
        <td>${esc(p.mechanic_name || "—")}</td><td>${F.badge(F.label("pepResult", p.result), LB.pepResultTone[p.result])}</td>
        <td class="num">${p.non_conforme_count || ""}</td>
        <td class="right"><button class="btn secondary sm" data-act="pep-open" data-id="${p.id}">Ouvrir</button></td></tr>`).join("")}
      </tbody></table></div></div>`;
  }

  function infoTab(v) {
    const d = [["Numéro d'unité", v.unit], ["Type", F.label("vKind", v.kind)], ["Marque et modèle", [v.make, v.model].filter(Boolean).join(" ")], ["Année", v.year],
      ["Plaque", v.plate], ["NIV", v.vin], ["Dépôt", v.depot_name], ["Statut", F.label("vStatus", v.status)], ["Appareil Geotab", v.geotab_device_id], ["Notes", v.notes]];
    return `<div class="card"><div class="body"><dl class="defs">${d.map(([k, x]) => `<div><dt>${esc(k)}</dt><dd>${esc(x || "—")}</dd></div>`).join("")}</dl></div></div>`;
  }

  function repairRows(items, showUnit) {
    const costs = items.some(r => r.total_cost !== undefined);
    if (!items.length) return F.empty("Aucune intervention.");
    return `<div class="table-wrap"><table><thead><tr><th>Date</th>${showUnit ? "<th>Unité</th>" : ""}<th>Type</th><th>Intervention</th><th>Statut</th><th>Exécutée par</th><th class="num">Kilométrage</th>${costs ? `<th class="num">Coût</th>` : ""}<th class="num">Fichiers</th></tr></thead><tbody>
      ${items.map(r => `<tr class="clickable" data-act="repair-open" data-id="${r.id}">
        <td class="nowrap">${F.date(r.repair_date)}</td>${showUnit ? `<td><a href="#/vehicles/${r.vehicle_id}">${esc(r.unit)}</a></td>` : ""}
        <td>${esc(F.label("kind", r.kind))}</td><td><b>${esc(r.title)}</b>${r.description ? `<div class="sub">${esc(r.description.slice(0, 110))}${r.description.length > 110 ? "..." : ""}</div>` : ""}</td>
        <td>${F.repairBadge(r.status)}</td><td>${esc(r.mechanic_name || r.vendor || "—")}</td><td class="num">${F.km(r.odometer_km)}</td>
        ${costs ? `<td class="num">${r.total_cost !== undefined ? F.money(r.total_cost) : "—"}</td>` : ""}
        <td class="num">${r.attachment_count || ""}</td></tr>`).join("")}</tbody></table></div>`;
  }
  const historyTab = items => `<div class="card">${repairRows(items, false)}</div>`;

  function plansTab(plans) {
    const canPlan = F.can("maintenance.plan");
    return `<div class="card"><header><h2>Plans d'entretien</h2>${canPlan ? `<button class="btn sm" data-act="plan-new">Ajouter un plan</button>` : ""}</header>
      ${plans.length ? `<div class="table-wrap"><table><thead><tr><th>Tâche</th><th>Intervalle</th><th>Dernier entretien</th><th>Reste</th><th>État</th><th></th></tr></thead><tbody>
      ${plans.map(p => `<tr><td><b>${esc(p.task)}</b></td>
        <td>${[p.interval_km ? F.int(p.interval_km) + " km" : "", p.interval_days ? p.interval_days + " jours" : ""].filter(Boolean).join(" ou ")}</td>
        <td>${p.last_done_date ? F.date(p.last_done_date) : "—"}${p.last_done_km != null ? `<div class="sub">${F.km(p.last_done_km)}</div>` : ""}</td>
        <td>${remaining(p)}</td><td>${F.badge(F.label("mState", p.state), LB.mTone[p.state])}</td>
        <td class="right nowrap">${F.can("repair.create") ? `<button class="btn secondary sm" data-act="plan-repair" data-id="${p.id}">Saisir l'intervention</button> ` : ""}${canPlan ? `<button class="btn secondary sm" data-act="plan-edit" data-id="${p.id}">Modifier</button>` : ""}</td></tr>`).join("")}
      </tbody></table></div>` : F.empty("Aucun plan d'entretien pour ce véhicule.")}</div>`;
  }
  function remaining(p) {
    const parts = [];
    if (p.remaining_km != null) parts.push(p.remaining_km < 0 ? `${F.int(-p.remaining_km)} km de retard` : `${F.int(p.remaining_km)} km`);
    if (p.remaining_days != null) parts.push(p.remaining_days < 0 ? `${-p.remaining_days} j de retard` : `${p.remaining_days} j`);
    return esc(parts.join(" / ") || "—");
  }

  F.acts["veh-edit"] = F.guard(async () => {
    const depots = (await F.api("/depots")).items, v = cur.veh;
    const photoBox = v.photo_thumb_url ? `<div class="full"><img class="mini-thumb-lg" alt="Photo actuelle" src="${v.photo_thumb_url}">
      <button type="button" class="btn secondary sm" data-act="veh-photo-remove" data-id="${v.id}">Retirer la photo</button></div>` : "";
    F.modal.open({ title: "Modifier " + v.unit, body: vehicleForm(v, depots, F.can("vehicle.odometer")) + photoBox, wide: true, onSubmit: async d => {
      await F.api("/vehicles/" + v.id, "PUT", vehPayload(d));
      await uploadVehiclePhoto(v.id);
      F.toast("Fiche mise à jour.");
      F.refresh();
    } });
  });
  F.acts["veh-photo-remove"] = F.guard(async t => {
    await F.api("/vehicles/" + t.dataset.id + "/photo", "DELETE");
    F.toast("Photo retirée.");
    F.modal.close();
    F.refresh();
  });

  // -- plans d'entretien
  function planForm(p = {}) {
    return `<div class="fields"><label class="full">Tâche<input name="task" required maxlength="150" value="${esc(p.task)}" placeholder="ex. Changement d'huile et filtres"></label>
      <label>Intervalle (km)<input name="interval_km" type="number" min="1" step="1" value="${esc(p.interval_km)}"></label>
      <label>Intervalle (jours)<input name="interval_days" type="number" min="1" step="1" value="${esc(p.interval_days)}"></label>
      <label>Dernier entretien (km)<input name="last_done_km" type="number" min="0" step="0.1" value="${esc(p.last_done_km)}"></label>
      <label>Dernier entretien (date)<input name="last_done_date" type="date" value="${esc(p.last_done_date)}"></label>
      <div class="full small muted">Indiquez un intervalle en kilomètres, en jours, ou les deux. Sans dernier entretien, le compteur démarre aujourd'hui.</div></div>`;
  }
  const planPayload = d => ({ task: d.task, interval_km: num(d.interval_km), interval_days: num(d.interval_days), last_done_km: num(d.last_done_km), last_done_date: d.last_done_date || null });
  F.acts["plan-new"] = () => F.modal.open({ title: "Nouveau plan d'entretien", body: planForm(), submit: "Créer", onSubmit: async d => {
    await F.api(`/vehicles/${cur.veh.id}/plans`, "POST", planPayload(d)); F.toast("Plan créé."); F.refresh();
  } });
  F.acts["plan-edit"] = t => {
    const p = cur.plans.find(x => x.id === Number(t.dataset.id));
    F.modal.open({ title: "Modifier le plan", body: planForm(p) + `<label class="check"><input type="checkbox" name="active" checked> Plan actif</label>`, onSubmit: async d => {
      await F.api("/plans/" + p.id, "PUT", { ...planPayload(d), active: d.active }); F.toast("Plan mis à jour."); F.refresh();
    } });
  };
  F.acts["plan-repair"] = t => {
    const p = cur.plans.find(x => x.id === Number(t.dataset.id));
    openRepairForm({ vehicle: cur.veh, plans: cur.plans, init: { plan_id: p.id, title: p.task, kind: "maintenance", odometer_km: cur.veh.odometer_km } });
  };

  // =============================================================== interventions
  const rs = { q: "", status: "", kind: "", from: "", to: "", mine: "", page: 1 };
  let rToken = 0;

  F.views.repairs = async function (el) {
    el.innerHTML = `
      <div class="page-head"><div><h1>Interventions</h1><div class="sub">Réparations, entretiens et inspections</div></div>
        <div class="actions">${F.can("repair.create") ? `<button class="btn" data-act="repair-new">Nouvelle intervention</button>` : ""}</div></div>
      <div class="card"><div class="filters">
        <label style="flex:1;min-width:200px">Recherche<input type="search" data-rf="q" placeholder="Titre, description, unité" value="${esc(rs.q)}"></label>
        <label>Statut<select data-rf="status">${F.opts(LB.repairStatus, rs.status, "Tous")}</select></label>
        <label>Type<select data-rf="kind">${F.opts(LB.kind, rs.kind, "Tous")}</select></label>
        ${F.can("repair.edit_own") ? `<label>Affichage<select data-rf="mine"><option value="">Toutes</option><option value="1" ${rs.mine ? "selected" : ""}>Mes interventions</option></select></label>` : ""}
        <label>Du<input type="date" data-rf="from" value="${esc(rs.from)}"></label><label>Au<input type="date" data-rf="to" value="${esc(rs.to)}"></label>
      </div><div id="rlist"></div></div>`;
    const reload = F.debounce(() => { rs.page = 1; loadRepairs(); }, 300);
    el.querySelectorAll("[data-rf]").forEach(i => i.addEventListener(i.tagName === "INPUT" && i.type === "search" ? "input" : "change", () => { rs[i.dataset.rf] = i.value; reload(); }));
    await loadRepairs();
  };
  async function loadRepairs() {
    const box = $("#rlist");
    if (!box) return;
    const my = ++rToken;
    const q = { ...rs, mechanic_id: rs.mine ? F.state.me.id : "", per_page: 50 };
    delete q.mine;
    const r = await F.api("/repairs" + F.qs(q));
    if (my !== rToken || !$("#rlist")) return;
    box.innerHTML = repairRows(r.items, true) + F.pager(r, "rep-page");
  }
  F.acts["rep-page"] = t => { rs.page = Number(t.dataset.page); loadRepairs(); };

  // --------------------------------------------------------- détail d'une intervention
  F.acts["repair-open"] = F.guard(t => openRepair(Number(t.dataset.id)));

  async function openRepair(id) {
    const r = await F.api("/repairs/" + id);
    const me = F.state.me;
    const upOk = r.can_attach && F.canAny("attachment.upload_photo", "attachment.upload_document");
    const att = (r.attachments || []);
    const costs = r.total_cost !== undefined;
    const defs = [["Véhicule", `<a href="#/vehicles/${r.vehicle_id}" data-act="modal-close">${esc(r.unit)}</a>`], ["Type", esc(F.label("kind", r.kind))],
      ["Statut", F.repairBadge(r.status)], ["Date", F.date(r.repair_date)], ["Kilométrage", F.km(r.odometer_km)],
      ["Exécutée par", esc(r.mechanic_name || "—")], ["Garage externe", esc(r.vendor || "—")], ["Saisie par", esc(r.created_by_name || "—")]];
    if (costs) defs.push(["Main-d'oeuvre", F.money(r.labor_cost)], ["Pièces", F.money(r.parts_cost)], ["Coût total", `<b>${F.money(r.total_cost)}</b>`]);
    const form = F.modal.open({ title: r.title, wide: true, cancel: "Fermer", body: `
      <div class="actions" style="margin-bottom:14px">
        ${r.can_edit ? `<button type="button" class="btn secondary sm" data-act="repair-edit" data-id="${r.id}">Modifier</button>` : ""}
        ${r.can_validate ? `<button type="button" class="btn sm" data-act="repair-validate" data-id="${r.id}">Valider et verrouiller</button>` : ""}
        ${r.can_reopen ? `<button type="button" class="btn secondary sm" data-act="repair-reopen" data-id="${r.id}">Rouvrir</button>` : ""}
        ${F.can("repair.delete") ? `<button type="button" class="btn danger sm" data-act="repair-delete" data-id="${r.id}">Supprimer</button>` : ""}</div>
      ${r.status === "validated" ? `<div class="notice">Intervention validée : elle est verrouillée contre toute modification.</div>` : ""}
      <dl class="defs">${defs.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${v}</dd></div>`).join("")}</dl>
      ${r.description ? `<h3 style="margin:18px 0 6px">Description</h3><p style="white-space:pre-wrap">${esc(r.description)}</p>` : ""}
      ${F.can("attachment.view") ? `<h3 style="margin:18px 0 8px">Photos et documents (${att.length})</h3>
      ${att.length ? `<div class="thumbs">${att.map(a => {
        const canDel = F.can("attachment.delete_any") || (F.can("attachment.delete_own") && a.uploaded_by === me.id && r.status !== "validated");
        return `<div class="thumb"><a target="_blank" rel="noopener" href="/api/v1/attachments/${a.id}/file">${a.kind === "photo" ? `<img loading="lazy" alt="${esc(a.original_name || "Photo")}" src="/api/v1/attachments/${a.id}/thumb">` : `<div class="doc">PDF</div>`}</a>
          <div class="meta"><span title="${esc(a.uploaded_by_name || "")}">${esc((a.uploaded_by_name || "").split(" ")[0])}</span>${canDel ? `<button type="button" class="link-btn" data-act="att-delete" data-id="${a.id}" data-repair="${r.id}">Retirer</button>` : ""}</div></div>`;
      }).join("")}</div>` : `<p class="muted">Aucun fichier.</p>`}
      ${upOk ? `<div style="margin-top:14px"><label>Ajouter des fichiers (JPEG, PNG, WebP${F.can("attachment.upload_document") ? " ou PDF" : ""}, ${me.max_upload_mb} Mo max chacun)
        <input type="file" id="upfile" multiple accept="image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif${F.can("attachment.upload_document") ? ",application/pdf" : ""}"></label>
        <button type="button" class="btn secondary sm" data-act="att-upload" data-id="${r.id}">Téléverser</button></div>` : ""}` : ""}` });
    return form;
  }

  F.acts["att-upload"] = F.guard(async t => {
    const input = $("#upfile"), id = Number(t.dataset.id);
    if (!input || !input.files.length) { F.toast("Choisissez au moins un fichier.", true); return; }
    t.disabled = true;
    let ok = 0;
    for (const f of input.files) {
      if (f.size > F.state.me.max_upload_mb * 1024 * 1024) { F.toast(`${f.name} dépasse ${F.state.me.max_upload_mb} Mo.`, true); continue; }
      const fd = new FormData(); fd.append("file", f);
      try { await F.api(`/repairs/${id}/attachments`, "POST", fd); ok++; } catch (e) { F.toast(`${f.name} : ${e.message}`, true); }
    }
    if (ok) F.toast(`${ok} fichier(s) ajouté(s).`);
    await openRepair(id);
    F.refresh(true);
  });
  F.acts["att-delete"] = F.guard(async t => {
    await F.api("/attachments/" + t.dataset.id, "DELETE");
    F.toast("Fichier retiré.");
    await openRepair(Number(t.dataset.repair));
    F.refresh(true);
  });
  F.acts["repair-validate"] = F.guard(async t => {
    await F.api(`/repairs/${t.dataset.id}/validate`, "POST", {});
    F.toast("Intervention validée."); await openRepair(Number(t.dataset.id)); F.refresh(true);
  });
  F.acts["repair-reopen"] = F.guard(async t => {
    await F.api(`/repairs/${t.dataset.id}/reopen`, "POST", {});
    F.toast("Intervention rouverte."); await openRepair(Number(t.dataset.id)); F.refresh(true);
  });
  F.acts["repair-delete"] = t => {
    const id = t.dataset.id;
    F.modal.open({ title: "Supprimer cette intervention ?", danger: true, submit: "Supprimer définitivement", body: `<p>L'intervention et ses fichiers seront supprimés. L'opération reste consignée dans le journal d'audit.</p>`, onSubmit: async () => {
      await F.api("/repairs/" + id, "DELETE"); F.toast("Intervention supprimée."); F.refresh(true);
    } });
  };
  F.acts["repair-edit"] = F.guard(async t => {
    const r = await F.api("/repairs/" + t.dataset.id);
    const plans = F.can("maintenance.view") ? (await F.api(`/vehicles/${r.vehicle_id}/plans`)).items : [];
    openRepairForm({ repair: r, vehicle: { id: r.vehicle_id, unit: r.unit }, plans });
  });

  // ------------------------------------------------- formulaire d'intervention
  F.acts["repair-new"] = F.guard(async t => {
    let vehicle = null, plans = [];
    if (t.dataset.vehicle && cur && cur.veh && String(cur.veh.id) === t.dataset.vehicle) { vehicle = cur.veh; plans = cur.plans; }
    openRepairForm({ vehicle, plans });
  });

  async function openRepairForm({ repair, vehicle, plans = [], init = {} }) {
    const r = repair || init, edit = !!repair;
    const staff = F.can("repair.edit_any") ? (await F.api("/staff")).items : [];
    const showCost = F.can("repair.cost_enter") && (!edit || repair.total_cost !== undefined);
    const statuses = edit ? ["reported", "planned", "in_progress", "done"].filter(s => s !== "reported" || repair.status === "reported")
      : ["planned", "in_progress", "done"];
    const stMap = Object.fromEntries(statuses.map(s => [s, LB.repairStatus[s]]));
    const body = `<div class="fields">
      ${vehicle ? `<div class="full small"><b>Véhicule : ${esc(vehicle.unit)}</b><input type="hidden" name="vehicle_id" value="${vehicle.id}"></div>` : F.vehiclePicker("vehicle_id")}
      <label>Type<select name="kind">${F.opts(LB.kind, r.kind || "repair")}</select></label>
      <label>Statut<select name="status">${F.opts(stMap, r.status || "planned")}</select></label>
      <label class="full">Titre<input name="title" required maxlength="150" value="${esc(r.title)}"></label>
      <label class="full">Description<textarea name="description" maxlength="2000">${esc(r.description)}</textarea></label>
      <label>Date<input type="date" name="repair_date" required value="${esc(r.repair_date || new Date().toISOString().slice(0, 10))}"></label>
      <label>Kilométrage<input type="number" name="odometer_km" min="0" step="0.1" value="${esc(r.odometer_km)}"></label>
      ${F.can("repair.edit_any") ? `<label>Mécanicien<select name="mechanic_id"><option value="">Non assigné</option>${staff.map(s => `<option value="${s.id}" ${s.id === r.mechanic_id ? "selected" : ""}>${esc(s.full_name)}</option>`).join("")}</select></label>` : ""}
      <label>Garage externe (le cas échéant)<input name="vendor" maxlength="120" value="${esc(r.vendor)}"></label>
      ${showCost ? `<label>Main-d'oeuvre (${esc(F.state.me.currency)})<input type="number" name="labor_cost" min="0" step="0.01" value="${esc(r.labor_cost ?? 0)}"></label>
        <label>Pièces (${esc(F.state.me.currency)})<input type="number" name="parts_cost" min="0" step="0.01" value="${esc(r.parts_cost ?? 0)}"></label>` : ""}
      ${plans.length ? `<label class="full">Plan d'entretien concerné<select name="plan_id"><option value="">Aucun</option>${plans.map(p => `<option value="${p.id}" ${p.id === r.plan_id ? "selected" : ""}>${esc(p.task)}</option>`).join("")}</select></label>` : ""}
      ${F.canAny("attachment.upload_photo", "attachment.upload_document") ? `<label class="full">Photos (facultatif)<input type="file" id="rfiles" multiple accept="image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif${F.can("attachment.upload_document") ? ",application/pdf" : ""}"></label>` : ""}
    </div>`;
    const form = F.modal.open({ title: edit ? "Modifier l'intervention" : "Nouvelle intervention", wide: true, body, submit: edit ? "Enregistrer" : "Créer", onSubmit: async d => {
      const p = { ...d, vehicle_id: num(d.vehicle_id), odometer_km: num(d.odometer_km), mechanic_id: num(d.mechanic_id), plan_id: num(d.plan_id) };
      if (!p.vehicle_id) throw new Error("Choisissez un véhicule dans la liste.");
      let id;
      if (edit) { delete p.vehicle_id; await F.api("/repairs/" + repair.id, "PUT", p); id = repair.id; F.toast("Intervention mise à jour."); }
      else { const created = await F.api("/repairs", "POST", p); id = created.id; F.toast("Intervention enregistrée."); }
      let sent = 0;
      for (const f of ($("#rfiles") || { files: [] }).files) {
        const fd = new FormData(); fd.append("file", f);
        try { await F.api(`/repairs/${id}/attachments`, "POST", fd); sent++; } catch (e) { F.toast(`${f.name} : ${e.message}`, true); }
      }
      if (sent) F.toast(`${sent} photo(s) ajoutée(s).`);
      F.refresh(true);
    } });
    if (!vehicle) F.bindPicker(form, "vehicle_id");
  }
  F.openRepairForm = openRepairForm;

  // Signalement par un chauffeur (avec photos)
  F.acts["repair-report"] = () => F.modal.open({ title: "Signaler un problème", submit: "Envoyer le signalement", body: `
    <label>Problème constaté<input name="title" required maxlength="150" placeholder="ex. Bruit anormal au freinage"></label>
    <label>Détails<textarea name="description" maxlength="2000"></textarea></label>
    <label>Photos (facultatif)<input type="file" id="rfiles" multiple accept="image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif"></label>`, onSubmit: async d => {
    const r = await F.api("/repairs/report", "POST", { title: d.title, description: d.description });
    let sent = 0;
    for (const f of ($("#rfiles") || { files: [] }).files) {
      const fd = new FormData(); fd.append("file", f);
      try { await F.api(`/repairs/${r.id}/attachments`, "POST", fd); sent++; } catch (e) { F.toast(`${f.name} : ${e.message}`, true); }
    }
    F.toast(`Signalement envoyé${sent ? ` avec ${sent} photo(s)` : ""}.`);
    F.refresh(true);
  } });

  // ================================================================== entretien
  const ms = { state: "attention", depot_id: "", page: 1 };
  function dueTable(items, withAction = true) {
    if (!items.length) return F.empty("Aucun entretien à traiter.");
    return `<div class="table-wrap"><table><thead><tr><th>Unité</th><th>Tâche</th><th>Dernier entretien</th><th>Reste</th><th>État</th>${withAction && F.can("repair.create") ? "<th></th>" : ""}</tr></thead><tbody>
      ${items.map(p => `<tr><td><a href="#/vehicles/${p.vehicle_id}"><b>${esc(p.unit)}</b></a><div class="sub">${F.km(p.odometer_km)}</div></td><td>${esc(p.task)}</td>
        <td>${p.last_done_date ? F.date(p.last_done_date) : "—"}${p.last_done_km != null ? `<div class="sub">${F.km(p.last_done_km)}</div>` : ""}</td>
        <td>${remaining(p)}</td><td>${F.badge(F.label("mState", p.state), LB.mTone[p.state])}</td>
        ${withAction && F.can("repair.create") ? `<td class="right"><button class="btn secondary sm" data-act="due-repair" data-id="${p.id}" data-vehicle="${p.vehicle_id}">Saisir l'intervention</button></td>` : ""}</tr>`).join("")}</tbody></table></div>`;
  }
  let dueItems = [];
  F.views.maintenance = async function (el) {
    const t = F.token;
    const [r, depots] = await Promise.all([F.api("/maintenance/due" + F.qs({ ...ms, per_page: 50 })), F.api("/depots")]);
    if (t !== F.token) return;
    dueItems = r.items;
    el.innerHTML = `<div class="page-head"><div><h1>Entretien préventif</h1><div class="sub">${F.int(r.overdue_total)} en retard sur ${F.int(r.total)} échéance(s) affichée(s)</div></div></div>
      <div class="card"><div class="filters">
        <label>Afficher<select data-mf="state">${F.opts({ attention: "À traiter (en retard et à venir)", overdue: "En retard seulement", soon: "À venir seulement", ok: "À jour", all: "Tout" }, ms.state)}</select></label>
        <label>Dépôt<select data-mf="depot_id"><option value="">Tous</option>${depots.items.map(d => `<option value="${d.id}" ${String(d.id) === String(ms.depot_id) ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select></label>
      </div>${dueTable(r.items)}${F.pager(r, "due-page")}</div>`;
    el.querySelectorAll("[data-mf]").forEach(i => i.addEventListener("change", () => { ms[i.dataset.mf] = i.value; ms.page = 1; F.refresh(); }));
  };
  F.acts["due-page"] = t => { ms.page = Number(t.dataset.page); F.refresh(); };
  F.acts["due-repair"] = F.guard(async t => {
    const p = dueItems.find(x => x.id === Number(t.dataset.id));
    const veh = await F.api("/vehicles/" + p.vehicle_id);
    openRepairForm({ vehicle: veh, plans: [{ id: p.id, task: p.task }], init: { plan_id: p.id, title: p.task, kind: "maintenance", odometer_km: veh.odometer_km } });
  });

  // ================================================================== inspections PEP
  const pepKindToCategory = { truck: "lourd", trailer: "remorque", heavy_equipment: "lourd", car: "auto", other: "autre" };
  const pepState = { q: "", category: "", result: "", page: 1 };

  F.views.pep = async function (el) {
    el.innerHTML = `
      <div class="page-head"><div><h1>Inspections PEP</h1><div class="sub">Vérifications mécaniques (programme d'entretien préventif)</div></div></div>
      <div class="card"><div class="filters">
        <label style="flex:1;min-width:200px">Recherche<input type="search" data-pf="q" placeholder="Numéro d'unité" value="${esc(pepState.q)}"></label>
        <label>Catégorie<select data-pf="category">${F.opts(LB.pepCategory, pepState.category, "Toutes")}</select></label>
        <label>Résultat<select data-pf="result">${F.opts(LB.pepResult, pepState.result, "Tous")}</select></label>
      </div><div id="plist"></div></div>`;
    const reload = F.debounce(() => { pepState.page = 1; loadPep(); }, 300);
    el.querySelectorAll("[data-pf]").forEach(i => i.addEventListener(i.type === "search" ? "input" : "change", () => { pepState[i.dataset.pf] = i.value; reload(); }));
    await loadPep();
  };
  async function loadPep() {
    const box = $("#plist");
    if (!box) return;
    const r = await F.api("/pep" + F.qs({ ...pepState, per_page: 50 }));
    if (!$("#plist")) return;
    box.innerHTML = r.items.length ? `<div class="table-wrap"><table><thead><tr><th>Date</th><th>Unité</th><th>Catégorie</th><th>Mécanicien</th><th>Résultat</th><th class="num">Non conformes</th></tr></thead><tbody>
      ${r.items.map(p => `<tr class="clickable" data-act="pep-open" data-id="${p.id}">
        <td class="nowrap">${F.date(p.inspection_date)}</td><td><a href="#/vehicles/${p.vehicle_id}"><b>${esc(p.unit)}</b></a></td>
        <td>${esc(F.label("pepCategory", p.category))}</td><td>${esc(p.mechanic_name || "—")}</td>
        <td>${F.badge(F.label("pepResult", p.result), LB.pepResultTone[p.result])}</td><td class="num">${p.non_conforme_count || ""}</td></tr>`).join("")}
      </tbody></table></div>${F.pager(r, "pep-page")}` : F.empty("Aucune inspection PEP.");
  }
  F.acts["pep-page"] = t => { pepState.page = Number(t.dataset.page); loadPep(); };

  function pepItemsHTML(sections, existing = {}) {
    return sections.map(s => `<fieldset class="pep-section"><legend>${esc(s.section)}</legend>
      ${s.items.map(it => {
        const cur2 = existing[it.id] || {};
        const st = cur2.status || "conforme";
        return `<div class="pep-item"><div class="pep-label">${esc(it.label)}</div>
          <div class="pep-choices">${["conforme", "non_conforme", "sans_objet"].map(v =>
            `<label class="check"><input type="radio" name="item_${it.id}" value="${v}" ${st === v ? "checked" : ""}> ${esc(F.label("pepStatus", v))}</label>`).join("")}</div>
          <input name="note_${it.id}" maxlength="500" placeholder="Note (facultatif)" value="${esc(cur2.note || "")}"></div>`;
      }).join("")}</fieldset>`).join("");
  }

  async function openPepForm({ vehicle, inspection }) {
    const edit = !!inspection;
    const cats = (await F.api("/pep/templates")).categories;
    const catMap = Object.fromEntries(cats.map(c => [c.code, c.label]));
    let category = inspection ? inspection.category : (pepKindToCategory[vehicle.kind] || "autre");
    let template = await F.api("/pep/templates" + F.qs({ category }));
    const staff = F.can("repair.edit_any") ? (await F.api("/staff")).items : [];
    const existing = {};
    if (edit) (inspection.sections || []).forEach(s => s.items.forEach(it => { existing[it.template_id] = it; }));
    const veh = edit ? { id: inspection.vehicle_id, unit: inspection.unit } : vehicle;
    const body = `<div class="fields">
      <div class="full small"><b>Véhicule : ${esc(veh.unit)}</b></div>
      <label>Catégorie<select name="category">${F.opts(catMap, category)}</select></label>
      <label>Date<input type="date" name="inspection_date" required value="${esc(inspection ? inspection.inspection_date : new Date().toISOString().slice(0, 10))}"></label>
      <label>Kilométrage<input type="number" name="odometer_km" min="0" step="0.1" value="${esc(inspection ? inspection.odometer_km : vehicle.odometer_km)}"></label>
      <label>Heures<input type="number" name="hours" min="0" step="0.1" value="${esc(inspection ? inspection.hours : "")}" placeholder="génératrice, compresseur"></label>
      ${staff.length ? `<label>Mécanicien<select name="mechanic_id"><option value="">Non assigné</option>${staff.map(s2 => `<option value="${s2.id}" ${inspection && s2.id === inspection.mechanic_id ? "selected" : ""}>${esc(s2.full_name)}</option>`).join("")}</select></label>` : ""}
      <label class="full">Notes générales<textarea name="notes" maxlength="2000">${esc(inspection ? inspection.notes : "")}</textarea></label>
      <div class="full small muted">Changer de catégorie recharge la liste de vérification (les points déjà cochés sont perdus).</div>
      <div class="full" id="pep-items">${pepItemsHTML(template.sections, existing)}</div>
      ${F.can("attachment.upload_photo") ? `<label class="full">Photos (facultatif)<input type="file" id="pfiles" multiple accept="image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif"></label>` : ""}
    </div>`;
    const form = F.modal.open({ title: edit ? "Modifier l'inspection PEP" : "Nouvelle inspection PEP", wide: true, body, submit: edit ? "Enregistrer" : "Créer", onSubmit: async d => {
      const items = [];
      template.sections.forEach(s => s.items.forEach(it => {
        items.push({ template_id: it.id, status: d["item_" + it.id] || "conforme", note: d["note_" + it.id] || null });
      }));
      const payload = { category, inspection_date: d.inspection_date, odometer_km: num(d.odometer_km), hours: num(d.hours), notes: d.notes, items };
      if (d.mechanic_id !== undefined) payload.mechanic_id = num(d.mechanic_id);
      let id;
      if (edit) { const r = await F.api("/pep/" + inspection.id, "PUT", payload); id = inspection.id; F.toast(`Inspection mise à jour : ${r.result === "a_corriger" ? "à corriger" : "conforme"}.`); }
      else { const r = await F.api(`/vehicles/${veh.id}/pep`, "POST", payload); id = r.id; F.toast(r.result === "a_corriger" ? "Inspection enregistrée : des points sont à corriger." : "Inspection enregistrée : conforme."); }
      let sent = 0;
      for (const f of ($("#pfiles") || { files: [] }).files) {
        const fd = new FormData(); fd.append("file", f);
        try { await F.api(`/pep/${id}/attachments`, "POST", fd); sent++; } catch (e) { F.toast(`${f.name} : ${e.message}`, true); }
      }
      if (sent) F.toast(`${sent} photo(s) ajoutée(s).`);
      F.refresh(true);
    } });
    form.querySelector('[name="category"]').addEventListener("change", async ev => {
      category = ev.target.value;
      template = await F.api("/pep/templates" + F.qs({ category }));
      $("#pep-items").innerHTML = pepItemsHTML(template.sections);
    });
  }

  F.acts["pep-new"] = F.guard(async t => {
    const veh = cur && cur.veh && String(cur.veh.id) === t.dataset.vehicle ? cur.veh : await F.api("/vehicles/" + t.dataset.vehicle);
    openPepForm({ vehicle: veh });
  });
  F.acts["pep-open"] = F.guard(async t => {
    const p = await F.api("/pep/" + t.dataset.id);
    const me = F.state.me;
    const upOk = F.can("pep.create") && F.can("attachment.upload_photo");
    const att = p.attachments || [];
    const form = F.modal.open({ title: `Inspection PEP — ${esc(p.unit)}`, wide: true, cancel: "Fermer", body: `
      <div class="actions" style="margin-bottom:14px">
        ${F.can("pep.create") ? `<button type="button" class="btn secondary sm" data-act="pep-edit" data-id="${p.id}">Modifier</button>` : ""}
        <button type="button" class="btn secondary sm" data-act="pep-print">Imprimer</button></div>
      <dl class="defs">
        <div><dt>Véhicule</dt><dd><a href="#/vehicles/${p.vehicle_id}" data-act="modal-close">${esc(p.unit)}</a></dd></div>
        <div><dt>Catégorie</dt><dd>${esc(F.label("pepCategory", p.category))}</dd></div>
        <div><dt>Date</dt><dd>${F.date(p.inspection_date)}</dd></div>
        <div><dt>Kilométrage</dt><dd>${F.km(p.odometer_km)}</dd></div>
        ${p.hours != null ? `<div><dt>Heures</dt><dd>${F.int(p.hours)} h</dd></div>` : ""}
        <div><dt>Mécanicien</dt><dd>${esc(p.mechanic_name || "—")}</dd></div>
        <div><dt>Résultat</dt><dd>${F.badge(F.label("pepResult", p.result), LB.pepResultTone[p.result])}</dd></div>
      </dl>
      ${p.notes ? `<h3 style="margin:18px 0 6px">Notes générales</h3><p style="white-space:pre-wrap">${esc(p.notes)}</p>` : ""}
      ${p.sections.map(s => `<h3 style="margin:18px 0 8px">${esc(s.section)}</h3>
        <div class="table-wrap"><table><tbody>
        ${s.items.map(it => `<tr><td>${esc(it.label)}</td><td>${F.badge(F.label("pepStatus", it.status), LB.pepTone[it.status])}</td><td>${esc(it.note || "")}</td></tr>`).join("")}
        </tbody></table></div>`).join("")}
      ${F.can("attachment.view") ? `<h3 style="margin:18px 0 8px">Photos (${att.length})</h3>
      ${att.length ? `<div class="thumbs">${att.map(a => `<div class="thumb"><a target="_blank" rel="noopener" href="/api/v1/attachments/${a.id}/file"><img loading="lazy" alt="${esc(a.original_name || "Photo")}" src="/api/v1/attachments/${a.id}/thumb"></a>
          <div class="meta"><span title="${esc(a.uploaded_by_name || "")}">${esc((a.uploaded_by_name || "").split(" ")[0])}</span>${F.can("attachment.delete_any") || (F.can("attachment.delete_own") && a.uploaded_by === me.id) ? `<button type="button" class="link-btn" data-act="pep-att-delete" data-id="${a.id}" data-pep="${p.id}">Retirer</button>` : ""}</div></div>`).join("")}</div>` : `<p class="muted">Aucune photo.</p>`}
      ${upOk ? `<div style="margin-top:14px"><label>Ajouter des photos (JPEG, PNG, WebP, ${me.max_upload_mb} Mo max chacune)
        <input type="file" id="upfile-pep" multiple accept="image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif"></label>
        <button type="button" class="btn secondary sm" data-act="pep-upload" data-id="${p.id}">Téléverser</button></div>` : ""}` : ""}` });
    return form;
  });
  F.acts["pep-edit"] = F.guard(async t => {
    const p = await F.api("/pep/" + t.dataset.id);
    F.modal.close();
    openPepForm({ vehicle: { id: p.vehicle_id, unit: p.unit, odometer_km: p.odometer_km }, inspection: p });
  });
  F.acts["pep-print"] = () => window.print();
  F.acts["pep-upload"] = F.guard(async t => {
    const input = $("#upfile-pep"), id = Number(t.dataset.id);
    if (!input || !input.files.length) { F.toast("Choisissez au moins un fichier.", true); return; }
    t.disabled = true;
    let ok = 0;
    for (const f of input.files) {
      if (f.size > F.state.me.max_upload_mb * 1024 * 1024) { F.toast(`${f.name} dépasse ${F.state.me.max_upload_mb} Mo.`, true); continue; }
      const fd = new FormData(); fd.append("file", f);
      try { await F.api(`/pep/${id}/attachments`, "POST", fd); ok++; } catch (e) { F.toast(`${f.name} : ${e.message}`, true); }
    }
    if (ok) F.toast(`${ok} photo(s) ajoutée(s).`);
    F.refresh(true);
  });
  F.acts["pep-att-delete"] = F.guard(async t => {
    await F.api("/attachments/" + t.dataset.id, "DELETE");
    F.toast("Photo retirée.");
    F.refresh(true);
  });

  // ==================================================================== carte
  let map = null;
  F.views.map = async function (el) {
    const t = F.token;
    const [pts, g] = await Promise.all([F.api("/vehicles/map"), F.api("/geotab/status")]);
    if (t !== F.token) return;
    el.innerHTML = `<div class="page-head"><div><h1>Carte de la flotte</h1><div class="sub">${F.int(pts.items.length)} véhicule(s) localisé(s)</div></div>
      <div class="actions">${F.badge(F.label("mode", g.mode), g.mode === "live" && g.live_confirmed ? "ok" : "warn")}
      ${F.can("geotab.sync") ? `<button class="btn" data-act="geotab-sync" ${g.mode === "disabled" ? "disabled" : ""}>Synchroniser Geotab</button>` : ""}</div></div>
      ${g.mode === "disabled" ? `<div class="warning">Geotab n'est pas encore configuré : les positions affichées sont les dernières enregistrées manuellement ou lors d'une synchronisation précédente.</div>` : ""}
      ${g.mode === "live" && !g.live_confirmed ? `<div class="warning">Mode réel Geotab : expérimental, jamais testé contre un vrai compte. La synchronisation demandera une confirmation explicite ; validez sur un petit groupe de véhicules avant le déploiement général.</div>` : ""}
      <div id="map"></div>`;
    if (map) { map.remove(); map = null; }
    if (typeof window.L === "undefined") {
      $("#map").innerHTML = `<div class="empty">La bibliothèque cartographique n'a pas pu être chargée.</div>`;
      return;
    }
    const Lf = window.L;
    map = Lf.map("map");
    Lf.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "&copy; contributeurs OpenStreetMap" }).addTo(map);
    const colors = { active: "#176b43", in_repair: "#c47a00", retired: "#6b7a8d" };
    const bounds = [];
    pts.items.forEach(v => {
      bounds.push([v.last_lat, v.last_lon]);
      const box = document.createElement("div");
      const b = document.createElement("b"); b.textContent = v.unit;
      const l1 = document.createElement("div"); l1.textContent = [v.make, v.model].filter(Boolean).join(" ");
      const l2 = document.createElement("div"); l2.textContent = `${F.km(v.odometer_km)}${v.last_speed != null ? " · " + Math.round(v.last_speed) + " km/h" : ""}`;
      const l3 = document.createElement("div"); l3.textContent = v.last_seen ? new Date(v.last_seen).toLocaleString("fr-CA") : "";
      const a = document.createElement("a"); a.href = "#/vehicles/" + v.id; a.textContent = "Ouvrir la fiche";
      box.append(b, l1, l2, l3, a);
      Lf.circleMarker([v.last_lat, v.last_lon], { radius: 7, color: "#fff", weight: 1.5, fillColor: colors[v.status] || "#176b43", fillOpacity: .95 }).addTo(map).bindPopup(box);
    });
    if (bounds.length) map.fitBounds(bounds, { padding: [40, 40], maxZoom: 13 }); else map.setView([45.5, -73.57], 8);
  };
  F.acts["geotab-sync"] = F.guard(async t => {
    t.disabled = true;
    try {
      const g = await F.api("/geotab/status");
      if (g.mode === "live" && !g.live_confirmed) {
        // Mode réel expérimental : confirmation explicite avant de toucher au compte.
        F.modal.open({ title: "Synchronisation Geotab (mode réel)", submit: "Synchroniser quand même",
          body: `<p>Le mode réel Geotab est <b>expérimental</b> : il n'a jamais été testé contre un vrai compte.</p>
            <p>La synchronisation va interroger votre compte MyGeotab et mettre à jour les positions et les kilométrages. Validez sur un petit groupe de véhicules avant le déploiement général.</p>
            <label><input type="checkbox" name="confirm_live" required> Je comprends, et je confirme la synchronisation.</label>`,
          onSubmit: async () => {
            const r = await F.api("/geotab/sync", "POST", { confirm_live: true });
            F.toast(`${F.int(r.updated)} véhicule(s) mis à jour.`);
            F.refresh();
          } });
        return;
      }
      const r = await F.api("/geotab/sync", "POST", {});
      F.toast(`${F.int(r.updated)} véhicule(s) mis à jour.`);
      F.refresh();
    } finally { t.disabled = false; }
  });
})(window.F);
