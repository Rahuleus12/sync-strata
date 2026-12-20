// Strata on this page: the state pill, the sheet that starts and stops it (11/15: and picks, downloads and switches models), the token count beside "考え中", and the
// speed shown under each message. The numbers come from the relay (server.mjs), which reads Strata's /metrics.
"use strict";

const fmtN = (n) => I18n.num(n);

function strataJobRunning() {
  const st = Store.S.strata;
  return !!(st && st.job && !st.job.endedAt);
}

// 0.2.0（12/02 本人の頼み 1・2．1 の読み込み中は本人の選び A4）: 読み込み中・考え中・書き込み中の数（tok・tok/s・%）を，1 秒に 1 回ではなく
// 毎コマ（最短 SyncFps.fxMs＝15 ms．飾りの時計 fx.js と同じコマの区切り）に動かす．エンジンと中継に聞く回数は前と同じ（中継が 1 秒に 1 回
// エンジンの /metrics を読み，画面が 1 秒に 1 回中継を読む）．2 つの読みの間は，画面が測った速さで先へ進める:
//  - 読み込み中: 読んだ位置（stage_tokens）を，その速さ（stage_tok_s）で時計に合わせて進める（読む総数は超えない）．
//  - 考え中・書き込み中: 同じ形で，開いている会話の返事の流れが届いたコマの時刻までだけ進める（流れが止まれば数も止まる）．
//    中継がまだその段を知らない間（中継の段は最大 2 秒遅れる）は，流れで届いた片の数．
//  - 次の読みが来たら直す: 前へはすぐ．後ろへは戻さず（数が戻ると壊れて見える），読みの線が追いつくまで止める．
//  - 先へ進めるのは最後の読みから CAP_S 秒まで（中継が止まっても走り続けない）．書き換えるのは文字が変わった時の textContent だけ．
// 段そのもの（stageOf）: 開いている会話では，考え中・書き込み中は返事の流れで決める（流れは中継より先に届く．中継の段は 0〜2 秒遅れる）．
// 中継から使うのは「読み込み中」（流れの無い段）だけで，しかもこの返事が始まった後に測った物に限る（12/02 の試しで，前の返事の古い
// 「考え中」「書き込み中」を次の返事の物と取り違えた）．数も，この返事が始まった後に測った物だけを使う．1 つの返事の中で段は前へだけ進む
// （読み込み中 → 考え中 → 書き込み中）．段が変わると document に "sync-stage" を出す（一覧の行がすぐ合わせる）．
// 測った時刻: 中継の at（中継の時計）．同じ PC なら時計は同じなので，届いた時刻との差がそのまま古さ．差が数秒より大きい時（時計の違う機器）
// だけ，差の最小を時計の違いとみなす．
// 12/02 案 B（修正対象 2．管理 21:15．本人の試用で見つけた）: 読み込み中は，エンジンが長い頼みを塊（8,192 語．3〜5 秒．SSD から読む時はもっと）
// ごとに読み，読んだ位置は塊が終わった時にだけ進む．その間も中継は 1 秒ごとに同じ位置を新しい時刻で返すので，前の形は毎秒そこから数え直して
// 「後ろへは戻さない」に当たり，次の塊まで止まって終わりに跳んでいた．tok/s（段の平均）も塊を待つ間に下がって塊の終わりで跳ね上がっていた．
// 読み込み中だけ次のように変える（考え中・書き込み中は前のまま．中継とエンジンに聞く回数も前のまま）:
//  - 同じ位置の答え: 起点（位置と測った時刻）を据え置き，中継がまだ答えていることだけを覚える．
//  - 数は起点から塊の速さ（位置が進んだ幅÷間の時間の平均）で進め，次の塊の終わり（前に進んだ幅）の手前で緩めて越えない．
//    幅が分からない間は前と同じく CAP_S 秒分まで．中継の最後の答えから CAP_S 秒で止まる（中継が止まったら走り続けない）．総数は越えない．
//  - 新しい位置が来たら，いま見えている数から新しい線へ滑らかに移る（遅れていれば遅れの大きさに応じて GLIDE_MIN_MS〜GLIDE_MAX_MS で
//    追いつき，進み過ぎていれば速さの SLOW_FRAC 以上を保って線が追いつくのを待つ）．跳ばず，戻らない．
//  - tok/s はエンジンの段の平均を位置が進んだ時にだけ取り，RATE_MS で新しい値へ移す（塊を待つ間の下がりは使わない）．
// 12/02 23:4x（組み直しの後の Edge の試し．UI 4 の筋書き＝エンジンの一歩が中継の 1 秒より短い形で，数がエンジンより遅れ過ぎた）:
//  - 塊の終わりの手前で緩めるのは，一歩進んだ後の位置で同じ答えが続けて 2 回以上返った時（本当に塊を待っている時．その時から．
//    以後その頼みの間はずっと）だけ．読み始めの位置（エンジンの用意の間とどまる）は数えない．それ以外は前と同じく，速さで最後の答えから
//    CAP_S 秒まで進める．
//  - 緩める区間も速さの MIN_FRAC より遅くはしない（塊の終わりに着いたらそこで止まる）．
//  - 塊でない時の速さは前と同じくエンジンの段の平均（1 秒ごとに見える位置は 1 歩と 2 歩の間で揺れるので，その幅からは取らない）．
//  - 追いつく時間は遅れの大きさに応じて（読みの 1 秒分の遅れで 0.125 秒．0.15〜0.6 秒）．総数での頭打ちは追いつきを足した後に掛ける．
// 12/03 00:4x（1202c の組み直しの後の Edge の試し．塊の筋書き・スマホで 317 ms・834 ms 止まった）: ページが中継に聞く時刻と中継の更新が
// 重なると，前と同じ答え（同じ at）が返ってその回は数えられず，塊の間に同じ位置の答えが 1 回しか数えられないことがあった．塊とみなせず，
// 塊でない時の「測った時刻から CAP_S 秒分」の頭打ちで止まっていた．次のように替える:
//  - 塊の見分けは答えの回数でなく，同じ位置が続いた時間（最後の答え − 測った時刻 ≥ STALL_MS）で．
//  - 塊でない時の頭打ちは「最後の答えから CAP_S 秒」（中継が止まった時の安全）と「測った時刻から CAP_S 秒分か一歩の幅の 2 倍の大きい方」．
//    一歩が中継の 1 秒より短い形は前と同じ（CAP_S 秒分の方が大きい）．塊は，まだ塊とみなす前でも一歩の 2 倍まで進む．
//  - 「最後の答えから CAP_S 秒」で止まった後に同じ位置の答えが来たら，止まっていた所から追いついて進む（跳ばない）．止まっていない時は
//    前と同じ（追いつきはそのまま）．
const StageLive = (() => {
  const ORDER = { reading: 1, thinking: 2, writing: 3 };
  const CAP_S = 3.2;        // the relay's answer can be 2 s old when it arrives and the next comes a second later
  // reading: a new position's line is met in GLIDE_PER_S ms for each second of reading the shown count is behind it (GLIDE_MIN_MS..GLIDE_MAX_MS):
  // a small lag goes at once, a whole chunk counts up in 0.6 s (12/02 23:5x: a fixed 0.6 / 0.4 s kept the count a step behind the Edge run's bound)
  const GLIDE_MIN_MS = 150;
  const GLIDE_MAX_MS = 600;
  // (12/03 00:0x: the page that reads the relay just before its tick gets answers a second old, and the reading's first second has no pace:
  // 250 and 150 lagged behind the Edge run's bound; 100 moved more than 250 tokens in a 240 Hz frame.  At most about 17x the pace for a moment)
  const GLIDE_PER_S = 125;
  const SLOW_FRAC = 0.2;    // reading: ahead of a new position's line, the count keeps at least this share of the pace
  const SOFT_FRAC = 0.85;   // reading: the count runs at the pace up to this share of a chunk past the position, then eases to the chunk's end
  const MIN_FRAC = 0.1;     // reading: ... easing no slower than this share of the pace, and stopping at the chunk's end
  // reading: the same position this long (its last answer since it was measured): the engine reads in chunks longer than the relay's second
  // (12/03: by time, not by the answers counted - an answer asked just before the relay's tick is the one before and is not counted)
  const STALL_MS = 1500;
  const RATE_MS = 600;      // reading: the tok/s moves to a new value in this long
  const FRESH_MS = 300;     // a measurement this much before the answer began still counts as its own (the clocks' and the trips' slack)
  const FRAME_MS = typeof SyncFps !== "undefined" ? SyncFps.fxMs : 15;
  const lags = [];          // (Date.now() at the arrival - st.at) of the last 20 answers: for a device whose clock is not the relay's
  let meas = null;          // the last reading: {chat, stage, tok, rate, pace, total, tm (performance.now() of when it was measured), at, run}
  let snapTm = -Infinity;   // when the relay's latest answer was measured (this page's clock)
  let runSeq = 0;           // a reading lower than the one before (same chat, same stage) is another request
  const hints = new Map();  // chat -> this page's answer in progress: {attempt, t0 (when it began), phase, n, last, top}
  const shown = new Map();  // chat -> {key, tok}: the last count shown (it does not go back within one key)
  const binds = new Set();  // {node, fn, born}: the texts moved every frame
  let raf = 0;
  let slot = -1;
  let frameT = null;        // the frame's time while the texts are made (one time for all of them)
  let memo = new Map();     // chat -> {t, v}
  let noted = false;
  const tNow = () => (frameT != null ? frameT : performance.now());

  function notify() {
    if (noted) return;
    noted = true;
    queueMicrotask(() => { noted = false; document.dispatchEvent(new Event("sync-stage")); });
  }

  function onStrata() {
    const st = Store.S.strata;
    const now = performance.now();
    const wall = Date.now();
    let wait = 0;
    if (st && st.online && typeof st.at === "number") {
      const raw = wall - st.at;
      lags.push(raw);
      if (lags.length > 20) lags.shift();
      wait = raw >= -500 && raw <= 3000 ? Math.max(0, raw) : Math.max(0, raw - Math.min(...lags));
    }
    snapTm = now - wait;
    if (st && st.online && st.chat && st.stage && typeof st.stage_tokens === "number"
        && (!meas || meas.at !== st.at || meas.chat !== st.chat || meas.stage !== st.stage)) {
      const same = !!meas && meas.chat === st.chat && meas.stage === st.stage;
      if (same && st.stage_tokens < meas.tok) runSeq++;
      const rate = typeof st.stage_tok_s === "number" && st.stage_tok_s > 0 ? st.stage_tok_s : null;
      let total = null;
      if (st.stage === "reading") {
        const fromPct = st.read_pct > 0 && st.stage_tokens > 0 ? (st.stage_tokens * 100) / st.read_pct : null;
        total = st.prompt_total > 0 && (fromPct == null || Math.abs((100 * st.stage_tokens) / st.prompt_total - st.read_pct) < 0.2)
          ? st.prompt_total : fromPct;
      }
      const prev = same && st.stage === "reading" && meas.run === runSeq ? meas : null;   // this request's reading before
      if (prev && st.stage_tokens === prev.tok) {
        // 12/02 案 B: the same position again (the engine is inside a chunk): the anchor stays; only that the relay still answers is noted
        prev.at = st.at;
        // 12/03: the line held CAP_S after the relay's last answer (it was away) moves on with this answer: what is shown goes on from
        // where it stood and glides onto the line (no jump).  With no hold the line does not move here and the glide is left as it is
        const shownNow = readingAt(prev, now);
        const lineWas = readingLine(prev, now);
        prev.seen = Math.max(prev.seen, now - wait);
        const lineNow = readingLine(prev, now);
        if (lineNow - lineWas > 1) prev.glide = glideOf(shownNow - lineNow, prev.pace, now);
        prev.repeats = (prev.repeats || 0) + 1;
        // the same position again and again after a step (not the reading's first position, which holds while the engine gets ready):
        // the engine reads in chunks longer than the relay's second - from now on ease to the chunk's end (only if the count is not past
        // where the easing begins: the count never goes down)
        if (!prev.chunky && prev.step > 0 && prev.seen - prev.tm >= STALL_MS && readingX(prev, now) <= SOFT_FRAC * prev.step) prev.chunky = true;
        if (prev.total == null) prev.total = total;
      } else if (st.stage === "reading") {
        const tm = now - wait;
        const m = { chat: st.chat, stage: st.stage, tok: st.stage_tokens, total, tm, seen: tm, at: st.at, run: runSeq,
          rate: rate || (prev ? prev.rate : null), pace: null, step: prev ? st.stage_tokens - prev.tok : null, glide: null, rateFrom: null,
          repeats: 0, chunky: !!(prev && prev.chunky) };      // once seen in chunks, this request stays so
        m.pace = m.rate;
        if (prev) {
          // the chunks' pace (the step over the time between the two positions), averaged with the one before, within half and twice the mean.
          // Used in chunks only; otherwise the engine's mean as before (the steps seen once a second jump between one and two steps)
          const dt = (tm - prev.tm) / 1000;
          const r = dt > 0.05 ? m.step / dt : null;
          let p = r == null ? prev.stepPace || m.rate : prev.stepPace ? (prev.stepPace + r) / 2 : r;
          if (p && m.rate) p = Math.min(2 * m.rate, Math.max(0.5 * m.rate, p));
          m.stepPace = p || null;
          m.pace = m.chunky ? m.stepPace : m.rate;
          // what is shown now glides onto the new line (no jump); the tok/s too
          m.glide = glideOf(readingAt(prev, now) - readingLine(m, now), m.pace, now);
          const r0 = rateAt(prev, now);
          if (r0 != null && m.rate != null && r0 !== m.rate) m.rateFrom = { v: r0, t0: now };
        }
        meas = m;
      } else {
        meas = { chat: st.chat, stage: st.stage, tok: st.stage_tokens, rate, total, tm: now - wait, at: st.at, run: runSeq,
          pace: rate || (typeof st.tok_s === "number" && st.tok_s > 0 ? st.tok_s : null) };
      }
    }
    memo = new Map();
    kick();
  }

  // 12/02 案 B: reading.  The line from the anchor: at the pace, until CAP_S after the relay's last answer (and at most CAP_S of the pace,
  // as before); when the engine reads in chunks (chunky), up to the next chunk's end instead (eased past SOFT_FRAC of it, no slower than
  // MIN_FRAC of the pace, stopping there); never past the total
  // what is shown glides onto a line it is off by off (shown - line): behind, in GLIDE_PER_S ms for each second of reading (GLIDE_MIN_MS..
  // GLIDE_MAX_MS); ahead, keeping at least SLOW_FRAC of the pace until the line catches up; on the line, no glide
  function glideOf(off, pace, now) {
    if (off < 0) return { off, t0: now, ms: pace ? Math.min(GLIDE_MAX_MS, Math.max(GLIDE_MIN_MS, (-off / pace) * GLIDE_PER_S)) : GLIDE_MIN_MS };
    if (off > 0) return { off, t0: now, ms: pace ? Math.max(GLIDE_MIN_MS, (2000 * off) / ((1 - SLOW_FRAC) * pace)) : GLIDE_MIN_MS };
    return null;
  }
  function soft(x, s) {
    const a = SOFT_FRAC * s;
    if (x <= a) return x;
    return Math.min(s, Math.max(a + (s - a) * (1 - Math.exp(-(x - a) / (s - a))), a + MIN_FRAC * (x - a)));
  }
  const readingX = (m, t) => (m.pace ? m.pace * Math.max(0, (Math.min(t, m.seen + CAP_S * 1000) - m.tm) / 1000) : 0);
  function readingLine(m, t) {          // (not yet held at the total: the glide below is added first)
    const x = readingX(m, t);
    // not in chunks: until CAP_S after the relay's last answer (x above) and at most CAP_S of the pace or two steps, whichever is more
    // (12/03: CAP_S of the pace alone stopped the count in a chunk not yet seen as one; steps shorter than the relay's second as before)
    return m.tok + (m.chunky && m.step > 0 ? soft(x, m.step) : Math.min(x, Math.max(m.step > 0 ? 2 * m.step : 0, m.pace ? m.pace * CAP_S : 0)));
  }
  // ... and the count shown: the line, plus what is left of the glide from the count shown when this position came, then held at the total
  // (12/02 23:5x: held after the glide, not before - a glide's last bit below the total kept the count a token short of it for its rest)
  function readingAt(m, t) {
    let v = readingLine(m, t);
    const g = m.glide;
    if (g) {
      const u = (t - g.t0) / g.ms;
      if (u < 1) v += g.off * (1 - Math.max(0, u)) ** 2;
    }
    return m.total ? Math.min(v, m.total) : v;
  }
  function rateAt(m, t) {
    const f = m.rateFrom;
    if (!f || m.rate == null) return m.rate;
    const u = (t - f.t0) / RATE_MS;
    if (u >= 1) return m.rate;
    const e = u <= 0 ? 0 : u * u * (3 - 2 * u);
    return f.v + (m.rate - f.v) * e;
  }

  // measured after this answer began (null hint: a chat not open here - all of the relay's answers count)
  const ownTime = (tm, hint) => !hint || tm >= hint.t0 - FRESH_MS;

  // the stage shown for one chat: "reading" | "thinking" | "writing" | null (none known, or an older relay without stages)
  function stageOf(chat) {
    const st = Store.S.strata;
    if (!st || !st.online || !Object.prototype.hasOwnProperty.call(st, "chat")) return null;
    let s = st.chat === chat ? st.stage || null : null;
    const hint = hints.get(chat);
    if (!hint) return s;
    // an answer that has ended: its last stage and count stay (they do not run on) until the relay has an answer measured after the end
    // (strictly after: one measured just before it still says "writing" and would run the count on)
    if (hint.ended) {
      if (snapTm >= hint.ended + 100 || performance.now() - hint.ended > 5000) { hints.delete(chat); shown.delete(chat); notify(); return s; }
      return hint.top;
    }
    // the open chat: of the relay only a reading measured after this answer began (thinking and writing come by the stream first)
    if (s !== "reading" || !ownTime(snapTm, hint)) s = null;
    if (hint.phase) s = hint.phase;                   // the answer's own stream, once it has begun
    if (hint.top && (!s || ORDER[s] < ORDER[hint.top])) s = hint.top;   // never back within one answer
    if (s && s !== hint.top) { hint.top = s; notify(); }
    return s;
  }

  // {stage, tok, rate, pct} for one chat now (null: no stage)
  function view(chat) {
    const t = tNow();
    const hit = memo.get(chat);
    if (hit && hit.t === t) return hit.v;
    const stage = stageOf(chat);
    const done = hints.get(chat);
    if (done && done.ended && done.frozen && stage === done.top) { memo.set(chat, { t, v: done.frozen }); return done.frozen; }   // as it ended
    let v = null;
    if (stage) {
      const st = Store.S.strata;
      const hint = hints.get(chat);
      const m = meas && meas.chat === chat && meas.stage === stage && ownTime(meas.tm, hint) ? meas : null;
      let tok = null;
      if (m && stage === "reading") {
        tok = readingAt(m, t);                        // 12/02 案 B: the chunks' line (above)
      } else if (m) {
        // thinking / writing on the open chat: only as far as its stream has come (the frame the last piece arrived in)
        const upto = hint && hint.phase === stage ? Math.min(t, Math.max(hint.last, m.tm)) : t;
        tok = m.tok + (m.pace ? m.pace * Math.min(CAP_S, Math.max(0, (upto - m.tm) / 1000)) : 0);
        if (m.total) tok = Math.min(tok, m.total);
      } else if (hint && hint.phase === stage) {
        tok = hint.n;                                 // the relay has not seen this stage yet: the stream's own count
      }
      if (tok != null) {
        const key = `${stage}|${hint ? hint.attempt : ""}|${m ? m.run : runSeq}`;
        const was = shown.get(chat);
        if (was && was.key === key && tok < was.tok) tok = was.tok;
        shown.set(chat, { key, tok });
        tok = Math.floor(tok);
      }
      let pct = null;
      if (stage === "reading") {
        if (m && m.total && tok != null) pct = Math.min(tok >= m.total ? 100 : 99, Math.floor((100 * tok) / m.total));
        else if (st && st.chat === chat && st.read_pct != null) pct = Math.floor(st.read_pct);
      }
      v = { stage, tok, rate: m ? (stage === "reading" ? rateAt(m, t) : m.rate) : null, pct };
    }
    memo.set(chat, { t, v });
    return v;
  }

  // {label: "考え中", nums: "1,234tok 57tok/s"} (the chat screen puts them in two places), or null
  function parts(v) {
    if (!v) return null;
    const tok = v.tok != null ? `${fmtN(v.tok)}tok` : "";
    const rate = v.rate ? `${fmtN(Math.round(v.rate))}tok/s` : "";
    if (v.stage === "reading") return { label: tr("Reading"), nums: [v.pct != null ? `${v.pct}%` : "", tok, rate].filter(Boolean).join(" ") };
    return { label: v.stage === "thinking" ? tr("Thinking") : tr("Writing"), nums: [tok, rate].filter(Boolean).join(" ") };
  }

  // the open chat's answer: begin(attempt) when it starts, chunk(kind, count) for each piece ("reasoning" | "text" | "tool"), end
  function begin(chat, attempt) {
    hints.set(chat, { attempt, t0: performance.now(), phase: null, n: 0, last: 0, top: null });
    shown.delete(chat);
    memo = new Map();
    notify();
    kick();
  }
  function chunk(chat, kind, count = 1) {
    const hint = hints.get(chat);
    if (!hint) return;
    const phase = kind === "reasoning" ? "thinking" : "writing";
    if (!hint.phase || ORDER[phase] > ORDER[hint.phase]) { hint.phase = phase; hint.n = 0; notify(); }
    if (hint.phase === phase) { hint.n += count; hint.last = performance.now(); }
    memo = new Map();
    kick();
  }
  // the answer has ended (its message came, or it was dropped): its count stops where it was (the relay's answers are up to 2 s late
  // and would run it on past the real end); stageOf lets it go once the relay has an answer measured after the end
  function end(chat, attempt) {
    const hint = hints.get(chat);
    if (!hint || hint.attempt !== attempt || hint.ended) return;
    memo = new Map();
    if (!hint.top) { hints.delete(chat); shown.delete(chat); notify(); kick(); return; }
    hint.frozen = view(chat);          // the stage and numbers shown when it ended: they stay as they are
    hint.ended = performance.now();
    memo = new Map();
    kick();
  }

  // a text that follows the numbers: fn(t) -> the text; set only when it changes
  function bind(node, fn) {
    binds.add({ node, fn, born: performance.now() });
    kick();
    return node;
  }
  function moving() {
    const st = Store.S.strata;
    if (st && st.online && st.stage) return true;
    for (const h of hints.values()) if (h.phase || h.top) return true;
    return false;
  }
  function kick() { if (!raf && binds.size && !document.hidden) raf = requestAnimationFrame(frame); }
  function frame(t) {
    raf = 0;
    if (document.hidden) return;
    const s = FRAME_MS > 0 ? Math.floor(t / FRAME_MS) : t;
    let did = false;
    if (s !== slot) {
      slot = s;
      did = true;
      frameT = t;
      try {
        for (const b of binds) {
          if (!b.node.isConnected) { if (t - b.born > 1000) binds.delete(b); continue; }
          const text = b.fn(t);
          if (b.node.textContent !== text) b.node.textContent = text;
        }
      } finally { frameT = null; }
    }
    // on while a stage moves; once it stops, one more round so the texts show where it stopped
    if (binds.size && (moving() || !did)) raf = requestAnimationFrame(frame);
  }

  Store.on((topic) => { if (topic === "strata") onStrata(); });
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => { if (!document.hidden) kick(); });
  return { stageOf, view, parts, begin, chunk, end, bind, _test: { hints, get meas() { return meas; }, binds } };
})();

