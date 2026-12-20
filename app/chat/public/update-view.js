// 11/18 係 W9: the "Updates" sheet, opened from the start settings (setup.js). For a relay the launcher (sync.py) started.
// - "Check for updates" asks GET /m/update (sync.py update check --json): the version now, the new version, the parts that would be replaced and
//   how much would be downloaded, the release notes (when the list has them). Nothing is downloaded and nothing is replaced by a check.
//   Nothing is checked until the button is pressed (the sheet opens with only the version now).
// - "Close and update" (PC only) asks for a yes, then POST /m/update/apply: the updater starts apart from the app, closes everything the same
//   way as "stop everything", replaces the changed parts (models and settings stay) and starts the app again. A window shows the progress
//   (Windows: a console window; Linux: a terminal, or a log file when there is none). This page loses its connection a few seconds later.
// - A phone sees the check, but not the button: applying closes the app on the PC (the same rule as the phone connection setting).
// - A failure is told in words (no network, GitHub not reachable, the list is of another OS, an old update tool) with the by-hand way.
// The relay sends keys and numbers; the words are made here (tr). Loaded after ctx-settings.js. Uses h, tr, toast, openSheet, confirmSheet, I18n from the page.
"use strict";

const UpdateView = (() => {
  const MIB = 1024 ** 2;
  const size = (b) => (b >= 1024 ** 3 ? `${I18n.num(Math.round((b / 1024 ** 3) * 10) / 10)} GiB` : `${I18n.num(Math.max(1, Math.round(b / MIB)))} MiB`);
  // the parts, in words (python, node, dsh are names as they are)
  const partName = (id, name) => {
    const base = String(id).startsWith("engine") ? "engine" : id;
    const known = { shell: tr("App window"), launcher: tr("Launcher"), chat: tr("Chat screen"), engine: tr("Engine"), pack: tr("Install tools"), licenses: tr("Licenses"),
      python: "Python", node: "Node", dsh: "dsh" };
    return known[base] || name || id;
  };
  const notesText = (n) => {
    if (!n) return "";
    const s = typeof n === "string" ? n : n[I18n.lang] || n.en || Object.values(n)[0] || "";
    return String(s).trim().slice(0, 1500);
  };

  // 12/09 engine 3 (fix 1): an update is offered only from a list that is not older than this install.  The update tool says so itself
  // (available false when older); this also holds when an older update tool (before the fix) still answers available true for an
  // older list (0.2.0 offered 0.1.4's dsh as "the same version, some parts can be updated"; pressing it went back to the 11/21 build).
  const offered = (r) => !!(r && r.ok && r.available && !r.older);

  async function call(url, opts) {
    let r;
    try { r = await fetch(url, { cache: "no-store", credentials: "same-origin", ...opts }); } catch { throw new Error(tr("Cannot reach the PC")); }
    let b = {};
    try { b = await r.json(); } catch { /* not JSON */ }
    if (r.status === 401) throw new Error(tr("Failed (HTTP {0})", [401]));
    if (!r.ok && !b.kind) throw new Error(b.error || tr("Failed (HTTP {0})", [r.status]));
    return b;
  }

  // 11/26 engine 3 (0.2.0): the parts update (GET/POST /m/models/patch; launcher\models_patch.py).  Only the changed parts of the
  // shared file are downloaded (in the background, paused while an answer is being written) and put in while the engine is stopped.
  const minutes = (s) => (s == null ? "?" : s < 60 ? tr("under a minute") : tr("{0} min", [I18n.num(Math.ceil(s / 60))]));

  function open() {
    const body = h("div", { class: "set-body" }, h("div", { class: "sheet-note muted" }, tr("Reading the settings…")));
    let now = null;        // the version now (from ?local=1)
    let res = null;        // the last check
    let busy = false;
    let started = null;    // the answer to "Close and update"
    let parts = null;      // 11/26: GET /m/models/patch
    let partsAuto = null;  // 11/26: the setting update_parts ("on" / "off")
    let partsRestart = "off";   // 11/26 evening: the setting update_parts_restart ("on": the relay starts Strata again after a put-in)
    let partsTimer = null;

    function box(kind, ...kids) { return h("div", { class: `mem-alert ${kind}` }, ...kids); }

    function failure(r) {
      const lines = [];
      if (r.kind === "unreachable") {
        lines.push(box("warn", h("div", { class: "mem-alert-text" }, tr("Could not reach the place of new versions. Check that the PC is online.")),
          r.detail ? h("div", { class: "mem-alert-apps small" }, r.detail) : null));
        const how = [h("div", { class: "set-note muted small" }, tr("To install by hand: download the release zip (SyncStrata-<version>.zip, or -linux.zip) from the release page, put it in one of these folders, and check again."))];
        if (r.page) how.push(h("div", { class: "set-note small" }, r.page));
        for (const f of r.folders || []) how.push(h("div", { class: "set-note muted small upd-path" }, f));
        lines.push(h("div", { class: "set-group" }, ...how));
      } else if (r.kind === "old_tool") {
        lines.push(box("warn", h("div", { class: "mem-alert-text" }, tr("The update tool of this install cannot check yet. Run \"Sync-Strata update\" from the Start menu once.")),
          r.detail ? h("div", { class: "mem-alert-apps small" }, r.detail) : null));
      } else if (r.kind === "not_installed") {
        lines.push(box("warn", h("div", { class: "mem-alert-text" }, tr("The folder where Sync-Strata is installed was not found."))));
      } else if (r.kind === "bad_manifest") {
        lines.push(box("bad", h("div", { class: "mem-alert-text" }, tr("The list of versions could not be used. It is in the wrong format or for another OS.")),
          r.detail ? h("div", { class: "mem-alert-apps small" }, r.detail) : null));
      } else {
        lines.push(box("bad", h("div", { class: "mem-alert-text" }, tr("The check failed.")),
          r.detail || r.error ? h("div", { class: "mem-alert-apps small" }, r.detail || r.error) : null));
      }
      return lines;
    }

    async function apply() {
      const ok = await confirmSheet({
        title: tr("Close and update?"),
        message: tr("Sync-Strata will close and update. Chats and downloads will stop. When the update finishes, it restarts automatically. Models and settings do not change."),
        okLabel: tr("Close and update"), danger: true,
      });
      if (!ok) return;
      try {
        const r = await call(`/m/update/apply?lang=${encodeURIComponent(I18n.lang)}`, { method: "POST", headers: { "x-dsh-mobile": "1" } });
        if (!r.ok) {
          const why = r.kind === "pc_only" ? tr("Update from the PC's screen.") : r.kind === "busy" ? tr("Strata is starting or stopping. Try again in a moment.") : r.error || tr("The check failed.");
          toast(why);
          return;
        }
        started = r;
        render();
      } catch (e) { toast(e.message); }
    }

    async function check() {
      if (busy) return;
      busy = true;
      res = null;
      render();
      try { res = await call("/m/update"); } catch (e) { res = { ok: false, kind: "error", detail: e.message }; }
      busy = false;
      if (res && res.current) now = res.current;
      render();
    }

    function result() {
      const r = res;
      if (!r.ok) return failure(r);
      const out = [];
      const cur = r.current || now;
      if (!offered(r)) {
        out.push(box("ok", h("div", { class: "mem-alert-text" }, r.older ? tr("The uploaded version ({0}) is older than this one. Nothing to do.", [r.release]) : tr("Up to date ({0}).", [cur]))));
        return out;
      }
      if (r.kind === "zip") out.push(box("warn", h("div", { class: "mem-alert-text" }, tr("Found a release zip ({0}). You can update with it.", [r.release])),
        r.zip ? h("div", { class: "mem-alert-apps small upd-path" }, r.zip) : null));
      else out.push(box("warn", h("div", { class: "mem-alert-text" }, r.newer ? tr("A new version is available: {0} to {1}", [cur, r.release]) : tr("Same version ({0}), but some parts can be updated.", [cur]))));
      const parts = r.components || [];
      if (parts.length) {
        out.push(h("div", { class: "set-group" },
          h("div", { class: "set-label muted small" }, tr("Parts to replace")),
          ...parts.map((c) => h("div", { class: "upd-part" }, h("span", {}, partName(c.id, c.name)), h("span", { class: "muted small" }, `${c.from ? c.from + " → " : ""}${c.to} · ${size(c.download_bytes)}`))),
          h("div", { class: "set-note muted small" }, tr("To download: {0}", [size(r.download_bytes || 0)]))));
      }
      const notes = notesText(r.notes);
      if (notes) out.push(h("div", { class: "set-group" }, h("div", { class: "set-label muted small" }, tr("Release notes")), h("div", { class: "upd-notes small" }, notes)));
      return out;
    }

    // ---- 11/26: the parts row ----
    async function loadParts() {
      try { parts = await call("/m/models/patch"); } catch { parts = null; }
      const p = parts && (parts.patches || [])[0];
      const moving = parts && (parts.busy || (p && p.progress && ["downloading", "paused", "applying"].includes(p.progress.state)));
      clearTimeout(partsTimer);
      if (moving) partsTimer = setTimeout(loadParts, 2000);
      render();
    }
    async function partsAction(action) {
      if (action === "apply" || action === "rollback") {
        const ok = await confirmSheet(action === "apply"
          ? { title: tr("Apply the part now?"), message: partsRestart === "on" ? tr("Strata stops once while the part is applied. It starts again by itself when done.") : tr("Strata stops while the part is applied. Start it again when it is done."), okLabel: tr("Apply now (stops Strata once)") }
          : { title: tr("Restore the previous part?"), message: tr("Strata stops once and the part from before the update is restored."), okLabel: tr("Restore the previous part"), danger: true });
        if (!ok) return;
      }
      try {
        const r = await call(`/m/models/patch?action=${action}`, { method: "POST", headers: { "x-dsh-mobile": "1" } });
        if (!r.ok) { toast(r.kind === "pc_only" ? tr("Apply parts from the PC's screen.") : r.error || tr("The check failed.")); return; }
      } catch (e) { toast(e.message); return; }
      setTimeout(loadParts, 600);
    }
    async function setAuto(on) {
      try { await call("/m/settings", { method: "POST", headers: { "content-type": "application/json", "x-dsh-mobile": "1" }, body: JSON.stringify({ update_parts: on ? "on" : "off" }) }); partsAuto = on ? "on" : "off"; }
      catch (e) { toast(e.message); }
      render();
    }
    function partsRow() {
      const p = parts && parts.ok !== false && (parts.patches || [])[0];
      if (!p) return [];
      const pr = p.progress || {};
      const out = [h("div", { class: "set-label muted small" }, tr("Parts"))];
      const pc = !!(res && res.pc) || !!(parts && parts.pc);
      const btn = (label, action, kind = "ghost") => h("button", { class: `btn wide-in ${kind}`, type: "button", onclick: () => partsAction(action) }, label);
      if (parts.busy && (!pr.state || pr.state === "done" || pr.state === "ready")) {
        out.push(box("warn", h("div", { class: "mem-alert-text" }, tr("Applying the part…"))));
      } else if (p.state === "applying" || pr.state === "applying") {
        out.push(box("warn", h("div", { class: "mem-alert-text" }, tr("Applying the part…"))));
      } else if (p.state === "new") {
        out.push(box("ok", h("div", { class: "mem-alert-text" }, tr("The part is up to date."))));
        if (p.backup && pc) out.push(btn(tr("Restore the previous part"), "rollback"));   // a phone: the note below instead
      } else if (p.state === "ready") {
        out.push(box("warn", h("div", { class: "mem-alert-text" }, tr("The part update is ready. It is applied at the next start."))));
        if (pc) out.push(btn(tr("Apply now (stops Strata once)"), "apply", "primary"));
      } else if (p.state === "old" && (pr.state === "downloading" || pr.state === "paused")) {
        out.push(box("warn", h("div", { class: "mem-alert-text" }, tr("Downloading the part update: {0} / {1}, about {2} left", [size(pr.done_bytes || 0), size(pr.total_bytes || p.download_bytes), minutes(pr.eta_s)])),
          pr.state === "paused" ? h("div", { class: "mem-alert-apps small" }, tr("Paused while an answer is being written.")) : null));
        out.push(btn(tr("Later"), "later"));
      } else if (p.state === "old") {
        const failed = pr.state === "failed";
        out.push(box(failed ? "bad" : "warn", h("div", { class: "mem-alert-text" }, failed ? tr("The part update failed: {0}", [pr.error || ""]) : tr("A model part update is available ({0}).", [size(p.download_bytes)])),
          h("div", { class: "mem-alert-apps small" }, p.later && !failed ? tr("Set to later. You can download it any time.") : tr("Only the changed parts are replaced. Chats and settings stay as they are."))));
        out.push(btn(failed ? tr("Try again") : tr("Download the part update"), "prepare", "primary"));
      }
      const last = parts.last;   // the last apply / update / rollback through this relay, within 10 minutes
      if (last && last.state === "done" && ["apply", "update", "rollback"].includes(last.action) && Date.now() / 1000 - (last.at || 0) < 600) {
        const d = ((last.result || {}).patches || [])[0] || last.result || {};
        out.push(h("div", { class: "set-note small" }, d.ok === false ? tr("The part update failed: {0}", [d.error || ""]) : last.restarted ? tr("Done.") : tr("Done. Start Strata again.")));
      }
      if (partsAuto) out.push(h("label", { class: "set-note small" }, h("input", { type: "checkbox", checked: partsAuto !== "off", onchange: (e) => setAuto(e.target.checked) }), " ", tr("Update the parts after an app update")));
      if (!pc && (p.state === "ready" || (p.state === "new" && p.backup))) out.push(h("div", { class: "set-note muted small" }, tr("Apply parts from the PC's screen.")));
      return [h("div", { class: "set-group" }, ...out)];
    }

    function render() {
      if (started) {
        body.replaceChildren(box("ok", h("div", { class: "mem-alert-text" }, tr("The update has started. You can see the progress in the window. When it finishes, Sync-Strata restarts automatically."))),
          !started.window && started.log ? h("div", { class: "set-note muted small upd-path" }, tr("The progress is written to {0}.", [started.log])) : null);
        return;
      }
      const kids = [];
      kids.push(h("div", { class: "set-group" }, h("div", { class: "set-label muted small" }, now ? tr("Current version: {0}", [now]) : tr("Current version: {0}", ["?"]))));
      kids.push(h("button", { class: `btn wide-in ${offered(res) ? "ghost" : "primary"}`, type: "button", disabled: busy, onclick: check },
        busy ? tr("Checking…") : tr("Check for updates")));
      if (res) kids.push(...result());
      if (offered(res)) {
        if (res.pc) kids.push(h("button", { class: "btn wide-in primary", type: "button", onclick: apply }, tr("Close and update")));
        else kids.push(h("div", { class: "sheet-note muted" }, tr("Update from the PC's screen.")));
      }
      kids.push(...partsRow());   // 11/26
      body.replaceChildren(...kids);
    }

    openSheet([h("div", { class: "sheet-title" }, tr("Updates")),
      h("div", { class: "sheet-note muted" }, tr("Nothing is downloaded or replaced until you press the button.")), body]);
    call("/m/update?local=1").then((b) => { if (b && b.current) now = b.current; render(); }, (e) => body.replaceChildren(h("div", { class: "sheet-note fit-warn" }, e.message)));
    loadParts();   // 11/26: no network (the journal, the record and the progress file)
    call("/m/settings").then((s) => {
      const v = s && (s.update_parts ?? (s.settings || {}).update_parts);
      partsAuto = v === "off" ? "off" : v ? "on" : null;
      // 11/26 evening: "auto" in settings.json is the schema's default
      const rv = s && (s.settings || {}).update_parts_restart;
      partsRestart = (rv == null || rv === "auto" ? ((s && s.schema) || {}).update_parts_restart?.default : rv) === "on" ? "on" : "off";
      render();
    }, () => {});
  }

  // 11/27 engine 3 (Sync-Strata 0.2.0): two rows of the start settings, shown here (setup.js is the page's own file): "use with other
  // apps" (coexist: m1127-use-coexist-*) and "use from other devices (API)" (lan_api: m1127-use-lanapi, from the PC's screen only).
  // Both off by default; the launcher reads them at the next start.  The words are drafts for the owner's review (確認箱).
  function useRows() {
    const group = h("div", { class: "set-group" });
    const rows = h("div", {});
    let cur = null, pc = false;
    const saveOne = async (k, v) => {
      try {
        await call("/m/settings", { method: "POST", headers: { "content-type": "application/json", "x-dsh-mobile": "1" }, body: JSON.stringify({ [k]: v }) });
        cur[k] = v;
        toast(tr("Saved. It takes effect at the next start"));
      } catch (e) { toast(e.message); }
      draw();
    };
    const row = (label, key, note, extraNote, pcOnly) => {
      const v = cur[key] === "on" ? "on" : "off";
      const locked = pcOnly && !pc;
      const chip = (val, text) => h("button", { class: `chip${v === val ? " on" : ""}`, type: "button", "aria-pressed": v === val ? "true" : "false", disabled: locked,
        onclick: () => { if (v !== val) saveOne(key, val); } }, text);
      return h("div", { class: "set-group" },
        h("div", { class: "set-label muted small" }, label),
        h("div", { class: "set-choices" }, chip("off", tr("Disabled")), chip("on", tr("Enabled"))),   // 切 ／ 入 (the sheet's other rows)
        h("div", { class: "set-note muted small" }, note),
        extraNote ? h("div", { class: "set-note muted small" }, extraNote) : null,
        locked ? h("div", { class: "set-note muted small" }, tr("This setting can only be changed on the PC.")) : null);
    };
    function draw() {
      if (!cur) return;
      // replaceChildren (unlike h) writes a null as the text "null": the rows that are not shown are left out first
      rows.replaceChildren(...[
        row(tr("Use with other apps"), "coexist",
          tr("When on, RAM is left for other apps, and the CPU and GPU give way to them. Replies are slower."), cur.coexist === "on" ? tr("While on, memory is not pushed out.") : null, false),
        row(tr("Use from other devices (API)"), "lan_api",
          tr("When on, other devices on the same network can use the API. A key is needed."), tr("To see the key, type sync key show on the PC."), true),
        cur.lan_api === "on" && /win/i.test(navigator.platform || navigator.userAgent) && pc
          ? h("div", { class: "set-note muted small" }, tr("If Windows Firewall asks, allow private networks only.")) : null,
      ].filter(Boolean));
    }
    group.append(rows);
    Promise.all([call("/m/settings"), call("/m/models/patch").catch(() => ({}))]).then(([s, p]) => {
      cur = { ...((s && s.settings) || {}) };
      pc = !!(p && p.pc);
      draw();
    }, () => {});
    return group;
  }

  // 0.2.0（11/27 本人の頼み ⑫）: where the experts are now - one bar of three colours (VRAM・RAM・SSD) and each one's % and GiB, from the
  // relay's snapshot (Store.S.strata.placement: what the engine reported last; running false = Strata stopped, the last values).
  // Drawn once when the sheet opens and again when the snapshot changes while it is open.  Widths only (no animation).
  function placementBox() {
    const box = h("div", { class: "set-group place" });
    const fmt = (x) => I18n.num(Math.round((Number(x) || 0) * 10) / 10);
    const draw = () => {
      const st = Store.S.strata;
      const p = st && st.placement;
      const parts = p ? [["vram", "VRAM", p.vram_pct, p.vram_gib], ["ram", "RAM", p.ram_pct, p.ram_gib], ["ssd", "SSD", p.file_pct, p.file_gib]] : [];
      box.replaceChildren(...[
        h("div", { class: "set-label muted small" }, tr("Where the experts are")),
        p ? h("div", { class: "place-bar", role: "img", "aria-label": parts.map(([, n, pct]) => `${n} ${fmt(pct)}%`).join(", ") },
          ...parts.filter(([, , pct]) => Number(pct) > 0).map(([k, , pct]) => h("span", { class: `place-seg ${k}`, style: `width: ${Math.max(0, Math.min(100, Number(pct)))}%` })))
          : null,
        p ? h("div", { class: "place-legend" }, ...parts.map(([k, n, pct, gib]) => h("div", { class: "place-item" },
          h("span", { class: `place-dot ${k}` }), h("span", { class: "place-name" }, n), h("span", { class: "place-val" }, `${fmt(pct)}%・${fmt(gib)} GiB`))))
          : null,
        p && p.running === false ? h("div", { class: "set-note muted small" }, tr("Stopped (the last values)")) : null,
        !p ? h("div", { class: "set-note muted small" }, tr("Not known yet. It shows after Strata starts.")) : null,
      ].filter(Boolean));
    };
    draw();
    let shown = false;     // stop following once the sheet that holds it has closed (not before it is put on the page)
    const off = Store.on((topic) => {
      if (topic !== "strata") return;
      if (box.isConnected) shown = true;
      else if (shown) { off(); return; }
      draw();
    });
    return box;
  }

  // for the start settings sheet: the button (small, at the end)
  function extras() {
    return [placementBox(), useRows(), h("div", { class: "set-group ctx-open-row" }, h("button", { class: "btn slim ghost ctx-open", type: "button", onclick: () => open() }, tr("Updates")))];
  }

  return { open, extras };
})();
