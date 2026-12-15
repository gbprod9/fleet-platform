"use strict";
/* Utilitaires partagés : formatage, appels API, fenêtres modales, pagination. */
window.F = window.F || { views: {}, acts: {}, state: { me: null } };
(function (F) {
  const $ = (sel, el = document) => el.querySelector(sel);
  F.$ = $;
  F.esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const esc = F.esc;

  F.L = {
    repairStatus: { reported: "Signalée", planned: "Planifiée", in_progress: "En cours", done: "Terminée", validated: "Validée" },
    repairTone: { reported: "bad", planned: "info", in_progress: "warn", done: "ok", validated: "" },
    kind: { repair: "Réparation", maintenance: "Entretien", inspection: "Inspection" },
    vStatus: { active: "Actif", in_repair: "En réparation", retired: "Retiré" },
    vTone: { active: "ok", in_repair: "warn", retired: "" },
    vKind: { truck: "Camion", trailer: "Remorque", heavy_equipment: "Machinerie lourde", car: "Véhicule léger", other: "Autre" },
    pepCategory: { lourd: "Véhicule lourd", pickup: "Pick-up", auto: "Auto", remorque: "Remorque", autre: "Autre (génératrice, compresseur)" },
    pepStatus: { conforme: "Conforme", non_conforme: "Non conforme", sans_objet: "Sans objet" },
    pepResult: { conforme: "Conforme", a_corriger: "À corriger" },
    pepTone: { conforme: "ok", non_conforme: "bad", sans_objet: "" },
    pepResultTone: { conforme: "ok", a_corriger: "bad" },
    mState: { overdue: "En retard", soon: "À venir", ok: "À jour" },
    mTone: { overdue: "bad", soon: "warn", ok: "ok" },
    mode: { disabled: "Geotab non configuré", simulation: "Geotab : mode simulation", live: "Geotab : connecté" },
  };
  F.label = (group, key) => (F.L[group] && F.L[group][key]) || key || "—";
  F.badge = (text, tone = "") => `<span class="badge ${tone}">${esc(text)}</span>`;
  F.repairBadge = s => F.badge(F.label("repairStatus", s), F.L.repairTone[s]);

  const cur = () => (F.state.me && F.state.me.currency) || "CAD";
  F.money = n => new Intl.NumberFormat("fr-CA", { style: "currency", currency: cur() }).format(n || 0);
  F.int = n => new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 0 }).format(n || 0);
  F.km = n => (n == null ? "—" : F.int(n) + " km");
  F.date = s => {
    if (!s) return "—";
    const d = new Date(String(s).slice(0, 10) + "T12:00:00");
    return isNaN(d) ? esc(s) : d.toLocaleDateString("fr-CA", { year: "numeric", month: "short", day: "numeric" });
  };
  F.datetime = s => {
    if (!s) return "—";
    const d = new Date(s);
    return isNaN(d) ? esc(s) : d.toLocaleString("fr-CA", { dateStyle: "medium", timeStyle: "short" });
  };
  F.can = p => !!F.state.me && F.state.me.permissions.includes(p);
  F.canAny = (...ps) => ps.some(F.can);
  F.debounce = (fn, ms = 300) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  F.opts = (map, selected, blank) => (blank ? `<option value="">${esc(blank)}</option>` : "") +
    Object.entries(map).map(([k, v]) => `<option value="${esc(k)}" ${k === selected ? "selected" : ""}>${esc(v)}</option>`).join("");

  // ------------------------------------------------------------------ API
  // Message affiché quand le navigateur n'a pas enregistré le cookie de session
  // (cause typique : accès en HTTP direct sur l'adresse IP au lieu de HTTPS via
  // le domaine / tunnel Cloudflare ; le cookie est marqué Secure et refusé en
  // HTTP). Le login semble réussir, mais chaque requête authentifiée échoue
  // ensuite avec 401, ce qui bouclait vers le login sans explication.
  F.SESSION_NOT_ESTABLISHED = "La session n'a pas pu être établie : le cookie de session n'a pas été enregistré par le navigateur. Vérifiez que vous accédez à l'application en HTTPS (via votre domaine / tunnel Cloudflare), pas en HTTP direct sur l'adresse IP, et que les cookies sont autorisés pour ce site.";
  F.api = async function (path, method = "GET", data) {
    const opts = { method, headers: { "X-Requested-With": "fleet" }, credentials: "same-origin" };
    if (data instanceof FormData) opts.body = data;
    else if (data !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(data); }
    let res;
    try { res = await fetch("/api/v1" + path, opts); } catch { throw new Error("Connexion au serveur impossible."); }
    let json = null;
    try { json = await res.json(); } catch { /* pas de corps JSON */ }
    if (!res.ok) {
      const err = new Error((json && json.error) || "Erreur " + res.status);
      err.status = res.status; err.code = json && json.code; err.data = json;
      // Chemins d'inscription forcée (changement de mot de passe, 2FA) : ne pas
      // renvoyer vers l'écran de login sans explication — l'écran en cours
      // affiche le message d'erreur lui-même et le formulaire reste visible.
      const pendingPath = path === "/auth/change-password" || path === "/auth/totp/setup" ||
        path === "/auth/totp/enable" || path === "/auth/totp/disable";
      if (res.status === 401 && path !== "/auth/login" && !pendingPath && F.onAuthLost) F.onAuthLost(err);
      if (res.status === 403 && (err.code === "password_change_required" || err.code === "2fa_enrollment_required") && F.onPending) F.onPending(err);
      throw err;
    }
    return json;
  };
  F.qs = obj => {
    const p = new URLSearchParams();
    Object.entries(obj).forEach(([k, v]) => { if (v !== "" && v != null) p.set(k, v); });
    const s = p.toString();
    return s ? "?" + s : "";
  };

  // --------------------------------------------------------------- messages
  F.toast = (msg, isErr = false) => {
    const el = document.createElement("div");
    if (isErr) el.className = "err";
    el.textContent = msg;
    $("#toast").appendChild(el);
    setTimeout(() => el.remove(), isErr ? 7000 : 3500);
  };
  F.guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { F.toast(e.message, true); } };

  // ---------------------------------------------------------- fenêtres modales
  let lastFocus = null;
  F.modal = {
    open({ title, body, submit = "Enregistrer", onSubmit, wide = false, cancel = "Annuler", danger = false }) {
      lastFocus = document.activeElement;
      const m = $("#modal");
      m.innerHTML = `<div class="modal ${wide ? "wide" : ""}"><header><h2>${esc(title)}</h2>
        <button type="button" class="link-btn" data-act="modal-close" aria-label="Fermer">Fermer</button></header>
        <form id="mform" novalidate><div class="body">${body}<div class="error hidden" id="merr"></div></div>
        <footer><button type="button" class="btn secondary" data-act="modal-close">${esc(cancel)}</button>
        ${onSubmit ? `<button class="btn ${danger ? "danger" : ""}" type="submit">${esc(submit)}</button>` : ""}</footer></form></div>`;
      m.classList.remove("hidden");
      const form = $("#mform");
      const first = form.querySelector("input:not([type=hidden]):not([disabled]),select,textarea");
      (first || form.querySelector("button")).focus();
      form.addEventListener("submit", async ev => {
        ev.preventDefault();
        if (!onSubmit) return;
        if (!form.reportValidity()) return;
        const btn = form.querySelector("button[type=submit]");
        btn.disabled = true;
        const data = {};
        new FormData(form).forEach((v, k) => { data[k] = v; });
        form.querySelectorAll("input[type=checkbox][name]").forEach(c => { data[c.name] = c.checked; });
        try {
          const keep = await onSubmit(data, form);
          if (keep !== false) F.modal.close(); else btn.disabled = false;
        } catch (e) {
          const err = $("#merr");
          err.textContent = e.message;
          err.classList.remove("hidden");
          btn.disabled = false;
        }
      });
      return form;
    },
    close() {
      const m = $("#modal");
      m.classList.add("hidden");
      m.innerHTML = "";
      if (lastFocus && lastFocus.focus) lastFocus.focus();
    },
    error(msg) { const e = $("#merr"); if (e) { e.textContent = msg; e.classList.remove("hidden"); } },
  };

  // ------------------------------------------------------------- pagination
  F.pager = (info, act) => {
    if (!info || info.total === 0) return "";
    const from = (info.page - 1) * info.per_page + 1, to = Math.min(info.total, info.page * info.per_page);
    return `<div class="pager"><span>${F.int(from)} à ${F.int(to)} sur ${F.int(info.total)}</span>
      <span class="actions"><button class="btn secondary sm" data-act="${act}" data-page="${info.page - 1}" ${info.page <= 1 ? "disabled" : ""}>Précédent</button>
      <span>Page ${info.page} sur ${info.pages}</span>
      <button class="btn secondary sm" data-act="${act}" data-page="${info.page + 1}" ${info.page >= info.pages ? "disabled" : ""}>Suivant</button></span></div>`;
  };
  F.empty = msg => `<div class="empty">${esc(msg)}</div>`;
  F.loading = el => { el.innerHTML = `<div class="empty">Chargement...</div>`; };

  // Sélecteur de véhicule avec recherche (adapté à une flotte de plusieurs centaines d'unités).
  F.vehiclePicker = (name = "vehicle_id", current) => `
    <label class="full">Véhicule (numéro d'unité)
      <input type="text" data-picker="${name}" list="vp-${name}" autocomplete="off" required placeholder="Tapez pour rechercher"
        value="${esc(current ? current.unit : "")}">
      <datalist id="vp-${name}"></datalist>
      <input type="hidden" name="${name}" value="${esc(current ? current.id : "")}">
    </label>`;
  F.bindPicker = (form, name = "vehicle_id") => {
    const input = form.querySelector(`[data-picker="${name}"]`);
    const hidden = form.querySelector(`input[name="${name}"]`);
    const list = form.querySelector(`#vp-${name}`);
    if (!input) return;
    let known = [];
    const fetchList = F.debounce(async () => {
      try {
        const r = await F.api("/vehicles" + F.qs({ q: input.value.trim(), per_page: 15 }));
        known = r.items;
        list.innerHTML = known.map(v => `<option value="${esc(v.unit)}">${esc([v.make, v.model].filter(Boolean).join(" "))}</option>`).join("");
        sync();
      } catch { /* recherche indisponible */ }
    }, 250);
    const sync = () => {
      const m = known.find(v => v.unit.toLowerCase() === input.value.trim().toLowerCase());
      hidden.value = m ? m.id : "";
      input.setCustomValidity(m || !input.value ? "" : "Choisissez un numéro d'unité existant.");
      form.dispatchEvent(new CustomEvent("vehicle-picked", { detail: m || null }));
    };
    input.addEventListener("input", () => { sync(); fetchList(); });
    fetchList();
  };

  F.copy = async text => {
    try { await navigator.clipboard.writeText(text); F.toast("Copié dans le presse-papiers."); }
    catch { F.toast("Copie impossible : sélectionnez le texte manuellement.", true); }
  };
})(window.F);