// 0.2.0（11/27 本人の頼み ④⑤）: the stage line "読み込み中 〇% 〇tok 〇tok/s" / "考え中 〇tok 〇tok/s" / "書き込み中 〇tok 〇tok/s".
// tok/s is the mean since the stage began (the relay's stage_tok_s; reading: the tokens newly read / s), not the moment's.
// null when the relay is older (no stage fields) or Strata works for no known chat.  12/02: the stage and numbers of StageLive (above).
// {label: "考え中", nums: "1,234tok 57tok/s"} (the chat screen puts them in two places), or null
function stageParts(st) {
  if (!st || !st.online || !st.chat) return null;
  return StageLive.parts(StageLive.view(st.chat));
}
function stageText(st) {
  const p = stageParts(st);
  return p ? `${p.label} ${p.nums}`.trim() : null;
}

function strataPill() {
  const st = Store.S.strata;
  // 11/16: until the first state arrives (Store.S.strata is still empty) show no pill: "stopped" here was wrong when Strata was running
  if (!st) return h("span", { class: "pill hidden", "aria-hidden": "true" });
  let cls = "off";
  let text = tr("Strata stopped");
  const stage = stageText(st);
  let moving = false;
  if (strataJobRunning()) {
    cls = "busy";
    text = st.job.kind === "start" ? tr("Strata starting") : tr("Strata stopping");
  } else if (stage) {
    cls = "busy";
    text = stage;
    moving = true;    // 12/02: its numbers move every frame (StageLive)
  } else if (st && st.online) {
    if (st.state === "generating") {
      cls = "busy";
      if (st.phase === "thinking") {
        text = tr("Thinking {0} tokens", [fmtN(st.generated || 0)]);
        if (st.tok_s) text += ` · ${Math.round(st.tok_s)} tok/s`;
      } else {
        const what = /tool call/.test(st.phase || "") ? tr("Writing") : tr("Generating");
        text = st.tok_s ? `${what} ${Math.round(st.tok_s)} tok/s` : what;
      }
    } else if (st.state === "reading") {
      cls = "busy";
      text = st.prompt_total ? tr("Reading {0}%", [Math.round((100 * (st.prompt_read || 0)) / st.prompt_total)]) : tr("Reading…");
    } else if (st.state === "unloaded") {
      text = tr("Strata getting ready");
    } else {
      cls = "idle";
      text = tr("Strata idle");
    }
  }
  const label = h("span", { class: "pill-text" }, text);
  if (moving) StageLive.bind(label, () => stageText(Store.S.strata) || text);
  return h("span", { class: `pill ${cls}` }, h("span", { class: "dot" }), label);
}

