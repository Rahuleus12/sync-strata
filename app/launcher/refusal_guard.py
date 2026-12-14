"""  python refusal_guard.py feed <feed> [--prev <feed>] [--base Qwen4-35B-A3B ...]   (rc 1 when a problem is found)
12/07 engine 3 (the manager 09:56; the author's decision 09:55 as relayed: the four fixes go into the finish too): a DRAFT for 0.2.0, nothing in
app-1115 or any install changed.  The four fixes of the uncensor-upgrade audit (12/07) section 4, as plain functions
(stdlib only) that sync_launch.py / sync.py / the release checks would call.  Where each one goes: PATCHES-1207.md.

  1. feed_check(feed, prev_feed)    the final feed before it is published: every base's directions in the common engine's data, the
                                    launcher passing them per base, and no component that keeps its version name with other files
                                    (an update decides by version first: the same name would not stop the app, nor say what changed)
                                    (the update's stop rule uses update_core's own plan_components "rebuild": PATCHES-1207.md P1c)
  2. shared_projection_off(cfg)     SYNC_HOME\\run\\cfg\\auto.shared-settings.json turns the directions off for every request without the
                                    key (Strata's own page, "use for the other apps too"); an update keeps it
  3. exe_has_cvec2(exe)             the GPU engine's strata.exe knows STRATA_QL_CVEC2 (0.1.4's does not: the second direction is ignored
                                    without a word when an update left the old exe)
  4. after_start_check(log, args, env)  the engine's own lines after a start: "(N steered)" and "STRATA_QL_CVEC2 ... on N layers"
                                    against what the launcher asked for (--control-vector-layer-range lo hi -> hi - lo + 1)
  notices(...)                      the four as short notices for the settings screen (refusal_state()["notices"]); the wording is a
                                    draft for the person to confirm
"""
import json
import os
import re
import zipfile

DIR_STEM = "-experimental-speed-projection"
FLASH = "Qwen3.8-Flash-Next"                      # the rows without base_name (sync-xs..l): the two files in engine\data as before
WIRING = 'H.refusal_files(pick.get("base_name")'   # app-1115 launcher/sync_launch.py 1213 (12/05): directions per base
OLD_GATE = 'if not shape and H.effective().get("refusal_reduction") == "on"'   # 0.2.0 daily (12/05 05:21) 1210: none for Melc
CVEC2 = b"STRATA_QL_CVEC2"
RE_STEER = re.compile(r"strata generate: control vector mode = (\S+), dir = (\S+), layers (\d+)\.\.(\d+) \((\d+) steered\)")
RE_CVEC2 = re.compile(r"strata: STRATA_QL_CVEC2 (.+?): a second direction .*? on (\d+) layers")


# ------------------------------------------------------------------------------------------------- 1. the feed and the update
def _manifest(feed):
    return json.load(open(os.path.join(feed, "manifest.json"), encoding="utf-8"))


def _comp(m, cid):
    return next((c for c in m.get("components", []) if c.get("id") == cid), None)


def feed_check(feed, prev_feed=None, bases=("Qwen4-35B-A3B",)):
    """-> list of problems (empty = fine).  feed / prev_feed: a feed folder (manifest.json + components/)"""
    out = []
    m = _manifest(feed)
    eng = _comp(m, "engine")
    if not eng:
        return ["manifest.json に engine（共通のエンジン）が無い"]
    with zipfile.ZipFile(os.path.join(feed, *eng["archive"].split("/"))) as z:
        data = {os.path.basename(n) for n in z.namelist() if n.replace("\\", "/").startswith("data/") and not n.endswith("/")}
    for b, need in [(FLASH, (".gguf", "-2.gguf"))] + [(b, (".gguf", "-2.gguf", ".json")) for b in bases]:
        miss = [b + DIR_STEM + s for s in need if b + DIR_STEM + s not in data]
        if miss:
            out.append(f"{eng['archive']} の data に {b} の方向が無い: {miss}")
    lau = _comp(m, "launcher")
    if not lau:
        out.append("manifest.json に launcher が無い")
    else:
        with zipfile.ZipFile(os.path.join(feed, *lau["archive"].split("/"))) as z:
            src = next((z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith("sync_launch.py")), "")
        if WIRING not in src or OLD_GATE in src:
            out.append(f"{lau['archive']} の sync_launch.py が方向をモデルの元ごとに渡さない（{'古い守りのまま' if OLD_GATE in src else '結線が無い'}）")
    if prev_feed:
        pm = _manifest(prev_feed)
        for c in m.get("components", []):
            p = _comp(pm, c["id"])
            if p and p.get("version") == c.get("version") and p.get("files_sha256") != c.get("files_sha256"):
                out.append(f"{c['id']} {c['version']}: 前の feed と版の名前が同じで中身が違う（版を上げる）")
    return out


# ------------------------------------------------------------------------------------------------- 2. the shared settings
def shared_projection_off(cfg_dir):
    """True: auto.shared-settings.json says experimental_speed_projection false (every request without the key goes without the
    directions).  False: not there / not false.  None: there but unreadable (said as such, not guessed)"""
    p = os.path.join(cfg_dir, "auto.shared-settings.json")
    if not os.path.exists(p):
        return False
    try:
        d = json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return isinstance(d, dict) and d.get("experimental_speed_projection") is False


