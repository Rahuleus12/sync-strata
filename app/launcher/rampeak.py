"""11/27 エンジン 3（strata-desktop の決め．release\\audit-1121\\budget-lend-region-plan-1127.md の B）: 読み込みの山を見込んだ RAM の余白．

前は起動の道具の余白が決め打ち（エンジンの分 2.7 GiB＋余白 2.25 GiB．wintune の ENGINE_RAM_GIB_WIN・SAFETY_GIB）で，本番の枠のまま
（Sync-S，枠 20.25 GiB，起動の時点の空き 約 24.5 GB）でも読み込みの途中に使える RAM が 2.0 GB まで下がった（11/27 19:36 エンジン 1）．
起動の道具は，エンジンの読み込みの間（start_once が /health を 1 秒ごとに待つ間）に空き RAM を 1 秒ごとに読み，その最小を取る．起動が
通ったら「山の上乗せ」＝（起動の前の空き − 読み込みの間の最小の空き）− エンジンが取った RAM の写し（記録の resident X GiB）を，
モデルごとに SYNC_HOME\\run\\ram-peak.json に残す（新しい 3 回）．次の起動の余白は:
  - 記録があれば  max(今の決め打ち, 3 回の上乗せの最大 ＋ 山で残したい空き)
  - 初めての起動  今の決め打ち ＋ max(1 GiB, 積んでいる RAM の 3%)（記録が無いので，今より安全側）
山で残したい空き ＝ エンジン自身の余白（STRATA_RESIDENT_HEADROOM_GIB．ひな形 2）＋ max(1 GiB, 積んでいる RAM の 3%)．
エンジンの余白に足すのは，「max(1 GiB, 3%)」だけでは RAM 32 GB で 1 GiB になり，2.0 GB まで下がった回も足りていることになるため．
決め打ちより小さくはしない（それより枠を大きくしても，エンジンが写す時に空き − 余白へ削る．wintune.SAFETY_GIB の説明）．
"""
import json
import os
import time

KEEP_FREE_MIN_GIB = 1.0
KEEP_FREE_FRAC = 0.03
KEEP_N = 3
# 11/28 エンジン 3（strata-desktop の決め，案 2．release\\audit-1121\\ram-runtime-margin-plan-1128.md）: 起動の後（頼みごとの間）の RAM の山．
# エンジンが頼みごとに「strata serve: RAM: lowest available X GiB during this request」を出す（e1e3-1128 から）．次の起動の始めに，前の回の
# 記録のその行の最小を読み，「起動の山の最低の空き − 頼みの中の最低の空き」を，その回の行に run_extra_gib として足す．余白には新しい 3 回の
# 最大を足す．行が無い（学ぶ前・前の版のエンジン）なら RUN_EXTRA_FIRST_GIB（夜と今朝の 62 回の 9 割＝2.0）．上限 RUN_EXTRA_MAX_GIB
RUN_EXTRA_FIRST_GIB = 2.0
RUN_EXTRA_MAX_GIB = 6.0
RUN_LINE = "strata serve: RAM: lowest available "


def _path():
    import sync_home as H
    return H.path("run", "ram-peak.json")