// The tokens thought so far, for the "考え中" line of one session. Strata reports only the request it is working on,
// so the count is shown only while this session is the one running (with two at once it could be the other's).
function thinkingCount(sessionId) {
  const st = Store.S.strata;
  // 0.2.0（11/27 ⑨）: the relay now says which chat Strata works for (st.chat): the count shows on that chat, a subagent too.
  // Before, two running chats (a parent waiting on its subagent) hid it everywhere.
  if (st && Object.prototype.hasOwnProperty.call(st, "chat")) {
    if (!st.online || st.chat !== sessionId || st.stage !== "thinking") return "";
    return tr("{0} tokens", [fmtN(st.stage_tokens || 0)]);
  }
  if (!st || !st.online || st.state !== "generating" || st.phase !== "thinking" || !st.generated) return "";
  const running = Store.runningAll(); // 11/2: subagents count too (a parent waiting on one is "running" as well)
  if (running.length !== 1 || running[0].sessionId !== sessionId) return "";
  return tr("{0} tokens", [fmtN(st.generated)]);
}

// --- 11/2: the pill jumps to the session Strata is writing for (a subagent's too) ---
function strataBusy() {
  const st = Store.S.strata;
  return !!(st && st.online && !strataJobRunning() && (st.state === "generating" || st.state === "reading"));
}

// Is this session's answer streaming now? Its session/follow opens with the attempt in progress: the one Strata writes
// for has text, thinking or a tool call in it; one still waiting its turn (the 8081 proxy queues them) has none yet.
// "writing" | "waiting" | "idle" | null (no answer in time)
function probeStreaming(s, ms = 2500) {
  return new Promise((resolve) => {
    let stop = null;
    let done = false;
    const finish = (v) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (stop) stop();
      resolve(v);
    };
    const timer = setTimeout(() => finish(null), ms);
    const address = Store.isChild(s.sessionId)
      ? { kind: "subagent", parentSessionId: s.parentSessionId, childSessionId: s.sessionId, mode: "unknown" }
      : { kind: "session", sessionId: s.sessionId };
    stop = Api.mux.open("session/follow", { request: { address, assistantStream: true, maxMessages: 1 } }, {
      item: (f) => {
        if (f.type !== "snapshot") return;
        const a = f.assistantStream && f.assistantStream.activeAttempt;
        if (!a) return finish("idle");
        const moved = (a.stream || []).some((r) => r.type === "chunk"
          || ((r.type === "text-chunks" || r.type === "reasoning-chunks") && (r.texts || []).some(Boolean)));
        finish(moved ? "writing" : "waiting");
      },
      error: () => finish(null),
    });
    if (done && stop) stop();
  });
}

// the conversation at the top of a subagent's line, for "親: …"
function topOf(id) {
  let cur = id;
  for (let i = 0; i < 8 && Store.isChild(cur); i++) cur = Store.S.children.get(cur).parentSessionId;
  return cur;
}

let jumping = false;
async function jumpToWriting(go) {
  if (jumping) return;
  const all = Store.runningAll();
  // a parent waiting on its subagents is "running" too: the ones with no running subagent are the candidates
  let cands = all.filter((s) => !all.some((c) => c.parentSessionId === s.sessionId));
  if (!cands.length) cands = all;
  if (!cands.length) { openStrataSheet(); return; }
  if (cands.length === 1) { go(Store.routeOf(cands[0].sessionId)); return; }
  jumping = true;
  const slow = setTimeout(() => toast(tr("Looking for the session being written…")), 400);
  let probe;
  try {
    probe = await Promise.all(cands.slice(0, 16).map((s) => probeStreaming(s)));
  } finally {
    clearTimeout(slow);
    jumping = false;
  }
  const writing = cands.filter((s, i) => probe[i] === "writing");
  if (writing.length === 1) { go(Store.routeOf(writing[0].sessionId)); return; }
  openRunningSheet(go, cands, probe);
}

// More than one could be the one (Strata still reading the prompt, or the probe did not answer): let the user pick.
function openRunningSheet(go, cands, probe) {
  const rank = { writing: 0, waiting: 1, idle: 3 };
  const rows = cands.map((s, i) => ({ s, p: probe[i] })).sort((a, b) => (rank[a.p] ?? 2) - (rank[b.p] ?? 2)).map(({ s, p }) => {
    const child = Store.isChild(s.sessionId);
    const name = child ? Store.subLabel(s.sessionId) || tr("Subagent") : Store.title(s.sessionId);
    const state = p === "writing" ? tr("Writing") : p === "waiting" ? tr("Waiting its turn") : tr("Running");
    return h("button", { class: "sheet-item with-icon run-pick", type: "button", onclick: () => { sh.close(true); go(Store.routeOf(s.sessionId)); } },
      icon(child ? "tool" : "code"),
      h("span", { class: "run-pick-text" }, h("span", { class: "run-pick-name" }, name),
        child ? h("span", { class: "run-pick-parent muted small" }, tr("Parent: {0}", [Store.title(topOf(s.sessionId))])) : null),
      h("span", { class: `run-pick-state${p === "writing" ? " on" : ""}` }, state));
  });
  const sh = openSheet([h("div", { class: "sheet-title" }, tr("Running sessions")), ...rows,
    sheetItem("power", tr("Start / stop Strata"), () => { sh.close(true); openStrataSheet(); })]);
}