# ------------------------------------------------------------------------------------------------- 3. the GPU engine's exe
def exe_has_cvec2(exe, chunk=8 << 20):
    """True / False (the exe ignores the second direction) / None (no exe there).  exe: a path or the bytes"""
    if isinstance(exe, (bytes, bytearray)):
        return CVEC2 in exe
    if not exe or not os.path.isfile(exe):
        return None
    tail = b""
    with open(exe, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            if CVEC2 in tail + b:
                return True
            tail = b[-len(CVEC2):]
    return False


# ------------------------------------------------------------------------------------------------- 4. after the start
def expected(args, env):
    """what the launcher asked for: (vectors 0..2, layers or None)"""
    args = [str(x) for x in args or []]
    if "--control-vector-scaled" not in args:
        return 0, None
    n = None
    if "--control-vector-layer-range" in args:
        i = args.index("--control-vector-layer-range")
        try:
            lo, hi = int(args[i + 1]), int(args[i + 2])
            n = hi - lo + 1 if hi >= lo else None
        except (IndexError, ValueError):
            n = None
    return (2 if (env or {}).get("STRATA_QL_CVEC2") else 1), n


def after_start_check(log_text, args, env):
    """-> {"want": (vectors, layers), "steered": N or None, "cvec2_layers": N or None, "problems": [...]}.
    log_text: strata-auto.log from this start (sync_launch reads it from log0)"""
    vec, n = expected(args, env)
    st = [m for m in RE_STEER.finditer(log_text or "")]
    c2 = [m for m in RE_CVEC2.finditer(log_text or "")]
    steered = int(st[-1].group(5)) if st else None
    l2 = int(c2[-1].group(2)) if c2 else None
    pr = []
    if vec and steered is None:
        pr.append("方向を付けて起動したのに，エンジンの記録に方向の行（steered）が無い")
    elif vec and n is not None and steered != n:
        pr.append(f"方向の掛かった層が {steered}（{n} のはず）")
    if not vec and steered:
        pr.append(f"方向を付けていないのに，エンジンが {steered} 層に掛けている")
    if vec == 2 and l2 is None:
        pr.append("2 本目の方向を頼んだのに，エンジンの記録に 2 本目の行が無い（古い strata.exe の見込み）")
    elif vec == 2 and steered is not None and l2 != steered:
        pr.append(f"2 本目の掛かった層が {l2}（1 本目は {steered}）")
    return {"want": [vec, n], "steered": steered, "cvec2_layers": l2, "problems": pr}


# ------------------------------------------------------------------------------------------------- the record for the screen
def write_check(path, d):
    """cfg\refusal_check.json: tmp then os.replace (engine 2's review B2); an error is returned, never raised"""
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(path + ".tmp", path)
        return None
    except (OSError, TypeError, ValueError) as e:
        return str(e)


def read_check(path):
    """-> the dict, or {} when it is not there or unreadable"""
    try:
        d = json.load(open(path, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------------------------- the screen
def notices(setting_on, shared_off=False, exe_cvec2=True, want_vectors=0, check=None, parts_mismatch=None):
    """the notices for the settings screen (setup.js refusalNow) when "Fewer refusals" is on.  Draft wording: the person confirms it."""
    if not setting_on:
        return []
    out = []
    if shared_off:
        # 0.2.0 serve web/index.html 310-315: the toggles "Experimental speed projection" (s-esp) and "Use for other apps too" (s-share)
        out.append({"id": "shared_off", "text": "Strata の画面で「Experimental speed projection」が切のまま「Use for other apps too」で保存されていて，"
                    "会話の頼みごとに方向が切られています。Strata の画面でそれを入に戻すと効きます。"})
    elif shared_off is None:
        out.append({"id": "shared_unread", "text": "Strata の共有の設定（auto.shared-settings.json）が読めません。方向が効いているか確かめられません。"})
    if want_vectors == 2 and exe_cvec2 is False:
        out.append({"id": "old_exe", "text": "GPU のエンジン（strata.exe）が古く，2 本目の方向を読みません。Sync-Strata の更新をもう一度流してください。"})
    if parts_mismatch:
        out.append({"id": "parts_mismatch", "text": "エンジンの部品の版がそろっていません（{}）。Sync-Strata の更新をもう一度流してください。".format(
            "・".join(str(x) for x in parts_mismatch))})
    for p in (check or {}).get("problems", []):
        out.append({"id": "after_start", "text": "起動の記録で: " + p + "。"})
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    f = sp.add_parser("feed")
    f.add_argument("feed")
    f.add_argument("--prev", default=None)
    f.add_argument("--base", action="append", default=None)
    a = ap.parse_args(argv)
    p = feed_check(a.feed, a.prev, tuple(a.base) if a.base else ("Qwen4-35B-A3B",))
    for x in p:
        print("!!", x)
    print("拒否を減らす方向と結線:", "そろっている" if not p else f"{len(p)} 件の問題")
    return 1 if p else 0


if __name__ == "__main__":
    raise SystemExit(main())
