// 11/15 app1115: the start settings, the first-run guide and "stop" choices, for a relay the launcher (sync.py) started.
// - The settings sheet: the model, quality or speed, the RAM limit and the VRAM kept free, each "automatic" by default. They are
//   the launcher's settings.json (GET/POST /m/settings) and take effect at the next start.
// - The first-run guide opens by itself when /m/models says first_run (no model, or a shared part missing): the model to download,
//   how big (the shared parts it needs included), the free space, and the button (11/17: the relay's download list does the rest).
// - "Stop": Strata only, or everything (this page then loses its connection too).
// strata.js (loaded before) gives Models, loadModels, modelsPost, fmtGiB, fmtSpeed, fmtLeft, startStrata, stopStrata.
"use strict";

const Setup = (() => {
  // --- settings ---
  async function settingsCall(body) {
    let r;
    try {
      r = await fetch("/m/settings", body
        ? { method: "POST", headers: { "x-dsh-mobile": "1", "content-type": "application/json" }, credentials: "same-origin", cache: "no-store", body: JSON.stringify(body) }
        : { cache: "no-store", credentials: "same-origin" });
    } catch {
      throw new Error(tr("Cannot reach the PC"));
    }
    let b = {};
    try { b = await r.json(); } catch { /* not JSON */ }
    if (!r.ok || !b.ok) throw new Error(b.error || tr("Failed (HTTP {0})", [r.status]));
    return b;
  }

  function modelDirectoryShortcut() {
    const button = h("button", { class: "btn wide-in ghost hidden", type: "button",
      onclick: () => openSettingsSheet({ directoryOnly: true }) }, tr("Model directory"));
    settingsCall().then((cur) => {
      if (cur.models_directory?.configurable) button.classList.remove("hidden");
    }, () => {});
    return button;
  }

  function openSettingsSheet({ directoryOnly = false } = {}) {
    const body = h("div", { class: "set-body" }, h("div", { class: "sheet-note muted" }, tr("Reading the settings…")));
    const note = h("div", { class: "sheet-note muted" }, tr("Takes effect from the next start."));
    let cur = null;
    const choice = (label, name, options, help) => h("div", { class: "set-group" },
      h("div", { class: "set-label muted small" }, label),
      h("div", { class: "set-choices" }, options.map(([v, text]) => h("button", {
        class: `chip${String(cur.settings[name]) === String(v) ? " on" : ""}`, type: "button",
        "aria-pressed": String(cur.settings[name]) === String(v) ? "true" : "false",
        onclick: () => save({ [name]: v }),
      }, text))),
      help ? h("div", { class: "set-note muted small" }, help) : null);
    // a number: "automatic" or the value (tap it to type another)
    const number = (label, name, unit, help, placeholder) => {
      const v = cur.settings[name];
      const custom = v !== "auto";
      const ask = () => openPrompt({
        title: label, value: custom ? String(v) : "", placeholder, okLabel: tr("Save"), note: help,
        onSubmit: async (text) => { await save({ [name]: text.replace(/[^\d.]/g, "") }); },
      });
      return h("div", { class: "set-group" },
        h("div", { class: "set-label muted small" }, label),
        h("div", { class: "set-choices" },
          h("button", { class: `chip${custom ? "" : " on"}`, type: "button", "aria-pressed": custom ? "false" : "true", onclick: () => save({ [name]: "auto" }) }, tr("Automatic")),
          h("button", { class: `chip${custom ? " on" : ""}`, type: "button", "aria-pressed": custom ? "true" : "false", onclick: ask },
            custom ? `${I18n.num(v)} ${unit}` : tr("Set a value…"))),
        h("div", { class: "set-note muted small" }, help));
    };
    function modelDirectory() {
      const dir = cur.models_directory;
      if (!dir?.configurable) return null;
      const label = tr("Model directory");
      const help = tr("Finish or cancel model downloads and checks first. After saving, choose Stop everything and reopen Sync-Strata; closing the window alone is not enough. No files are moved or deleted. Models will be read and downloaded in the new folder. Chat history and the existing chat cache location stay unchanged.");
      const automatic = !cur.settings.models_dir || cur.settings.models_dir === "auto";
      return h("div", { class: "set-group" },
        h("div", { class: "set-label muted small" }, label),
        h("div", { class: "set-note small", style: "overflow-wrap: anywhere" }, dir.path),
        h("div", { class: "set-choices" },
          h("button", { class: `chip${automatic ? " on" : ""}`, type: "button", "aria-pressed": String(automatic),
            onclick: async () => {
              if (automatic) return;
              if (await confirmSheet({ title: tr("Use the default model directory?"), message: help, okLabel: tr("Save") })) {
                try { await save({ models_dir: "auto" }); } catch { /* save shows the error */ }
              }
            } }, tr("Automatic")),
          h("button", { class: "chip", type: "button", onclick: () => openPrompt({
            title: label, value: dir.path, placeholder: tr("Absolute folder path"), note: help, maxLength: 4096,
            onSubmit: async (text) => { if (text !== dir.path) await save({ models_dir: text }); },
          }) }, tr("Change folder…"))),
        h("div", { class: "set-note muted small" }, help));
    }
    function render() {
      if (!cur) return;
      if (directoryOnly) {
        body.replaceChildren(modelDirectory() || h("div", { class: "sheet-note muted" }, tr("Model directory cannot be changed here.")));
        return;
      }
      if (cur.settings && cur.settings.ram_squeeze == null) cur.settings.ram_squeeze = "auto";   // 11/16: not set = the default, on
      // 11/20 0.1.3: not set = off.  12/04 エンジン 3（検閲解除の直し 2 の続き）: 起動器の settings_raw は値の無い鍵を "auto" で返すので，
      // null だけでは当たらず，入・切のどちらも選ばれていない見え方だった（入にしたことの無い家のほとんど）．"auto" も切として見せる
      if (cur.settings && (cur.settings.refusal_reduction == null || cur.settings.refusal_reduction === "auto")) cur.settings.refusal_reduction = "off";
      // 11/16 本人: the phone connection moved out of here to its own icon on the session list (Remote.openSheet)
      // 12/04 エンジン 3（Melc．管理の決め 17:27 の B の 3）: 準備中（pending）のモデルは選べる物に出さない（起動器は選ばず，中継も断る）．
      // 今の設定がそれなら，その 1 つは残す（設定の値を隠さない）
      const pendingOf = (m) => (typeof m === "string" ? !!(modelOf(m) || {}).pending : !!(m && m.pending));
      const idOf = (m) => (typeof m === "string" ? m : m.id);
      const models = (cur.models || []).filter((m) => !pendingOf(m) || String(cur.settings.model) === idOf(m))
        .map((m) => (typeof m === "string" ? [m, (modelOf(m) || {}).name || m] : [m.id, m.name || m.id]));
      body.replaceChildren(
        choice(tr("Model"), "model", [["auto", tr("Automatic")], ...models], tr("Automatic: the model that suits this PC")),
        ...[modelDirectory()].filter(Boolean),
        // 11/15 本人: 起動時の tail skip は R4・R7・R10（自動＝この PC に推奨の方）．API を別のソフトから使うときだけ効く
        // 12/08 エンジン 3: 推奨の印は設定のモデルの物（Melc は Melc の勧め．自動＝どれを起こすか未定の時は Sync の勧め）
        choice(tr("Tail skip at start"), "tail_skip", [["auto", tr("Automatic")], ...[4, 7, 10].map((r) => [r, Spec.v && Spec.rec(String(cur.settings.model) !== "auto" ? modelOf(cur.settings.model) : null) === r ? `${rLabel(r)} · ${tr("Recommended for this PC")}` : rLabel(r)])],
          tr("Applies only when another program uses the API.")),
        number(tr("RAM limit"), "ram_max_gib", "GiB", tr("Automatic: follows the free RAM"), "20"),
        number(tr("VRAM kept free"), "vram_reserve_mib", "MiB", tr("Automatic"), "1024"),
        // 11/16 係 S4・G2 (本人の決めた文): ram_squeeze = auto（既定．「入」と見せる）か off（「切」）．起動・モデルの切り替えのとき 1 回だけ，
        // ほかのアプリのメモリを追い出して（アプリは閉じない）モデルに回す．
        choice(tr("Memory push-out"), "ram_squeeze", [["auto", tr("Push out")], ["off", tr("Leave alone")]],
          tr("When starting or switching models, other apps' memory is pushed out and given to the model. No apps are closed.")),
        // 11/20 0.1.3 本人の決定: 拒否を減らす（本家 Strata の制御ベクトル．既定は切．次の起動から効く）．文は本人が確認箱で OK
        choice(tr("Fewer refusals (uncensored, experimental)"), "refusal_reduction", [["off", tr("Leave alone")], ["on", tr("Reduce")]],
          tr("With Reduce, the model declines less often. Its safety behavior is weakened too, so you are responsible for what you have it write.")));
      const rn = refusalNow();   // 12/04 エンジン 3（検閲解除の直し 1・2）
      if (rn) body.append(rn);
      // 12/04 エンジン 3（長文脈の型．管理の決め 17:27 の E・17:31 の 5・6）: 形のあるモデル（Melc-L）が一覧にあって準備中でない時だけ，
      // 「長い文脈（100 万トークン）」と「長い会話の保存」．起動器がその鍵を知らない（前の版）時は出さない．文は下書き（本人の確認待ち）
      const shapeNames = (cur.models || []).filter((m) => m && typeof m === "object" && m.shape && !m.pending).map((m) => m.name || m.id);
      if (shapeNames.length && cur.settings && "long_context" in cur.settings) {
        // not set = the default, off (the launcher's settings_raw gives "auto" for a key not set, older files have none)
        if (cur.settings.long_context == null || cur.settings.long_context === "auto") cur.settings.long_context = "off";
        if (cur.settings.long_sessions == null || cur.settings.long_sessions === "auto") cur.settings.long_sessions = "off";
        // 0.2.1 #5 (12/13 engine 3): the setting is on but the last start did not use long context - say why (the launcher's
        // long_context_note: code ram / fit / shape and the numbers; before, only one line of the start's log said it)
        const lcn = cur.long_context_note;
        const lcr = cur.settings.long_context === "on" && lcn && lcn.refused;
        const lcNote = !lcr ? [] : [h("div", { class: "set-note small fit-warn" },
          lcr.code === "ram" ? tr("Long context was not used at the last start. It needs {0} GB of RAM or more (this PC has {1} GB).", [I18n.num(lcr.need_gb), I18n.num(lcr.have_gb)])
            : lcr.code === "shape" ? tr("Long context was not used at the last start. It works with {0} only.", [shapeNames.join("・")])
              : tr("Long context was not used at the last start. Not enough RAM and VRAM."))];
        body.append(
          choice(tr("Long context (1M tokens, {0} only)", [shapeNames.join("・")]), "long_context", [["off", tr("Leave alone")], ["on", tr("Use")]],
            tr("With Use, Strata starts more slowly and uses about 8 GiB more RAM.")),
          ...lcNote,
          choice(tr("Long conversations (over 262,144 tokens)"), "long_sessions", [["off", tr("Do not keep")], ["one", tr("Keep one")]],
            tr("A long conversation's cache is about 10 GB.")));
      }
      // 12/07 エンジン 3（画面と CLI の一致．本人の GO 11:21）・12/08（draft-guard-cc-1208．単語の守りも既定を入に）: 言語混在防止．
      // エンジンが持つ時だけ（features は sync settings get --json）．文は下書き
      const ft = cur.features || {};
      if (ft.script_guard && cur.settings && "script_guard" in cur.settings) {
        if (cur.settings.script_guard == null || cur.settings.script_guard === "auto") cur.settings.script_guard = "auto";
        if (cur.settings.script_guard_words == null || cur.settings.script_guard_words === "auto") cur.settings.script_guard_words = "on";
        const sgOff = cur.settings.script_guard === "off";
        body.append(
          choice(tr("Keep the reply in the request's writing system"), "script_guard", [["auto", tr("Use")], ["off", tr("Leave alone")]],
            tr("Lowers characters of another script mixed into a reply, such as simplified Chinese in Japanese.")));
        if (ft.script_guard_words) body.append(
          choice(tr("Also lower English words mixed in"), "script_guard_words", [["on", tr("Use")], ["off", tr("Leave alone")]],
            sgOff ? tr("Has no effect while the setting above is off.") : tr("Words you wrote in the request are kept.")));
      }
      if (typeof CtxSettings !== "undefined") body.append(...CtxSettings.extras());   // 11/15 係 C
      if (typeof UpdateView !== "undefined") body.append(...UpdateView.extras());     // 11/18 係 W9: 更新
    }
    // 12/04 エンジン 3（検閲解除の直し 1・2．管理の GO 17:31）: 「拒否を減らす」が動いている Strata に効いているか．起動器の settings の
    // refusal（最後の起動の設定 cfg\auto.json が掛けた方向の本数．動いているエンジンはこの設定で起きた）と，動いているか（/m/strata）から．
    // 0.1.3・0.1.4 では，入にしてもアプリを開き直すとエンジンが使い回され，効かないままになりえた（sync up は動いているエンジンを使う）．
    // 設定と違えばそう書き，同じモデル・同じ R で起動し直すボタンを出す（dsh の「今すぐ切り替える（dsh を再起動）」と同じ形）．
    // 止まっている時は出さない（上の「次の起動から反映されます」のとおり）．方向の無いモデル（12/04 までは形の違うモデル＝Melc-L）の時も出さない．
    // 文は下書き（本人の確認待ち）
    function refusalNow() {
      const st = Store.S.strata;
      const rs = cur && cur.refusal;
      const ls = rs && rs.last_start;
      const want = String(cur && cur.settings && cur.settings.refusal_reduction) === "on";
      // 12/07（draft-uncensor-1207 の画面．draft-cli-settings-1207 の M2）: 起動器の notices（共有の設定で方向が切られている・古い exe・
      // 起動の記録の照らし）を，入の時（この起動だけの入も含む）に 1 件ずつ注意の行で出す．どの戻り値の前にも並べる．文は下書き
      const ns = (rs && Array.isArray(rs.notices)) ? rs.notices : [];
      const warn = (want || (ls && ls.on)) && ns.length ? ns.map((n) => h("div", { class: "set-note small fit-warn" }, n.text)) : [];
      const withWarn = (el) => (warn.length ? h("div", { class: "set-group" }, ...warn, ...(el ? [el] : [])) : el);
      // 12/04（エンジン 2 のレビュー 18:05 の 3）: 方向のファイルが無い（壊れた入れ先・作者の並び）と，入でも掛けられない．起動し直しても
      // 変わらないので，起動し直すボタンは出さずにそう書く（止まっていても）
      // 12/05 エンジン 3（② の下書き）: available は最後の起動のモデルの方向の有無（起動器 refusal_state）．形のあるモデルで方向が無い時は，
      // 前と同じく何も出さない（下の covered）
      if (want && rs && rs.available === false && !(ls && ls.shape)) {
        return withWarn(h("div", { class: "set-note small fit-warn" }, tr("The direction files were not found, so it does not take effect. Update or reinstall Sync-Strata.")));
      }
      // 12/05（② の下書き）: covered＝そのモデルに方向がある（Melc-L も Qwen4-35B-A3B の方向があれば出す）．前の版の起動器は covered が無いので shape で
      if (!st || !st.online || !ls || (ls.covered === undefined ? ls.shape : !ls.covered)) return withWarn(null);
      // 動いているエンジンの名乗りが最後の起動の物と違えば（ほかの SYNC_HOME・ほかの道で同じ口に起こした），その設定とはみなさない（(c)）
      if (ls.model && typeof st.model === "string" && st.model && ls.model.toLowerCase() !== st.model.toLowerCase()) return withWarn(null);
      // 12/07: sync up --refusal-reduction (this start only): say so, and no restart button (it would start with the saved setting).
      // The notices of draft-uncensor-1207 (warn) are kept in front of it.
      if (ls.once && ls.once.refusal_reduction !== undefined) {
        return h("div", { class: "set-group" }, ...warn,
          h("div", { class: "set-note muted small" }, tr("Running Strata: {0} for this start only (sync up --refusal-reduction)",
            [ls.on ? tr("Reduce") : tr("Leave alone")])));
      }
      if (ls.on === want) {
        return withWarn(h("div", { class: "set-note muted small" }, ls.on ? tr("Running Strata: Reduce ({0} directions)", [ls.vectors]) : tr("Running Strata: Leave alone")));
      }
      const run = Models.list && Models.list.running;
      const m = run && run.model ? modelOf(run.model) : null;
      const r = m ? (SHOWN_R.includes(Number(run.r)) ? Number(run.r) : Spec.rec(m) || m.default_r || 7) : null;   // 12/08 (audit 8a): Melc's own
      return h("div", { class: "set-group" }, ...warn,
        h("div", { class: "set-note small fit-warn" }, tr("Not yet in the running Strata. It takes effect when Strata starts again.")),
        m ? h("button", { class: "btn slim", type: "button", onclick: async () => {
          sheet.close(true);
          try { await startStrata(m.preset, { model: m.id, r, restart: true, name: `${m.name} ${rLabel(r)}` }); } catch (e) { toast(e.message); }
        } }, tr("Apply now (restart Strata)")) : null);
    }
    async function save(change) {
      try {
        cur = await settingsCall(change);
        toast(Object.hasOwn(change, "models_dir")
          ? tr("Saved. Stop everything and reopen Sync-Strata to apply the model directory.")
          : tr("Saved. It takes effect at the next start"));
      } catch (e) {
        toast(e.message);
        throw e;
      }
      render();
    }
    const sheet = openSheet([h("div", { class: "sheet-title" }, directoryOnly ? tr("Model directory") : tr("Strata settings")), directoryOnly ? null : note, body]);   // 11/20 0.1.3 本人: 題は「Strata の設定」
    // 12/04: the model list too (refusalNow restarts the running model with its R: /m/models "running")
    (directoryOnly || Spec.v ? Promise.resolve() : Spec.load()).then(() => (Models.list ? null : loadModels().catch(() => {}))).then(() => settingsCall(null))
      .then((b) => { cur = b; render(); }, (e) => body.replaceChildren(h("div", { class: "sheet-note fit-warn" }, e.message)));
  }

  // --- stop: Strata only, or everything ---
  function openStopSheet() {
    const sh = openSheet([h("div", { class: "sheet-title" }, tr("Stop")),
      sheetItem("power", tr("Stop Strata"), async () => { sh.close(true); try { await stopStrata(); } catch (e) { toast(e.message); } }),
      sheetItem("stop", tr("Stop everything (this page also disconnects)"), async () => {
        sh.close(true);
        const ok = await confirmSheet({
          title: tr("Stop everything?"),
          message: tr("To use it again, start it on the PC."),
          okLabel: tr("Stop everything"), danger: true,
        });
        if (!ok) return;
        try {
          const r = await fetch("/m/shutdown?what=all", { method: "POST", headers: { "x-dsh-mobile": "1" }, credentials: "same-origin", cache: "no-store" });
          const b = await r.json().catch(() => ({}));
          if (!r.ok || !b.ok) throw new Error(b.error || tr("Failed (HTTP {0})", [r.status]));
          toast(tr("Stopping everything"));
        } catch (e) { toast(e.message); }
      }, "bad"),
      h("button", { class: "btn wide-in ghost", type: "button", onclick: () => sh.close() }, tr("Cancel"))]);
  }

  // --- the first-run guide ---
  // 11/17 W1 (D, E): one model (the recommended one) and one button. Pressing it puts the model on the download list together with
  // the shared parts it lacks (those come first); the relay fetches them one after another. Closing the guide changes nothing: the
  // downloads go on, and the Strata sheet's model list shows them and can add more. There is no screen of shared parts alone.
  let guideOpen = false;
  function openGuide() {
    if (guideOpen) return;
    guideOpen = true;
    const list = h("div", { class: "msel-group" });
    const free = h("div", { class: "sheet-note muted" });
    const title = h("div", { class: "sheet-title" }, tr("Download a model"));
    const intro = h("div", { class: "sheet-note muted" }, tr("Once the download finishes, Strata can start."));
    const all = h("button", { class: "btn wide-in primary", type: "button" }, tr("Getting ready…"));
    const later = h("button", { class: "btn wide-in ghost", type: "button" }, tr("Later"));
    let closed = false;
    let timer = null;

    // the model to show: the one on the download list, the one being checked, the recommended one when none is here yet, or a model
    // that is here but lacks a shared part it needs to start
    function pickModel() {
      const L = Models.list;
      if (!L) return null;
      const ms = (L.models || []).filter((m) => !m.pending);   // 11/15: 準備中のモデルは案内に出さない
      const haveModel = ms.some((m) => m.local.complete);
      const rec = ms.find((m) => m.recommended) || ms[0];
      return ms.find((m) => queueOf(m.id)) || ms.find(dlActive) || (!haveModel ? rec : ms.find((m) => m.local.complete && m.shared_missing && m.shared_missing.length)) || null;
    }
    function row(m) {
      const d = m.download;
      const q = queueOf(m.id);
      const left = m.local.total_bytes - m.local.have_bytes;
      const lines = [h("div", { class: "msel-note" }, tr("Model · {0} to download", [fmtGiB(left)]) + (m.recommended ? tr(" · recommended for this PC") : ""))];
      const acts = [];
      if (dlActive(m)) {
        const [pct, text] = progressText(d);
        const fill = h("div", { class: "ctx-fill" });
        fill.style.width = `${pct}%`;
        lines.push(h("div", { class: "ctx-bar dl-bar" }, fill), h("div", { class: "msel-note dl-text" }, text));
        acts.push(h("button", { class: "btn slim ghost", type: "button", onclick: () => act(() => modelsPost("cancel", m.id)) }, tr("Stop the download")));
      } else if (q) {
        lines.push(h("div", { class: "msel-note" }, tr("Waiting to download")));
        acts.push(h("button", { class: "btn slim ghost", type: "button", onclick: () => act(() => modelsPost("cancel", m.id)) }, tr("Take off the list")));
      } else if (d && d.state === "failed" && d.error) {
        lines.push(h("div", { class: "msel-note fit-warn" }, dlFailText(d)));
      }
      return h("div", { class: "msel-item strata-model" }, h("div", { class: "msel-text" },
        h("div", { class: "msel-name" }, m.name), lines, acts.length ? h("div", { class: "model-acts" }, acts) : null));
    }
    async function act(fn) {
      try { await fn(); } catch (e) { toast(e.message); }
      await loadModels();
      render();
    }
    function render() {
      const L = Models.list;
      if (!L) return;
      const m = pickModel();
      const queued = (L.queue || []).length > 0;
      // what is still to fetch for this model (its own files, and the shared parts that are not on the list yet)
      const need = m ? (m.local.complete ? 0 : m.local.total_bytes - m.local.have_bytes) + (m.shared_bytes || 0) : 0;
      const ready = (L.models || []).filter(engineModelReady);
      const start = ready.find((x) => x.recommended) || ready[0];
      if (start && !queued) {
        // ready: offer the start
        title.textContent = tr("Ready");
        intro.textContent = tr("Strata can start now.");
        list.replaceChildren();
        free.textContent = "";
        all.textContent = tr("Start Strata");
        all.disabled = !!(Store.S.strata && Store.S.strata.online);
        if (typeof EnvCheck !== "undefined") EnvCheck.guide(list, all);   // 11/15 係 C env: not supported -> no start
        all.onclick = () => {
          const r = start.engine ? null : Spec.rec(start) ?? start.default_r ?? 7;   // 12/08: Melc の勧めの R（engine の物は tail skip 無し）
          const name = r == null ? start.name : `${start.name} ${rLabel(r)}`;
          startStrata(start.preset, { model: start.id, r, name }).catch((e) => toast(e.message));
          sh.close();
        };
        return;
      }
      title.textContent = tr("Download a model");
      intro.textContent = tr("Once the download finishes, Strata can start.");
      const shared = sharedRow(L, () => act(() => stopSharedParts()));
      list.replaceChildren(...(m ? [row(m)] : []), ...(shared ? [shared] : []));
      const fb = (m && m.free_bytes) ?? L.free_bytes;
      free.textContent = fb != null ? tr("Free space: {0} (to download: {1})", [fmtGiB(fb), fmtGiB(need)]) : tr("To download: {0}", [fmtGiB(need)]);
      free.classList.toggle("fit-warn", fb != null && fb < need + 2 * GIB);
      const resume = !!m && m.local.have_bytes + m.local.partial_bytes > 0 && !m.local.complete;
      const canDownload = !!m && (!m.local.complete || m.shared_pending?.length) && !dlActive(m);
      all.textContent = queued || dlActive(m) ? tr("Downloading…")
        : !canDownload ? tr("Manage local models") : resume ? tr("Resume the download") : tr("Download ({0})", [fmtGiB(need)]);
      all.disabled = queued || dlActive(m);
      all.onclick = canDownload ? () => act(() => modelsPost("download", m.id)) : () => { sh.close(true); openStrataSheet(); };
      if (typeof EnvCheck !== "undefined") EnvCheck.guide(list, all);   // 11/15 係 C env: not supported -> no download
    }
    async function poll() {
      if (!Spec.v) await Spec.load();   // 11/15: 「Strata を起動」は，この PC に推奨の R で
      await loadModels();
      if (closed) return;
      render();
      timer = setTimeout(poll, Models.list && (Models.list.active || (Models.list.queue || []).length) ? 1000 : 3000);
    }
    later.onclick = () => sh.close();
    const sh = openSheet([title, intro, list, free, all, Models.list?.launcher ? modelDirectoryShortcut() : null, later], {
      onClose: () => { closed = true; guideOpen = false; clearTimeout(timer); try { sessionStorage.setItem("dsh-setup-later", "1"); } catch { /* private */ } },
    });
    render();
    poll();
  }

  // opens the guide once per page load, when logged in and the relay says first_run (not again after "Later" in this tab)
  let asked = false;
  async function maybeGuide() {
    if (asked || Store.S.conn !== "online") return;
    asked = true;
    try { if (sessionStorage.getItem("dsh-setup-later")) return; } catch { /* private */ }
    await loadModels();
    const L = Models.list;
    // 0.2.0（11/27 strata-desktop）: the model list could not be read (no model counted): say so in short - the reason is in the
    // relay's log - instead of a guide with nothing to download
    if (L && L.catalog_error && !(L.models || []).length) { toast(tr("Could not read the model list.")); return; }
    if (L && L.first_run && guideHasWork(L)) openGuide();
  }
  // 0.2.0（11/27 strata-desktop）: first_run with nothing to fetch - the model list could not be read (no model counted), or a
  // shared part counted missing with 0 bytes left (a list and the files out of step, e.g. after a parts update) - showed
  // "ダウンロード（0 GiB）" that could not be pressed.  The guide opens only when there is something to download or a download runs.
  function guideHasWork(L) {
    const ms = (L.models || []).filter((m) => !m.pending);
    if ((L.queue || []).length || ms.some(dlActive)) return true;
    const haveModel = ms.some((m) => m.local.complete);
    const m = haveModel ? ms.find((x) => x.local.complete && x.shared_missing && x.shared_missing.length) : ms.find((x) => x.recommended) || ms[0];
    if (!m) return false;
    const need = (m.local.complete ? 0 : m.local.total_bytes - m.local.have_bytes) + (m.shared_bytes || 0);
    return need > 0;
  }
  Store.on((topic) => { if (topic === "conn") maybeGuide(); });
  setTimeout(maybeGuide, 1500);

  // 11/20 0.1.3 本人の決定（GitHub Issue #5）: 画面の言語を起動の道具の設定 ui_lang にも残し，窓の部品（閉じる小窓・起動中・状態の窓）が
  // 同じ言語で出るようにする．「自動」は auto（窓の部品は OS の言語）．起動の道具から起こした中継でなければ何もしない（404 は黙る）
  async function saveLang(code) {
    try { await settingsCall({ ui_lang: code || "auto" }); } catch { /* 起動の道具が無い中継・古い起動の道具 */ }
  }
  // 開いたときに 1 回: 0.1.2 までに画面で選んだ言語（この端末にだけ残っていた）を ui_lang にそろえる
  async function syncLang() {
    try {
      const b = await settingsCall(null);
      const want = I18n.saved() || "auto";
      if (b.settings && b.schema && b.schema.ui_lang && (b.settings.ui_lang || "auto") !== want) await saveLang(want);
    } catch { /* 同上 */ }
  }
  return { openSettingsSheet, openStopSheet, openGuide, settingsCall, saveLang, syncLang, modelDirectoryShortcut, launcher: () => !!(Models.list && Models.list.launcher) };
})();