// 0.2.0（11/27 本人の頼み ③）: the pill always opens one sheet: the chats that run or wait their turn - a parent with a running
// subagent too (before, a parent with a running subagent was left out of the list), its subagents under it - each row opens its chat;
// below them, the button to the Strata sheet (start / stop, the models).  Which chat Strata works for and which wait come from the
// relay (st.chat, st.waiting); an older relay leaves them out and the rows say "running".
function openStatusSheet(go) {
  // 11/27 (the real check's photo 34): the sheet follows Strata's state while it is open (before, its texts were those of the moment it
  // opened, and said "書き込み中" after the pill had gone back to "待機").  The rows are made again only when which chats are listed, their
  // order, depth or names change; otherwise only each row's state text is set, so a tap on a row is not lost to a redraw every second.
  const box = h("div", { class: "status-rows" });
  let lastKey = null;
  let spans = new Map();          // sessionId -> the row's state span
  // 12/02: the state of a row now (the running chat's numbers move every frame: StageLive)
  const stateNow = (id) => {
    const st = Store.S.strata || {};
    const waiting = Array.isArray(st.waiting) ? st.waiting : [];
    return id === st.chat ? stageText(st) || tr("Running") : waiting.includes(id) ? tr("Waiting its turn") : tr("Running");
  };
  const build = () => {
    const st = Store.S.strata || {};
    const waiting = Array.isArray(st.waiting) ? st.waiting : [];
    const all = [...Store.runningAll()];
    const ids = new Set(all.map((s) => s.sessionId));
    for (const id of [st.chat, ...waiting]) {
      if (!id || ids.has(id)) continue;
      const s = Store.S.sessions.get(id) || Store.S.children.get(id);
      if (s) { all.push(s); ids.add(id); }
    }
    const own = (id) => (id === st.chat ? 0 : waiting.includes(id) ? 1 + waiting.indexOf(id) / 1000 : 2);
    const kids = new Map();
    for (const s of all) {
      const p = s.parentSessionId;
      if (p && ids.has(p) && p !== s.sessionId) { if (!kids.has(p)) kids.set(p, []); kids.get(p).push(s); }
    }
    const rankOf = (s, d = 0) => Math.min(own(s.sessionId), ...(d > 8 ? [] : (kids.get(s.sessionId) || []).map((c) => rankOf(c, d + 1))));
    const stateOf = stateNow;
    const order = [];
    const seen = new Set();
    const walk = (s, d) => {
      if (seen.has(s.sessionId) || d > 8) return;
      seen.add(s.sessionId);
      const child = Store.isChild(s.sessionId);
      order.push({ s, d, child, name: child ? Store.subLabel(s.sessionId) || tr("Subagent") : Store.title(s.sessionId) });
      for (const c of (kids.get(s.sessionId) || []).slice().sort((a, b) => rankOf(a) - rankOf(b))) walk(c, d + 1);
    };
    for (const r of all.filter((s) => !(s.parentSessionId && ids.has(s.parentSessionId))).sort((a, b) => rankOf(a) - rankOf(b))) walk(r, 0);
    const stop = stopText(st.last_stop);
    const key = JSON.stringify([order.map((o) => [o.s.sessionId, o.d, o.name]), stop]);
    if (key !== lastKey) {
      lastKey = key;
      spans = new Map();
      const rows = order.map(({ s, d, child, name }) => {
        const span = h("span", { class: "run-pick-state" });
        spans.set(s.sessionId, span);
        StageLive.bind(span, () => stateNow(s.sessionId));
        return h("button", { class: `sheet-item with-icon run-pick${d ? ` run-pick-d${Math.min(d, 3)}` : ""}`, type: "button",
          onclick: () => { sh.close(true); go(Store.routeOf(s.sessionId)); } },
          icon(child ? "tool" : "code"),
          h("span", { class: "run-pick-text" }, h("span", { class: "run-pick-name" }, name)),
          span);
      });
      box.replaceChildren(...(rows.length ? rows : [h("div", { class: "sheet-note muted" }, tr("No sessions are running"))]),
        ...(stop ? [h("div", { class: "sheet-note stop-note" }, tr("Stop since this start: {0}", [stop]))] : []));
    }
    for (const [id, span] of spans) {
      const t = stateOf(id);
      if (span.textContent !== t) span.textContent = t;
      span.classList.toggle("on", id === st.chat);
    }
  };
  const off = Store.on((topic) => { if (topic === "strata" || topic === "sessions") build(); });
  const sh = openSheet([h("div", { class: "sheet-title" }, tr("Running sessions")), box,
    sheetItem("power", tr("Start / stop Strata"), () => { sh.close(true); openStrataSheet(); })], { onClose: () => off() });
  build();
}

// 0.2.0（11/27 P5，本人 OK 17:0x）: why the engine last stopped itself since the launcher's last start (/m/strata's last_stop, from the
// engine's "strata stop: <code> | <detail>" line).  The words are the page's own (the same as the launcher's stop_reason.py);
// a code this page does not know (one added later) gets the plain words.  null: no stop since that start.
const STOP_WORDS = {
  "no-progress": "The engine stopped because processing stopped making progress.",
  "vram-full-stall": "The engine stopped because the VRAM was full and processing stopped making progress. Close other apps that use VRAM.",
  "gpu-copy-failed": "The engine stopped because data could not be sent to the GPU.",
};
function stopText(s) {
  if (!s || typeof s.code !== "string" || !s.code) return null;
  return tr(STOP_WORDS[s.code] || "The engine stopped.");
}

// 0.2.0（11/27 本人の頼み ⑦）: on a phone (one screen at a time) the pill stays on every screen that has a place for it: on the list where
// the list's own pill is (that one keeps its room, unseen), on a chat just under its top bar on the left.  When the screens slide, the
// pill glides to its new place in step with the slide (0.32 s; transform and opacity only, set once - no per-frame JS), and fades out
// on a screen without a place (new chat, archive, search).  Reduced motion: it jumps.  Wide layouts keep the list's own pill.
const PillFloat = (() => {
  let el = null;
  const phone = () => document.documentElement.dataset.layout === "phone";
  function anchor() {
    const app = document.getElementById("app");
    const screens = app ? [...app.children].filter((x) => x.classList.contains("screen")) : [];
    const scr = screens[screens.length - 1];      // the screen coming in is appended last
    if (!scr) return null;
    const base = scr.getBoundingClientRect();     // (the slide only moves it sideways: the place inside it is the final place)
    if (scr.classList.contains("list") && !scr.classList.contains("searching")) {
      const slot = scr.querySelector(".pill-slot");
      if (!slot || !slot.offsetParent) return null;
      const r = slot.getBoundingClientRect();
      return { x: r.left - base.left, y: r.top - base.top };
    }
    if (scr.classList.contains("chat")) {   // in the header, under the title (the header's background keeps the messages clear)
      const slot = scr.querySelector(".chat-pill-slot");
      if (!slot || !slot.offsetParent) return null;
      const r = slot.getBoundingClientRect();
      return { x: r.left - base.left, y: r.top - base.top };
    }
    return null;
  }
  function draw() { if (el) el.replaceChildren(strataPill()); }
  function place(animate) {
    const root = document.documentElement;
    if (!phone() || !Store.S.strata) {
      if (el) { el.remove(); el = null; }
      root.classList.remove("pill-float-on");
      return;
    }
    if (!el) {
      el = h("button", { class: "pill-float", type: "button", "aria-label": tr("Strata status (the running sessions)"),
        onclick: () => openStatusSheet((x) => (window.dshRoute ? dshRoute.go(x) : (location.hash = x))) });
      document.body.append(el);
      animate = false;
    }
    root.classList.add("pill-float-on");
    draw();
    const a = anchor();
    el.classList.toggle("animate", !!animate && !reducedMotion());
    if (!a) { el.classList.add("away"); return; }
    el.classList.remove("away");
    el.style.transform = `translate(${Math.round(a.x)}px, ${Math.round(a.y)}px)`;
  }
  const later = (animate) => requestAnimationFrame(() => place(animate));   // after app.js has put the new screen in
  if (typeof window !== "undefined") {
    window.addEventListener("hashchange", () => later(true));
    window.addEventListener("resize", () => later(false));
  }
  if (typeof document !== "undefined") {
    document.addEventListener("dsh:layout", () => later(false));
    document.addEventListener("click", (e) => { if (e.target.closest && e.target.closest(".icon-btn, .searchbar")) setTimeout(() => later(true), 40); }, true);
  }
  // what is above the list's pill can come and go (the "connecting" banner, a reload of the list): follow its place - but never in the
  // middle of a slide (two screens on stage), where the glide is already on its way to the right place
  let pending = 0;
  const follow = () => {
    if (!el || pending) return;
    pending = requestAnimationFrame(() => {
      pending = 0;
      const app = document.getElementById("app");
      if (app && [...app.children].filter((x) => x.classList.contains("screen")).length === 1) place(false);
    });
  };
  Store.on((topic) => {
    if (topic === "strata") { if (!el) later(false); else draw(); }
    follow();
  });
  if (typeof window !== "undefined") window.addEventListener("load", () => later(false));
  return { place: later };
})();

// 0.2.0（11/27 本人の頼み ⑪）: a chat's token totals - 入力トークン（うちキャッシュ）・出力トークン・平均 prefill・平均 decode - counted per
// chat by the relay (GET /m/strata/usage; the counting began with 0.2.0).  A main chat shows the total of all, then itself and each of
// its subagents; a subagent shows only its own.  Used by the chat's ⋮ menu (a sheet) and the PC's side panel (always, every 5 s).
function usageIds(sessionId) {
  if (Store.isChild(sessionId)) return [sessionId];
  const out = [sessionId];
  const walk = (id, d) => {
    if (d > 8) return;
    for (const c of Store.childrenOf(id)) if (!out.includes(c.sessionId)) { out.push(c.sessionId); walk(c.sessionId, d + 1); }
  };
  walk(sessionId, 0);
  return out.slice(0, 64);
}
function usageBlock(name, u) {
  const n = (x) => fmtN(Math.round(x || 0));
  const rate = (x) => (x ? n(x) : "—");
  return h("div", { class: "usage-block" },
    name ? h("div", { class: "usage-name" }, name) : null,
    h("div", { class: "usage-line" }, tr("Input {0}tok (cached {1}tok)", [n(u.input), n(u.cached)])),
    h("div", { class: "usage-line" }, tr("Output {0}tok", [n(u.output)])),
    h("div", { class: "usage-line muted" }, `${tr("Mean prefill {0}tok/s", [rate(u.prefill_tok_s)])} · ${tr("Mean decode {0}tok/s", [rate(u.decode_tok_s)])}`));
}
async function usageView(sessionId) {
  const ids = usageIds(sessionId);
  let b = null;
  try {
    const r = await fetch(`/m/strata/usage?chats=${ids.map(encodeURIComponent).join(",")}`, { headers: { "x-dsh-mobile": "1" }, credentials: "same-origin", cache: "no-store" });
    b = r.ok ? await r.json() : null;
  } catch { /* below */ }
  if (!b || typeof b.chats !== "object") return [h("div", { class: "muted small" }, tr("Could not read the token totals."))];
  const known = ids.filter((id) => b.chats[id]);
  if (!known.length) return [h("div", { class: "muted small" }, tr("No records yet. Counting began with 0.2.0."))];
  if (ids.length === 1) return [usageBlock(null, b.chats[ids[0]])];
  const nameOf = (id) => (id === sessionId ? tr("This chat") : Store.subLabel(id) || tr("Subagent"));
  return [usageBlock(tr("Total"), b.sum || {}), ...known.map((id) => usageBlock(nameOf(id), b.chats[id]))];
}
function openUsageSheet(sessionId) {
  const body = h("div", { class: "usage" });
  openSheet([h("div", { class: "sheet-title" }, tr("Token totals")), body]);
  usageView(sessionId).then((els) => body.replaceChildren(...els));
}

