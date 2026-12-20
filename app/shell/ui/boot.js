// 「起動中」の画面．枠（Rust）の start を呼び，進み具合を 1 行ずつ出す．準備ができたら枠が会話の画面へ移す．
// 文は i18n.js の t()（進み具合の行は枠が選んだ言語で送ってくる）．
(async () => {
  const T = window.__TAURI__;
  const steps = document.getElementById("steps");
  const pill = document.getElementById("pill");
  const pillText = document.getElementById("pill-text");
  const error = document.getElementById("error");
  const actions = document.getElementById("actions");
  // 0.2.0（11/27 本人の頼み ⑧）: 起動の進捗バー．枠が段ごとに step {at, next} を送る．at へすぐ動かし（0.4 秒），
  // その段の間は next へゆっくり進める（長い段でも止まって見えないように）．動かすのは transform だけ．
  const bar = document.getElementById("bar");
  const fill = bar.firstElementChild;
  bar.setAttribute("aria-label", t("boot.starting"));
  let creep = 0;
  const shown = () => {    // いま描かれている幅（0〜1）
    const m = /matrix\(([-\d.e]+)/.exec(getComputedStyle(fill).transform);
    return m ? Number(m[1]) : 0;
  };
  function setBar(at, next) {
    clearTimeout(creep);
    fill.style.transition = "transform 0.4s cubic-bezier(0.2, 0.8, 0.2, 1)";
    fill.style.transform = `scaleX(${at})`;
    void shown();          // ここで描き直しの計算をさせて，0.4 秒の動きを今から始める
    bar.setAttribute("aria-valuenow", String(Math.round(at * 100)));
    if (next > at) {
      creep = setTimeout(() => {
        // 11/27: 窓が出る前は描かれないので，短い段の動きが飛ばされることがある．ゆっくり進める前に，その段の位置へ置き直す
        fill.style.transition = "none";
        fill.style.transform = `scaleX(${Math.max(at, shown())})`;
        void shown();
        fill.style.transition = "transform 90s cubic-bezier(0.1, 0.6, 0.3, 1)";
        fill.style.transform = `scaleX(${next})`;
      }, 450);
    }
  }
  function holdBar() {     // 失敗: 今の位置で止める
    clearTimeout(creep);
    const now = getComputedStyle(fill).transform;
    fill.style.transition = "none";
    fill.style.transform = now === "none" ? "scaleX(0)" : now;
  }

  function add(line) {
    const li = document.createElement("li");
    li.textContent = line;
    if (/^[！!]/.test(line)) li.className = "warn";   // 0.2.0 ②: 注意の行（頭の「！」）は色で見せる
    li.title = line;
    steps.appendChild(li);
    while (steps.children.length > 40) steps.removeChild(steps.firstChild);
    steps.scrollTop = steps.scrollHeight;
  }
  function begin() {
    error.classList.add("hidden");
    actions.classList.add("hidden");
    pill.className = "pill";
    pillText.textContent = t("boot.starting");
    bar.className = "bar";
    setBar(0, 0);
    T.core.invoke("start");
  }

  await T.event.listen("progress", (e) => add(String(e.payload)));
  await T.event.listen("step", (e) => {
    const p = e.payload || {};
    const at = Math.min(1, Math.max(0, Number(p.at) || 0));
    setBar(at, Math.min(1, Math.max(at, Number(p.next) || at)));
  });
  await T.event.listen("ready", () => { pill.className = "pill ok"; pillText.textContent = t("boot.ready"); bar.className = "bar ok"; setBar(1, 1); });
  await T.event.listen("failed", (e) => {
    holdBar();
    bar.className = "bar bad";
    pill.className = "pill bad";
    pillText.textContent = t("boot.failed");
    error.textContent = String(e.payload);
    error.classList.remove("hidden");
    actions.classList.remove("hidden");
  });
  document.getElementById("retry").addEventListener("click", () => { add(t("boot.retrying")); begin(); });
  begin();
})();

// 隠れている間は CSS のアニメーションを止める．
document.addEventListener("visibilitychange", () => document.documentElement.classList.toggle("paused", document.hidden));
