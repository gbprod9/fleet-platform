"use strict";
/* Coque de l'application : connexion, navigation selon les permissions, routeur, délégation d'événements. */
(function (F) {
  const { $, esc } = F;
  F.token = 0;
  let current = { name: "", ctx: {} };
  let appName = "Gestion de flotte";

  // ------------------------------------------------------------ navigation
  function navItems(me) {
    const can = F.can, items = [];
    const add = (group, route, label, ok) => { if (ok) items.push({ group, route, label }); };
    add("Aperçu", "dashboard", "Tableau de bord", can("report.view"));
    add("Aperçu", "mine", "Mon véhicule", can("vehicle.view_assigned") && !can("vehicle.view") && me.vehicle_id);
    add("Exploitation", "vehicles", "Véhicules", can("vehicle.view"));
    add("Exploitation", "repairs", "Interventions", can("repair.view"));
    add("Exploitation", "pep", "Inspections PEP", can("pep.view"));
    add("Exploitation", "maintenance", "Entretien préventif", can("maintenance.view"));
    add("Exploitation", "map", "Carte et kilométrage", can("map.view"));
    add("Administration", "users", "Utilisateurs", can("user.manage"));
    add("Administration", "roles", "Rôles et permissions", can("user.manage") || can("role.manage"));
    add("Administration", "security", "Sécurité (2FA)", can("user.manage"));
    add("Administration", "depots", "Dépôts", can("depot.manage"));
    add("Administration", "audit", "Journal d'audit", can("audit.view"));
    return items;
  }
  const home = me => (navItems(me)[0] || { route: "account" }).route;

  function shell(me) {
    let last = "";
    const nav = navItems(me).map(i => {
      const g = i.group !== last ? `<div class="group">${esc(i.group)}</div>` : "";
      last = i.group;
      return `${g}<a href="#/${i.route}" data-route="${i.route}">${esc(i.label)}</a>`;
    }).join("");
    $("#root").innerHTML = `<div class="shell">
      <aside class="sidebar" id="sidebar"><div class="brand"><strong>${esc(appName)}</strong><span>Exploitation de la flotte</span></div>
        <nav class="nav">${nav}</nav>
        <div class="user"><b>${esc(me.full_name)}</b><span class="muted">${esc(me.role_label)}</span><div style="margin-top:8px"><a href="#/account" data-route="account">Mon compte</a><a href="#" data-act="logout">Déconnexion</a></div></div></aside>
      <div class="main"><div class="topbar"><button class="btn secondary sm" data-act="menu" aria-label="Menu">Menu</button><strong>${esc(appName)}</strong></div>
        <main class="content" id="content"></main></div></div>`;
  }

  // ---------------------------------------------------------------- routeur
  const ROUTES = [
    [/^dashboard$/, "dashboard", () => F.can("report.view")],
    [/^vehicles$/, "vehicles", () => F.can("vehicle.view")],
    [/^vehicles\/(\d+)$/, "vehicle", () => F.canAny("vehicle.view", "vehicle.view_assigned")],
    [/^mine$/, "mine", () => F.can("vehicle.view_assigned")],
    [/^repairs$/, "repairs", () => F.can("repair.view")],
    [/^pep$/, "pep", () => F.can("pep.view")],
    [/^maintenance$/, "maintenance", () => F.can("maintenance.view")],
    [/^map$/, "map", () => F.can("map.view")],
    [/^users$/, "users", () => F.can("user.manage")],
    [/^security$/, "security", () => F.can("user.manage")],
    [/^roles$/, "roles", () => F.canAny("user.manage", "role.manage")],
    [/^depots$/, "depots", () => F.can("depot.manage")],
    [/^audit$/, "audit", () => F.can("audit.view")],
    [/^account$/, "account", () => true],
  ];

  async function render() {
    const me = F.state.me;
    if (!me || !$("#content")) return;
    const path = location.hash.replace(/^#\/?/, "");
    if (!path) { location.replace("#/" + home(me)); return; }
    const hit = ROUTES.map(r => [r, path.match(r[0])]).find(([, m]) => m);
    const el = $("#content");
    const token = ++F.token;
    if (!hit || !hit[0][2]()) {
      el.innerHTML = `<div class="card"><div class="body">${F.empty("Page introuvable ou accès non autorisé.")}</div></div>`;
      return;
    }
    const [, name, , ] = [0, hit[0][1]];
    let view = name, ctx = {};
    if (name === "vehicle") ctx = { id: Number(hit[1][1]) };
    if (name === "mine") {
      if (!me.vehicle_id) { el.innerHTML = `<div class="card"><div class="body">${F.empty("Aucun véhicule ne vous est assigné. Contactez votre gestionnaire.")}</div></div>`; return; }
      view = "vehicle"; ctx = { id: me.vehicle_id };
    }
    current = { name, ctx };
    document.querySelectorAll(".nav a").forEach(a => a.classList.toggle("active", a.dataset.route === name || (name === "vehicle" && a.dataset.route === "vehicles")));
    $("#sidebar").classList.remove("open");
    if (!el.dataset.keep) F.loading(el);
    try {
      await F.views[view](el, ctx);
    } catch (e) {
      if (token === F.token && F.state.me) el.innerHTML = `<div class="card"><div class="body"><div class="error">${esc(e.message)}</div></div></div>`;
    }
  }
  // Rafraîchit la vue courante sans effacer le contenu (garde la position de défilement).
  F.refresh = async () => {
    const el = $("#content");
    if (!el) return;
    el.dataset.keep = "1";
    const y = window.scrollY;
    try { await render(); } finally { delete el.dataset.keep; window.scrollTo(0, y); }
  };

  // --------------------------------------------------------------- connexion
  function authScreen(inner) {
    $("#root").innerHTML = `<div class="auth"><div class="panel">${inner}</div></div>`;
  }
  function loginScreen(msg) {
    F.state.me = null;
    authScreen(`<h1>${esc(appName)}</h1><p class="lead">Connexion sécurisée</p>
      <form id="login" novalidate>
        ${msg ? `<div class="notice">${esc(msg)}</div>` : ""}
        <div id="lf1"><label>Identifiant<input name="username" autocomplete="username" required autofocus></label>
        <label>Mot de passe<input name="password" type="password" autocomplete="current-password" required></label></div>
        <div id="lf2" class="hidden"><label>Code de vérification (application d'authentification)<input name="otp" inputmode="numeric" maxlength="6" autocomplete="one-time-code"></label></div>
        <div class="error hidden" id="lerr"></div>
        <button class="btn" type="submit">Se connecter</button></form>`);
    const form = $("#login");
    form.addEventListener("submit", async ev => {
      ev.preventDefault();
      const d = Object.fromEntries(new FormData(form)), err = $("#lerr"), btn = form.querySelector("button");
      err.classList.add("hidden"); btn.disabled = true;
      try {
        await F.api("/auth/login", "POST", d);
        // Vérifie que le cookie de session a bien été enregistré par le
        // navigateur avant d'aller plus loin : sans lui, l'écran de changement
        // de mot de passe s'afficherait puis chaque requête serait rejetée
        // avec 401, ce qui bouclait vers le login sans que le mot de passe
        // soit jamais enregistré. Si la vérification échoue, on reste sur
        // l'écran de login avec un message qui explique la cause probable.
        let me;
        try {
          me = await F.api("/auth/me");
        } catch (e2) {
          if (e2.status === 401) throw new Error(F.SESSION_NOT_ESTABLISHED);
          throw e2;
        }
        F.state.me = me;
        location.hash = "";
        start(me);
      } catch (e) {
        if (e.code === "otp_required") {
          $("#lf2").classList.remove("hidden"); $("#lf2 input").focus();
          err.textContent = e.message;
        } else {
          err.textContent = e.message;
          if (e.code === "invalid_otp") $("#lf2 input").value = "";
        }
        err.classList.remove("hidden");
      } finally { btn.disabled = false; }
    });
  }

  function pendingScreen(me, kind) {
    authScreen(`<h1>${kind === "password" ? "Changement de mot de passe requis" : "Authentification à deux facteurs requise"}</h1>
      <p class="lead">${kind === "password" ? "Votre mot de passe est temporaire. Choisissez-en un nouveau pour continuer." : "Votre rôle exige un second facteur. Configurez-le pour continuer."}</p>
      <div id="pbox"></div><p style="margin-top:14px"><a href="#" data-act="logout">Se déconnecter</a></p>`);
    const done = () => boot();
    if (kind === "password") F.passwordForm($("#pbox"), done); else F.totpSetup($("#pbox"), me, done);
  }

  F.onAuthLost = () => {
    if (!F.state.me) return;
    // Si on était en plein changement de mot de passe forcé ou en inscription
    // 2FA, la cause probable n'est pas une vraie expiration : c'est le cookie
    // de session qui n'a jamais été enregistré (accès HTTP au lieu de HTTPS).
    const pending = F.state.me.must_change_password || F.state.me.must_enroll_2fa;
    loginScreen(pending ? F.SESSION_NOT_ESTABLISHED : "Votre session a expiré. Veuillez vous reconnecter.");
  };
  F.onPending = err => {
    if (!F.state.me) return;
    pendingScreen(F.state.me, err.code === "password_change_required" ? "password" : "2fa");
  };

  function start(me) {
    F.state.me = me;
    if (me.must_change_password) return pendingScreen(me, "password");
    if (me.must_enroll_2fa) return pendingScreen(me, "2fa");
    shell(me);
    render();
  }

  async function boot() {
    try {
      const meta = await fetch("/api/v1/meta").then(r => r.json());
      appName = meta.app_name || appName;
      document.title = appName;
    } catch { /* valeur par défaut */ }
    try { start(await F.api("/auth/me")); }
    // Si l'écran de login a déjà été affiché (par onAuthLost, avec le message
    // adapté), ne pas le réafficher vide par-dessus.
    catch { if (!document.querySelector("#login")) loginScreen(); }
  }

  // ------------------------------------------------------ événements globaux
  document.addEventListener("click", ev => {
    const act = ev.target.closest("[data-act]");
    if (act) {
      const name = act.dataset.act;
      if (name === "modal-close") { if (act.tagName === "A") { /* la navigation suit */ } F.modal.close(); if (act.tagName !== "A") ev.preventDefault(); return; }
      if (name === "logout") { ev.preventDefault(); F.api("/auth/logout", "POST", {}).catch(() => {}).finally(() => { location.hash = ""; loginScreen(); }); return; }
      if (name === "menu") { $("#sidebar").classList.toggle("open"); return; }
      const fn = F.acts[name];
      if (fn) { if (act.tagName === "A") ev.preventDefault(); fn(act, ev); }
      return;
    }
    const row = ev.target.closest("tr[data-href]");
    if (row && !ev.target.closest("a,button,input,select")) location.hash = row.dataset.href;
    if (ev.target.id === "modal") F.modal.close();
  });
  document.addEventListener("keydown", ev => {
    if (ev.key === "Escape" && !$("#modal").classList.contains("hidden")) F.modal.close();
    if ((ev.key === "Enter" || ev.key === " ") && ev.target.matches("tr[data-act]")) { ev.preventDefault(); ev.target.click(); }
  });
  window.addEventListener("hashchange", () => { if (F.state.me && $("#content")) render(); });

  boot();
})(window.F);