// --- starting and stopping ---
async function strataControl(action, query = "") {
  let r;
  try {
    r = await fetch(`/m/strata/${action}${query}`, { method: "POST", headers: { "x-dsh-mobile": "1" }, credentials: "same-origin", cache: "no-store" });
  } catch {
    throw new Error(tr("Cannot reach the PC"));
  }
  let body = {};
  try { body = await r.json(); } catch { /* not JSON */ }
  if (!r.ok || !body.ok) throw new Error(body.error || tr("Failed (HTTP {0})", [r.status]));
  return body;
}

// 11/9: 起動の設定は 2 つ．"syncm" = Sync-M（いつもの，品質が高い），"syncs" = Sync-S（decode が速い代わりに品質が下がる）．
// どちらも tail skip あり（11/9 夜から）・画像を読める（画像の読み取りは画像が来たときだけ起動）ので，画像のあり・なしは選ばない
// 11/15: モデルは中継の一覧（GET /m/models．中継の models/models.json）から選ぶ．手元に無いものはここからダウンロードできる．
// 一覧を出さない古い中継（404）のときは，前の 2 つのボタン（Sync-M・Sync-S）に戻る．
const STRATA_PRESETS = DSH_CONFIG.strataPresets;
// 最後に読んだ /m/models の答え（Strata の欄を開いている間だけ読み直す）．legacy: 中継が一覧を出さない
const Models = { list: null, legacy: false, error: null };

// 動いている Strata の設定の名前（/metrics のモデル名から）．11/15: 欄で選んで起動したなら tail skip も（例「Sync-S · R4」）
function strataPresetName(model, row) {
  let name = model || "";
  // 11/16 夜 本人: Sync-XS だけ「qwen3.8-flash-next-sync-xs」と長い小文字で出ていた（前は sync-m・sync-s だけを見ていた）．
  // 名乗りの最後の「sync-<名前>」から，ほかの物と同じ「Sync-XS」の形に（config.js の strataPresets に名前があればそれ）
  const pm = /sync-([a-z]+)$/i.exec(model || "");
  if (pm) name = STRATA_PRESETS["sync" + pm[1].toLowerCase()] || `Sync-${pm[1].toUpperCase()}`;
  // 12/04 エンジン 3（Melc．管理の決め 17:27 の B の 4）: 「sync-<名前>」で終わらない名乗り（Melc-L は melc-l）は，中継が一覧の行の
  // match で見分けた行（/m/strata の model_row）の名前．Sync は上のまま
  else if (row && row.name) name = row.name;
  const run = Models.list && Models.list.running;
  return run && run.r ? `${name} · R${run.r}` : name;
}

const GIB = 1024 ** 3;
const fmtGiB = (b) => `${I18n.num(Math.round((b / GIB) * 10) / 10)} GiB`;
const fmtSpeed = (bps) => (bps ? `${I18n.num(Math.round(bps / 1e6))} MB/s` : "");
function fmtLeft(s) {
  if (s == null || !isFinite(s)) return "";
  if (s < 60) return tr("{0} s left", [Math.max(1, Math.round(s))]);
  if (s < 3600) return tr("{0} min left", [Math.round(s / 60)]);
  return tr("{0} h {1} min left", [Math.floor(s / 3600), Math.round((s % 3600) / 60)]);
}
const modelDesc = (m) => (m.description && (m.description[I18n.lang] || m.description.en)) || "";
const modelOf = (id) => ((Models.list && Models.list.models) || []).find((m) => m.id === id) || null;
const DL_ACTIVE = ["starting", "downloading", "verifying"];
const dlActive = (m) => !!(m && m.download && DL_ACTIVE.includes(m.download.state));
const engineModelReady = (m) => !!m && !m.pending && m.local.complete && !dlActive(m) && !queueOf(m.id) && !m.shared_missing?.length;

// 11/17 W1 (D, E): the waiting list (L.queue = [{id, name, kind: "model"|"shared", active}], the one running first). A download
// press puts the model on it together with the shared parts it lacks; the relay fetches them one after another.
const queueOf = (id) => ((Models.list && Models.list.queue) || []).find((q) => q.id === id) || null;
// how many models are ahead of this one on the list (the running one counts)
function modelsAhead(id) {
  const qs = (Models.list && Models.list.queue) || [];
  return qs.slice(0, Math.max(0, qs.findIndex((q) => q.id === id))).filter((q) => q.kind === "model").length;
}
function progressText(d) {
  if (d.state === "starting") return [0, tr("Getting ready…")];
  if (d.state === "verifying" && d.verify) {
    const pct = d.verify.total_bytes ? Math.floor((100 * d.verify.done_bytes) / d.verify.total_bytes) : 0;
    return [pct, tr("Checking the files {0}%", [pct])];
  }
  const pct = d.total_bytes ? Math.floor((100 * (d.done_bytes || 0)) / d.total_bytes) : 0;
  const parts = [`${pct}%`, fmtGiB(d.done_bytes || 0) + " / " + fmtGiB(d.total_bytes || 0), fmtSpeed(d.speed_bps), fmtLeft(d.eta_s)].filter(Boolean);
  return [pct, parts.join(" · ")];
}
// The text for a download that failed: a private repository says what to do (the token is put in from a terminal; there is no field)
const dlFailText = (d) => (d.error_kind === "auth" ? tr("This is a private repository. Enter the token in a terminal.") : d.error);
// The shared parts as one row (the page has no row of their own for each): the one being fetched with its progress, how many
// wait, or why the last try failed. null when there is nothing to show. reg(fill, text) lets a caller update the progress in place.
function sharedRow(L, onStop, reg) {
  const qs = (L.queue || []).filter((q) => q.kind === "shared");
  const bad = (L.shared || []).find((x) => !x.local.complete && x.download && x.download.state === "failed" && x.download.error && !qs.some((q) => q.id === x.id));
  if (!qs.length && !bad) return null;
  const lines = [];
  const acts = [];
  const cur = qs.find((q) => q.active);
  const d = cur && (L.shared || []).find((x) => x.id === cur.id);
  if (cur && d && d.download) {
    const [pct, text] = progressText(d.download);
    const fill = h("div", { class: "ctx-fill" });
    fill.style.width = `${pct}%`;
    const t = h("div", { class: "msel-note dl-text" }, text);
    if (reg) reg(fill, t);
    lines.push(h("div", { class: "msel-note" }, tr("Downloading {0} of {1}", [qs.indexOf(cur) + 1, qs.length])), h("div", { class: "ctx-bar dl-bar" }, fill), t);
  } else if (qs.length) {
    lines.push(h("div", { class: "msel-note" }, tr("Waiting to download")));
  }
  if (qs.length) acts.push(h("button", { class: "btn slim ghost", type: "button", onclick: onStop }, tr("Stop the download")));
  if (bad) lines.push(h("div", { class: "msel-note fit-warn" }, dlFailText(bad.download)));
  return h("div", { class: "msel-item strata-model" }, h("div", { class: "msel-text" },
    h("div", { class: "msel-name" }, tr("Shared parts")), lines, acts.length ? h("div", { class: "model-acts" }, acts) : null));
}
// stops the shared parts on the list (the waiting ones first, then the running one)
async function stopSharedParts() {
  const qs = ((Models.list && Models.list.queue) || []).filter((q) => q.kind === "shared");
  for (const q of [...qs].sort((a, b) => Number(a.active) - Number(b.active))) await modelsPost("cancel", q.id);
}

async function modelsPost(action, id) {
  let r;
  try {
    r = await fetch(`/m/models/${action}?id=${encodeURIComponent(id)}`, { method: "POST", headers: { "x-dsh-mobile": "1" }, credentials: "same-origin", cache: "no-store" });
  } catch {
    throw new Error(tr("Cannot reach the PC"));
  }
  let body = {};
  try { body = await r.json(); } catch { /* not JSON */ }
  if (!r.ok || !body.ok) throw new Error(body.error || tr("Failed (HTTP {0})", [r.status]));
  return body;
}

async function loadModels() {
  try {
    const r = await fetch("/m/models", { cache: "no-store" });
    if (r.status === 404) { Models.legacy = true; Models.list = null; Models.error = null; return; }
    const b = await r.json();
    if (r.ok && b.ok) { Models.list = b; Models.legacy = false; Models.error = null; } else Models.error = b.error || tr("Failed (HTTP {0})", [r.status]);
  } catch {
    Models.error = tr("Cannot reach the PC");
  }
}

// A conversation running, or Strata working, gets a warning first (stopping ends that work with an error).
async function confirmStop(title, okLabel) {
  const running = [...Store.S.sessions.values()].filter((s) => s.running).length;
  const st = Store.S.strata;
  const busy = st && st.online && (st.state === "reading" || st.state === "generating");
  if (!running && !busy) return true;
  return confirmSheet({
    title,
    message: (running ? trp("{0} conversation is running.", "{0} conversations are running.", running) : tr("Strata is processing now."))
      + tr(" Stopping ends that work."),
    okLabel, danger: true,
  });
}

