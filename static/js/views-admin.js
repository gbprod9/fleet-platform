"use strict";
/* Administration : utilisateurs, rôles et permissions, dépôts, journal d'audit, compte personnel. */
(function (F) {
  const { $, esc } = F;
  const nn = v => (v === "" || v == null ? null : Number(v));

  // Affichage d'un mot de passe temporaire : montré une seule fois.
  function showSecret(title, intro, pw) {
    F.modal.open({ title, cancel: "Fermer", body: `
      <p>${esc(intro)}</p><div class="secret-box" id="tmp-pw">${esc(pw)}</div>
      <div class="warning">Ce mot de passe n'est affiché qu'une seule fois. Il devra être remplacé à la première connexion.</div>
      <button type="button" class="btn secondary sm" data-act="copy-secret">Copier</button>` });
  }
  F.acts["copy-secret"] = () => F.copy(($("#tmp-pw") || {}).textContent || "");

  // ================================================================ utilisateurs
  const us = { q: "", role: "", active: "", page: 1 };
  let roleCache = null, uToken = 0, userRows = [];

  async function roles() {
    if (!roleCache) roleCache = await F.api("/roles");
    return roleCache;
  }

  F.views.users = async function (el) {
    const t = F.token;
    roleCache = null;
    const r = await roles();
    if (t !== F.token) return;
    const map = Object.fromEntries(r.items.map(x => [x.code, x.label]));
    el.innerHTML = `
      <div class="page-head"><div><h1>Utilisateurs</h1><div class="sub">Comptes, rôles et accès</div></div>
        <div class="actions"><button class="btn secondary" data-act="user-import">Importer des employés (CSV)</button><button class="btn" data-act="user-new">Créer un utilisateur</button></div></div>
      <div class="card"><div class="filters">
        <label style="flex:1;min-width:200px">Recherche<input type="search" data-uf="q" placeholder="Nom, identifiant, courriel" value="${esc(us.q)}"></label>
        <label>Rôle<select data-uf="role">${F.opts(map, us.role, "Tous")}</select></label>
        <label>État<select data-uf="active">${F.opts({ 1: "Actifs", 0: "Désactivés" }, us.active, "Tous")}</select></label>
      </div><div id="ulist"></div></div>`;
    const reload = F.debounce(() => { us.page = 1; loadUsers(); }, 300);
    el.querySelectorAll("[data-uf]").forEach(i => i.addEventListener(i.type === "search" ? "input" : "change", () => { us[i.dataset.uf] = i.value; reload(); }));
    await loadUsers();
  };

  async function loadUsers() {
    const box = $("#ulist");
    if (!box) return;
    const my = ++uToken;
    const r = await F.api("/users" + F.qs({ ...us, per_page: 50 }));
    if (my !== uToken || !$("#ulist")) return;
    userRows = r.items;
    box.innerHTML = r.items.length ? `<div class="table-wrap"><table><thead><tr><th>Nom</th><th>Identifiant</th><th>Rôle</th><th>Dépôt</th><th>Dernière connexion</th><th>2FA</th><th>État</th><th></th></tr></thead><tbody>
      ${r.items.map(u => `<tr><td><b>${esc(u.full_name)}</b><div class="sub">${esc(u.email || "")}</div></td><td>${esc(u.username)}</td>
        <td>${esc(u.role_label || u.role)}${u.vehicle_unit ? `<div class="sub">Véhicule ${esc(u.vehicle_unit)}</div>` : ""}</td>
        <td>${esc(u.depot_name || "—")}</td><td>${u.last_login_at ? F.datetime(u.last_login_at) : "Jamais"}</td>
        <td>${u.totp_enabled ? F.badge("Activée", "ok") : F.badge("Non", "")}</td>
        <td>${u.locked ? F.badge("Verrouillé", "bad") : u.active ? F.badge("Actif", "ok") : F.badge("Désactivé", "")}${u.must_change_password ? `<div class="sub">Mot de passe temporaire</div>` : ""}</td>
        <td class="right nowrap"><button class="btn secondary sm" data-act="user-edit" data-id="${u.id}">Modifier</button></td></tr>`).join("")}
      </tbody></table></div>${F.pager(r, "user-page")}` : F.empty("Aucun utilisateur.");
  }
  F.acts["user-page"] = t => { us.page = Number(t.dataset.page); loadUsers(); };

  async function userForm(u = {}) {
    const [r, d] = await Promise.all([roles(), F.api("/depots")]);
    const map = Object.fromEntries(r.items.map(x => [x.code, x.label]));
    const edit = !!u.id;
    const body = `<div class="fields">
      <label>Nom complet<input name="full_name" required maxlength="100" value="${esc(u.full_name)}"></label>
      <label>Identifiant de connexion<input name="username" required minlength="3" maxlength="60" value="${esc(u.username)}" ${edit ? "disabled" : ""} autocomplete="off"></label>
      <label>Courriel<input name="email" type="email" maxlength="150" value="${esc(u.email)}"></label>
      <label>Rôle<select name="role">${F.opts(map, u.role || "mechanic")}</select></label>
      <label>Dépôt (restreint la vue aux véhicules de ce dépôt)<select name="depot_id"><option value="">Tous les dépôts</option>${d.items.filter(x => x.active || x.id === u.depot_id).map(x => `<option value="${x.id}" ${x.id === u.depot_id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
      ${F.vehiclePicker("vehicle_id", u.vehicle_id ? { id: u.vehicle_id, unit: u.vehicle_unit } : null).replace("Véhicule (numéro d'unité)", "Véhicule assigné (chauffeurs)").replace(" required", "")}
      ${edit ? `<label class="check full"><input type="checkbox" name="active" ${u.active ? "checked" : ""}> Compte actif</label>`
        : `<div class="full small muted">Un mot de passe temporaire sera généré. L'utilisateur devra le remplacer à sa première connexion.</div>`}
    </div>`;
    return { body };
  }
  const userPayload = d => ({ ...d, depot_id: nn(d.depot_id), vehicle_id: nn(d.vehicle_id) });

  F.acts["user-new"] = F.guard(async () => {
    const { body } = await userForm();
    const form = F.modal.open({ title: "Nouvel utilisateur", wide: true, body, submit: "Créer le compte", onSubmit: async d => {
      const r = await F.api("/users", "POST", userPayload(d));
      F.modal.close();
      if (r.temporary_password) showSecret("Compte créé", `Mot de passe temporaire pour ${d.username} :`, r.temporary_password);
      loadUsers();
      return false;
    } });
    F.bindPicker(form);
  });

  F.acts["user-edit"] = F.guard(async t => {
    const u = userRows.find(x => x.id === Number(t.dataset.id));
    const { body } = await userForm(u);
    const extra = `<hr style="margin:18px 0;border:0;border-top:1px solid var(--line)">
      <div class="actions">
        <button type="button" class="btn secondary sm" data-act="user-reset" data-id="${u.id}">Réinitialiser le mot de passe</button>
        ${u.locked ? `<button type="button" class="btn secondary sm" data-act="user-unlock" data-id="${u.id}">Déverrouiller</button>` : ""}
        ${u.totp_enabled ? `<button type="button" class="btn secondary sm" data-act="user-reset2fa" data-id="${u.id}">Réinitialiser la 2FA</button>` : ""}</div>`;
    const form = F.modal.open({ title: "Modifier " + u.full_name, wide: true, body: body + extra, onSubmit: async d => {
      const p = userPayload(d); delete p.username;
      if (!("active" in p)) p.active = false;
      await F.api("/users/" + u.id, "PUT", p);
      F.toast("Utilisateur mis à jour.");
      loadUsers();
    } });
    F.bindPicker(form);
  });

  F.acts["user-import"] = () => F.importDialog({
    title: "Importer des employés", noun: "compte(s)", path: "/users/import", template: "users",
    intro: "Chargez la liste de vos employés. Colonnes : nom complet et rôle (obligatoires), identifiant (généré si vide, ex. marc.tremblay), courriel, dépôt, véhicule assigné (chauffeurs). Rôles reconnus : mécanicien, gérant, chauffeur, administrateur et vos rôles personnalisés. Un mot de passe temporaire est généré pour chaque compte.",
    after: r => { loadUsers(); showAccounts(r.accounts); },
  });
  function showAccounts(accounts) {
    const csv = "identifiant;nom;role;mot_de_passe_temporaire\r\n" + accounts.map(a => [a.username, a.full_name, a.role, a.temporary_password].map(x => `"${String(x).replace(/"/g, '""')}"`).join(";")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv" }));
    F.modal.open({ title: "Comptes créés", wide: true, cancel: "Fermer", body: `
      <div class="warning">Les mots de passe temporaires ne sont affichés qu'une seule fois. Téléchargez ce fichier et transmettez chaque mot de passe de façon sécuritaire. Chaque employé devra le remplacer à sa première connexion. Supprimez ensuite le fichier.</div>
      <p><a class="btn" href="${url}" download="comptes-employes.csv">Télécharger la liste (CSV)</a></p>
      <div class="table-wrap" style="max-height:320px;overflow:auto"><table><thead><tr><th>Identifiant</th><th>Nom</th><th>Mot de passe temporaire</th></tr></thead><tbody>
      ${accounts.map(a => `<tr><td>${esc(a.username)}</td><td>${esc(a.full_name)}</td><td><code>${esc(a.temporary_password)}</code></td></tr>`).join("")}</tbody></table></div>` });
  }

  F.acts["user-reset"] = t => {
    const id = t.dataset.id, u = userRows.find(x => x.id === Number(id));
    F.modal.open({ title: "Réinitialiser le mot de passe", danger: true, submit: "Réinitialiser", body:
      `<p>Un nouveau mot de passe temporaire sera généré pour <b>${esc(u.full_name)}</b>. Ses sessions ouvertes seront fermées.</p>`, onSubmit: async () => {
      const r = await F.api(`/users/${id}/reset-password`, "POST", {});
      F.modal.close();
      showSecret("Mot de passe réinitialisé", `Nouveau mot de passe temporaire pour ${u.username} :`, r.temporary_password);
      loadUsers();
      return false;
    } });
  };
  F.acts["user-unlock"] = F.guard(async t => { await F.api(`/users/${t.dataset.id}/unlock`, "POST", {}); F.toast("Compte déverrouillé."); F.modal.close(); loadUsers(); });
  F.acts["user-reset2fa"] = t => {
    const id = t.dataset.id;
    F.modal.open({ title: "Réinitialiser la 2FA", danger: true, submit: "Réinitialiser", body: `<p>L'authentification à deux facteurs sera désactivée pour ce compte et ses sessions fermées.</p>`, onSubmit: async () => {
      await F.api(`/users/${id}/reset-2fa`, "POST", {}); F.toast("2FA réinitialisée."); loadUsers();
    } });
  };

  // ============================================================== rôles et permissions
  let rolesSel = null;
  F.views.roles = async function (el) {
    const t = F.token;
    roleCache = null;
    const r = await roles();
    if (t !== F.token) return;
    if (!rolesSel || !r.items.some(x => x.code === rolesSel)) rolesSel = r.items[0].code;
    const role = r.items.find(x => x.code === rolesSel);
    const canEdit = F.can("role.manage");
    const locked = role.code === "admin";
    const groups = {};
    r.catalog.forEach(c => (groups[c.group] = groups[c.group] || []).push(c));
    el.innerHTML = `
      <div class="page-head"><div><h1>Rôles et permissions</h1><div class="sub">Définissez précisément ce que chaque rôle peut voir et faire</div></div>
        <div class="actions">${canEdit ? `<button class="btn" data-act="role-new">Créer un rôle</button>` : ""}</div></div>
      <div class="split"><div class="card list-pick">${r.items.map(x => `<button data-act="role-pick" data-code="${esc(x.code)}" class="${x.code === rolesSel ? "active" : ""}"><span>${esc(x.label)}</span><span class="muted">${x.user_count}</span></button>`).join("")}</div>
      <div class="card"><header><h2>${esc(role.label)}</h2>
        ${canEdit && !role.is_system ? `<button class="btn danger sm" data-act="role-delete" data-code="${esc(role.code)}">Supprimer</button>` : ""}</header>
        <form id="permform"><div class="body">
          ${locked ? `<div class="notice">Le rôle administrateur possède toujours toutes les permissions.</div>` : ""}
          ${Object.entries(groups).map(([g, items]) => `<div class="perm-group"><h4>${esc(g)}</h4>${items.map(c => `<label class="check"><input type="checkbox" name="perm" value="${esc(c.code)}" ${role.permissions.includes(c.code) ? "checked" : ""} ${locked || !canEdit ? "disabled" : ""}> ${esc(c.label)}</label>`).join("")}</div>`).join("")}
          ${canEdit && !locked ? `<button class="btn" type="submit">Enregistrer les permissions</button>` : ""}
        </div></form></div></div>`;
    const form = $("#permform");
    form.addEventListener("submit", F.guard(async ev => {
      ev.preventDefault();
      const wanted = [...form.querySelectorAll("input[name=perm]:checked")].map(i => i.value);
      await F.api("/roles/" + role.code, "PUT", { label: role.label, permissions: wanted });
      F.toast("Permissions enregistrées. Elles s'appliquent à la prochaine action de chaque utilisateur.");
      F.refresh();
    }));
  };
  F.acts["role-pick"] = t => { rolesSel = t.dataset.code; F.refresh(); };
  F.acts["role-new"] = F.guard(async () => {
    const r = await roles();
    const base = Object.fromEntries(r.items.map(x => [x.code, x.label]));
    F.modal.open({ title: "Nouveau rôle", submit: "Créer", body: `<div class="fields">
      <label>Nom affiché<input name="label" required maxlength="80" placeholder="ex. Adjoint aux opérations"></label>
      <label>Code (minuscules, chiffres, _)<input name="code" required pattern="[a-z][a-z0-9_]{2,29}" maxlength="30" placeholder="ex. adjoint_operations"></label>
      <label class="full">Copier les permissions du rôle<select name="from">${F.opts(base, "mechanic")}</select></label></div>`, onSubmit: async d => {
      const src = r.items.find(x => x.code === d.from);
      const perms = F.state.me.role === "admin" ? src.permissions : src.permissions.filter(p => F.can(p));
      await F.api("/roles", "POST", { code: d.code, label: d.label, permissions: perms });
      rolesSel = d.code; F.toast("Rôle créé. Ajustez ses permissions."); F.refresh();
    } });
  });
  F.acts["role-delete"] = t => {
    const code = t.dataset.code;
    F.modal.open({ title: "Supprimer ce rôle ?", danger: true, submit: "Supprimer", body: `<p>Un rôle encore attribué à des utilisateurs ne peut pas être supprimé.</p>`, onSubmit: async () => {
      await F.api("/roles/" + code, "DELETE"); rolesSel = null; F.toast("Rôle supprimé."); F.refresh();
    } });
  };

  // ==================================================================== dépôts
  let depotRows = [];
  F.views.depots = async function (el) {
    const t = F.token;
    const r = await F.api("/depots");
    if (t !== F.token) return;
    depotRows = r.items;
    el.innerHTML = `<div class="page-head"><div><h1>Dépôts</h1><div class="sub">Sites d'exploitation. Un utilisateur rattaché à un dépôt ne voit que ses véhicules.</div></div>
      <div class="actions"><button class="btn" data-act="depot-new">Ajouter un dépôt</button></div></div>
      <div class="card"><div class="table-wrap"><table><thead><tr><th>Nom</th><th class="num">Véhicules</th><th>État</th><th></th></tr></thead><tbody>
      ${r.items.map(d => `<tr><td><b>${esc(d.name)}</b></td><td class="num">${F.int(d.vehicle_count)}</td><td>${d.active ? F.badge("Actif", "ok") : F.badge("Inactif", "")}</td>
        <td class="right"><button class="btn secondary sm" data-act="depot-edit" data-id="${d.id}">Modifier</button></td></tr>`).join("")}
      </tbody></table></div></div>`;
  };
  F.acts["depot-new"] = () => F.modal.open({ title: "Nouveau dépôt", submit: "Créer", body: `<label>Nom<input name="name" required maxlength="100"></label>`, onSubmit: async d => {
    await F.api("/depots", "POST", { name: d.name }); F.toast("Dépôt créé."); F.refresh();
  } });
  F.acts["depot-edit"] = t => {
    const d = depotRows.find(x => x.id === Number(t.dataset.id));
    F.modal.open({ title: "Modifier le dépôt", body: `<label>Nom<input name="name" required maxlength="100" value="${esc(d.name)}"></label>
      <label class="check"><input type="checkbox" name="active" ${d.active ? "checked" : ""}> Dépôt actif</label>`, onSubmit: async x => {
      await F.api("/depots/" + d.id, "PUT", { name: x.name, active: x.active }); F.toast("Dépôt mis à jour."); F.refresh();
    } });
  };

  // ============================================================= journal d'audit
  const as = { action: "", entity: "", from: "", to: "", page: 1 };
  let aToken = 0;
  F.views.audit = async function (el) {
    el.innerHTML = `<div class="page-head"><div><h1>Journal d'audit</h1><div class="sub">Historique inaltérable des actions : connexions, modifications, validations, exports</div></div></div>
      <div class="card"><div class="filters">
        <label>Action (préfixe)<input data-af="action" placeholder="ex. repair. ou auth." value="${esc(as.action)}"></label>
        <label>Objet<select data-af="entity">${F.opts({ user: "Utilisateur", repair: "Intervention", vehicle: "Véhicule", role: "Rôle", depot: "Dépôt", attachment: "Fichier", maintenance_plan: "Plan d'entretien", repairs: "Export" }, as.entity, "Tous")}</select></label>
        <label>Du<input type="date" data-af="from" value="${esc(as.from)}"></label><label>Au<input type="date" data-af="to" value="${esc(as.to)}"></label>
      </div><div id="alist"></div></div>`;
    const reload = F.debounce(() => { as.page = 1; loadAudit(); }, 300);
    el.querySelectorAll("[data-af]").forEach(i => i.addEventListener(i.type === "text" ? "input" : "change", () => { as[i.dataset.af] = i.value; reload(); }));
    await loadAudit();
  };
  async function loadAudit() {
    const box = $("#alist");
    if (!box) return;
    const my = ++aToken;
    const r = await F.api("/audit" + F.qs({ ...as, per_page: 50 }));
    if (my !== aToken || !$("#alist")) return;
    box.innerHTML = r.items.length ? `<div class="table-wrap"><table><thead><tr><th>Date</th><th>Utilisateur</th><th>Action</th><th>Objet</th><th>Détail</th><th>Adresse IP</th></tr></thead><tbody>
      ${r.items.map(a => `<tr><td class="nowrap">${F.datetime(a.ts)}</td><td>${esc(a.username || "—")}</td><td><code>${esc(a.action)}</code></td>
        <td>${esc(a.entity || "")}${a.entity_id != null && a.entity_id !== "" ? " #" + esc(a.entity_id) : ""}</td>
        <td>${a.detail ? `<details><summary>Voir</summary><pre class="detail">${esc(typeof a.detail === "string" ? a.detail : JSON.stringify(a.detail, null, 2))}</pre></details>` : ""}</td>
        <td>${esc(a.ip || "")}</td></tr>`).join("")}</tbody></table></div>${F.pager(r, "audit-page")}` : F.empty("Aucune entrée.");
  }
  F.acts["audit-page"] = t => { as.page = Number(t.dataset.page); loadAudit(); };

  // ============================================== mot de passe et 2FA (compte et écrans obligatoires)
  F.passwordForm = function (box, onDone) {
    box.innerHTML = `<form id="pwform" novalidate><div class="fields">
      <label class="full">Mot de passe actuel<input type="password" name="current_password" required autocomplete="current-password"></label>
      <label class="full">Nouveau mot de passe<input type="password" name="new_password" required minlength="12" autocomplete="new-password"></label>
      <label class="full">Confirmer le nouveau mot de passe<input type="password" name="confirm" required autocomplete="new-password"></label></div>
      <p class="small muted">Au moins 12 caractères, avec au moins trois types parmi : minuscules, majuscules, chiffres, symboles. Ne contient pas votre identifiant.</p>
      <div class="error hidden" id="pwerr"></div><button class="btn" type="submit">Changer le mot de passe</button></form>`;
    const form = $("#pwform", box);
    form.addEventListener("submit", async ev => {
      ev.preventDefault();
      const err = $("#pwerr", box), d = Object.fromEntries(new FormData(form));
      err.classList.add("hidden");
      try {
        if (d.new_password !== d.confirm) throw new Error("Les deux mots de passe ne correspondent pas.");
        await F.api("/auth/change-password", "POST", { current_password: d.current_password, new_password: d.new_password });
        F.toast("Mot de passe modifié.");
        onDone();
      } catch (e) {
        // 401 ici = la session n'a jamais été établie (cookie non enregistré,
        // accès HTTP au lieu de HTTPS) : on reste sur le formulaire avec un
        // message qui explique la cause, au lieu de retomber au login.
        err.textContent = e.status === 401 ? F.SESSION_NOT_ESTABLISHED : e.message;
        err.classList.remove("hidden");
      }
    });
  };

  F.totpSetup = function (box, me, onDone) {
    if (me.totp_enabled) {
      box.innerHTML = `<p>${F.badge("Activée", "ok")} L'authentification à deux facteurs protège votre compte.</p>
        <form id="tdis" novalidate><div class="fields"><label>Mot de passe<input type="password" name="password" required autocomplete="current-password"></label>
        <label>Code actuel de l'application<input name="code" required inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code"></label></div>
        <div class="error hidden" id="terr"></div><button class="btn danger" type="submit">Désactiver la 2FA</button></form>`;
      $("#tdis", box).addEventListener("submit", async ev => {
        ev.preventDefault();
        const err = $("#terr", box);
        try { await F.api("/auth/totp/disable", "POST", Object.fromEntries(new FormData(ev.target))); F.toast("2FA désactivée."); onDone(); }
        catch (e) { err.textContent = e.status === 401 ? F.SESSION_NOT_ESTABLISHED : e.message; err.classList.remove("hidden"); }
      });
      return;
    }
    box.innerHTML = `<p>Ajoutez un second facteur avec une application d'authentification (Microsoft Authenticator, Google Authenticator, Authy, 1Password ou équivalent).</p>
      <button class="btn" type="button" id="tstart">Commencer la configuration</button><div id="tstep"></div>`;
    $("#tstart", box).addEventListener("click", async ev => {
      ev.target.disabled = true;
      try {
      const r = await F.api("/auth/totp/setup", "POST", {});
      $("#tstep", box).innerHTML = `${r.qr ? `<p style="margin-top:14px">Scannez ce code avec l'application d'authentification :</p>
        <img src="${r.qr}" alt="Code QR pour l'authentification à deux facteurs" style="background:#fff;padding:8px;border:1px solid #ccc;max-width:220px">` : ""}
        <p style="margin-top:14px">Sinon, dans l'application, choisissez « Ajouter un compte » puis « Saisir une clé de configuration », et entrez cette clé (type : basé sur le temps) :</p>
        <div class="secret-box">${esc(r.secret.replace(/(.{4})/g, "$1 ").trim())}</div>
        <details><summary>Adresse de configuration (otpauth)</summary><pre class="detail">${esc(r.uri)}</pre></details>
        <form id="ten" novalidate style="margin-top:14px"><div class="fields"><label>Code à 6 chiffres affiché par l'application<input name="code" required inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code"></label></div>
        <div class="error hidden" id="terr"></div><button class="btn" type="submit">Activer la 2FA</button></form>`;
      $("#ten", box).addEventListener("submit", async e2 => {
        e2.preventDefault();
        const err = $("#terr", box);
        try { await F.api("/auth/totp/enable", "POST", Object.fromEntries(new FormData(e2.target))); F.toast("2FA activée."); onDone(); }
        catch (e) { err.textContent = e.status === 401 ? F.SESSION_NOT_ESTABLISHED : e.message; err.classList.remove("hidden"); }
      });
      } catch (e) {
        // 401 ici = la session n'a jamais été établie (cookie non enregistré).
        F.toast(e.status === 401 ? F.SESSION_NOT_ESTABLISHED : e.message, true);
        ev.target.disabled = false;
      }
    });
  };

  // ============================================== sécurité : 2FA obligatoire par rôle
  F.views.security = async function (el) {
    const t = F.token;
    const s = await F.api("/settings/security");
    if (t !== F.token) return;
    const forced = new Set(s.require_2fa_roles);
    el.innerHTML = `
      <div class="page-head"><div><h1>Sécurité</h1><div class="sub">Authentification à deux facteurs (2FA)</div></div></div>
      <div class="card"><div class="body">
        <p>Par défaut, la 2FA n'est <b>jamais obligatoire</b> : chaque utilisateur peut l'activer
        volontairement dans « Mon compte ». Cochez ici les rôles qui <b>doivent</b> configurer la 2FA :
        ils seront invités à le faire à leur prochaine connexion, avant d'accéder à l'application.</p>
        ${s.env_override ? `<div class="warning">La variable d'environnement <code>REQUIRE_2FA_ROLES</code> est définie
          (${esc(s.env_roles.join(", "))}) : elle l'emporte sur ces cases. Retirez-la de <code>/etc/fleet/fleet.env</code>
          (puis redémarrez le service) pour que ces réglages s'appliquent.</div>` : ""}
        <form id="secform"><div class="body">
          ${s.roles.map(r => `<label class="check"><input type="checkbox" name="role" value="${esc(r.code)}" ${forced.has(r.code) ? "checked" : ""}> Exiger la 2FA pour les ${esc(r.label.toLowerCase())}s</label>`).join("")}
          <button class="btn" type="submit">Enregistrer</button>
        </div></form>
        <p class="small muted">Un administrateur peut aussi désactiver la 2FA d'un compte précis depuis
        « Utilisateurs » → « Modifier » → « Réinitialiser la 2FA ».</p>
      </div></div>`;
    $("#secform").addEventListener("submit", F.guard(async ev => {
      ev.preventDefault();
      const wanted = [...ev.target.querySelectorAll("input[name=role]:checked")].map(i => i.value);
      await F.api("/settings/security", "PUT", { require_2fa_roles: wanted });
      F.toast("Réglages de sécurité enregistrés.");
      F.refresh();
    }));
  };

  F.views.account = async function (el) {
    const me = await F.api("/auth/me");
    F.state.me = me;
    el.innerHTML = `<div class="page-head"><div><h1>Mon compte</h1><div class="sub">${esc(me.full_name)} · ${esc(me.role_label)}</div></div></div>
      <div class="card"><header><h2>Mot de passe</h2></header><div class="body" id="pwbox"></div></div>
      <div class="card"><header><h2>Authentification à deux facteurs</h2></header><div class="body" id="tbox"></div></div>`;
    F.passwordForm($("#pwbox"), () => F.refresh());
    F.totpSetup($("#tbox"), me, () => F.refresh());
  };
})(window.F);