def load():
    try:
        d = json.load(open(_path(), encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def keep_extra_gib(total_gib):
    """エンジンの余白の上に，山で残したい分（RAM の量に合わせる）"""
    return max(KEEP_FREE_MIN_GIB, KEEP_FREE_FRAC * float(total_gib or 0))


def overhead_gib(model_id, data=None):
    """そのモデルの新しい KEEP_N 回の「山の上乗せ」の最大．記録が無ければ None"""
    rows = ((data if data is not None else load()).get(str(model_id)) or [])[-KEEP_N:]
    vals = [float(r["overhead_gib"]) for r in rows if isinstance(r, dict) and r.get("overhead_gib") is not None]
    return max(vals) if vals else None


def run_extra_gib(model_id, data=None):
    """そのモデルの新しい KEEP_N 回の「起動の後の上乗せ」の最大（学んだ値．無ければ None）"""
    rows = ((data if data is not None else load()).get(str(model_id)) or [])[-KEEP_N:]
    vals = [float(r["run_extra_gib"]) for r in rows if isinstance(r, dict) and r.get("run_extra_gib") is not None]
    return min(RUN_EXTRA_MAX_GIB, max(vals)) if vals else None


def _floor_a(total_gib):
    t = float(total_gib or 0)
    return min(4.0, max(1.0, t / 16.0)) if t > 0 else 2.0


def _drop_a(row):
    try:
        a0, cp, mn = float(row["avail0_gib"]), float(row["copy_gib"]), float(row["min_avail_gib"])
    except (KeyError, TypeError, ValueError):
        return None
    rm = row.get("run_min_gib")
    low = mn - RUN_EXTRA_FIRST_GIB if rm is None else min(mn, float(rm))
    return max(0.0, a0 - cp - low)


def margin_gib(model_id, total_gib, base_gib, headroom_gib, data=None):
    # 11/29 22:5x (engine 3, the manager 22:4x): SYNC_MARGIN_MODE = now (default) | 014 (0.1.4's base_gib only) | a (engine 2's draft)
    # 11/30 02:02（本人の決め）: 既定を 014（0.1.4 の 4.95）に．now（11/27〜29 の上乗せの形）・a は env で選べるまま
    mode = (os.environ.get("SYNC_MARGIN_MODE") or "014").strip().lower()
    if mode == "014":
        return round(float(base_gib), 2), "0.1.4 (SYNC_MARGIN_MODE=014)"
    if mode == "a":
        rows = [x for x in ((data if data is not None else load()).get(str(model_id)) or [])[-KEEP_N:] if isinstance(x, dict)]
        drops = [v for v in (_drop_a(x) for x in rows) if v is not None]
        if drops:
            return round(max(drops) + _floor_a(total_gib), 2), "learned (SYNC_MARGIN_MODE=a)"
        return round(float(base_gib) + keep_extra_gib(total_gib) + RUN_EXTRA_FIRST_GIB, 2), "first (SYNC_MARGIN_MODE=a)"
    return _margin_now(model_id, total_gib, base_gib, headroom_gib, data)


def _margin_now(model_id, total_gib, base_gib, headroom_gib, data=None):
    """空き RAM から専門家の枠の前に引く余白（GiB）と，その決め方（"learned" か "first"）．
    11/28: 起動の山の余白に，起動の後の上乗せ（学んだ値，無ければ 2.0 GiB）を足す"""
    extra = keep_extra_gib(total_gib)
    ov = overhead_gib(model_id, data)
    rx = run_extra_gib(model_id, data)
    run = RUN_EXTRA_FIRST_GIB if rx is None else rx
    if ov is None:
        return round(float(base_gib) + extra + run, 2), "first"
    return round(max(float(base_gib), ov + float(headroom_gib) + extra) + run, 2), "learned"


def learn_runtime(started_path, data=None):
    """11/28: 前の起動の記録（started.json の log と log_offset から後ろ）の「lowest available X GiB during this request」の最小を読み，
    その起動の後に残した ram-peak.json の行（started.json より新しい行のうち一番古い物）に run_extra_gib を足す．
    書いたら (モデル, 上乗せ GiB)，何もしなければ None．エンジンの行が無い・記録が読めない時は何もしない"""
    import re
    try:
        st = json.load(open(started_path, encoding="utf-8"))
        log, off = st.get("log"), int(st.get("log_offset") or 0)
        t_start = os.path.getmtime(started_path)
        with open(log, "rb") as f:
            f.seek(off)
            text = f.read().decode("utf-8", "replace")
    except (OSError, ValueError, TypeError):
        return None
    vals = [float(m.group(1)) for m in re.finditer(re.escape(RUN_LINE) + r"([0-9.]+) GiB", text)]
    if not vals:
        return None
    run_min = min(vals)
    d = data if data is not None else load()
    best = None
    for mid, rows in d.items():
        for r in rows or []:
            if not isinstance(r, dict) or r.get("min_avail_gib") is None:
                continue
            try:
                at = time.mktime(time.strptime(r["at"], "%Y-%m-%d %H:%M:%S"))
            except (KeyError, ValueError):
                continue
            if at + 1 >= t_start and (best is None or at < best[0]):
                best = (at, mid, r)
    if best is None:
        return None
    _, mid, r = best
    if r.get("run_extra_gib") is not None:
        return None   # 学び済み（同じ記録を 2 回読んだ）
    r["run_min_gib"] = round(run_min, 2)
    r["run_extra_gib"] = round(min(RUN_EXTRA_MAX_GIB, max(0.0, float(r["min_avail_gib"]) - run_min)), 2)
    if data is None:
        try:
            p = _path()
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            os.replace(p + ".tmp", p)
        except OSError:
            return None
    return mid, r["run_extra_gib"]


def record(model_id, avail0_gib, min_avail_gib, copy_gib, total_gib=None):
    """起動が通った回の山を残す．読めない値があれば残さない．戻り値は残した行か None"""
    try:
        a0, mn, cp = float(avail0_gib), float(min_avail_gib), float(copy_gib)
    except (TypeError, ValueError):
        return None
    if a0 <= 0 or mn < 0 or cp < 0:
        return None
    row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "avail0_gib": round(a0, 2), "min_avail_gib": round(mn, 2),
           "copy_gib": round(cp, 2), "overhead_gib": round(max(0.0, a0 - mn - cp), 2)}
    if total_gib is not None:
        row["total_gib"] = round(float(total_gib), 1)
    d = load()
    rows = [r for r in (d.get(str(model_id)) or []) if isinstance(r, dict)]
    d[str(model_id)] = (rows + [row])[-KEEP_N:]
    try:
        p = _path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(p + ".tmp", p)
    except OSError:
        return None
    return row