// Unity running, or Unity work another session announced, gets a warning that can be overridden.
// 11/15: opts = {model, r, restart, name}: the model of the list, its tail skip, and "stop the running one first".
async function startStrata(preset = "syncm", opts = null) {
  const g = await strataControl("guard");
  const lines = [];
  if (g.unityRunning) lines.push(tr("• Unity (Unity.exe) is running."));
  for (const a of g.announced || []) lines.push(tr("• {0}: {1}", [a.who, a.note]));
  if (lines.length) {
    const ok = await confirmSheet({
      title: tr("This may clash with Unity work"),
      message: `${lines.join("\n")}\n\n${DSH_CONFIG.strataRamGiB
        ? tr("Starting uses about {0} GiB of RAM. A Unity build becomes much slower.", [DSH_CONFIG.strataRamGiB])
        : tr("Starting uses a lot of RAM. A Unity build becomes much slower.")}`,
      okLabel: tr("Start anyway"), danger: true,
    });
    if (!ok) return;
  }
  const p = preset === "syncs" ? "syncs" : "syncm";
  if (opts && opts.model) {
    if (opts.restart && !(await confirmStop(tr("Strata is busy. Switch anyway?"), tr("Yes, switch")))) return;
    // preset= too: a relay older than 11/15 reads only that (and starts the same pack with its own tail skip)
    const q = new URLSearchParams({ model: opts.model });
    if (opts.r != null && !inklingId(opts.model)) q.set("r", opts.r);
    if (opts.restart) q.set("restart", "1");
    if (!inklingId(opts.model)) { q.set("preset", p); q.set("mode", "vision"); }
    await strataControl("start", `?${q}`);
    toast(opts.restart ? tr("Switching Strata to {0} (1–2 min)", [opts.name]) : tr("Starting Strata with {0} (1–2 min)", [opts.name]));
    await Store.refreshStrata();
    return;
  }
  // mode=vision: 11/9 より前の中継（preset を読まない）でも，古い画像なしの設定ではなく Sync-M で起動するように
  await strataControl("start", `?preset=${p}&mode=vision`);
  toast(tr("Starting Strata with {0} (1–2 min)", [STRATA_PRESETS[p]]));
  await Store.refreshStrata();
}

async function stopStrata() {
  if (!(await confirmStop(tr("Stop Strata while it is working?"), tr("Yes, stop")))) return;
  await strataControl("stop");
  toast(tr("Stopping Strata"));
  await Store.refreshStrata();
}

// What runs now, from Strata's own state (polled every 1-3 s, fresher than the last list): the model whose name matches,
// and the tail skip it was started with (the relay's record of the last start, when that start was this model).
function liveRunning() {
  const L = Models.list;
  const running = runningChatModel();
  if (!L?.models || !running) return null;
  // Catalog patterns for Inkling are shared across variants; only an exact match identifies one.
  const m = L.models.find((x) => x.id.toLowerCase() === running.toLowerCase()) ||
    L.models.find((x) => {
      if (x.engine || inklingId(x.id)) return false;
      try { return new RegExp(x.match || x.id, "i").test(running); } catch { return false; }
    });
  return m ? { model: m.id, r: !m.engine && !inklingId(m.id) && L.choice?.model === m.id ? L.choice.r ?? null : null } : null;
}

// The name of a start job: the model of the list (with its tail skip) or the 11/9 preset.
function jobName(job) {
  const m = job.model && modelOf(job.model);
  const inkling = inklingId(job.model);
  const name = m?.name || INKLING_NAMES.get(inkling) || STRATA_PRESETS[job.mode] || null;
  return name && job.r && !m?.engine && !inkling ? `${name} ${rLabel(job.r)}` : name;
}

// 0.2.0（11/27 エンジン 3．err-400-plan-1127.md）: the engine wrote an error and ended in the middle of the reply (serve's 503
// "engine_failed", which the conversation proxy sends again once before it lets it through): one line above the box.  The words are
// the owner's choice in the review box (engine-failed-text-1127, 20:2x: plan B, 送信してください).
const ENGINE_FAILED_WORDS = "The engine stopped partway, so it could not reply. Please send it again.";
const EngineFailedNote = {
  has(text) { return /engine_failed|the engine stopped with an error/.test(String(text || "")); },
  el() { return h("div", { class: "seat-short efail" }, h("div", { class: "seat-short-text" }, tr(ENGINE_FAILED_WORDS))); },
};

// 11/17 係 W6: the engine could not start again for lack of GPU memory ("seat_short"): suggest a lighter model.
// strata.restart_note comes from /m/strata (the engine's GET /v1/status); a 503 text with "seat_short" in a chat says the same.
const SeatShort = {
  noted() { const st = Store.S.strata; return !!(st && st.restart_note === "seat_short" && !st.online); },   // 遅い起動で動いているときは「起動できませんでした」と出さない
  has(text) { return /seat_short/.test(String(text || "")); },
  el() {
    return h("div", { class: "seat-short" },
      h("div", { class: "seat-short-text" }, tr("The GPU memory was not enough to start this model. A lighter model (Sync-XS) is likely to start.")),
      h("button", { class: "btn slim", type: "button", onclick: () => openStrataSheet({ light: true }) }, tr("Choose a lighter model")));
  },
};

function openStrataSheet(opts) {
  const wantLight = !!(opts && opts.light);   // 11/17 係 W6: from the seat_short notice: the lightest model is chosen first
  const seatBox = h("div", { class: "seat-short-box hidden" });
  const state = h("div", { class: "strata-state" });
  const logBox = h("pre", { class: "job-log hidden" });
  const btn = h("button", { class: "btn wide-in", type: "button" });
  const btn2 = h("button", { class: "btn wide-in ghost hidden", type: "button" });
  const note = h("div", { class: "sheet-note muted" });
  // 11/15: the model list, why one is recommended, and quality (R7) or speed (R4)
  const listBox = h("div", { class: "set-group strata-models hidden" });
  const why = h("div", { class: "sheet-note muted hidden" });
  const rBox = h("div", { class: "set-group hidden" });
  // 11/15 app1115: the launcher's start settings and the stop choices (only when the launcher is behind this relay; setup.js)
  const extra = h("div", { class: "strata-extra" });
  let sel = null; // {model, r}
  let picked = false; // the user chose here: polling no longer moves the choice
  let rPicked = false; // 12/08 (audit 8a): the user pressed an R here: a model change keeps it; else the R follows that model's recommendation
  let shownKey = "";
  const prog = new Map(); // id -> {fill, text}: the progress line, updated in place between redraws
  let closed = false;
  let submitting = false;
  let timer = null;

  function selectModel(m, r) {
    return { model: m.id, r: m.engine ? null : r ?? Spec.rec(m) ?? m.default_r ?? 7 };
  }

  function defaultSel(run) {
    const L = Models.list;
    const ms = ((L && L.models) || []).filter((x) => !x.pending);   // 11/15: 準備中のモデルは選ばない
    if (wantLight && ms.length) {   // 11/17 係 W6: the lightest model (the smallest experts) first
      // 12/04 エンジン 3（Melc．管理の決め 17:27 の B の 5）: 「軽いモデル」は Sync の大きさの段から（形の違う Melc-L は専門家が小さくても
      // 別の物なので勧めない）．Sync が 1 つも無い一覧だけ全部から
      const light = ms.filter((x) => !x.engine && !x.shape);
      const pool = light.length ? light : ms.filter((x) => !x.engine);
      const lm = (pool.length ? pool : ms).slice().sort((a, b) => (a.experts_gib || 0) - (b.experts_gib || 0))[0];
      if (lm) return selectModel(lm, lm.default_r || Spec.rec(lm));   // 12/08: Spec.rec - Melc's own recommended R for a shape row
    }
    const ready = ms.filter(engineModelReady);
    const m = ms.find((x) => x.id === run?.model) || ready.find((x) => x.id === L.choice?.model) || ready.find((x) => x.recommended)
      || ready[0] || ms.find((x) => x.recommended) || ms[0];
    if (!m) return null;
    const r = run?.model === m.id ? run.r : L.choice?.model === m.id ? L.choice.r : null;
    // Preserve the live rank, including legacy R5/R6, without offering them for new starts.
    return selectModel(m, run?.model === m.id || SHOWN_R.includes(r) ? r : null);
  }


  function act(fn) {
    return async (e) => {
      e.stopPropagation();
      try { await fn(); } catch (err) { toast(err.message); }
      await loadModels();
      render();
    };
  }

  function modelItem(m, run) {
    const L = Models.list;
    if (m.pending) {   // 11/15 本人: Sync-XS も一覧に．pack がまだ無い間は「準備中」で，選べない
      return h("div", { class: "msel-item strata-model pending", "aria-disabled": "true" },
        h("div", { class: "msel-text" },
          h("div", { class: "msel-name" }, m.name, h("span", { class: "model-tags" }, [h("span", { class: "mini model-tag" }, tr("Coming soon"))])),
          h("div", { class: "msel-note" }, modelDesc(m))));
    }
    const d = m.download;
    const on = sel && sel.model === m.id;
    const tags = [];
    if (m.recommended) tags.push(h("span", { class: "mini model-tag rec" }, tr("Recommended")));
    const running = run?.model === m.id;
    if (running) tags.push(h("span", { class: "mini model-tag" }, tr("Running")));
    const lines = [h("div", { class: "msel-note" }, modelDesc(m))];
    const loc = m.local;
    let have = loc.complete
      ? tr("Downloaded · {0}", [fmtGiB(loc.total_bytes)]) + (loc.verified ? tr(" · files checked") : "")
      : loc.have_bytes + loc.partial_bytes > 0 ? tr("Partly downloaded · {0} of {1}", [fmtGiB(loc.have_bytes + loc.partial_bytes), fmtGiB(loc.total_bytes)])
        : tr("Not downloaded · {0}", [fmtGiB(loc.total_bytes)]);
    lines.push(h("div", { class: "msel-note" }, have));
    // a model on its own engine (Inkling 2 Mini): no RAM tier; the engine splits the experts between VRAM and RAM itself
    if (m.engine) lines.push(h("div", { class: "msel-note" }, tr("NVIDIA GPUs only. The experts that do not fit in GPU memory stay in RAM and the CPU computes them.")));
    else lines.push(h("div", { class: `msel-note${m.fits ? "" : " fit-warn"}` }, m.fits
      ? tr("Runs fine on this PC", [I18n.num(Math.round(m.experts_gib * 10) / 10)])
      // 0.2.1 #12 (12/13 engine 3; engine 1's nit of 12/12): the recommended row when no size fits is the fastest here even when its
      // VRAM is short - the row said "slow" under the heading "{1} runs fastest on this PC."
      : m.recommended && m.short === "vram" ? tr("This PC does not have enough VRAM for it, but it is still the fastest model here.")
      : m.short === "vram" ? tr("Slow on this PC (not enough VRAM)")
      // 12/12 (the person 10:4x through the manager): the row recommended when no size fits (the smallest body) reads part of it from the SSD
      // too, but it is the fastest here - only then this text
      : m.recommended && m.short === "ram" ? tr("This PC reads part of it from the SSD, but it is still the fastest model here.")
      : m.fits_ram_gib ? tr("This model is for {0} GB of RAM. This PC ({1} GB) reads part of it from the SSD, so it is slower.", [m.fits_ram_gib, Math.round(L.ram_gib)])
      : tr("Slow on this PC (not enough RAM)", [I18n.num(L.ram_gib), I18n.num(Math.round(m.experts_gib * 10) / 10)])));
    if (m.shared_missing && m.shared_missing.length) {
      lines.push(h("div", { class: "msel-note fit-warn" }, tr("Missing files: {0}", [m.shared_missing.join(", ")])));
    }
    const acts = [];
    const qm = queueOf(m.id);
    if (qm && !qm.active && !dlActive(m)) {   // 11/17 W1: on the list, its turn has not come
      const ahead = modelsAhead(m.id);
      lines.push(h("div", { class: "msel-note" }, ahead ? tr("Waiting · {0} ahead", [ahead]) : tr("Waiting · next")));
      acts.push(h("button", { class: "btn slim ghost", type: "button", onclick: act(() => modelsPost("cancel", m.id)) }, tr("Take off the list")));
    } else if (dlActive(m)) {
      const [pct, text] = progressText(d);
      const fill = h("div", { class: "ctx-fill" });
      fill.style.width = `${pct}%`;
      const t = h("div", { class: "msel-note dl-text" }, text);
      prog.set(m.id, { fill, text: t });
      lines.push(h("div", { class: "ctx-bar dl-bar" }, fill), t);
      acts.push(h("button", { class: "btn slim ghost", type: "button", onclick: act(() => modelsPost("cancel", m.id)) },
        d.state === "verifying" || d.mode === "verify" ? tr("Stop the check") : tr("Stop the download")));
    } else {
      if (d && d.state === "failed" && d.error) lines.push(h("div", { class: "msel-note fit-warn" }, dlFailText(d)));
      if (d && (d.state === "stopped" || d.state === "interrupted") && !loc.complete) {
        const pct = d.total_bytes ? Math.floor((100 * (d.done_bytes || 0)) / d.total_bytes) : null;
        lines.push(h("div", { class: "msel-note" }, pct != null ? tr("Download stopped at {0}%", [pct]) : tr("Download stopped")));
      }
      if (d && d.state === "done" && d.mode === "download" && loc.complete) lines.push(h("div", { class: "msel-note ok-note" }, tr("Download complete")));
      if (d && d.state === "done" && d.mode === "verify" && loc.verified) lines.push(h("div", { class: "msel-note ok-note" }, tr("The files are fine")));
      const busyOther = L.active && L.active !== m.id;
      // 11/17 W1: the button is always on: another download may be running, this one then waits its turn (D: the shared parts the
      // model lacks come with it, so the size on the button includes them)
      const press = act(async () => {
        sel = selectModel(m, running ? run.r : rPicked && sel && SHOWN_R.includes(sel.r) ? sel.r : Spec.rec(m)); picked = true;   // 12/08: the R follows the model unless pressed
        const wait = !!(L.queue && L.queue.length);
        await modelsPost("download", m.id);
        if (wait) toast(tr("Added to the list. It starts after the others."));
      });
      if (!loc.complete) {
        const resume = loc.have_bytes + loc.partial_bytes > 0;
        acts.push(h("button", { class: "btn slim primary", type: "button", onclick: press },
          resume ? tr("Resume the download") : tr("Download ({0})", [fmtGiB(loc.total_bytes - loc.have_bytes + (m.shared_bytes || 0))])));
      } else {
        if (m.shared_pending && m.shared_pending.length) {
          // 12/12 (the person 10:4x through the manager): only the optional picture part is left: the button says what it is
          acts.push(h("button", { class: "btn slim primary", type: "button", onclick: press }, m.shared_picture_only
            ? tr("Download the picture-reading part ({0}, optional)", [fmtGiB(m.shared_bytes || 0)])
            : tr("Download the shared parts ({0})", [fmtGiB(m.shared_bytes || 0)])));
        }
        if (!loc.verified && !running) acts.push(h("button", { class: "btn slim ghost", type: "button", disabled: busyOther, onclick: act(() => modelsPost("verify", m.id)) }, tr("Check the files")));
      }
    }
    if (loc.complete || loc.have_bytes > 0) {
      const st = Store.S.strata;
      const blocked = L.delete_blocked || (st && (st.online || (st.job && !st.job.endedAt)));
      acts.push(h("button", {
        class: "btn slim ghost", type: "button", disabled: !!blocked,
        title: blocked ? tr("Stop Strata and wait for model operations to finish before deleting.") : null,
        onclick: act(async () => {
          if (await confirmSheet({
            title: tr("Delete {0} from this PC?", [m.name]),
            message: tr("This removes the model files. Shared files stay on this PC. To use this model again, download it again."),
            okLabel: tr("Delete model"), danger: true,
          })) await modelsPost("delete", m.id);
        }),
      }, tr("Delete model")));
    }
    const item = h("div", {
      class: `msel-item strata-model${on ? " current" : ""}`, role: "radio", tabindex: "0", "aria-checked": on ? "true" : "false",
      onclick: (e) => {
        if (e.target.closest("button")) return;
        sel = selectModel(m, running ? run.r : rPicked && sel && SHOWN_R.includes(sel.r) ? sel.r : Spec.rec(m));
        picked = true;
        render();
      },
      onkeydown: (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); e.currentTarget.click(); } },
    },
    h("div", { class: "msel-text" },
      h("div", { class: "msel-name" }, m.name, tags.length ? h("span", { class: "model-tags" }, tags) : null),
      lines, acts.length ? h("div", { class: "model-acts" }, acts) : null),
    on ? h("span", { class: "msel-check", html: ICONS.check }) : null);
    return item;
  }

  function renderModels(run) {
    const L = Models.list;
    const show = !!(L && L.models && L.models.length);
    listBox.classList.toggle("hidden", !show);
    rBox.classList.toggle("hidden", !show);
    why.classList.toggle("hidden", !show || !L.models.some((m) => m.recommended && !m.pending));
    if (!show) return;
    if (!picked || !L.models.some((m) => m.id === sel?.model && !m.pending)) { picked = false; sel = defaultSel(run); }
    const selM = modelOf(sel?.model);
    rBox.classList.toggle("hidden", !selM || !!selM.engine);
    const st = Store.S.strata;
    const key = JSON.stringify([sel, Spec.v && Spec.v.recommended_r, Spec.v && Spec.v.recommended_r_melc, L.active, L.ram_gib, run, L.delete_blocked,
      st && st.online, !!(st && st.job && !st.job.endedAt), L.models.map((m) => [m.id, m.pending, m.engine, m.local.complete, m.local.verified, m.local.have_bytes > 0, m.local.have_bytes + m.local.partial_bytes > 0,
      m.download && m.download.state, m.download && m.download.mode, m.download && m.download.error, m.recommended, m.fits, m.short, m.shared_missing,
      m.shared_pending, m.shared_bytes]), (L.queue || []).map((q) => [q.id, q.active]),
    (L.shared || []).map((x) => [x.id, x.local.complete, x.download && x.download.state, x.download && x.download.error])]);
    if (key === shownKey) {
      for (const m of L.models) {
        const p = prog.get(m.id);
        if (p && dlActive(m)) { const [pct, text] = progressText(m.download); p.fill.style.width = `${pct}%`; p.text.textContent = text; }
      }
      const ps = prog.get("shared");
      const cur = (L.queue || []).find((q) => q.kind === "shared" && q.active);
      const sd = cur && (L.shared || []).find((x) => x.id === cur.id);
      if (ps && sd && sd.download) { const [pct, text] = progressText(sd.download); ps.fill.style.width = `${pct}%`; ps.text.textContent = text; }
      return;
    }
    shownKey = key;
    prog.clear();
    const sharedEl = sharedRow(L, act(() => stopSharedParts()), (fill, text) => prog.set("shared", { fill, text }));   // 11/17 W1
    listBox.replaceChildren(h("div", { class: "set-label muted small" }, tr("Model")), h("div", { class: "msel-group" }, L.models.map((m) => modelItem(m, run))),
      ...(sharedEl ? [h("div", { class: "msel-group" }, sharedEl)] : []));
    const rec = L.models.find((m) => m.recommended);
    if (rec) {
      // 12/04（Melc．B の 5）: 比べるのは Sync の大きさの段だけ（おすすめも中継が Sync から選ぶ）
      const bigger = L.models.filter((m) => !m.shape && !m.fits && (m.experts_gib || 0) > (rec.experts_gib || 0)).map((m) => m.name);
      // 12/12 (the person 10:4x through the manager): no size fits: the relay recommends the smallest body (shape rows too), the fastest here
      why.textContent = !rec.fits ? tr("{1} runs fastest on this PC.", [I18n.num(L.ram_gib), rec.name])
        : bigger.length ? tr("{1} is recommended for this PC.", [I18n.num(L.ram_gib), rec.name, bigger.join(", ")])
          : tr("{1} also runs well on this PC.", [I18n.num(L.ram_gib), rec.name]);
    }
    const choice = (r, label) => h("button", {
      class: `chip${sel.r === r ? " on" : ""}`, type: "button", "aria-pressed": sel.r === r ? "true" : "false",
      onclick: () => { sel = { ...sel, r }; picked = true; rPicked = true; render(); },
    }, label);
    if (!selM || selM.engine) { rBox.replaceChildren(); return; }
    rBox.replaceChildren(h("div", { class: "set-label muted small" }, tr("Tail skip at start")),
      // 11/15 本人: R4・R7・R10 の 3 択と推奨の印．起動時の tail skip は API を別のソフトから使うときだけ効く
      h("div", { class: "set-choices" }, [4, 7, 10].map((r) => choice(r, Spec.v && Spec.rec(selM) === r ? `${rLabel(r)} · ${tr("Recommended for this PC")}` : rLabel(r)))),
      Spec.v ? h("div", { class: "set-note muted small" }, Spec.reason(selM)) : null,
      h("div", { class: "set-note muted small strata-r-note" }, tr("Applies only when another program uses the API.")));
  }

  function render() {
    const st = Store.S.strata;
    const job = st && st.job;
    const working = strataJobRunning();
    const blocked = working || submitting || !st || st.auth === false;
    const running = runningChatModel();
    state.replaceChildren(strataPill());
    if (running) state.append(h("span", { class: "muted small" }, localModelName(running)));
    if (job) {
      const secs = Math.round(((job.endedAt || Date.now()) - job.startedAt) / 1000);
      const preset = job.kind === "start" ? jobName(job) : null;
      const head = job.kind === "start"
        ? (working ? (preset ? (job.restart ? tr("Switching to {0} ({1} s)", [preset, secs]) : tr("Starting with {0} ({1} s)", [preset, secs])) : tr("Starting ({0} s)", [secs]))
          : job.code === 0 ? (preset ? tr("Started with {0} ({1} s)", [preset, secs]) : tr("Started ({0} s)", [secs]))
            : (preset ? tr("Start with {0} failed (exit code {1})", [preset, job.code]) : tr("Start failed (exit code {0})", [job.code])))
        : (working ? tr("Stopping ({0} s)", [secs])
          : job.code === 0 ? tr("Stopped ({0} s)", [secs]) : tr("Stop failed (exit code {0})", [job.code]));
      // 11/16 係 G2（本人の決めた文）: 起動の道具が「ほかのアプリの RAM を追い出しています」と書いてから，その終わりの行が来るまでの間，段の文を足す．
      // 終わりの行は ramsqueeze.run の why（追い出しました／ほとんどありませんでした）か detail（失敗・off）や，次の段（PC の調べ・RAM の枠）．未確認: 実機の行の並び
      const tail = job.tail || [];
      let sq = -1;
      for (let i = tail.length - 1; i >= 0; i--) if (/RAM を追い出しています/.test(tail[i])) { sq = i; break; }
      const sqDone = sq >= 0 && tail.slice(sq + 1).some((x) => /追い出しました|追い出せる分|追い出しに失敗|追い出しません|RAM の枠|エンジンを起こ/.test(x));
      const step = working && job.kind === "start" && sq >= 0 && !sqDone ? [tr("Pushing out other apps' memory.")] : [];
      logBox.textContent = [head, ...step, ...tail].join("\n");
      logBox.classList.remove("hidden");
    } else {
      logBox.classList.add("hidden");
    }
    const online = !!(st && st.online);
    seatBox.classList.toggle("hidden", !SeatShort.noted());
    if (SeatShort.noted() && !seatBox.firstChild) seatBox.replaceChildren(h("div", { class: "seat-short-text" }, tr("The GPU memory was not enough to start this model. A lighter model (Sync-XS) is likely to start.")));
    const L = Models.list;
    const live = liveRunning();
    renderModels(live);
    btn2.className = "btn wide-in ghost";
    btn2.textContent = tr("Stop Strata");
    btn2.disabled = blocked;
    btn2.classList.toggle("hidden", !online || working);
    btn2.onclick = () => run(stopStrata);
    btn.className = "btn wide-in primary";
    btn.onclick = null;
    const error = Models.error || L?.catalog_error;
    if (!L?.models?.length) {
      // Legacy preset buttons are valid only after a confirmed 404, not while loading or on failure.
      const legacyStart = Models.legacy && !error && !online && !working;
      btn.disabled = blocked || !legacyStart;
      btn.textContent = working ? tr("Working…") : tr("Start {0} (usual)", [STRATA_PRESETS.syncm]);
      btn.classList.toggle("hidden", !working && !legacyStart);
      btn.onclick = legacyStart ? () => run(() => startStrata("syncm")) : null;
      if (legacyStart) {
        btn2.textContent = tr("Start {0} (fast)", [STRATA_PRESETS.syncs]);
        btn2.classList.remove("hidden");
        btn2.onclick = () => run(() => startStrata("syncs"));
      }
      note.textContent = error ? tr("Could not read the local model list: {0}", [error])
        : legacyStart ? tr("{0} is the usual setting (higher quality). {1} decodes faster but with lower quality.", [STRATA_PRESETS.syncm, STRATA_PRESETS.syncs])
        : L ? tr("No local models are available.") : Models.legacy ? "" : tr("Reading the model list…");
      return;
    }
    const lau = !!L.launcher && typeof Setup !== "undefined";
    if (lau !== (extra.childElementCount > 0)) {
      extra.replaceChildren(...(lau ? [
        sheetItem("gear", tr("Strata settings"), () => Setup.openSettingsSheet()),   // 11/20 0.1.3 本人: 「Strata の設定」
        sheetItem("power", tr("Stop…"), () => Setup.openStopSheet()),
      ] : []));
    }
    const m = modelOf(sel?.model);
    const same = m && live?.model === m.id && (m.engine || live.r === sel.r);
    const label = m && (m.engine ? m.name : `${m.name} ${rLabel(sel.r)}`);
    const ready = engineModelReady(m);
    btn.disabled = blocked || !ready || !!error;
    btn.classList.toggle("hidden", !working && (!m || !!same));
    btn.textContent = working ? tr("Working…") : !m || same ? "" : online ? tr("Switch to {0}", [label]) : tr("Start {0}", [label]);
    if (!btn.disabled && !same) btn.onclick = () => run(() => startStrata(m.preset, { model: m.id, r: sel.r, name: label, restart: online }));
    note.textContent = error ? tr("Could not read the local model list: {0}", [error])
      : !m ? tr("No local models are available.")
      : same ? tr("{0} is already running.", [live.r == null ? m.name : label])
      : !m.local.complete ? tr(" {0} is not downloaded.", [m.name]).trimStart()
      : !ready ? tr("The selected model is not ready to start. Check its files and download status below.")
      : online ? tr(" Switching takes 1–2 minutes.").trimStart()
      : tr("Starting takes 1–2 minutes, and the PC is slow meanwhile.");
    if (m && m.short === "ram" && m.fits_ram_gib) note.textContent += `
${m.recommended ? tr("This PC reads part of it from the SSD, but it is still the fastest model here.")   // 12/12: the recommended row when no size fits
  : tr("This model is for {0} GB of RAM. This PC ({1} GB) reads part of it from the SSD, so it is slower.", [m.fits_ram_gib, Math.round(L.ram_gib)])}`;   // 11/17 係 W6
    if (online) note.textContent += `\n${tr("Stopping frees RAM.")}`;
    if (typeof EnvCheck !== "undefined") EnvCheck.strata(state, btn, false);
  }

  async function run(fn) {
    if (submitting || strataJobRunning()) return;
    submitting = true;
    render();
    try {
      await fn();
    } catch (e) {
      toast(e.message);
    } finally {
      submitting = false;
      if (!closed) render();
    }
  }

  async function poll() {
    await Promise.all([loadModels(), !Spec.v && Spec.load()]);
    if (closed) return;
    render();
    const fast = (Models.list && (Models.list.active || (Models.list.queue || []).length)) || strataJobRunning();
    timer = setTimeout(poll, fast ? 1000 : 4000);
  }

  const off = Store.on((topic) => { if (topic === "strata" || topic === "sessions") render(); });
  const memBox = typeof MemView !== "undefined" ? MemView.inline() : null;   // 11/17 係 W5: the memory box (hidden unless the launcher relay answers)
  const title = opts?.onBack ? h("div", { class: "msel-head" },
    h("button", { class: "msel-x", type: "button", "aria-label": tr("Back"), html: ICONS.back,
      onclick: () => { s.close(true); opts.onBack(); } }),
    h("div", { class: "msel-title" }, tr("Manage local models")), h("div"))
    : h("div", { class: "sheet-title" }, "Strata");
  const s = openSheet([title, opts?.onBack ? h("div", { class: "sheet-note muted" }, tr("Changing the local model affects all chats. It does not change their saved chat routes.")) : null,
    seatBox, state, note, memBox, listBox, why, rBox, btn, btn2, logBox, extra],
    { onClose: () => { closed = true; clearTimeout(timer); off(); } });
  render();
  poll();
}

// --- the speed under each message ---
// A message is matched to Strata's record of its request by the output tokens (dsh's usage.outputTokens is Strata's
// output_tokens) and the time it ended (the event's time; Strata's start + duration). Lookups are batched; one for a
// message that just ended is retried for a while, since the relay may not have seen its request yet.
const Speeds = (() => {
  const rows = new Map(); // Strata's request id -> {id, end, out, tps, first, dur, ...}
  let wanted = [];
  let timer = null;

  function find(w) {
    let best = null;
    for (const r of rows.values()) {
      if (r.out !== w.out) continue;
      const d = Math.abs(r.end - w.at);
      if (d < 20000 && (!best || d < best.d)) best = { r, d };
    }
    return best && best.r;
  }

  function fill(el, r) {
    let tps = r.tps;
    if (tps == null && r.dur) {
      const s = r.dur - (r.first || 0); // no decode clock (a cancelled request): from its whole answer time
      if (s > 0) tps = r.out / s;
    }
    if (tps == null) return;
    // 10/31: the prefill speed too (prompt tokens read ÷ the time they took), when the relay kept them (rows from
    // 10/31 18:50 on). A read of a few tokens says little about the speed, so below 64 only the count is shown.
    let pre = "";
    if (r.read != null && r.pms) {
      pre = r.read >= 64 ? tr("prefill {0} tok/s ({1} tokens) · ", [fmtN(Math.round(r.read / (r.pms / 1000))), fmtN(r.read)])
        : tr("prefill {0} tokens · ", [fmtN(r.read)]);
    }
    el.textContent = `${pre}${pre ? "decode " : ""}${tr("{0} tok/s · {1} tokens", [tps.toFixed(1), fmtN(r.out)])}`;
    el.classList.remove("hidden");
  }

  async function run() {
    timer = null;
    const list = wanted.filter((w) => w.el.isConnected || !w.placed);
    wanted = [];
    const need = list.filter((w) => { const r = find(w); if (r) fill(w.el, r); return !r; });
    if (!need.length) return;
    const from = Math.min(...need.map((w) => w.at)) - 60000;
    const to = Math.max(...need.map((w) => w.at)) + 60000;
    try {
      const r = await (await fetch(`/m/strata/requests?from=${from}&to=${to}`, { cache: "no-store" })).json();
      for (const x of r.items || []) rows.set(x.id, x);
    } catch { /* the relay is away: the recent ones are asked again below */ }
    for (const w of need) {
      w.placed = true;
      const r = find(w);
      if (r) fill(w.el, r);
      else if (Date.now() - w.at < 90000 && w.tries++ < 8) wanted.push(w);
    }
    if (wanted.length && !timer) timer = setTimeout(run, 3000);
  }

  return {
    // el: an empty, hidden line under the message; it is filled when the request is found.
    request(el, out, at) {
      wanted.push({ el, out, at, tries: 0, placed: false });
      if (!timer) timer = setTimeout(run, 50);
    },
  };
})();
