#!/usr/bin/env python3
"""起動の道具の土台（11/15 app1115．INTERFACE.md の 3・4）: 設定ファイル，置き場，モデルの一覧，起こしたプロセスの記録，dsh の起こし方．

- SYNC_HOME（環境変数．無ければ %LOCALAPPDATA%\\SyncStrata）の下:
    settings.json   設定（どの項目も値か "auto"．既定は全部 auto）
    run\\            起こしたプロセスの記録（procs.json），dsh のログイン用 URL（dsh-url.json．この利用者だけが読める）
    logs\\           dsh・中継・会話の中継・エンジンの記録（トークンは書かない）
    dsh-home\\       自分で起こす dsh の DSH_HOME（設定 dsh_home で替えられる）
    sessions\\       会話の中継（session-proxy）の控えの置き場
- 部品の置き場（11/15 S2: 自分の位置から並びを見る．layout()）:
    1. 環境変数 SYNC_DSH_ROOT・SYNC_RELAY_JS・SYNC_PROXY_JS・SYNC_CATALOG・SYNC_NODE・SYNC_DSH_PROFILE（あればいちばん先）．
    2. 入れた先の並び: この道具が <app>\\launcher\\ にあり，隣に engine\\bin\\strata.exe か chat\\server.mjs があるとき，
       <app>\\engine・python・node・dsh・chat・pack\\dsh-profile を使う．モデルの一覧は chat\\models\\models.dist.json（道のりは
       設定 models_dir からの相対）を SYNC_HOME\\models-state\\catalogs に絶対の道のりで書き出して使う（中継にも同じ物を渡す）．
    3. どちらでもなければ，同じフォルダーの layout.dev.json（作者の PC の作業場の並び．配布物には入らない）．
- 止めるのは，ここで起こして procs.json に残したプロセスだけ（番号と生まれた時刻の両方が合うとき）．この PC の常駐の dsh（タスク DshAutoStart）には触れない．
"""
import ctypes, hashlib, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oscompat as OS  # noqa: E402  11/16 S2: Windows と Linux の違い（Linux では creationflags を外す）
X = OS.EXE
GIB = 1024 ** 3


def home():
    h = os.environ.get("SYNC_HOME") or OS.default_home()
    os.makedirs(h, exist_ok=True)
    return h


def path(*p):
    d = os.path.join(home(), *p)
    os.makedirs(os.path.dirname(d), exist_ok=True)
    return d


APP = os.path.dirname(HERE)


def _installed():
    """入れた先の並び（<app>\\launcher\\ とその隣の部品）か"""
    return os.path.basename(HERE).lower() == "launcher" and (
        os.path.isfile(os.path.join(APP, "chat", "server.mjs")) or os.path.isdir(os.path.join(APP, "engine", "serve"))
        or any(os.path.isfile(os.path.join(APP, d, "bin", "strata" + X)) for d in os.listdir(APP) if d.startswith("engine")))


def _layout():
    """部品の置き場（INSTALLED なら入れた先，そうでなければ layout.dev.json）．値は絶対の道のりか None"""
    if _installed():
        j = lambda *p: os.path.join(APP, *p)
        prof = j("engine", "data", "expert-profile-upstream.bin")
        rv = j("engine", "data", "Qwen3.8-Flash-Next-experimental-speed-projection.gguf")
        rv2 = j("engine", "data", "Qwen3.8-Flash-Next-experimental-speed-projection-2.gguf")   # 11/25 0.1.5: 2 本目（STRATA_QL_CVEC2）
        # 11/15 夜: エンジンは世代ごとの部品 engine-<種類>（cuda13・cuda12・hip-*）．この PC の GPU に合う物（sync_env）を使う．
        # 無ければ前の並び（enginein）
        try:
            import sync_env
            kind = sync_env.check()["engine"]
        except Exception:
            kind = None
        bin_ = j(f"engine-{kind}", "bin") if kind and os.path.isfile(j(f"engine-{kind}", "bin", "strata" + X)) else j("engine", "bin")
        vis = os.path.join(bin_, "strata-vision" + X)
        py = j("python", "python.exe") if OS.IS_WIN else j("python", "bin", "python3")     # Linux の同梱の Python は python-build-standalone の並び
        return {"kind": "installed", "python": py, "server_py": j("engine", "serve", "serve", "server.py"),
                "engine_exe": os.path.join(bin_, "strata" + X),
                # 12/12 (handoff-1212 §1 D): + bin/rocm/lib - the Linux HIP engines keep ROCm there (libhipblas.so.3 ...) and their RUNPATH is only
                # $ORIGIN and the build PC's path, so without it the engine did not start (12:17, the integrated Radeon check).  Windows has
                # rocm/bin only (no rocm/lib): nothing changes there.  serve puts these at the head of LD_LIBRARY_PATH (PATH on Windows)
                "engine_lib_dirs": [bin_] + [d for d in (os.path.join(bin_, "rocm", "bin"), os.path.join(bin_, "rocm", "lib")) if os.path.isdir(d)],   # HIP: ROCm の DLL・so と GEMM のカーネル
                # 12/04 エンジン 3（管理の決め 17:15）: 次の 2 つの鍵は，前は上の行の終わりの注記の中に入っていて辞書に無かった（入れた先では
                # 起動の設定に cwd が無く，エンジンは serve の場所 app\engine\serve で起きていた．HIP の照らしは RADEON_ENGINE の時だけ）．
                # 直すと，エンジンの作業の場所が app\engine になり，sync_launch の HIP ランタイムの照らしが種類 hip-* でも働く
                "engine_cwd": j("engine"), "engine_kind": kind,
                "engine_template": os.path.join(HERE, "engine-template.json"), "expert_profile": prof if os.path.isfile(prof) else None,
                "refusal_vector": rv if os.path.isfile(rv) else None,   # 11/20 0.1.3: 拒否を減らす制御ベクトル（engine\data）
                "refusal_vector_2": rv2 if os.path.isfile(rv2) else None,   # 11/25 0.1.5: その 2 本目の方向（同じ置き場）
                "refusal_dir": j("engine", "data"),   # 12/05 エンジン 3（② の下書き）: 元のモデルごとの方向の置き場（refusal_files）
                "slot_save_path": None, "stop_ps1": None, "dsh_root": j("dsh"), "node": j("node", "dsh-node" + X),
                "dsh_profile": j("pack", "dsh-profile"), "relay_js": j("chat", "server.mjs"), "proxy_js": j("chat", "session-proxy.mjs"),
                "catalog": None, "catalog_dist": j("chat", "models", "models.dist.json"), "daily_choice": None, "packs_extra": [],
                "vision_exe": vis if os.path.isfile(vis) else None, "inkling_kit": _inkling_kit(j("engine-inkling2")) or _inkling_kit(_CHECKOUT_KIT),
                # 12/20: NemoChonk's engine kit (upstream Strata's strata-nemochonk + its serve): <app>/engine-nemochonk (tools/install_nemochonk_kit.sh),
                # else the one tools/build_nemochonk_kit.sh made in this checkout
                "nemochonk_kit": _nemochonk_kit(j("engine-nemochonk")) or _nemochonk_kit(_CHECKOUT_NEMO_KIT)}
    try:
        d = json.load(open(os.path.join(HERE, "layout.dev.json"), encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    out = {"kind": "dev" if d else "none", "packs_extra": d.get("packs_extra") or []}
    for k in ("python", "server_py", "engine_exe", "engine_template", "slot_save_path", "stop_ps1", "dsh_root", "node", "dsh_profile",
              "relay_js", "proxy_js", "catalog", "catalog_dist", "daily_choice", "expert_profile", "engine_cwd", "refusal_vector",
              "refusal_vector_2", "refusal_dir"):
        out[k] = os.path.normpath(d[k]) if d.get(k) else None
    out["engine_lib_dirs"] = [os.path.normpath(x) for x in d.get("engine_lib_dirs") or []] or None
    # Inkling 2 Mini's engine kit: layout.dev.json's inkling_kit, else the one tools/build_inkling_kit.sh made in this checkout
    out["inkling_kit"] = _inkling_kit(d.get("inkling_kit") or _CHECKOUT_KIT)
    out["nemochonk_kit"] = _nemochonk_kit(d.get("nemochonk_kit") or _CHECKOUT_NEMO_KIT)   # 12/20: as inkling_kit, for NemoChonk
    out["shape_engines"] = d.get("shape_engines") or {}   # 12/04: {shape: {"engine_exe", "engine_lib_dirs", "vision_exe"}} (shape_engine below)
    return out


# a source checkout: the kit tools/build_inkling_kit.sh makes (an installed app has no build/ beside it)
_CHECKOUT_KIT = os.path.join(os.path.dirname(APP), "build", "kit-linux-inkling2")
_CHECKOUT_NEMO_KIT = os.path.join(os.path.dirname(APP), "build", "kit-linux-nemochonk")   # 12/20: tools/build_nemochonk_kit.sh


def _inkling_kit(d):
    """Inkling 2 Mini's engine kit (bin/strata and its own serve/), when it is there: its folder, else None"""
    d = os.path.normpath(d) if d else None
    ok = d and os.path.isfile(os.path.join(d, "bin", "strata" + X)) and os.path.isfile(os.path.join(d, "serve", "serve", "server.py"))
    return d if ok else None


def _nemochonk_kit(d):
    """NemoChonk's engine kit (bin/strata-nemochonk + bin/ncx and its own serve/ with strata_control), when it is there: its
    folder, else None.  12/20"""
    d = os.path.normpath(d) if d else None
    ok = d and os.path.isfile(os.path.join(d, "bin", "strata-nemochonk" + X)) and os.path.isfile(os.path.join(d, "bin", "ncx" + X)) \
        and os.path.isfile(os.path.join(d, "serve", "serve", "server.py")) and os.path.isdir(os.path.join(d, "serve", "strata_control"))
    return d if ok else None


LAYOUT = _layout()
DSH_ROOT = os.environ.get("SYNC_DSH_ROOT") or LAYOUT["dsh_root"] or os.path.join(APP, "dsh")
RELAY_JS = os.environ.get("SYNC_RELAY_JS") or LAYOUT["relay_js"] or os.path.join(DSH_ROOT, "mobile", "server.mjs")
PROXY_JS = os.environ.get("SYNC_PROXY_JS") or LAYOUT["proxy_js"] or os.path.join(os.path.dirname(RELAY_JS), "session-proxy.mjs")
DSH_BIN = os.path.join(DSH_ROOT, "node_modules", "@deepseek-ai", "dsh", "lib", "bin.js")
# 自分で起こす dsh の設定の元（profiles\\web の 4 つ）．会話の中継の番地と文脈の長さだけ合わせて dsh_home に写す
DSH_PROFILE_SRC = os.environ.get("SYNC_DSH_PROFILE") or LAYOUT["dsh_profile"] or os.path.join(DSH_ROOT, "home", "profiles", "web")
DSH_PROFILE_FILES = ["cordis.yml", "cordis.patch.yml", "package.json", "pnpm-workspace.yaml"]


def node_exe():
    n = os.environ.get("SYNC_NODE") or LAYOUT["node"] or os.path.join(DSH_ROOT, "bin", "dsh-node" + X)
    return n if os.path.exists(n) else (shutil.which("node") or "node")


# ------------------------------------------------------------------ 設定（INTERFACE.md の 4）
# 名前 → (説明, 値の検め方, auto のときの値（None は「PC を調べて決める」）)
def _num(lo, hi, integer=False):
    def f(v):
        x = int(v) if integer else float(v)
        if not lo <= x <= hi:
            raise ValueError(f"{lo}〜{hi} の数")
        return x
    return f


def _choice(*cs):
    def f(v):
        if v not in cs:
            raise ValueError("・".join(cs) + " のどれか")
        return v
    return f


def _tail(v):
    x = int(v)
    if x not in (4, 7, 10):
        raise ValueError("4・7・10 のどれか（10＝省かない）")
    return x


def _effort(v):
    """12/09 エンジン 3（直し 2）: dsh の一覧のエフォートの id（low・medium・high など）．形だけ見る（英小文字で始まる 2〜16 字の 1 語）"""
    v = str(v)
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,15}", v):
        raise ValueError("エフォートの名前（low・medium・high など．英小文字の 1 語）")
    return v


def _model(v):
    ids = [m["id"] for m in catalog().get("models", [])]
    if ids and v not in ids:
        raise ValueError("一覧のモデル（" + "・".join(ids) + "）")
    return v


SCHEMA = {
    "model":            ("使うモデル（auto: PC を調べて，全部 RAM に載るいちばん大きいもの）", _model, None),
    "preset":           ("品質重視 quality（R7）か速度重視 speed（R4）．tail_skip の別名（tail_skip が auto のときだけ見る）", _choice("quality", "speed"), None),
    # 11/15 本人: 起動時の tail skip は R4・R7・R10（R10＝省かない．エンジンへは 0）．API を別のソフトから使うときだけ効く
    "tail_skip":        ("起動時の tail skip 4・7・10（10＝省かない．auto: PC のスペックで推奨の方．API を別のソフトから使うときだけ効く）", lambda v: _tail(v), None),
    "ram_max_gib":      ("RAM の写しの最大の枠 GiB（auto: 空き RAM から決める）", _num(1, 512), None),
    "vram_reserve_mib": ("ほかのアプリのために空けておく VRAM MiB（auto: 画面をつないでいれば 1024，いなければ 512）", _num(0, 16384, True), None),
    # 11/16 係 S4: 起動と，画面からのモデルの切り替えのときに 1 回だけ，ほかのアプリの RAM を追い出して（アプリは閉じない），空いた分を専門家の RAM に回す
    "ram_squeeze":      ("起動・モデルの切り替えのとき，ほかのアプリの RAM を追い出して専門家に回す auto（既定．入）か off", _choice("auto", "off"), "auto"),
    # 11/27 エンジン 3（0.2.0．確認箱 m1127-use-coexist-ram・-prio）: ほかのアプリと一緒に使う．既定は切（decode を遅くしない決まり）
    "coexist":          ("ほかのアプリと一緒に使う on か off（既定）．on は RAM を全体の 2 割（最低 6 GiB）残し，追い出しをせず，CPU と GPU の優先度を下げ，CPU の計算を 2 コア減らす（decode は遅くなる）", _choice("on", "off"), "off"),
    # 11/16: 専門家の並びをこの PC の会話で学習して保存する．測り（Sync-S R4 の dsh の会話）で学習した並びは本家の並びより速くならなかった
    # （93.7 対 96.1 tok/s）ので既定は off（本人の決まり: decode を遅くしない．速くならない物は既定で入れない）
    # 11/20 0.1.3（本人の決定）: 拒否を減らす（無検閲・試験的）．本家 Strata の Experimental speed projection と同じ制御ベクトル
    # （refusal-direction projection．層 4〜44 で h -= (h·v) v）を起動時に読み込む．既定は off．on のときだけ decode が少し遅くなる
    # 11/20 0.1.3（本人の決定．GitHub Issue #5）: 画面の言語．会話の画面で選んだ物を画面が残し，窓の部品（Tauri）が読む．auto は OS の言語
    "ui_lang":          ("画面の言語 auto・en・ja・zh（会話の画面で選んだ物．窓の部品が読む．auto は OS の言語）", _choice("auto", "en", "ja", "zh"), "auto"),
    "refusal_reduction": ("拒否を減らす（無検閲・試験的）on か off（既定）．書かせた内容は使う人の責任", _choice("on", "off"), "off"),
    "expert_learning":  ("専門家の並びをこの PC の会話で学習して保存する on か off（既定）", _choice("on", "off"), "off"),
    # 11/22 0.1.5 候補（本人の決定．GitHub Issue #2）: エンジンの PCIe の受け渡しの方式（--pcie-mode）．auto は起動の道具の表 PCIE_MODE_AUTO で決める
    # （11/23 本人の決定 17:0x．C4: Windows の Radeon は kernel，ほかの GPU は雛形の dma．11/24 9:0x: Linux の Radeon も kernel）．kernel は窓の中の写しのカーネルで RAM の専門家を読む（上流の既定．SDMA・ホストの関数を使わない）
    # 11/23 本人の決定 17:2x: 説明の文は案 B（「、。」）．この表のほかの行は「，．」のまま（頼まれていない）
    "pcie_mode":        ("PCIe の受け渡しの方式 auto（既定）・dma・kernel。auto は Radeon では kernel、ほかの GPU では dma。次の起動から効く", _choice("dma", "kernel"), None),
    # 11/26 エンジン 3（0.2.0．作者の決め 17:3x，案 2）: アプリの更新の続きとして，共通の部品の変わった所だけも更新する（既定で入）．
    # 更新・入れ直しの後の最初の起動で当てる（models_patch.auto_after_update）．失敗してもアプリはそのまま使える
    "update_parts":     ("アプリの更新のあとに、共通の部品も更新する on（既定）か off", _choice("on", "off"), "on"),
    # 11/26 夜 エンジン 3（strata-desktop: 両方の形を切り替えられるように．本人の答えで既定を決める）: 会話の画面の「今すぐ適用」・
    # 「前の部品に戻す」で Strata を止めたあと，中継が起動し直すか（on）．off は画面が「起動し直してください」と出す（今の形）
    "update_parts_restart": ("部品を画面から適用したあと、Strata を自動で起動し直す on か、自分で起動し直す off（既定）", _choice("on", "off"), "off"),
    "context":          ("文脈の長さ（トークン．auto: 262144）", _num(4096, 1048576, True), 262144),
    "api_port":         ("エンジン（API）の待ち受けの番号", _num(1, 65535, True), 8080),
    "api_host":         ("エンジンの待ち受けの番地（127.0.0.1 以外は鍵が要る）", str, "127.0.0.1"),
    # 11/27 エンジン 3（0.2.0．m1127-use-lanapi）: API を LAN に開く．on は 0.0.0.0 で待ち受け，鍵（sync key．無ければ起動のときに作る）が要る
    "lan_api":          ("API を LAN のほかの機器に開く on か off（既定）．on は鍵が要る（無ければ起動のときに作る．sync key show で見る）", _choice("on", "off"), "off"),
    "lan_remote":       ("スマホの接続 off・lan（同じ Wi-Fi）・tailscale", _choice("off", "lan", "tailscale"), "off"),
    # 11/15 app1115 で足した項目（INTERFACE.md の 4 の形に合わせた）
    "dsh_port":         ("dsh web の待ち受けの番号（auto: 新しく入れた PC は 3089，前から dsh を起こしている PC は 3080．12/14 #18）", _num(1, 65535, True), 3080),
    "relay_port":       ("会話の画面（中継）の待ち受けの番号", _num(1, 65535, True), 3081),
    "proxy_port":       ("会話の中継（session-proxy）の待ち受けの番号", _num(1, 65535, True), 8081),
    "dsh_home":         ("自分で起こす dsh の DSH_HOME（auto: SYNC_HOME\\dsh-home）", str, None),
    # 11/15 S2: 配布物の setup が書く項目（係 P）．消さずに持ち回る
    "models_dir":       ("モデルの置き場（auto: SYNC_HOME\\models．setup が見つけた置き場を書く）", str, None),
    "update_feed":      ("更新の置き場（フォルダーか URL．auto: 配布物の一覧の値）", str, None),
    # 11/16: 会話の控え（K/V の保存）．大きいので，既定はモデルと同じドライブ．合計に上限（超えたら古い物から消す）
    "sessions_dir":     ("会話のキャッシュの置き場（auto: モデルの置き場と同じドライブの SyncStrata-sessions．モデルが既定の置き場なら SYNC_HOME\\engine-sessions）", str, None),
    "desktop_auto_start": ("デスクトップアプリを開くときにエンジンを自動で起こす on（既定）か off", _choice("on", "off"), "on"),
    # 11/17: 会話の窓（Tauri の枠）の描き方．枠が settings.json を直接読む（引数 --gpu・環境変数 SYNC_GUI_GPU が先）．次に窓を開くときから効く
    "gui_gpu":          ("会話の窓を GPU で描くか．auto（既定．Linux は白い窓を避ける設定だけ）・on・off（CPU で描く．decode と GPU を取り合わない．CPU は増える）", _choice("auto", "on", "off"), "auto"),
    # 11/27 エンジン 3: auto を「今ある一番大きい控えの 6 本分まで広げる（ドライブに 10 GiB は残す）」に（sessions_cap_auto．6 は本人の決定 3:0x）
    "sessions_max_gib": ("会話のキャッシュの合計の上限 GiB（auto: 20 と，そのドライブの空き＋キャッシュの 1 割の小さい方（最低 2）．今ある一番大きいキャッシュの 6 本分まではそれより広げる．ただしドライブの空きを 10 GiB は残す）", _num(1, 4096), None),
    # 12/04 エンジン 3（長文脈の型．管理の決め 17:27 の E・17:31 の 5〜7）: Melc-L（形のあるモデル）だけの 100 万語の型．既定は切（起動時に K/V の
    # 約 8 GiB を RAM に固定し，索引の鍵 約 1.25 GiB を VRAM に置くので，日常の速さを落とさないよう opt-in．エンジン 1 の 17:27 の見立て）
    "long_context":     ("長い文脈（100 万語．Melc-L だけ）on か off（既定）．on は起動が遅くなり，RAM を約 8 GiB 多く使う", _choice("on", "off"), "off"),
    # 12/04（管理の決め 17:31 の 6）: 262,144 語を超えた会話のキャッシュ（1 本 約 10 GB）．off（既定）＝保存しない，one＝1 本だけ（新しい物を残す）
    "long_sessions":    ("長い会話（262,144 語を超える）のキャッシュ．off（既定．保存しない）か one（1 本だけ保存．1 本 約 10 GB）", _choice("off", "one"), "off"),
    # 12/07 エンジン 3（画面と CLI の一致．本人の GO 11:21）・12/08（draft-guard-cc-1208．単語の守りも既定を入に）: 言語混在防止（serve の
    # script_guard.py）．auto.json へは cli_settings.guard_config が書く．エンジンが持たない時は効かない（画面は出さない）．文は下書き
    "script_guard":     ("言語混在防止（返事を頼みの文字の体系にそろえる．日本語の返事に混ざる簡体字などを抑える）auto（既定．入）か off．次の起動から効く", _choice("auto", "off"), "auto"),
    "script_guard_words": ("言語混在防止の単語の守り（日本語などの文に混ざる英単語を抑える．頼みに書いた単語は残す）on（既定）か off．script_guard が off の間は効かない．次の起動から効く", _choice("on", "off"), "on"),
    # 12/09 エンジン 3（直し 2・3．作者の決め 16:24：reasoning effort の初期値は，最後のセッションで選んでいた値にする）:
    # 新しい会話の最初のエフォート．会話の画面が，モデルの選び・エフォートの選びで選んだ物を書く（composer.js の NewEffort．ui_lang と同じく
    # 画面が書いて別の部品が読む形）．起動の温め（sync_launch.head_warm_body）は，このエフォートの頭で温める（違うと頭の 1〜8 トークン目で外れ，
    # 最初の新しい会話が tools まで読み直す）．auto（既定）＝low（config.js の newSessionModel と同じ）．設定の画面には出さない
    "new_session_effort": ("新しい会話の最初のエフォート（会話の画面で最後に選んだ物を画面が書く．起動の温めもこのエフォートで温める）auto（既定．low）か low・medium・high など", _effort, "low"),
}


def _settings_file():
    p = os.path.join(home(), "settings.json")
    try:
        with open(p, encoding="utf-8-sig") as f:      # 11/15 S2: BOM つきでも読む（手で書いた設定）
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def settings_raw():
    d = _settings_file()
    return {k: d.get(k, "auto") for k in SCHEMA}


def settings_set(name, value):
    if name not in SCHEMA:
        raise KeyError(f"そういう設定はありません: {name}（あるのは {', '.join(SCHEMA)}）")
    d = _settings_file()      # 11/15 S2: 知らない項目（ほかの係が足した物）も消さずに書き戻す
    for k in SCHEMA:
        d.setdefault(k, "auto")
    if value in (None, "", "auto"):
        d[name] = "auto"
    else:
        try:
            d[name] = SCHEMA[name][1](value)
        except ValueError as e:
            raise ValueError(f"{name} は {e}") from None
    if name == "models_dir":
        v = d[name]
        if v != "auto":
            if (not os.path.isabs(v) or (OS.IS_WIN and not os.path.splitdrive(v)[0])
                    or any(ord(c) < 32 for c in v)):
                raise ValueError("Model directory must be an absolute folder path")
            if os.path.lexists(v) and not os.path.isdir(v):
                raise ValueError("Model directory is not a folder")
            d[name] = os.path.normpath(v)
        if d["sessions_dir"] in (None, "", "auto"):
            old = sessions_dir_auto(_models_dir())
            new = sessions_dir_auto(None if v == "auto" else d[name])
            if os.path.normcase(old) != os.path.normcase(new):
                d["sessions_dir"] = old
    p = os.path.join(home(), "settings.json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return d[name]


# 12/14 エンジン 3（0.2.1 #18．本人 OK 00:3x，管理経由）: 本家の dsh（DeepSeek Harness）の `dsh web` の既定は 3080（dsh-web-app の
# cordis.patch.yml）で，私たちの dsh の既定 3080 と同じ．単体の dsh を入れている PC で，後から起こした方が EADDRINUSE で起きない．
# 新しく入れた PC（この SYNC_HOME で dsh をまだ起こしたことが無い＝dsh-home に dsh が最初の起動で作る storages・logs が無い．
# profiles は入れる道具（installer.ps1 の Set-DshProfile・setup.sh）が先に作るので見分けに使えない）だけ，既定を DSH_PORT_NEW にする．
# dsh を起こしたことのある PC と settings.json に番号を書いた PC は 3080 のまま（変えない）．初めて dsh を起こす時に settings.json に
# 書くので，dsh が storages を作った後も同じ番号が続く（start_dsh → _keep_new_dsh_port）
DSH_PORT_OLD = 3080
DSH_PORT_NEW = 3089


def dsh_port_is_new(dsh_home):
    """dsh の番号の既定に DSH_PORT_NEW を使うか（設定が auto の時だけ呼ぶ）．この dsh_home で dsh が一度でも起きていれば（storages か
    logs がある）使わない．作者の PC の常駐の dsh に任せる時（SYNC_USE_DSH_TASK=1．その dsh は 3080）も使わない"""
    if os.environ.get("SYNC_USE_DSH_TASK") == "1":
        return False
    return not any(os.path.exists(os.path.join(dsh_home, d)) for d in ("storages", "logs"))


def effective(overrides=None):
    """設定ファイル → 引数の上書きの順．auto で PC を調べる項目は None のまま返す（sync_launch.choose が決める）"""
    d = settings_raw()
    for k, v in (overrides or {}).items():
        if v is not None:
            d[k] = v if v == "auto" else SCHEMA[k][1](v)
    out = {}
    for k, (_, _, dflt) in SCHEMA.items():
        out[k] = dflt if d[k] == "auto" else d[k]
    if not out["dsh_home"]:
        out["dsh_home"] = os.path.join(home(), "dsh-home")
    if d["dsh_port"] == "auto" and dsh_port_is_new(out["dsh_home"]):   # 12/14 #18: 新しく入れた PC だけ dsh の既定を 3080 から外す
        out["dsh_port"] = DSH_PORT_NEW
    if not out["models_dir"]:
        out["models_dir"] = OS.default_models_dir(home())
    if not out["sessions_dir"]:
        out["sessions_dir"] = sessions_dir_auto(out["models_dir"])
    return out


# ------------------------------------------------------------------ 11/16: 会話の控え（K/V の保存）の置き場と上限
SESSIONS_CAP_GIB = 20.0        # 上限の頭打ち（控え 1 つは 0.4〜0.5 GiB＝本人の 1 時間で 7 個 3.05 GB．20 GiB で 40 会話ほど．中継の 16 個の上限が先に効く）
SESSIONS_CAP_FRAC = 0.10       # そのドライブの（空き＋控え）の 1 割まで
SESSIONS_CAP_MIN = 2.0         # 小さいドライブでも 4 会話ほどは残す
LOW_FREE_GIB = 10.0            # ドライブの空きがこれ未満なら新しい控えは書かない（中継の MIN_SAVE_TOKENS を上げる）
# 11/27 エンジン 3（0.2.0．本人の日常で見つかった: 長いエージェントの会話は控え 1 つが 1.5〜2.2 GiB（11〜16 万語）で，E: の空き 28 GiB の
# 上限 2.94 GiB にはメインとサブエージェントの 2 つも入らず，切り替えのたびに 13〜15 万語を読み直した）: auto の上限は，上の式（20 と 1 割）を
# 下限にして，今ある一番大きい控えの SESSIONS_CAP_LARGEST 本分まで広げる．ただしドライブに LOW_FREE_GIB は残す（空き＋控え−LOW_FREE_GIB まで．
# それより狭いと次の起動で控えを書かなくなる）．エンジンも空きが 4 GiB を切る保存は断る（--session-min-free-mib の既定）．
# 中継も同じ形で，保存のたびにその場の控えの大きさとドライブの空きで決め直す（CAP_LARGEST・CAP_FREE_FLOOR_GIB）
SESSIONS_CAP_LARGEST = 6       # 11/27 本人の決定 3:0x（案は 4）
LONG_SESSION_TOKENS = 262144   # 12/04 エンジン 3（長文脈の型．管理の決め 17:31 の 6）: これを超える会話は「長い会話」（設定 long_sessions）


def sessions_dir_auto(models_dir):
    """モデルの置き場が既定（SYNC_HOME と同じドライブ）なら SYNC_HOME\\engine-sessions，別のドライブなら その親の SyncStrata-sessions"""
    md = os.path.abspath(models_dir or OS.default_models_dir(home()))
    if os.path.splitdrive(md)[0].lower() == os.path.splitdrive(home())[0].lower() or md == os.path.abspath(OS.default_models_dir(home())):
        return os.path.join(home(), "engine-sessions")
    return os.path.join(os.path.dirname(md.rstrip("\\/")), "SyncStrata-sessions")


def _sessions_files(d):
    """会話の控え（*.bin）だけを (最後に使った時刻, 大きさ, 道) の古い順で返す．
    12/09 エンジン 3: 前は index.json と .tmp 以外の全部を数えていた．中継の chat-usage.json（会話ごとの使った量の記録）が一番新しいと，
    prune_sessions の「一番新しい 1 個を残す」がそれに当たって控えが 1 本も残らず（12/09 22:24 の日常），chat-usage.json 自体も
    消す側に入っていた．最後に使った時刻は，中継の index.json の usedAt と書いた時刻の新しい方（戻しただけの会話は書いた時刻が古いまま）．
    index.json が無い・読めない時は書いた時刻だけ（前と同じ）"""
    used_at = {}
    try:
        with open(os.path.join(d, "index.json"), encoding="utf-8") as f:
            for e in json.load(f).get("entries") or []:
                if isinstance(e, dict) and isinstance(e.get("file"), str) and isinstance(e.get("usedAt"), (int, float)):
                    used_at[e["file"]] = e["usedAt"] / 1000.0
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    out = []
    try:
        for f in os.listdir(d):
            p = os.path.join(d, f)
            if f.lower().endswith(".bin") and os.path.isfile(p):
                st = os.stat(p)
                out.append((max(st.st_mtime, used_at.get(f, 0.0)), st.st_size, p))
    except OSError:
        pass
    return sorted(out)


def sessions_cap_auto(free, used, largest):
    """11/27: auto の上限 (下限, 上限) GiB．free＝ドライブの空き，used＝控えの合計，largest＝一番大きい控え"""
    base = max(SESSIONS_CAP_MIN, min(SESSIONS_CAP_GIB, (free + used) * SESSIONS_CAP_FRAC))
    return base, max(base, min(SESSIONS_CAP_LARGEST * largest, free + used - LOW_FREE_GIB))


def sessions_caps(s):
    """11/27: {dir, cap, base, fixed, low}．cap＝今の上限 GiB，base＝auto の下限（設定に値があれば その値），fixed＝設定の値か，low＝空きが少ないか"""
    d = s["sessions_dir"]
    os.makedirs(d, exist_ok=True)
    files = _sessions_files(d)
    used = sum(x[1] for x in files) / GIB
    largest = max((x[1] for x in files), default=0) / GIB
    free = shutil.disk_usage(d).free / GIB
    fixed = s.get("sessions_max_gib")
    if fixed:
        base = cap = float(fixed)
    else:
        base, cap = sessions_cap_auto(free, used, largest)
    return {"dir": d, "cap": cap, "base": base, "fixed": bool(fixed), "low": free < LOW_FREE_GIB,
            "long": s.get("long_sessions") or "off",    # 12/04 エンジン 3（長文脈の型）: 長い会話の保存（中継の LONG_SAVE）
            "free": free, "used": used}                 # 12/09 エンジン 3: prune_sessions が空きの少ない時の残す量に使う


def sessions_plan(s):
    """(置き場, 上限 GiB, 空きが少ないか)"""
    c = sessions_caps(s)
    return c["dir"], c["cap"], c["low"]


def sessions_proxy_env(c):
    """11/27: 中継に渡す上限．設定に値があれば MAX_GIB だけ（固定）．auto は MAX_GIB に下限を渡し，中継がその場の控えの大きさで広げる"""
    # 12/04 エンジン 3（長文脈の型．管理の決め 17:31 の 6）: LONG_TOKENS を超える会話は，LONG_SAVE が one の時だけ 1 本保存する（既定 off＝保存しない）
    lng = {"LONG_TOKENS": str(LONG_SESSION_TOKENS), "LONG_SAVE": "one" if c.get("long") == "one" else "off"}
    if c["fixed"]:
        return {"MAX_GIB": f"{c['cap']:.2f}", "CAP_LARGEST": "0", **lng}     # 0: 環境から受け継いだ値でも広げない
    return {"MAX_GIB": f"{c['base']:.2f}", "CAP_LARGEST": str(SESSIONS_CAP_LARGEST), "CAP_FREE_FLOOR_GIB": f"{LOW_FREE_GIB:.2f}", **lng}


def sessions_room(free, used):
    """12/09 エンジン 3: ドライブの空きが LOW_FREE_GIB を切っている時に，控えが持ってよい量 GiB（空き＋控え−LOW_FREE_GIB．0 未満は 0）．
    ここまで消せば，ドライブの空きは LOW_FREE_GIB に戻る"""
    return max(0.0, free + used - LOW_FREE_GIB)


# 0.2.1 #10（12/13 エンジン 3．12/09 のエンジン 2 のレビュー review-prune-e2-1209.md の低 3）: エンジンは会話の控えを
# 「.＋名前の頭＋.＋16 進＋.tmp」に書いてから名前を替える（conversation_file.cpp 113）．書く途中でエンジンが落ちると，控えと同じ大きさの
# 書きかけが残り，誰も片付けない（.bin だけを数えるので控えの量に入らず，空きだけが減って .bin が余計に消える）．
SESSION_TMP_RE = re.compile(r"^\..+\.[0-9a-f]{16}\.tmp$")   # temp_name: "." + the name's head + "." + %016llx + ".tmp"（エンジン 2 の nit）
SESSION_TMP_MIN_AGE_S = 3600    # これより新しい書きかけは，書いている最中かもしれないので触れない（控え 1 本の書き込みは数秒〜数十秒）


def clean_session_tmps(s, say=print, now=None):
    """控えの置き場の，エンジンの書きかけ（SESSION_TMP_RE）で 1 時間以上古い物を消す．エンジンが待ち受けている間は何もしない
    （書いている最中の物に触れない．止めた後の sync down と，次の起動の前に片付く）．中継の小さな *.tmp（index.json.tmp など．名前が
    「.」で始まらない）と控え（*.bin）には触れない．戻り値は (消した数, 消した大きさ GiB)"""
    try:
        if listening(s["api_port"]):
            return 0, 0.0
        d = sessions_caps(s)["dir"]
        names = os.listdir(d)
    except (OSError, KeyError, TypeError, ValueError):
        return 0, 0.0
    now = time.time() if now is None else now
    n, size = 0, 0
    for f in names:
        if not SESSION_TMP_RE.match(f):
            continue
        p = os.path.join(d, f)
        try:
            st = os.stat(p)
            if not os.path.isfile(p) or now - st.st_mtime < SESSION_TMP_MIN_AGE_S:
                continue
            os.remove(p)
            n += 1
            size += st.st_size
        except OSError:
            pass
    if n:
        say(f"  書きかけのまま残った会話のキャッシュを {n} 個（{size / GIB:.1f} GiB）削除しました。")
    return n, size / GIB


def prune_sessions(s, say=print, keep_newest=1):
    """控えの合計が上限を超えていたら古い物（最後に使った時刻の古い順．_sessions_files）から消す．いちばん新しい keep_newest 個は残す
    （エンジンが今使っている会話の控え）．数えるのも消すのも控え（*.bin）だけ（index.json・chat-usage.json などは数えず，消さない）．
    ドライブの空きが少なければ，上限を「空き＋控え−LOW_FREE_GIB」までに下げる（空きが LOW_FREE_GIB に戻る分だけ消す）．
    12/09 エンジン 3: 前はこの時の上限を 0 にしていて，空き 9.56 GiB・控え 10 本 9.96 GiB の日常で，残せた 9.5 GiB を含めて全部を消した
    （12/09 22:24 の sync down --all）．中継の index.json は，中継が起きたときに無いファイルを外す"""
    clean_session_tmps(s, say)     # 0.2.1 #10: 先に書きかけの残りを消す（空きが戻るので，下の上限が控えを余計に消さない）
    c = sessions_caps(s)
    d, cap = c["dir"], c["cap"]
    if c["low"]:
        cap = min(cap, sessions_room(c["free"], c["used"]))
    files = _sessions_files(d)
    total = sum(x[1] for x in files)
    removed = 0
    for mt, size, p in files[:max(0, len(files) - keep_newest)]:
        if total / GIB <= cap:
            break
        try:
            os.remove(p)
            total -= size
            removed += 1
        except OSError:
            pass
    if removed:
        say(f"  古い会話のキャッシュを {removed} 個削除しました。")
        why = f"．ドライブの空きを {LOW_FREE_GIB:.0f} GiB に戻す分" if c["low"] else ""
        gui_quiet(say, f"  （上限 {cap:.1f} GiB．残り {total / GIB:.1f} GiB{why}．{d}）")
    return removed


def engine_gpu_if_amd():
    """11/22 0.1.5 候補（features の p-multi-gpu-ui．Discord の RX 9060 XT 16 GB（計算用）＋GTX 970 4 GB（画面用）の PC）:
    起動（sync_env.check の pick_gpu．対応する NVIDIA が無ければ Radeon）が Radeon を選ぶなら，その GPU の辞書（名前・VRAM はレジストリの大きさ），
    そうでなければ None．画面の数字（spec の VRAM・sync_mem の VRAM の棒）を nvidia-smi の GPU でなく，エンジンが使う GPU で出すため．
    Radeon の表示アダプターが無い PC（NVIDIA だけの PC）は sync_env の調べを呼ばない（レジストリを 1 回読むだけ．数字は前と同じ）"""
    try:
        import sync_env
        if not any(a.get("vendor_id") == "0x1002" or re.search(r"radeon|\bamd\b", a.get("name") or "", re.I) for a in sync_env._adapters()):
            return None
        g = sync_env.check()["gpu"]
        # 11/22 レビュー L5: 対応外の Radeon（内蔵だけ・古い物．engine が無い）は返さない（起動もしないので画面の値も前と同じに）
        return g if g and g.get("vendor") == "amd" and g.get("engine") else None
    except Exception:
        return None


# ------------------------------------------------------------------ 11/15: PC のスペックと推奨の tail skip
def spec():
    """RAM・VRAM・GPU・CPU．決め方は中継（server.mjs の /m/spec）と同じ控えの決まり（decode の見積もりの式がまだ無いため）:
    VRAM 16 GB 以上，または RAM 48 GB 以上かつ VRAM 12 GB 以上なら R7，ほかは R4（本人の PC＝3080 12 GB・RAM 32 GB は R4）"""
    ram = round(OS.mem_gib()[0], 1)
    gpu, vram = None, 0.0
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=8, creationflags=0x08000000).stdout
        rows = [[x.strip() for x in l.split(",")] for l in o.strip().splitlines() if "," in l]
        if rows:
            best = max(rows, key=lambda r: float(r[1]))
            gpu, vram = best[0], round(float(best[1]) / 1024, 1)
            if len(rows) > 1:     # 11/19 0.1.2: GPU が複数のときは，起動の道具が使う GPU（sync_env の選び）の値で勧める
                import sync_env
                g = sync_env.check()["gpu"]
                if g.get("vendor") == "nvidia" and g.get("name"):
                    gpu, vram = g["name"], float(g.get("vram_gib") or vram)
    except Exception:
        pass
    if gpu:          # 11/22 0.1.5 候補（features の p-multi-gpu-ui）: nvidia-smi が答えても，起動が Radeon を選ぶ PC（画面用の古い NVIDIA＋計算用の Radeon）は Radeon の値で
        g = engine_gpu_if_amd()
        if g:
            gpu, vram = g.get("name") or None, float(g.get("vram_gib") or 0)
    if not gpu:      # 11/16 S2: Radeon（nvidia-smi が無い）は対応環境の調べの値
        try:
            import sync_env
            g = sync_env.check()["gpu"]
            gpu, vram = g.get("name") or None, float(g.get("vram_gib") or 0)
        except Exception:
            pass
    try:
        ov = json.loads(os.environ.get("DSH_SPEC_OVERRIDE") or "{}")
        ram, vram, gpu = ov.get("ram_gib", ram), ov.get("vram_gib", vram), ov.get("gpu", gpu)
    except ValueError:
        pass
    import ramtier   # 11/27 エンジン 3（m1127-use-ramtier）: 48 GB の段も下の段＋1（33 GiB から）．中継の specView と同じ
    high = vram + 0.5 >= 16 or (ramtier.fits(ram, 48) and vram + 0.5 >= 12)
    mr = melc_r(ram, vram)   # 12/08 エンジン 3: 形のあるモデル（Melc）の推奨 R（Sync の recommended_r は前のまま）
    return {"ram_gib": ram, "vram_gib": vram, "gpu": gpu, "threads": os.cpu_count(), "recommended_r": 7 if high else 4,
            "reason": f"この PC は VRAM {vram} GiB・RAM {ram} GiB なので R{7 if high else 4} を勧めます",
            "recommended_r_melc": mr, "reason_melc": f"この PC は VRAM {vram} GiB・RAM {ram} GiB なので Melc は R{mr} を勧めます"}


def melc_r(ram, vram):
    """12/08 エンジン 3（本人 12/06 07:41 の決め．管理の知らせ．本人 12/08 05:10 の念押しも管理経由）: 形のあるモデル（Melc）の推奨 R．
    RAM 32 GB 以上かつ VRAM 12 GB 以上 → R10，RAM 32 GB 以上かつ VRAM 8〜12 GB → R7，RAM 32 GB 未満か VRAM 8 GB 未満 → R4．
    Sync の勧め（recommended_r）は変えない．量の数え方は recommended_r と同じ：RAM は ramtier の段（32 GB の段は 25 GiB から），
    VRAM は +0.5 GiB の余裕（12 GB の 3080 は 11.8 GiB と見える）．中継の melcR（server-pack1115.mjs の specView）と同じ式"""
    import ramtier
    if not ramtier.fits(ram, 32) or vram + 0.5 < 8:
        return 4
    return 10 if vram + 0.5 >= 12 else 7


def engine_tail(r):
    """画面・設定の R（4・7・10）→ エンジンの値（10＝省かない＝0）"""
    return 0 if int(r) >= 10 else int(r)


# 11/15 係 C: 設定 context（差し替え）と kv_format（足す）．auto の値は VRAM で決める（sync_ctx.AUTO_TABLE）
import sync_ctx as _sync_ctx  # noqa: E402
_sync_ctx.install(sys.modules[__name__])


# ------------------------------------------------------------------ モデルの一覧
# 11/15 S2: 配布物の一覧（chat\models\models.dist.json）は local_dir が設定 models_dir からの相対．起動の道具がそれを
# 絶対の道のりにした写しを SYNC_HOME\models-state\catalog.json に書き，自分も中継（DSH_MODELS_CATALOG）もそれを読む．
# 本番の models.json（この PC の日常．絶対の道のり）は形を変えずにそのまま読む．
def _models_dir():
    v = _settings_file().get("models_dir")
    return os.path.abspath(v) if v and v != "auto" else OS.default_models_dir(home())


def resolve_catalog(dist_path, models_dir, out_path, python=None):
    """配布の一覧 → 絶対の道のりの一覧（中身が変わったときだけ書き直す）．書いた先を返す"""
    with open(dist_path, encoding="utf-8-sig") as f:
        c = json.load(f)
    for e in (c.get("models") or []) + (c.get("shared") or []):
        rel = e.get("local_dir", "")
        if os.path.isabs(rel) or re.match(r"^[A-Za-z]:", rel):
            raise ValueError(f"配布の一覧の local_dir は相対の道のりにする: {e.get('id')}")
        e["local_dir"] = os.path.normpath(os.path.join(models_dir, rel))
        e.pop("start_config", None)       # 配布物では起動の道具が起動の設定を作る（中継は SYNC_LAUNCHER 経由）
    c["models_dir"] = models_dir
    if python:
        c["python"] = python              # 中継がダウンロードの道具（model_dl.py）を流す Python＝同梱の物
    text = json.dumps(c, ensure_ascii=False, indent=1)
    try:
        with open(out_path, encoding="utf-8") as f:
            if f.read() == text:
                return out_path
    except OSError:
        pass
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(out_path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, out_path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return out_path


def configurable_catalog():
    dist = LAYOUT["catalog_dist"]
    return not (os.environ.get("SYNC_CATALOG") or LAYOUT["catalog"]) and bool(dist and os.path.isfile(dist))


def catalog_path():
    """読むモデルの一覧の道のり: 環境変数 SYNC_CATALOG → 本番の一覧（layout.dev.json の catalog）→ 配布の一覧を書き出した物"""
    if os.environ.get("SYNC_CATALOG"):
        return os.environ["SYNC_CATALOG"]
    if LAYOUT["catalog"]:
        return LAYOUT["catalog"]
    dist = LAYOUT["catalog_dist"]
    root = _models_dir()
    # A running relay and its workers retain their catalog when settings change.
    key = hashlib.sha256(os.fsencode(os.path.normcase(root))).hexdigest()
    out = os.path.join(home(), "models-state", "catalogs", key + ".json")
    if dist and os.path.isfile(dist):
        py = LAYOUT["python"] if LAYOUT["kind"] == "installed" and LAYOUT["python"] and os.path.isfile(LAYOUT["python"]) else None
        try:
            return resolve_catalog(dist, root, out, py)
        except (OSError, ValueError):
            pass
    return out


def catalog():
    try:
        with open(catalog_path(), encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"models": [], "shared": []}


def complete(entry):
    fs = entry.get("files") or []
    return bool(fs) and all(os.path.isfile(os.path.join(entry["local_dir"], f["path"])) and
                            os.path.getsize(os.path.join(entry["local_dir"], f["path"])) == f["bytes"] for f in fs)


def parts_of(c, m):
    """12/04 エンジン 3（Melc．管理の決め 17:27 の B の 1．中継の partsOf と同じ数え方）: モデルの行が使う共通の部品（一覧の shared の行）．
    行の needs（Sync の行は全部持つ）．形のある行で needs が無ければ無し．m が None か，形も needs も無い行は，形の無い行（Sync）の部品
    （needs の無い一覧では全部＝前と同じ）．Melc-L の部品は Sync の部品と同じ role の名前（--native など）を持つので，ほかのモデルの部品を
    渡さない・数えない"""
    shared = c.get("shared", [])
    if m is not None and isinstance(m.get("needs"), list):
        want = set(m["needs"])
        return [s for s in shared if s.get("id") in want]
    if m is not None and m.get("shape"):
        return []      # 形のモデルで needs の無い行: 部品は無し（sync_launch.pick_parts と同じ．main は done 7 で止める）
    # m が None か，形も needs も無い行（needs より前の一覧・作者の packs_extra）: 形の無い行（Sync）の部品＝その行の needs と，needs の無い
    # 行にはどの行の needs にも無い部品．needs の無い一覧では全部（前と同じ）．12/04 エンジン 2 のレビュー 18:05 の 2: 前の案（どの行の needs にも
    # 無い部品だけ）では，日常の一覧（Sync の行は全部 needs を持つ）で作者の packs_extra の行が部品を 1 つも受け取らなかった
    named = {i for x in c.get("models", []) if isinstance(x.get("needs"), list) for i in x["needs"]}
    loose = {s.get("id") for s in shared if s.get("id") not in named}
    ids = set()
    for x in c.get("models", []):
        if not x.get("shape"):
            ids |= set(x["needs"]) if isinstance(x.get("needs"), list) else loose
    if not c.get("models"):
        ids = loose
    return [s for s in shared if s.get("id") in ids]


def models_state():
    """installed: pack のそろったモデル．ready: そのうち起動できる物（準備中でなく，自分の部品のうち任意でない物がそろっている）．
    missing_shared: 起動できる物が 1 つも無い時に足りない部品（pack のある行の分．pack が 1 つも無ければ Sync の行の分）．起動できる物が
    あれば []．12/04 エンジン 3（Melc）: 前は「任意でない部品が 1 つでも無ければ初めての起動」で，手元が Melc だけの PC は Sync の部品を
    数えて止まっていた（管理の決め 17:27 の A＝手元が Melc だけなら Melc を起こす，に届かなかった）．Sync だけの一覧では前と同じ"""
    c = catalog()
    rows = c.get("models", [])
    installed = [m["id"] for m in rows if complete(m)]

    def lacks(m):
        if m.get("shape") and not m.get("needs"):
            return ["(needs)"]       # 形のモデルは needs が要る（無い行は main が done 7 で止める）．一覧の部品ではないので missing_shared には出ない
        return [s["id"] for s in parts_of(c, m) if not s.get("optional") and not complete(s)]
    lack = {m["id"]: lacks(m) for m in rows if complete(m) and not m.get("pending")}
    ready = [i for i, v in lack.items() if not v]
    if ready:
        missing = set()
    elif lack:
        missing = {i for v in lack.values() for i in v}
    else:
        missing = {s["id"] for s in parts_of(c, None) if not s.get("optional") and not complete(s)}
    missing_shared = [s["id"] for s in c.get("shared", []) if s.get("id") in missing]
    return {"installed": installed, "ready": ready, "missing_shared": missing_shared, "catalog": catalog_path()}


def shared_paths(needs=None):
    """共通の部品の置き場（エンジンの設定に入れる）．role → 道のり．
    12/04 エンジン 3（Melc）: needs（一覧のモデルの行の "needs"）を渡すと，その部品だけ（Melc の部品と Sync の部品は同じ role の名前
    （--native など）を持つので，モデルごとに絞る）．None なら今までどおり全部"""
    out = {}
    want = None if needs is None else set(needs)
    for s in catalog().get("shared", []):
        if want is not None and s.get("id") not in want:
            continue
        if not complete(s) or not s.get("files"):
            continue
        d = s["local_dir"]
        if len(s["files"]) == 1:
            p = os.path.normpath(os.path.join(d, s["files"][0]["path"]))
        else:   # 11/15 夜: 置き場の中の並び（<id>/<ファイル>）のまま落とした物は，ファイルの共通のフォルダー
            p = os.path.normpath(os.path.join(d, os.path.commonpath([os.path.dirname(f["path"]) or "." for f in s["files"]])))
        for r in s.get("role") or []:
            out[r] = p
    return out


def missing_needs(needs):
    """12/04 エンジン 3（Melc）: モデルの行の "needs" のうち，手元でそろっていない共通の部品の id（そろっていれば []）．
    任意の部品（optional．画像の mmproj）は数えない（無ければ画像を読まずに起こす．Sync と同じ．12/04 17:4x）．一覧に無い id は足りない"""
    sh = catalog().get("shared", [])
    have = {s.get("id") for s in sh if complete(s)}
    opt = {s.get("id") for s in sh if s.get("optional")}
    return sorted(i for i in set(needs or []) if i not in have and i not in opt)


def engine_kind():
    """12/04 エンジン 3: 入れた先で使う Strata のエンジンの種類（cuda13・cuda12・hip-*）．_layout が選んだ exe の置き場 engine-<種類>\\bin から読む
    （_layout の "engine_kind" は sync_env の選んだ種類で，その置き場に exe が無く前の並び engine\\bin に落ちた時も種類を持つ．形のエンジンは
    実際に使う置き場の隣に置くので，ここは置き場から読む）．前の並び（engine\\bin）や作者の並びは None"""
    eb = os.path.dirname(LAYOUT.get("engine_exe") or "")
    part = os.path.basename(os.path.dirname(eb)) if eb else ""
    return part[len("engine-"):] if part.startswith("engine-") and len(part) > len("engine-") else None


def _geometry_key(exe):
    """engine_geometry の控えの鍵: 道のり｜大きさ｜先頭と末尾の 1 MiB の sha256．12/04（エンジン 2 のレビュー 20:3x の 1）: 配布の zip は
    時刻を全部そろえる（12/01 の教訓）ので時刻は鍵にしない．PE は節の詰め物で小さな直しでは大きさが変わらないので，中身の印を入れる．
    読めなければ None"""
    import hashlib
    try:
        size = os.path.getsize(exe)
        h = hashlib.sha256()
        with open(exe, "rb") as f:
            h.update(f.read(1 << 20))
            if size > (2 << 20):
                f.seek(size - (1 << 20))
            h.update(f.read(1 << 20))
    except (OSError, TypeError, ValueError):
        return None
    return f"{os.path.normcase(os.path.abspath(exe))}|{size}|{h.hexdigest()[:32]}"


def engine_lib_env(exe, lib_dirs=None):
    """0.2.1 #15（12/13 エンジン 3）: エンジンを直に流す時の環境．serve（server.py の engine_env）と同じく，ライブラリの置き場（既定は
    exe の bin と，あれば bin/rocm/bin・bin/rocm/lib＝_layout・shape_engine の engine_lib_dirs と同じ並び）を PATH（Windows）か
    LD_LIBRARY_PATH（Linux）の頭に足す．sync_env.hip_ordinal の strata-device と同じ形"""
    b = os.path.dirname(os.path.abspath(exe))
    cand = lib_dirs if lib_dirs else [b, os.path.join(b, "rocm", "bin"), os.path.join(b, "rocm", "lib")]
    dirs = [d for d in cand if d and os.path.isdir(d)]
    env = dict(os.environ)
    var = "PATH" if OS.IS_WIN else "LD_LIBRARY_PATH"
    if dirs:
        env[var] = os.pathsep.join(dirs + ([env[var]] if env.get(var) else []))
    return env


def engine_geometry(exe, save=True):
    """12/04 エンジン 3（形の照らし．管理の GO 20:28．本家 terminal/strata_control/shape_engine.py と同じ考え）: エンジンの組みの形．
    `strata --geometry` の答え（Flash-Next＝flash_next，Melc＝q4_lite）．GPU を起こさずに 1 行を出して終わる（エンジン 1 20:29．generate.cpp
    4641．E: の写しで 0.3〜1.4 秒）．_geometry_key を鍵に run\\geometry.json へ控え，同じ exe には聞き直さない．save=False（sync up --dry）は
    控えを読むだけで書かない（エンジン 2 のレビュー 20:3x の 2）．答えない・読めない時は None（控えない＝次の起動でまた聞く）"""
    key = _geometry_key(exe)
    if key is None:
        return None
    cache_p = path("run", "geometry.json")
    try:
        with open(cache_p, encoding="utf-8") as f:
            cache = json.load(f)
        if not isinstance(cache, dict):
            cache = {}
    except (OSError, ValueError):
        cache = {}
    if cache.get(key):
        return cache[key]
    try:
        # 0.2.1 #15（12/13 エンジン 3．エンジン 1 の 12/12 の nit）: serve と同じライブラリの置き場を渡す（Linux の Radeon のエンジンは
        # bin/rocm/lib の libhipblas が無いと読み込みで落ち，形が None になって照らしが黙って飛んでいた）
        r = subprocess.run([exe, "--geometry"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                           stdin=subprocess.DEVNULL, cwd=os.path.dirname(os.path.abspath(exe)), env=engine_lib_env(exe),
                           creationflags=0x08000000)
        lines = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
        g = lines[-1].split()[0] if r.returncode == 0 and lines else None
    except (OSError, ValueError, subprocess.SubprocessError):
        g = None
    if not g or not re.fullmatch(r"[a-z0-9_]{2,32}", g):
        return None
    if not save:
        return g
    cache[key] = g
    try:
        with open(cache_p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(cache_p + ".tmp", cache_p)
    except OSError:
        pass
    return g


def pack_shape(pack_dir):
    """12/04 エンジン 3（形の照らし）: pack の MANIFEST.json の "shape"．欄が無ければ flash_next（Sync の pack の MANIFEST は name・variant・
    engine・files だけ）．MANIFEST.json が無い・読めない時は None（作者の手で置いた pack など．pack の照らしは飛ばす）"""
    try:
        with open(os.path.join(pack_dir, "MANIFEST.json"), encoding="utf-8-sig") as f:
            m = json.load(f)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(m, dict):
        return None
    return str(m.get("shape") or "flash_next")


def engine_parts_mismatch():
    """12/04 エンジン 3（検閲解除の直し 3．管理の GO 17:31）: 入れた先の記録（<入れた先>\\state\\state.json の components）で，engine（serve と
    engine\\data）と，この PC の GPU の engine-<種類>（strata.exe）の版が違えば (engine の版, 種類, engine-<種類> の版)．同じ・記録が無い・
    入れた先でない時は None．公開の道具は engine と engine-* に同じ版を付ける（0.1.3・0.1.4 は 0.2.7-win1120，0.2.0 の候補は 0.2.7-win1202）．
    違うのは，更新が GPU の種類を調べられずに engine-<種類> を入れ替えなかった時（0.1.0〜0.1.4 の update は黙って飛ばした）"""
    if LAYOUT.get("kind") != "installed":
        return None
    kind = engine_kind()
    if not kind:
        return None
    try:
        st = json.load(open(os.path.join(os.path.dirname(APP), "state", "state.json"), encoding="utf-8-sig"))
        comps = st.get("components") or {}
        a, b = (comps.get("engine") or {}).get("version"), (comps.get(f"engine-{kind}") or {}).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return (a, kind, b) if a and b and a != b else None


REFUSAL_RANGE_DEFAULT = [4, 44]   # 配っている Flash-Next の方向の .json（本家 esp-1120）の layer_range．その .json は配っていない


def refusal_files(base=None, shape=None):
    """12/05 エンジン 3（② の下書き．管理 13:1x）: 拒否を減らす方向を，元のモデル（一覧の行の base_name．Melc は Qwen4-35B-A3B）ごとに選ぶ．
    base が無い行（Flash-Next）は今までどおり置き場の 2 本（refusal_vector・refusal_vector_2）．base がある行は refusal_dir の
    <base>-experimental-speed-projection.gguf（1 本目）と同じ名前の -2.gguf（2 本目）．層の範囲は 1 本目と同じ名前の .json の layer_range
    （Melc は [8, 33]）．.json が無いか読めなければ REFUSAL_RANGE_DEFAULT（今までの 4〜44）．エンジンは tensor の無い層と 0 の層を飛ばし，
    層の数より先は切り詰める（エンジン 1 12:58・13:05）ので，範囲の外の層は掛からない．
    {"base", "vector", "vector_2"（無ければ None）, "layer_range": [first, last], "range_from": "json"|"default"} か None（1 本目が無い）．
    12/05（エンジン 2 のレビュー 13:15）: 形のある行（shape）で base が無ければ None（Flash-Next の幅 2560 の方向を渡すとエンジンが rc 2 で
    止まる．前の `not shape` の守り）．base は道のりに使うので [A-Za-z0-9._-] だけ（一覧は models.override で書き換えられる）"""
    if shape and not base:
        return None
    if base and not re.fullmatch(r"[A-Za-z0-9._-]+", str(base)):
        return None
    if not base:
        v, v2 = LAYOUT.get("refusal_vector"), LAYOUT.get("refusal_vector_2")
    else:
        d = LAYOUT.get("refusal_dir")
        stem = os.path.join(d, f"{base}-experimental-speed-projection") if d else None
        v = stem + ".gguf" if stem and os.path.isfile(stem + ".gguf") else None
        v2 = stem + "-2.gguf" if stem and os.path.isfile(stem + "-2.gguf") else None
    if not v:
        return None
    rng, frm = list(REFUSAL_RANGE_DEFAULT), "default"
    try:
        r = json.load(open(os.path.splitext(v)[0] + ".json", encoding="utf-8")).get("layer_range")
        if (isinstance(r, list) and len(r) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in r)
                and 1 <= r[0] <= r[1]):
            rng, frm = [r[0], r[1]], "json"
    except (OSError, ValueError, AttributeError):
        pass
    return {"base": base or None, "vector": v, "vector_2": v2 if v2 and os.path.isfile(v2) else None, "layer_range": rng,
            "range_from": frm}


def shape_engine(shape):
    """12/04 エンジン 3（Melc．管理の決め 16:55・16:58）: 形の違うモデル（Melc-L＝q4_lite）のエンジン．Strata のエンジン engine-<種類> を
    置き換えず，その隣の部品 engine-<種類>-<形>（本家 0.2.23 の shape engine の考えを私たちの部品の形に写した物）．
    {"engine_exe", "engine_lib_dirs", "vision_exe"}，無ければ None．作者の並び（layout.dev.json）は "shape_engines" の {形: {...}}"""
    if not shape:
        return None
    if LAYOUT.get("kind") == "installed":
        kind = engine_kind()
        if not kind:
            return None
        bin_ = os.path.join(APP, f"engine-{kind}-{shape}", "bin")
        exe = os.path.join(bin_, "strata" + X)
        if not os.path.isfile(exe):
            return None
        vis = os.path.join(bin_, "strata-vision" + X)
        # 12/12 (handoff-1212 §1 D): + bin/rocm/lib, as the installed layout above (the shape engines: Melc-L's q4_lite on a Linux Radeon)
        return {"engine_exe": exe, "engine_lib_dirs": [bin_] + [d for d in (os.path.join(bin_, "rocm", "bin"), os.path.join(bin_, "rocm", "lib")) if os.path.isdir(d)],
                "vision_exe": vis if os.path.isfile(vis) else None}
    d = (LAYOUT.get("shape_engines") or {}).get(shape) or {}
    exe = d.get("engine_exe")
    if not exe or not os.path.isfile(exe):
        return None
    vis = d.get("vision_exe")
    return {"engine_exe": os.path.normpath(exe),
            "engine_lib_dirs": [os.path.normpath(x) for x in d.get("engine_lib_dirs") or [os.path.dirname(exe)]],
            "vision_exe": os.path.normpath(vis) if vis and os.path.isfile(vis) else None}


# ------------------------------------------------------------------ 起こしたプロセスの記録
def _listen_ports():
    """待ち受けている TCP の番号の集まり（OS に聞く．つなぎに行かない）．11/15 S2: Windows では待ち受けの無い番号への
    つなぎが断られるまで 約 0.5〜1 秒かかり，status が毎回 2〜4 秒かかっていた．中身は oscompat.listen_ports"""
    return OS.listen_ports()


def listening(port, host="127.0.0.1"):
    ports = _listen_ports() if host in ("127.0.0.1", "localhost") else None
    if ports is not None:
        return int(port) in ports
    s = socket.socket()
    s.settimeout(0.5)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def _proc_created(pid):
    """プロセスの生まれた時刻（OS ごとの数）．無ければ None（oscompat）"""
    return OS.proc_created(pid)


def procs():
    try:
        return json.load(open(path("run", "procs.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_procs(d):
    p = path("run", "procs.json")
    json.dump(d, open(p + ".tmp", "w", encoding="utf-8"), indent=1)
    os.replace(p + ".tmp", p)


def remember(name, pid, port=None, **more):
    d = procs()
    d[name] = {"pid": pid, "created": _proc_created(pid), "port": port, "at": time.time(), **more}
    _save_procs(d)


def alive(name):
    r = procs().get(name)
    return bool(r) and r.get("created") is not None and _proc_created(r["pid"]) == r["created"]


def stop(name):
    """記録した番号のプロセスを止める（生まれた時刻も合うときだけ）．止めたら True"""
    d = procs()
    r = d.get(name)
    if not r:
        return False
    ok = False
    if r.get("created") is not None and _proc_created(r["pid"]) == r["created"]:
        ok = OS.terminate(r["pid"])
    d.pop(name, None)
    _save_procs(d)
    return ok


def _children(pid, created):
    """pid の子（親の番号が pid で，親より後に生まれた物）の番号．孫まで"""
    pairs = OS.proc_pairs()
    out, todo = [], [(pid, created)]
    while todo:
        ppid, pc = todo.pop()
        for c, par in pairs:
            if par == ppid and c != ppid:
                cc = _proc_created(c)
                if cc is not None and pc is not None and cc >= pc and (c, cc) not in out:
                    out.append((c, cc))
                    todo.append((c, cc))
    return out


def stop_tree(name):
    """記録した番号のプロセスと，その子・孫（生まれた時刻で確かめた物だけ）を止める（11/15 S2．stop-strata.ps1 の代わり）"""
    r = procs().get(name)
    if not r or r.get("created") is None or _proc_created(r["pid"]) != r["created"]:
        return stop(name)
    kids = _children(r["pid"], r["created"])
    ok = stop(name)
    for c, cc in kids:
        if _proc_created(c) == cc:
            OS.terminate(c)
    return ok


NO_WINDOW = 0x08000000 | 0x00000200   # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP（窓を出さず，起こした端末を閉じても残る）


def spawn(name, cmd, env=None, log=None, port=None, cwd=None):
    out = open(log, "a", encoding="utf-8") if log else subprocess.DEVNULL
    p = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                         close_fds=True)
    try:
        remember(name, p.pid, port)
    except Exception:
        # 12/14 エンジン 3（0.2.1 #18c．GitHub #21・作者の決め 02:13：両方入れる）: 記録（procs.json）に書けなかったら，起こしたばかりの子を
        # その場で止めてから上げる．前は子が記録なしで残り，次の起動がその番号を「ほかのアプリ」と見て 1 つずつずらしていった
        _stop_unrecorded(p)
        raise
    return p


def _stop_unrecorded(p):
    """記録できなかった子（とその子）を止める．起こした直後なので木は自分の物だけ"""
    try:
        if OS.IS_WIN:
            subprocess.run([OS.sys32("taskkill.exe"), "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW, timeout=30)
        else:
            p.kill()
        p.wait(timeout=10)
    except Exception:     # noqa: BLE001  止められなくても元の例外を上げる
        pass


def ensure_run_access(say=print):
    """12/14 エンジン 3（0.2.1 #18c）: 起動の頭で SYNC_HOME\\run（procs.json・起動の記録・ログインの URL の置き場）を読み書きできるかを見る．
    できなければ ACL を受け継ぐ形に戻し（持ち主は締め出されていても戻せる），今の利用者の SID で絞り直す．0.2.0 の restrict が %USERNAME%
    の名前で許して利用者を締め出した家（GitHub #21 の候補 A）の手当て．読み書きできれば True"""
    run = os.path.join(home(), "run")
    private = os.path.join(run, "private")      # （エンジン 2 の低 1）apikey が別に restrict する鍵の置き場．ここだけ締め出された家もありうる
    bad = [d for d in (run, private) if os.path.isdir(d) and not OS.rw_ok(d)]
    if not bad:
        return True
    ok = True
    for d in bad:
        OS.reset_acl(d)
        if not OS.rw_ok(d):
            ok = False
            gui_quiet(say, f"  （{os.path.basename(d)} を読み書きできない．ACL を戻しても直らない）")
            continue
        tight = restrict(d)          # （小 1）戻り値で文を分ける．False の時は restrict が受け継ぐ形に戻している
        gui_quiet(say, f"  （{os.path.basename(d)} を読み書きできなかったので，ACL を受け継ぐ形に戻し，" +
                  ("利用者の SID で絞り直した）" if tight else "絞り直しはできなかった．受け継ぐ ACL のまま）"))
        ok = ok and OS.rw_ok(d)
    return ok


def restrict(p):
    """このファイル（やフォルダー）を今の利用者だけが読めるようにする（oscompat）．12/14 #18c: 利用者は SID で指し，付けた後に読み書き
    できなければ元に戻して False"""
    return OS.restrict(p)


def wait_port(port, secs, proc=None):
    t0 = time.time()
    while time.time() - t0 < secs:
        if listening(port):
            return True
        if proc is not None and proc.poll() is not None:
            return False
        time.sleep(0.5)
    return listening(port)


def http_ok(url, timeout=3):
    try:
        return urllib.request.urlopen(url, timeout=timeout).status < 500
    except urllib.error.HTTPError as e:
        return e.code < 500
    except Exception:
        return False


# ------------------------------------------------------------------ dsh（会話の中継 → dsh web → 会話の画面の中継）
def task_exists():
    if not OS.IS_WIN:
        return False       # Linux にはこの PC の常駐のタスク（DshAutoStart）は無い
    r = subprocess.run(["schtasks", "/Query", "/TN", "DshAutoStart"], capture_output=True, creationflags=0x08000000)
    return r.returncode == 0


# ------------------------------------------------------------------ 11/16: ウェブ検索（RustXNG）
# 差し込み dsh-rustxng（MIT．配布物の dsh の部品の plugins/ に同梱）で，dsh の内蔵の web_search の裏側を RustXNG にする．
# RustXNG 本体（AGPL-3.0）は配布しない: 初めて検索したときに差し込みが作者の配布元（11/26 から GitLab）の固定の版から DSH_HOME/bin に落とし
# （本家の .sha256 で照らす），使わない間は止める（idleMinutes）．起動の道具は，dsh を起こす前に置いてある本体を下の固定の sha256 で
# 照らし，合わなければ消す（次の検索で落とし直す）．127.0.0.1:8888 に RustXNG がいればそれを使い，別の物がいれば別の番号で起こす．
# 11/26 エンジン 3（0.2.0．本人の決定 17:3x）: 配布元は GitLab（sahenjp/rustxng-mirror．GitHub の本家は 11/22 から 404）．
# 版は Windows・Linux とも v0.32.0（GitLab で Windows 版がある最新）．sha256 は 11/26 に落として配布元の .sha256 と照らした値．
# 12/07 エンジン 3（GitHub #12．下書き）: 固定の sha256 と違っても，--version に RustXNG と答えて rc 0 で終わる本体は消さずに残す
# （利用者が自分で組んだ・別の版を置いた本体．配布元が消えると，消した物は落とし直せず検索が止まる）．走らない・答えない・時間切れの
# 物（途中で切れた落とし物など）は横の rustxng(.exe).bad-<時刻> へ移す（消さない．一時の失敗で正しい本体を失っても戻せる．
# 移した物は 1 つだけ残す）．差し込みは本体が無いと落とし直すので，検索の動きは消した時と同じ．固定の値はこの RUSTXNG の 1 か所．
# ただし差し込みは置き場に本体があると落とし直さない（install-binary.js 'already installed'）ので，ここを上げても，残した本体の
# ある PC には届かない（届くのは新しい PC と答えない本体だけ．12/07 エンジン 2 の監査 中 1）．
RUSTXNG = {"version": "0.32.0", "port": 8888, "idle_minutes": 30,
           "sha256": {"windows": "58ee07c420f5d3787024210c1e2fedc8685b6593ae9d8cfadf56db632950eca1",
                      "linux": "b19d2fbea16a1b182823edad000518391d435a1a9cca8d182ec61a6df38a484e"}}
SEARCH_BEGIN = "# >>> sync-strata: web search (RustXNG). The launcher rewrites this block on every start; do not edit."
SEARCH_END = "# <<< sync-strata: web search"


def search_plugin():
    p = os.path.join(DSH_ROOT, "plugins", "dsh-rustxng", "index.js")
    return p if os.path.isfile(p) else None


def search_port():
    """RustXNG の番号: 8888 に RustXNG がいればそれ（例 この PC の本人の物），何もいなければ 8888（差し込みが起こす），
    別の物がいれば 8889〜8899 の空いている番号"""
    base = int(os.environ.get("SYNC_RUSTXNG_PORT") or RUSTXNG["port"])     # 試し用に替えられる
    try:
        if urllib.request.urlopen(f"http://127.0.0.1:{base}/healthz", timeout=2).status == 200:
            return base, "existing"
    except Exception:
        pass
    if not listening(base):
        return base, "free"
    for p in range(base + 1, base + 12):
        if not listening(p):
            return p, "other"
    return base, "busy"


def _rustxng_answers(exe, timeout=5):
    """12/07 エンジン 3（GitHub #12）: 本体に --version を尋ね，rc 0 で答えに "rustxng"（大文字小文字は問わない）があれば，その行
    （表示できる ASCII だけ，80 字まで）を返す．走らない・時間切れ・rc 0 でない・違う答えは None．
    引数は列で渡す（shell を通さない．道のりは DSH_HOME/bin の決まった名前だけ）．入力は閉じ，窓は出さない．答えは管でなく
    一時ファイルに受ける（孫が管を握ったままでも，時間切れの後に待ち続けない．12/05 の教訓）．読むのは頭の 8 KiB だけ"""
    import tempfile
    try:
        with tempfile.TemporaryFile() as out:
            try:
                r = subprocess.run([exe, "--version"], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                   cwd=os.path.dirname(exe), timeout=timeout, creationflags=0x08000000 if OS.IS_WIN else 0)
            except subprocess.TimeoutExpired:
                return None
            out.seek(0)
            text = out.read(8192).decode("utf-8", "replace")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    line = next((x.strip() for x in text.splitlines() if "rustxng" in x.lower()), None)
    return re.sub(r"[^\x20-\x7e]", "?", line)[:80] if line else None


def search_pin_check(dsh_home, say=print):
    """DSH_HOME/bin の RustXNG 本体を固定の sha256 で照らす．合えば True．合わなくても RustXNG として答える本体は残して "kept"
    （12/07 GitHub #12）．答えない物は横の .bad-<時刻> へ移して False（次の検索で落とし直す．移せなければ前のとおり消す）．
    無ければ None"""
    import hashlib
    exe = os.path.abspath(os.path.join(dsh_home, "bin", "rustxng" + X))   # 相対の dsh_home でも cwd と重ならない（監査 中 2）
    if not os.path.isfile(exe):
        return None
    h = hashlib.sha256()
    with open(exe, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    want = RUSTXNG["sha256"]["windows" if OS.IS_WIN else "linux"]
    if h.hexdigest() != want:
        ver = _rustxng_answers(exe)
        if ver:
            gui_quiet(say, f"  （{exe} は固定の版と違いますが，RustXNG として動くので残します: {ver}）")
            return "kept"
        bad = exe + ".bad-" + time.strftime("%Y%m%d-%H%M%S")
        try:
            os.replace(exe, bad)      # 12/07（監査 中 2）: 消さずに移す．時間切れ・一時ファイルが作れない等の一時の失敗でも戻せる
            done = f"{os.path.basename(bad)} へ移しました"
            for p in os.listdir(os.path.dirname(exe)):          # 移した物は今の 1 つだけ残す
                if p.startswith(os.path.basename(exe) + ".bad-") and p != os.path.basename(bad):
                    try:
                        os.remove(os.path.join(os.path.dirname(exe), p))
                    except OSError:
                        pass
        except OSError:
            try:
                os.remove(exe)
                done = "消しました"
            except OSError:
                return False
        say("  ウェブ検索の部品を入れ直します。")
        gui_quiet(say, f"  （{exe} が固定の版と違い，RustXNG として答えないので{done}．次の検索で落とし直します）")
        return False
    return True


# 11/22 エンジン 3（0.1.5 の候補）: RustXNG の配布元が消えたとき（11/22: sahenjp/RustXNG → 301 → RustXNG/RustXNG → 404）．
# 本体も無い PC（新しく入れた PC）では，検索のたびに落とし直しが 404 で失敗し，モデルには「RustXNG を自分で起こせ」という英語の文だけが
# 届く（本当の理由は差し込みの中に隠れる）．配布元を確かめ（11/26 から 1 日に 1 回まで．search_source_cached），消えていたら検索の差し込みを外し，DSH_HOME の AGENTS.md
# （dsh の全部の型が全体の指示として読む）に「検索は今使えないと利用者に伝えて続ける」を書く．戻っていれば両方とも元に戻す（自動）．
# 本体が置いてある・8888 に RustXNG がいる・つながらない（オフライン）ときは今までどおり．SYNC_SEARCH_FALLBACK=0 で切る．
RUSTXNG_BASE = "https://gitlab.com/api/v4/projects/89398191/packages/generic/rustxng"   # 11/26: 前は github.com/sahenjp/RustXNG の releases
SEARCH_SOURCE_TTL = 24 * 3600   # 11/26 本人: 配布元の確かめは 1 日に 1 回まで（裏の糸．結果は run\search-source.json に取っておく）
SEARCH_NOTE_BEGIN = "<!-- >>> sync-strata: web search notice. The launcher rewrites this block on every start; do not edit. -->"
SEARCH_NOTE_END = "<!-- <<< sync-strata: web search notice -->"
SEARCH_NOTE = ("Web search is unavailable right now: its search component (RustXNG) can no longer be downloaded from its publisher. "
               "If the user asks you to search the web or needs current information, first tell them plainly that web search is "
               "temporarily unavailable, then continue with your own knowledge and say that it may be out of date. Do not call "
               "web_search, and do not ask the user to install or start anything for it. Reply in the user's language.")
SEARCH_GONE_SAY = "  ウェブ検索は今は使えません（配布元が停止中）。会話はふつうに使えます。"
SEARCH_GONE_SAY_OLD = "  ウェブ検索は現在使用できません（検索部品の配布元が公開停止中のため）。会話は通常どおり使用できます。配布元が復旧すると、次回の起動から自動で使用できるようになります。"   # 11/22 本人が案 B に決定


def search_asset_url():
    """差し込みが落とす本体の URL（差し込み lib/install-binary.js の assetName・assetUrl と同じ形）"""
    v = RUSTXNG["version"]
    triple, ext = ("x86_64-pc-windows-msvc", ".exe") if OS.IS_WIN else ("x86_64-unknown-linux-gnu", "")
    return f"{RUSTXNG_BASE}/{v}/rustxng-v{v}-{triple}{ext}"


class _KeepHead(urllib.request.HTTPRedirectHandler):
    """転送（301・302）の後も HEAD のまま（Python 3.12 の urllib は GET に変える → 本体を丸ごと落としてしまう）"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        r = super().redirect_request(req, fp, code, msg, headers, newurl)
        if r is not None and req.get_method() == "HEAD":
            r.method = "HEAD"
        return r


def _status_kind(code):
    return "ok" if 200 <= code < 300 else "gone" if code in (404, 410) else "unknown"


def search_source(timeout=6):
    """配布元の本体が落とせるか: "ok"（2xx．移った先への 301・302 も HEAD のまま追う）／"gone"（404・410）／"unknown"（つながらない・ほかの答え）．
    curl（Windows 10 以降は System32 にある．OS の証明書で確かめる）を先に使う: Python の証明書の確かめは，この PC でも github.com に
    時々失敗した（11/22: unable to get issuer certificate．curl は通る）．curl が無い・答えが取れないときだけ urllib"""
    import urllib.error
    url = os.environ.get("SYNC_RUSTXNG_PROBE_URL") or search_asset_url()     # 試し用に替えられる
    curl = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe") if OS.IS_WIN else shutil.which("curl")
    if curl and os.path.isfile(curl):
        try:
            # 11/26 本人: 待ちはつながるまで 3 秒・全部で 6 秒まで
            r = subprocess.run([curl, "-s", "-I", "-L", "--max-redirs", "5", "--connect-timeout", "3", "--max-time", str(timeout),
                                "-A", "sync-strata", "-o", os.devnull, "-w", "%{http_code}", url], capture_output=True, text=True,
                               timeout=timeout + 5, creationflags=0x08000000 if OS.IS_WIN else 0)
            code = int((r.stdout or "").strip()[-3:] or 0)
            # 11/26 エンジン 3（Gemini のレビュー #7）: curl が走って答えが無い（000＝つながらない・時間切れ）なら，urllib で
            # もう一度待たない（前はオフラインの PC で 8 秒 × 2 の待ちになった）．curl が無いときだけ urllib
            return _status_kind(code) if code else "unknown"
        except (OSError, ValueError, subprocess.SubprocessError):
            return "unknown"
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "sync-strata"})
        with urllib.request.build_opener(_KeepHead).open(req, timeout=timeout) as r:
            return _status_kind(r.status)
    except urllib.error.HTTPError as e:
        return _status_kind(e.code)
    except Exception:
        return "unknown"


_SEARCH_PROBE = []   # 裏の糸（1 つの起動で 1 本まで）


def _search_cache_path():
    return path("run", "search-source.json")


def _search_probe_and_store(url):
    kind = search_source()
    if kind == "unknown":     # つながらない・答えが取れない: 取っておかない（次の起動でまた確かめる）
        return
    try:
        with open(_search_cache_path() + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"url": url, "kind": kind, "at": time.time()}, f)
        os.replace(_search_cache_path() + ".tmp", _search_cache_path())
    except OSError:
        pass


def search_source_cached():
    """11/26 本人の決定（Gemini のレビュー #7 の続き）: 配布元の確かめは 1 日に 1 回まで．取っておいた結果が 24 時間内で同じ URL
    ならそれを使う．古い・無いときは裏の糸で確かめて取っておき（起動を待たせない），今回は取っておいた結果（無ければ unknown）を使う．
    なので「消えた」に切り替わるのは，確かめた次の起動から．糸は daemon にしない（起動の道具が先に終わっても書き終える．待ちは最大 6 秒）"""
    url = os.environ.get("SYNC_RUSTXNG_PROBE_URL") or search_asset_url()
    c = None
    try:
        with open(_search_cache_path(), encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        pass
    if c and c.get("url") == url and time.time() - float(c.get("at") or 0) < SEARCH_SOURCE_TTL:
        return c.get("kind") or "unknown"
    if not _SEARCH_PROBE:
        import threading
        t = threading.Thread(target=_search_probe_and_store, args=(url,), name="search-source", daemon=False)
        _SEARCH_PROBE.append(t)
        t.start()
    return (c.get("kind") or "unknown") if c and c.get("url") == url else "unknown"


def search_mode(dsh_home, port_state):
    """"on"（今までどおり）か "gone"（本体がどこにも無く，配布元も 404 → 検索を外して案内）．
    差し込みの探し方（lib/process-manager.js の binaryCandidates）と同じ所を見る: DSH_HOME/bin・~/.local/bin・PATH"""
    if os.environ.get("SYNC_SEARCH_FALLBACK", "1") == "0" or port_state == "existing":
        return "on"
    name = "rustxng" + X
    if os.path.isfile(os.path.join(dsh_home, "bin", name)) or os.path.isfile(os.path.join(os.path.expanduser("~"), ".local", "bin", name)) \
            or shutil.which("rustxng"):
        return "on"
    return "gone" if search_source_cached() == "gone" else "on"


def search_note(dsh_home, gone):
    """DSH_HOME/AGENTS.md の案内の塊を，gone なら入れる・合わせる，そうでなければ外す．利用者が書いた部分は触らない．
    塊だけのファイルになったら消す（もともと無かったファイル）"""
    p = os.path.join(dsh_home, "AGENTS.md")
    try:
        text = open(p, encoding="utf-8").read()
    except FileNotFoundError:
        text = None
    old = text or ""
    a, b = old.find(SEARCH_NOTE_BEGIN), old.find(SEARCH_NOTE_END)
    if a < 0:
        body = old
    else:
        head, tail = old[:a].rstrip("\n"), (old[b + len(SEARCH_NOTE_END):].lstrip("\n") if b >= 0 else "")
        body = (head + "\n\n" + tail if head and tail else head + "\n" if head else tail)
    if gone:
        new = (body.rstrip("\n") + "\n\n" if body.strip() else "") + SEARCH_NOTE_BEGIN + "\n" + SEARCH_NOTE + "\n" + SEARCH_NOTE_END + "\n"
    else:
        new = body
    if new == old:
        return
    if not new.strip():
        if text is not None:
            os.remove(p)
        return
    os.makedirs(dsh_home, exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as w:
        w.write(new)
    os.replace(p + ".tmp", p)


def _fit_search(text, s):
    """cordis.patch.yml にウェブ検索の塊（差し込みの読み込みと web の裏側）を入れる・合わせる．差し込みが無い並び，
    または元の設定にもう dsh-rustxng がある（作者の PC の日常の写し）ときは何もしない"""
    plugin = search_plugin()
    a, b = text.find(SEARCH_BEGIN), text.find(SEARCH_END)
    body = text if a < 0 else text[:a] + (text[b + len(SEARCH_END):] if b >= 0 else "")
    if not plugin or "dsh-rustxng" in body:
        return text
    if s.get("_search_mode") == "gone":      # 11/22 エンジン 3: 配布元が消えた → 差し込みを読み込まない（次の起動で確かめ直す）
        return body.rstrip("\n") + "\n\n" + "\n".join([
            SEARCH_BEGIN,
            "# web search is off for now: RustXNG's release cannot be downloaded (the launcher checks again once a day)",
            SEARCH_END, ""])
    port = s.get("_search_port") or RUSTXNG["port"]
    path_ = plugin.replace("\\", "/")
    block = "\n".join([
        SEARCH_BEGIN,
        "- insert:",
        "    - id: dsh-rustxng",
        f"      name: '{path_}'",
        "      config:",
        "        enabled: true",
        f"        baseUrl: 'http://127.0.0.1:{port}'",
        "        timeoutMs: 20000",
        "        defaultLimit: 10",
        "        exposeTools: false",
        "        webSearch: { enabled: true, autoSelect: false }",
        "        webFetch: { enabled: false, autoSelect: false }",
        f"        autoStart: {{ enabled: true, download: true, version: '{RUSTXNG['version']}', "
        f"sha256: '{RUSTXNG['sha256']['windows' if OS.IS_WIN else 'linux']}', binaryPath: '', idleMinutes: {RUSTXNG['idle_minutes']} }}",
        "        debug: false",
        "- id: web",
        "  config:",
        "    searchProvider: rustxng",
        "    fetchProvider: http",
        SEARCH_END, ""])
    return body.rstrip("\n") + "\n\n" + block


def _fit_patch(text, s):
    """dsh の cordis.patch.yml を，この起動の会話の中継の番地と文脈の長さに合わせる（11/15 S2）．
    - 提供元 strata の baseURL の番号 → 設定 proxy_port
    - contextWindow → エンジンの文脈の長さ（設定 context．auto は 262144）．maxTokens はその半分（上限 65536，ひな形の値）
    ほかの行は変えない．"""
    ctx = int(s.get("context") or 262144)
    text = re.sub(r"http://127\.0\.0\.1:\d+/v1", f"http://127.0.0.1:{s['proxy_port']}/v1", text)
    text = re.sub(r"(?m)^(\s*contextWindow:\s*)\d+", lambda m: f"{m.group(1)}{ctx}", text)
    text = re.sub(r"(?m)^(\s*maxTokens:\s*)(\d+)", lambda m: f"{m.group(1)}{min(65536, max(1024, ctx // 2))}", text)
    text = _sync_ctx.fit_patch(text, ctx)   # 11/15 係 C: モデルの出力の上限を文脈の長さの表（sync_ctx.DSH_TABLE）で
    text = _fit_search(text, s)              # 11/16: ウェブ検索（RustXNG）
    text = _fit_chat_ids(text)               # 11/27: 会話の番号（会話を完全に消すとき，その控えも消す）
    text = _fit_image_budget(text)           # 12/14 0.2.1 #19: 画像の合計の上限（古い画像を外して全部読み直すのを防ぐ）
    return text


# 12/14 エンジン 3（0.2.1 #19．作者の決め 04:1x，管理の伝え）: 同梱の dsh（0.2.0-rc.2 の dsh-llm-pi-ai）は，頼みの画像の合計が
# base64 で提供元の maxRequestImageBytes（既定 20 MiB．外の API に合わせた値）を超えると，送る前に止め，古い画像から「[image omitted to fit
# request image limits; …]」の文に替えて送り直す（dsh-compaction-image-offload．既定で入る）．会話の途中が変わるので，エンジンは頭の後ろを全部
# 読み直す（日常 12/14 03:50 から：22〜28 万トークンを 70〜92 秒，新しい画像が来るたびに）．手元のエンジンに 20 MiB の壁は無いので，提供元
# strata だけ上限を上げる．値は作者の決め（12/14 04:4x．案 ②，管理の伝え 05:00）の 64 MiB：上げるほど画像の多い会話の頼みごとの
# 上乗せ（dsh・中継・serve が画像を毎回送り直す．測りで 1 MiB あたり約 0.02 秒）が増えるので，最大約 +0.9 秒/回に抑え，超えた後は案 2（dsh の
# 継ぎ当て．上限の 1/4 ずつまとめて外す）で読み直しを約 12 枚に 1 回にする．serve の受け口の上限（本文 256 MiB．STRATA_MAX_BODY_MIB）と画像の
# 覚え（#7 の後：512 枚・1 GiB）に収まる．dsh は 1 枚を 1 MiB 以下に縮めて送る（base64 で 1,398,104 バイト）ので，大きい画像でも 47 枚まで外れない
# （既定の 20 MiB では 14 枚）
IMAGE_BUDGET_BYTES = 64 << 20


def _fit_image_budget(text):
    """0.2.1 #19: 提供元 strata（api が openai-completions の物）に maxRequestImageBytes（IMAGE_BUDGET_BYTES）を足す．
    もう書いてあれば何もしない（何度通しても同じ．利用者が書いた値はそのまま）．塊の見つけ方は _fit_chat_ids と同じ"""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)strata:\s*$", line)
        if not m:
            continue
        base = len(m.group(1))
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > base):
            j += 1
        block = lines[i + 1:j]
        kids = [x for x in block if x.strip() and not x.lstrip().startswith("#")]
        if not kids:
            return text
        ind = len(kids[0]) - len(kids[0].lstrip())
        own = [x for x in block if x.strip() and len(x) - len(x.lstrip()) == ind]
        if not any(x.strip().startswith("api:") and "openai-completions" in x for x in own):
            return text       # 別の作りの提供元（この名前の別の物）には触らない
        if any(x.strip().startswith("maxRequestImageBytes:") for x in own):
            return text
        at = next((k + 1 for k, x in enumerate(block) if x.strip().startswith("baseURL:") and len(x) - len(x.lstrip()) == ind), 0)
        block[at:at] = [f"{' ' * ind}maxRequestImageBytes: {IMAGE_BUDGET_BYTES}   # 0.2.1 起動の道具: 画像の合計の上限"
                        "（dsh の既定 20 MiB を超えると古い画像を外し，会話を全部読み直すため）"]
        return "\n".join(lines[:i + 1] + block + lines[j:])
    return text


def _fit_chat_ids(text):
    """11/27 エンジン 3（0.2.0．確認箱 m1127-gui-delete）: 提供元 strata に cacheRetention: long と compat.supportsLongCacheRetention: true．
    dsh の部品 pi-ai が，頼みの本文に prompt_cache_key（dsh の会話の番号）と prompt_cache_retention を載せる（openai-completions.js 575 行）．
    会話の中継（session-proxy）は 2 つを外してからエンジンへ渡し，控えのファイルに会話の番号を残す（会話を完全に消すと，その控えも消す）．
    dsh は sendSessionAffinityHeaders（見出しで送る）を設定から入れさせない（withhold）ので，この 2 つ（どちらも offer）を使う．
    もう書いてあれば何もしない（何度通しても同じ．利用者が書いた値はそのまま）"""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)strata:\s*$", line)
        if not m:
            continue
        base = len(m.group(1))
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > base):
            j += 1
        block = lines[i + 1:j]
        kids = [x for x in block if x.strip() and not x.lstrip().startswith("#")]
        if not kids:
            return text
        ind = len(kids[0]) - len(kids[0].lstrip())
        sp = " " * ind
        own = [x for x in block if x.strip() and len(x) - len(x.lstrip()) == ind]
        if not any(x.strip().startswith("api:") and "openai-completions" in x for x in own):
            return text       # 別の作りの提供元（この名前の別の物）には触らない
        add = []
        if not any(x.strip().startswith("cacheRetention:") for x in own):
            add.append(f"{sp}cacheRetention: long   # 11/27 起動の道具: 頼みに会話の番号（prompt_cache_key）を載せる．会話を完全に消すとき，その控えも消すため")
        comp = next((k for k, x in enumerate(block) if x.strip().startswith("compat:") and len(x) - len(x.lstrip()) == ind), None)
        if comp is None:
            add += [f"{sp}compat:", f"{sp}  supportsLongCacheRetention: true"]
        elif not any("supportsLongCacheRetention:" in x for x in block):
            block.insert(comp + 1, f"{sp}  supportsLongCacheRetention: true")
        if not add and block == lines[i + 1:j]:
            return text
        at = next((k + 1 for k, x in enumerate(block) if x.strip().startswith("baseURL:") and len(x) - len(x.lstrip()) == ind), 0)
        block[at:at] = add
        return "\n".join(lines[:i + 1] + block + lines[j:])
    return text


# 11/25 エンジン 3（作者の決め：問題があれば直して 0.1.5 に入れる．12:4x の答えで評価の画面も消す）:
# 同梱の dsh（0.2.0-rc.2）には，会話の中身を外（DeepSeek の集め先）へ送る部品がある．
#   - session-telemetry-otel: 評価（👍👎・/feedback）を付けると，その会話の始めからの記録を OTLP で送る（提供元を問わない）．
#   - session-log-deepseek・plugin-package-inventory-deepseek: DeepSeek の API に頼むとき，会話の記録と部品の一覧を頼みに足す．
#   - desktop-product-telemetry・product-analytics: デスクトップ版だけの計測（web では元から切．念のため）．
#   - message-feedback・ui-message-feedback・command-feedback: 評価の画面と /feedback（送りを切ったので，押しても行き先が無い）．
# 行は config では切れない作りなので，disabled: true の上書きを毎回書き直し，dsh の --patch の最後に渡す（利用者の
# cordis.patch.yml より後に重なるので，利用者の設定では戻らない）．DeepSeek を選んだ時の固定 ID のヘッダーは本人の判断で残す．
DSH_PRIVACY_ROWS = ("session-telemetry-otel", "session-log-deepseek", "plugin-package-inventory-deepseek",
                    "desktop-product-telemetry", "product-analytics",
                    "message-feedback", "ui-message-feedback", "command-feedback")


def dsh_privacy_text():
    head = ("# Sync-Strata: 同梱の dsh が外へ送る部品と評価の画面を切る上書き（起動の道具が起動のたびに書き直す．手で直さない）．\n"
            "# Sync-Strata: turns off the bundled dsh's outbound telemetry rows and the feedback UI (rewritten at every start).\n")
    return head + "".join(f"- id: {r}\n  disabled: true\n" for r in DSH_PRIVACY_ROWS)


# 11/26（Gemini のレビュー #6）: 守りを付けて起こした dsh には procs.json にこの印を残す．印の無い dsh（0.1.4 で起こした物など）が
# 動いていたら，sync up が起こし直す（守りの無い dsh を使い回さない）
DSH_PRIVACY_VER = "dsh-privacy-1"


def dsh_privacy_patch(say=print):
    """守りの上書きを SYNC_HOME\\run\\dsh-privacy.patch.yml に書いて道を返す．書けなければ None（そのときは dsh を起こさない）．
    11/26（レビュー #6）: 前は一時フォルダー（Linux の /tmp は誰でも書ける）へ逃げ，それも駄目なら守り無しで起こしていた"""
    text = dsh_privacy_text()
    f = os.path.join(home(), "run", "dsh-privacy.patch.yml")
    try:
        d = os.path.dirname(path("run", "x"))
        f = os.path.join(d, "dsh-privacy.patch.yml")
        os.makedirs(d, exist_ok=True)
        with open(f + ".tmp", "w", encoding="utf-8", newline="\n") as w:
            w.write(text)
        os.replace(f + ".tmp", f)
        if open(f, encoding="utf-8").read() != text:
            raise OSError("the file reads back different")
        return f
    except OSError as e:
        say("  会話の画面の安全設定を書き込めないため、起動を中止しました。")
        gui_quiet(say, f"  （dsh の守りの上書き {f} を書けない: {str(e)[:120]}）")
        return None


def dsh_privacy_args(cmd, say=print, patch_file=None):
    """dsh を起こす命令の --patch の並びの最後に守りの上書きを足す（ほかの --patch より後＝いちばん強い）．
    書けなければ None（呼ぶ側は dsh を起こさない）"""
    f = patch_file or dsh_privacy_patch(say)
    if f is None:
        return None
    cmd = list(cmd)
    try:
        i = cmd.index("web", cmd.index(DSH_BIN)) + 1
    except ValueError:
        say("  会話の画面の安全設定を書き込めないため、起動を中止しました。")
        gui_quiet(say, "  （dsh を起こす命令の形が想定と違うので，守りを付けられない）")
        return None
    while i + 1 < len(cmd) and cmd[i] == "--patch":
        i += 2
    return cmd[:i] + ["--patch", f] + cmd[i:]


def prepare_dsh_home(s, say=print):
    """dsh_home に dsh の設定（profiles\\web）が無ければ，元の設定を写す．あれば cordis.patch.yml の中継の番地と文脈の長さだけ
    この起動に合わせる（setup が置いたひな形は 8081・262144 のまま．11/15 S2）．dsh が動いている間に変えたときは dsh の起こし直しで効く"""
    dst = os.path.join(s["dsh_home"], "profiles", "web")
    if search_plugin():          # 11/16: ウェブ検索の番号と本体の確かめ（差し込みがある並びだけ）
        port, port_state = search_port()
        s = dict(s, _search_port=port)
        search_pin_check(s["dsh_home"], say)   # 11/26（レビュー #18）: --json のときの標準出力を壊さない
        s["_search_mode"] = search_mode(s["dsh_home"], port_state)     # 11/22 エンジン 3: 配布元が消えたときの切り替え
        search_note(s["dsh_home"], s["_search_mode"] == "gone")
        if s["_search_mode"] == "gone":
            say(SEARCH_GONE_SAY)
    patch = os.path.join(dst, "cordis.patch.yml")
    if not os.path.exists(patch):
        os.makedirs(dst, exist_ok=True)
        for f in DSH_PROFILE_FILES:
            for name in (f, f + ".template"):
                src = os.path.join(DSH_PROFILE_SRC, name)
                if os.path.exists(src):
                    break
            else:
                continue
            text = open(src, encoding="utf-8").read()
            if f == "cordis.patch.yml":
                text = _fit_patch(text, s)
            with open(os.path.join(dst, f), "w", encoding="utf-8") as w:
                w.write(text)
        return dst
    text = open(patch, encoding="utf-8").read()
    fit = _fit_patch(text, s)
    if fit != text:
        with open(patch + ".tmp", "w", encoding="utf-8") as w:
            w.write(fit)
        os.replace(patch + ".tmp", patch)
    return dst


def dsh_up(s):
    return listening(s["dsh_port"]) and listening(s["relay_port"]) and listening(s["proxy_port"])


# ------------------------------------------------------------------ 11/18 W12: 既定の番号がほかのプログラムにふさがれている PC
# 4 つの番号（エンジン・会話の中継・dsh・会話の画面の中継）それぞれを，起こす前に調べる．自分の物でないプログラムが待ち受けている
# （または OS が使わせない）なら，空いている番号を選んで settings.json に書き，その番号で続ける．一度選んだ番号は次からも使う
# （スマホのブックマークが毎回変わらないように）．選んだ番号が自分の物・空きなら何もしない
PORT_KEYS = ("api_port", "proxy_port", "dsh_port", "relay_port")
def in_gui_window():
    """11/27 ②: アプリの枠（GUI の窓）が起動の道具の出力を読んでいる（枠が SYNC_GUI_WINDOW=1 を渡す）"""
    return os.environ.get("SYNC_GUI_WINDOW") == "1"


def gui_quiet(say, line):
    """11/27 ②（本人 OK）: 利用者に意味の無い内部の行．窓には出さず起動の記録（run の up-window.log）にだけ書く．端末では say"""
    if not in_gui_window():
        say(line)
        return
    try:
        with open(path("run", "up-window.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + line.strip() + "\n")
    except OSError:
        pass


PORT_NAME = {"api_port": "エンジン", "proxy_port": "会話の中継", "dsh_port": "dsh", "relay_port": "会話の画面の中継"}
PORT_PROC = {"proxy_port": "proxy", "dsh_port": "dsh", "relay_port": "relay"}
DEFAULT_PORTS = (8080, 8081, 3080, 3081, DSH_PORT_NEW)   # 12/14 #18: dsh の新しい既定も，ほかの番号の替えの先にしない
# 12/14 #18: この起動（このプロセス）で ensure_ports が替えた番号 {設定名: (前, 後)}．番号を替えた起動が失敗した時に，
# 会話の中継・dsh・会話の画面の中継の 3 つを離れた帯（既定＋PORT_BAND_SHIFT）へ移して 1 回だけやり直す（start_dsh）
PORTS_MOVED = {}
PORT_BAND_SHIFT = 10000
DSH_SIDE_KEYS = ("proxy_port", "dsh_port", "relay_port")


def strata_health(port, timeout=2):
    """その番号の /health（鍵なしで答える）が Sync-Strata のエンジンの形か．serve は "service": "strata" を返す
    （古い版は service が無いので，max_context・images・api_key の 3 つの項目がそろえば同じ物と見る）．
    llama-server は {"status":"ok"}，Open WebUI は {"status":true} だけなので取り違えない"""
    try:
        r = urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=timeout)
        if r.status != 200:
            return False
        d = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return False
    return isinstance(d, dict) and (d.get("service") == "strata" or all(k in d for k in ("max_context", "images", "api_key")))


def engine_is_ours(port):
    """自分で起こしたエンジン（procs.json の engine の番号が合い，生きている）か，答えが Sync-Strata のエンジンの形のもの"""
    rec = procs().get("engine")
    if rec and alive("engine") and rec.get("port") == port:
        return True
    return strata_health(port)


def _bindable(port):
    """127.0.0.1 のその番号を今取れるか（OS が使わせない範囲・別のプログラムの占有は False）"""
    sk = socket.socket()
    try:
        if not OS.IS_WIN:
            sk.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sk.bind(("127.0.0.1", int(port)))
        return True
    except OSError:
        return False
    finally:
        sk.close()


def port_blocked(key, port):
    """その番号をほかのプログラムが使っているか（自分の物でない待ち受け，または待ち受けは無いが取れない番号）"""
    if listening(port):
        ours = engine_is_ours(port) if key == "api_port" else alive(PORT_PROC[key])
        return not ours
    if key != "api_port" and alive(PORT_PROC[key]):
        return False
    return not _bindable(port)


def pick_port(base, avoid):
    """base の近く（base+1 から順に．既定の 4 つの番号と avoid は避ける）で空いている番号．無ければ OS に聞く"""
    used = _listen_ports() or set()
    for p in range(base + 1, min(base + 300, 65535)):
        if p in avoid or p in used or p in DEFAULT_PORTS:
            continue
        if _bindable(p):
            return p
    sk = socket.socket()
    try:
        sk.bind(("127.0.0.1", 0))
        return sk.getsockname()[1]
    finally:
        sk.close()


def ensure_ports(s, say=print, persist=True):
    """s（effective() の値）の 4 つの番号を調べ，ふさがっている番号は空いている番号に替える（s を直接書き換える）．
    替えた番号は persist なら settings.json に書く（--dry は書かない）．替えた {設定名: 新しい番号} を返す．
    SYNC_USE_DSH_TASK=1（作者の PC の常駐の dsh に任せる）のときは，dsh・中継の 3 つは見ない"""
    keys = ("api_port",) if os.environ.get("SYNC_USE_DSH_TASK") == "1" else PORT_KEYS
    taken = {int(s[k]) for k in PORT_KEYS}
    changed = {}
    for k in keys:
        p = int(s[k])
        dup = [o for o in PORT_KEYS if o != k and int(s[o]) == p and PORT_KEYS.index(o) < PORT_KEYS.index(k)]   # 設定で 2 つが同じ番号
        if not dup and not port_blocked(k, p):
            continue
        n = pick_port(p, taken)
        taken.add(n)
        s[k] = n
        changed[k] = n
        PORTS_MOVED[k] = (p, n)      # 12/14 #18
        say(f"  ポート {p}（{PORT_NAME[k]}）は使用中のため、{n} を使います。" if not dup
            else f"  ポート {p}（{PORT_NAME[k]}）が重なっているため、{n} を使います。")
    if persist:
        for k, n in changed.items():
            try:
                settings_set(k, str(n))
            except (OSError, ValueError, KeyError):
                pass
    return changed


# Keep in sync with the packaged dsh-profile/cordis.patch.yml defaults.
DSH_ERROR = None      # 11/16: start_dsh が起こせなかった理由（up の JSON の error に出す）
PORT_LABEL = {"proxy": ("会話の中継", "proxy_port"), "dsh": ("dsh", "dsh_port"), "relay": ("会話の画面の中継", "relay_port")}


def dsh_ctx_restart_needed(rec_ctx, want_ctx):
    """12/04 エンジン 3（長文脈の型）: 動いている dsh（起こした時の窓 rec_ctx．前の版で起こした物は None＝普通の長さ）を，起こし直すか．
    長い文脈（LONG_SESSION_TOKENS を超える）と普通の長さをまたぐ時だけ True（普通の長さどうしの変更は前と同じく起こし直さない）"""
    try:
        was = int(rec_ctx or 0) > LONG_SESSION_TOKENS
        now = int(want_ctx or 0) > LONG_SESSION_TOKENS
    except (TypeError, ValueError):
        return False
    return was != now


# ------------------------------------------------------------------ 12/14 エンジン 3（0.2.1 #18．本人 OK 00:3x，管理経由）
# X の利用者の報告（0.2.0 を新しく入れ，8081 がふさがっていて 8082 に替わった後，枠に「起動の途中で止まりました。」．番号を大きく
# ずらすと起きた）: 枠はその文を，起動の道具が Python のエラーで落ちた時に出す（main.rs 640 行）ので，どこで止まったか分からなかった．
# (1) start_dsh の中の思わぬエラーを捕まえ，どの部品のどの番号で止まったかを窓に 1 文で出す（Traceback は run\up-window.log へ）．
# (2) この起動で番号を替えていて start_dsh が失敗した時は，3 つ（会話の中継・dsh・会話の画面の中継）を離れた帯へ移して 1 回だけやり直す
#     （利用者が手でした「大きくずらす」の形）．中継（ほかの 3 つも）が起動の仕事の親の時（画面からの切り替え）は止められないので，やり直さない
import traceback      # noqa: E402
_DSH_STAGE = None     # いま起こしている部品の設定名（PORT_NAME の鍵）．None は部品を起こす前の準備
_BAND_TRIED = False   # 離れた帯でのやり直しは 1 つの起動（プロセス）で 1 回だけ


def _stage(key):
    global _DSH_STAGE
    _DSH_STAGE = key


def _window_log(text):
    """起動の記録（run\\up-window.log）に，窓の有無によらず書く（Traceback を標準エラーに出すと，枠が「起動の途中で止まりました。」にする）"""
    try:
        with open(path("run", "up-window.log"), "a", encoding="utf-8") as f:
            for line in str(text).rstrip().splitlines():
                f.write(time.strftime("%H:%M:%S ") + line + "\n")
    except OSError:
        pass


def _mask_profile(text):
    """（エンジン 2 の小 3）%USERPROFILE% の頭（C:\\Users\\<名>）を伏せる．標準エラーの行は shell.log に入り，公開の issue に貼られうる"""
    prof = os.environ.get("USERPROFILE") or ""
    if len(prof) < 4:
        return text
    for v in {prof, prof.replace("\\", "/"), prof.replace("\\", "\\\\")}:
        text = re.sub(re.escape(v), "%USERPROFILE%", text, flags=re.IGNORECASE)
    return text


def dsh_stopped_text(s, key):
    """思わぬエラーで止まった時の窓の 1 文"""
    if key in PORT_NAME:
        return f"{PORT_NAME[key]}（ポート {s.get(key)}）の起動中に止まりました。"
    return "会話の画面の起動の準備中に止まりました。"


def _start_dsh_guarded(s, say):
    """_start_dsh_once を呼び，思わぬエラーは 1 文にして False を返す（DSH_ERROR にも同じ文）"""
    global DSH_ERROR
    _stage(None)
    try:
        return _start_dsh_once(s, say)
    except Exception as e:      # noqa: BLE001  ここで落ちると枠は理由の無い「起動の途中で止まりました。」しか出せない
        key = _DSH_STAGE
        DSH_ERROR = dsh_stopped_text(s, key)
        _window_log("start_dsh で思わぬエラー（" + (f"{key} {s.get(key)}" if key else "準備") + "）:\n" + traceback.format_exc())
        # 12/14 #18c: up-window.log に書けない時（run の締め出し）も訳が残るよう，標準エラーに 1 行（枠の shell.log の「標準エラーの最後」に
        # 入る）．"Traceback" の語は入れない（入れると枠が「起動の途中で止まりました。」にする．main.rs 639 行）
        try:
            # 伏せてから切る（切れ目にかかった道の頭を残さない．エンジン 2 の小 02:23）
            sys.stderr.write(_mask_profile(f"start_dsh: {type(e).__name__}: {' '.join(str(e).split())}")[:320].replace("Traceback", "trace back")
                             + "\n")
            sys.stderr.flush()
        except Exception:     # noqa: BLE001
            pass
        say("  " + DSH_ERROR)
        gui_quiet(say, f"  （{type(e).__name__}: {str(e)[:160]}．詳しくは {path('run', 'up-window.log')}）")
        return False


def _is_my_ancestor(name):
    """記録した name（自分で起こして生きている物）が，このプロセスの親・祖先か"""
    r = procs().get(name)
    if not r or not alive(name):
        return False
    try:
        parent = dict(OS.proc_pairs())
    except Exception:     # noqa: BLE001  読めなければ親かもしれない側に倒す（止めない）
        return True
    cur, seen = os.getpid(), set()
    while cur and cur not in seen:
        seen.add(cur)
        cur = parent.get(cur)
        if cur == r["pid"]:
            return True
    return False


def _band_retry(s, say):
    """3 つを離れた帯へ移して，もう 1 回 _start_dsh_guarded を呼ぶ．移さない時は None"""
    global _BAND_TRIED
    if _BAND_TRIED or os.environ.get("SYNC_USE_DSH_TASK") == "1" or not any(k in PORTS_MOVED for k in DSH_SIDE_KEYS):
        return None
    # 今この起動を起こすのは中継（SYNC_LAUNCHER を渡すのは中継だけ）．ほかの 3 つも見る（安い．エンジン 2 の照らしの小）
    parents = [n for n in ("relay", "dsh", "dsh-node", "proxy") if _is_my_ancestor(n)]
    if parents:
        gui_quiet(say, f"  （自分で起こした {'・'.join(parents)} がこの起動の親なので，番号を移してのやり直しはしない）")
        return None
    _BAND_TRIED = True
    # 前の試しで自分が起こした物を止める（記録の生まれた時刻が合う物だけ．中継・dsh は新しい番号を環境で受け取るので起こし直しが要る）
    old = {k: int(s[k]) for k in DSH_SIDE_KEYS}
    stopped = [n for n in ("dsh-node", "dsh", "relay", "proxy") if alive(n) and stop(n)]
    for k, n in (("dsh_port", "dsh"), ("relay_port", "relay"), ("proxy_port", "proxy")):
        if n in stopped:
            t0 = time.time()
            while listening(old[k]) and time.time() - t0 < 15:
                time.sleep(0.3)
    taken = {int(s[k]) for k in PORT_KEYS}
    for k in DSH_SIDE_KEYS:
        base = (DSH_PORT_NEW if k == "dsh_port" else SCHEMA[k][2]) + PORT_BAND_SHIFT
        n = pick_port(base - 1, taken)
        taken.add(n)
        s[k] = n
        PORTS_MOVED[k] = (old[k], n)
        try:
            settings_set(k, str(n))
        except (OSError, ValueError, KeyError):
            pass
    say(f"  ポートを離れた番号（{'・'.join(str(s[k]) for k in DSH_SIDE_KEYS)}）に替えて、もう一度起動します。")
    gui_quiet(say, "  （前: " + "・".join(f"{k} {old[k]}" for k in DSH_SIDE_KEYS) + (f"．止めた物: {'・'.join(stopped)}" if stopped else "") + "）")
    return _start_dsh_guarded(s, say)


def _keep_new_dsh_port(s):
    """dsh の番号が auto で新しい既定（DSH_PORT_NEW）の時，settings.json に書く（dsh-home ができた後も同じ番号のまま．#18）"""
    if int(s.get("dsh_port") or 0) != DSH_PORT_NEW or settings_raw().get("dsh_port") != "auto":
        return
    try:
        settings_set("dsh_port", str(DSH_PORT_NEW))
    except (OSError, ValueError, KeyError):
        pass


def start_dsh(s, say=print):
    """3 つ（会話の中継・dsh・会話の画面の中継）を起こす．中身は _start_dsh_once．12/14 #18: 思わぬエラーは 1 文にし，この起動で
    番号を替えていて失敗した時は，離れた帯で 1 回だけやり直す"""
    ok = _start_dsh_guarded(s, say)
    if ok:
        return True
    try:
        again = _band_retry(s, say)
    except Exception:     # noqa: BLE001  （エンジン 2 の照らしの低 2）やり直しの用意（止める・番号を選ぶ）の例外も標準エラーに出さない．
        # 窓の最後の行は 1 回目の失敗の 1 文のまま（DSH_ERROR も）
        _window_log("離れた帯でのやり直しの用意で思わぬエラー:\n" + traceback.format_exc())
        return False
    return False if again is None else again


def _start_dsh_once(s, say=print):
    """3 つを順に起こす（自分で起こして動いている物はそのまま）．
    11/16 本人の実機チェック: 既定では必ず自分の dsh を起こす．作者の PC の常駐（タスク DshAutoStart）に任せるのは，明示の旗
    SYNC_USE_DSH_TASK=1 のときだけ（前は既定の番号ならタスクに任せて 150 秒待ち，タスクを止めていると起きずに失敗した）．
    番号を自分で起こしていない別のプログラムが使っていれば，黙ってつながずに理由を出して止まる"""
    global DSH_ERROR
    DSH_ERROR = None
    ensure_ports(s, say)      # 11/18 W12: ふさがっている番号は空いている番号に替えて続ける（s を書き換える）
    _keep_new_dsh_port(s)     # 12/14 #18
    ports = {"proxy": s["proxy_port"], "dsh": s["dsh_port"], "relay": s["relay_port"]}
    use_task = os.environ.get("SYNC_USE_DSH_TASK") == "1"
    if not use_task:
        foreign = [(n, p) for n, p in ports.items() if listening(p) and not alive(n)]
        if foreign:
            DSH_ERROR = "、".join(f"ポート {p}（{PORT_LABEL[n][0]}）がほかのアプリに使われています" for n, p in foreign) + "。"
            say("  " + DSH_ERROR)
            gui_quiet(say, "  （そのプログラムを止めるか，sync settings set " + "・".join(PORT_LABEL[n][1] for n, _ in foreign) + " <別の番号> で替える）")
            return False
        # 11/26（レビュー #6）: 自分で起こした dsh でも，守りの印が無ければ（0.1.4 のときに起こして残っていた物など）起こし直す
        # 12/04 エンジン 3（長文脈の型）: 長い文脈（100 万語）と普通の長さを行き来する時も，dsh の文脈の窓と要約の始まりを合わせるため起こし直す
        # （dsh は起こした時の窓のまま．普通の長さどうしの変更は前と同じく起こし直さない）
        _stage("dsh_port")        # 12/14 #18
        _rec = procs().get("dsh") or {}
        _ctx_change = alive("dsh") and dsh_ctx_restart_needed(_rec.get("ctx"), s.get("context"))
        if _ctx_change:
            gui_quiet(say, f"  dsh を文脈の長さ {int(s.get('context') or 0):,} に合わせて起こし直します")
        if alive("dsh") and (_rec.get("privacy") != DSH_PRIVACY_VER or _ctx_change):
            if not _ctx_change:
                gui_quiet(say, "  dsh を外へ送らない設定で起こし直します")
            if procs().get("dsh-node"):
                stop("dsh-node")
            # 12/07 エンジン 3（本人の決め 00:53．起動 1 回目の失敗の直し 1）: 文脈の長さだけの変更では中継（relay）を止めない．
            # 中継は起動の仕事（sync up）の親で，仕事の状態を持つ．12/04 にここで中継まで止めたため，長い文脈をまたぐモデルの
            # 切り替えの 1 回目の押しが，エンジンを起こさずに消えていた．中継が dsh について持つのは 30 秒のログインの控え
            # （server.mjs の loginSeen）だけで，dsh の番号は変わらない．守りの版が変わった時だけ，今どおり両方を止める
            names = ("dsh",) if _ctx_change and _rec.get("privacy") == DSH_PRIVACY_VER else ("dsh", "relay")
            for name in names:
                stop(name)
            for port in [s["dsh_port"]] + ([s["relay_port"]] if "relay" in names else []):
                t0 = time.time()
                while listening(port) and time.time() - t0 < 15:
                    time.sleep(0.3)
        if all(listening(p) for p in ports.values()):
            return True
    elif dsh_up(s):
        return True
    if use_task and task_exists():
        subprocess.run(["schtasks", "/Run", "/TN", "DshAutoStart"], capture_output=True, creationflags=0x08000000)
        t0 = time.time()
        while time.time() - t0 < 150 and not dsh_up(s):
            time.sleep(2)
        return dsh_up(s)
    _stage(None)              # 12/14 #18: 部品を起こす前の準備（node・鍵）
    node = node_exe()
    env = dict(os.environ)
    env.pop("ELECTRON_RUN_AS_NODE", None)
    if not env.get("STRATA_API_KEY"):     # 11/27 エンジン 3（m1127-use-lanapi）: 置き場の鍵を中継・会話の中継・dsh にも（エンジンに鍵があると，送らない頼みは 401）
        import apikey
        _k = apikey.load()
        if _k:
            env["STRATA_API_KEY"] = _k
    logs = os.path.dirname(path("logs", "x"))
    _stage("proxy_port")      # 12/14 #18
    if not listening(s["proxy_port"]):
        prune_sessions(s, say)                    # 11/16: 起こす前に古い控えを消す
        caps = sessions_caps(s)
        sd, low = caps["dir"], caps["low"]
        e = dict(env, PROXY_PORT=str(s["proxy_port"]), STRATA_URL=f"http://127.0.0.1:{s['api_port']}",
                 SESSION_DIR=sd, PROXY_LOG=os.path.join(logs, "session-proxy.log"),
                 **sessions_proxy_env(caps),              # 11/27: auto は下限と広げ方（中継が保存のたびに決め直す）
                 SYNC_SETTINGS_FILE=os.path.join(home(), "settings.json"),   # 12/04（長文脈の型）: long_sessions を保存のたびに読む（変えるとすぐ効く）
                 HEAD_MODEL_NAME_FILE=path("run", "head-model-name.txt"),   # 11/18 W11: 起動の道具が sync up のたびに書く（中継が頼みごとに読む．モデルを替えても名前が追いつく）
                 WARM_HEAD_FILE=path("run", "warm-head.json"),    # 11/18 W11: dsh の頭の記録（起動の道具の温めが読む．会話の中身は入らない）
                 # 12/10 15:5x（頭の控えを run をまたいで．管理 15:5x の 1）: 起動の道具が設定を作るたびに書くエンジンの鍵（中継が変わるたびに読む）
                 **({"HEAD_ENGINE_ID_FILE": path("run", "head-engine-id.txt")} if os.environ.get("HEAD_FILE_PERSIST") != "0" else {}),
                 **({"LONG_SAVE_ONCE": "1"} if (s.get("_once") or {}).get("long_sessions") is not None else {}),   # 12/07: sync up --long-sessions
                 **({"MIN_SAVE_TOKENS": "1000000000"} if low else {}))   # 11/16: エンジンの slot_save_path と同じ置き場・上限・空きが少なければ書かない
        if low:
            say(f"  {os.path.splitdrive(sd)[0] or '保存先のドライブ'} の空きが {LOW_FREE_GIB:.0f} GiB 未満のため、会話のキャッシュは保存しません。")
        p = spawn("proxy", [node, PROXY_JS], env=e, log=os.path.join(logs, "session-proxy.out"), port=s["proxy_port"])
        if not wait_port(s["proxy_port"], 30, p):
            say("  会話の中継を起動できませんでした。")
            gui_quiet(say, f"  （{s['proxy_port']}．記録: {os.path.join(logs, 'session-proxy.out')}）")
            return False
    _stage("dsh_port")        # 12/14 #18
    if not listening(s["dsh_port"]):
        prepare_dsh_home(s, say)
        dsh_guard(s, node, say)       # 12/07 エンジン 3（m1207-dsh-guard）: 起動のたびに止まる原因の物だけを先に移す
        run = os.path.dirname(path("run", "x"))
        restrict(run)
        url_file = os.path.join(run, "dsh-url.json")
        if os.path.exists(url_file):
            os.remove(url_file)
        ws = os.path.dirname(path("workspace", "x"))
        e = dict(env, DSH_HOME=s["dsh_home"], STRATA_API_KEY=env.get("STRATA_API_KEY") or "strata-local",
                 DSH_TELEMETRY_DISABLED="1",   # 11/25 エンジン 3: 評価の送り（session-telemetry-otel）を dsh 自身の切り替えで切る（設定では戻せない）
                 # 11/27 エンジン 3: 要約の部品（dsh-compaction-sync）が「本文の無い答えをやり直した・どちらで済んだか」を 1 行書く置き場
                 SYNC_COMPACTION_LOG=os.path.join(_sync_ctx._home_run(), "strata-auto.log"))
        # 11/26（レビュー #6）: 計測の送り先を環境から渡さない（OpenTelemetry の OTEL_*・dsh の計測の送り先の上書き）
        for k in [k for k in e if k.upper().startswith("OTEL_") or k.upper() in ("DSH_TELEMETRY_OTLP_URL", "DSH_TELEMETRY_MODE",
                                                                                  "DSH_PRODUCT_ANALYTICS_OTLP_URL")]:
            e.pop(k, None)
        # dsh は窓の無い見張り（dsh_host.py）の子として起こす: ログイン用の URL（トークン入り）だけを抜き出して url_file に置き，記録には伏せて書く
        cmd = [sys.executable, "-X", "utf8", os.path.join(HERE, "dsh_host.py"), "--url-file", url_file, "--log", os.path.join(logs, "dsh.log"),
               "--", node, DSH_BIN, "web", "--no-open", "--port", str(s["dsh_port"])]
        cmd = _sync_ctx.dsh_cmd(cmd, s, node, DSH_BIN, e, say)   # 11/15 係 C: 要約の始まりを文脈の長さに（--patch の上書き）
        cmd = dsh_privacy_args(cmd, say)   # 11/25 エンジン 3: 外へ送る部品を切る上書き（dsh-ctx と別．必ず最後の --patch に）
        if cmd is None:      # 11/26（レビュー #6）: 守りを付けられなければ dsh を起こさない（守り無しで起こさない）
            DSH_ERROR = "dsh の守りの上書きを書けないので，dsh を起こしませんでした（SYNC_HOME の run フォルダーに書けるか確かめてください）"
            return False
        import sync_remote; cmd += sync_remote.dsh_args(s)   # 11/15 係 R: スマホの接続の名前を dsh の --trusted-host に
        p = spawn("dsh", cmd, env=e, port=s["dsh_port"], cwd=ws)
        _d = procs()                                   # 11/26（レビュー #6）: 守りを付けて起こした印
        if "dsh" in _d:
            _d["dsh"]["privacy"] = DSH_PRIVACY_VER
            _d["dsh"]["ctx"] = int(s.get("context") or 262144)   # 12/04（長文脈の型）: 起こした時の文脈の窓
            _save_procs(_d)
        if not wait_port(s["dsh_port"], 120, p):
            say("  会話の画面を起動できませんでした。")
            gui_quiet(say, f"  （dsh {s['dsh_port']}．記録: {os.path.join(logs, 'dsh.log')}）")
            return False
    if alive("dsh"):
        ensure_workspace(s, say)      # 11/15 夜: 初回は作業フォルダーが無く送れなかった（本物の通しで見つかった）
    _stage("relay_port")      # 12/14 #18
    if not listening(s["relay_port"]):
        e = dict(env, DSH_MOBILE_PORT=str(s["relay_port"]), DSH_PORT=str(s["dsh_port"]), STRATA_URL=f"http://127.0.0.1:{s['api_port']}",
                 SYNC_LAUNCHER=os.path.join(HERE, "sync.py"), SYNC_PYTHON=sys.executable, SYNC_HOME=home(),
                 DSH_MOBILE_STATE_DIR=os.path.dirname(path("relay", "x")), DSH_MODELS_STATE=os.path.dirname(path("models-state", "x")),
                 DSH_MODELS_CATALOG=catalog_path(),
                 # 11/27 エンジン 3（0.2.0．m1127-gui-delete）: 会話を完全に消す（中継の chat-purge.mjs）が使う dsh の home と会話の中継の番地
                 SYNC_DSH_HOME=s["dsh_home"], SYNC_PROXY_URL=f"http://127.0.0.1:{s['proxy_port']}",
                 SYNC_SESSIONS_DIR=sessions_caps(s)["dir"])   # 会話の中継が止まっているときは，消す部品が控えの置き場を直に片付ける
        import sync_remote; sync_remote.relay_env(s, e)   # 11/15 係 R: スマホの接続（lan_remote）の番地を中継に
        p = spawn("relay", [node, RELAY_JS], env=e, log=os.path.join(logs, "relay.out"), port=s["relay_port"])
        if not wait_port(s["relay_port"], 30, p):
            say("  会話の画面の中継を起動できませんでした。")
            gui_quiet(say, f"  （{s['relay_port']}．記録: {os.path.join(logs, 'relay.out')}）")
            return False
    return True


# ------------------------------------------------------------------ 12/07 エンジン 3（0.2.0．m1207-dsh-guard）: dsh を起こす前の照らし
DSH_GUARD_JS = os.environ.get("SYNC_DSH_GUARD_JS") or os.path.join(os.path.dirname(RELAY_JS), "dsh-home-check.mjs")


def dsh_guard(s, node, say=print, timeout=120):
    """dsh を起こす前に，dsh の会話の目次（storages\\workspace.json）と置き場（sessions）を照らし，dsh が起動のたびに止まる
    原因の物だけを SYNC_HOME\\dsh-quarantine\\<時刻> へ移す（消さない）．会話を完全に消す（chat-purge.mjs）が残したごみ箱
    （dsh_home\\.sync-trash）も空にする．
    12/06 の利用者の報告: AI にファイルで会話を消させている間に PC が落ち，以後は起動のたびに「session/list: active Service
    "sessionController" is unavailable」で，前の会話も新しい会話も使えなくなった．dsh（0.2.0-rc.2）は workspaceRegistry の起動が
    一度失敗すると再試行せず，それに頼る sessionController が起きない．照らしの決まり（dsh のどの行に当たるか）は
    dsh-home-check.mjs の頭．会話の記録は頭の 1 行（id と作業フォルダー）だけを読み，中身は読まない．
    照らせない時（node や部品が無い・時間切れ・壊れた答え）は何もせずに起こす（起こすのを止めない）．
    結果は logs\\dsh-guard.log に 1 行と，run\\dsh-guard.json（会話の画面が一覧を読めない時に出す）．
    12/07 01:xx（エンジン 2 のレビュー R1・R6・R9）: 移すのは，dsh 自身がその種類の起動の誤りを前回の照らしの後の dsh.log に
    書いていて，dsh が 0.2.0-rc.2 の時だけ（照らしの写しが dsh とずれても，正常な目次や会話を毎回移さないため）．
    ほかは記録だけ．どこまで読んだかは run\\dsh-guard.json の log_size．時間切れでも，移した分は quarantine.json から拾う"""
    home_ = s.get("dsh_home") or ""
    if not (node and os.path.isdir(home_) and os.path.isfile(DSH_GUARD_JS)):
        return None
    q = os.path.join(home(), "dsh-quarantine", time.strftime("%Y%m%d-%H%M%S"))
    try:
        prev = json.load(open(path("run", "dsh-guard.json"), encoding="utf-8"))
        log_from = int(prev.get("log_size") or 0) if isinstance(prev, dict) else 0
    except (OSError, ValueError, TypeError):
        log_from = 0
    pkg = os.path.join(os.path.dirname(os.path.dirname(DSH_BIN)), "package.json")
    try:
        r = subprocess.run([node, DSH_GUARD_JS, "--home", home_, "--quarantine", q, "--apply", "--log", path("logs", "dsh.log"),
                            "--log-from", str(max(log_from, 0)), "--dsh-pkg", pkg], capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, creationflags=0x08000000 if OS.IS_WIN else 0)
        res = json.loads(r.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
        if not isinstance(res, dict):
            raise ValueError(f"not a JSON object: {type(res).__name__}")
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as e:
        res = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300], "log_size": log_from}
        found = []                                  # 時間切れなどで答えが無くても，移した分は quarantine.json に残る（R6）
        for base in (q, os.path.join(home_, ".sync-quarantine", os.path.basename(q))):
            try:
                got = json.load(open(os.path.join(base, "quarantine.json"), encoding="utf-8")).get("moved")
                found += [m for m in got if isinstance(m, dict)] if isinstance(got, list) else []
            except (OSError, ValueError, AttributeError):
                pass
        if found:
            res["moved"], res["quarantine"] = found, q
    res["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    moved = [m for m in (res.get("moved") or []) if isinstance(m, dict)]
    items = [x for x in (res.get("items") or []) if isinstance(x, dict)]
    try:
        line = (f"{res['at']} ok={res.get('ok')} items={len(items)} moved={len(moved)} held={res.get('held', 0)} "
                f"trash={res.get('trash', 0)} errors={len(res.get('errors') or [])} evidence={','.join(res.get('evidence') or []) or '-'} "
                f"version={res.get('version')} log={res.get('log_size')}"
                + "".join(f" | {m.get('kind')} {m.get('from')} -> {m.get('to')}" for m in moved)
                + "".join(f" | not moved {x.get('kind')} {x.get('path')}" for x in items if x.get("hold") or x.get("noproof") or x.get("kind") == "unreadable")
                + (f" | {res['skipped']}" if res.get("skipped") else "")
                + (f" | {res['error']}" if res.get("error") else ""))
        with open(path("logs", "dsh-guard.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
        tmp = path("run", "dsh-guard.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
        os.replace(tmp, path("run", "dsh-guard.json"))
    except OSError:
        pass
    if moved:
        say(f"  dsh が読めない会話の目次・記録 {len(moved)} 件を、消さずに {q} へ移しました。")
        if any(m.get("kind") == "workspace" for m in moved):
            say("  会話の目次は記録から作り直します（アーカイブ・ピン・フォルダーの名前は戻りません）。")
    waiting = sum(1 for x in items if x.get("noproof") and not x.get("hold") and x.get("kind") != "unreadable")
    if res.get("errors") or res.get("held") or waiting:
        gui_quiet(say, f"  （dsh-home の照らし: 移せなかった物 {len(res.get('errors') or [])} 件・保留 {res.get('held', 0)} 件・"
                       f"dsh の誤りが無いので記録だけ {waiting} 件．記録: {path('logs', 'dsh-guard.log')}）")
    return res


# ------------------------------------------------------------------ 11/15 夜: 初回の作業フォルダー
def dsh_login(s, wait=20):
    """自分で起こした dsh にログインした urllib の opener と番地（ログイン用の URL は run\\dsh-url.json．トークンは表示しない）"""
    import http.cookiejar
    url_file = os.path.join(home(), "run", "dsh-url.json")
    t0 = time.time()
    u = ""
    while time.time() - t0 < wait:
        try:
            u = json.load(open(url_file, encoding="utf-8")).get("url", "")
        except (OSError, ValueError):
            u = ""
        if u:
            break
        time.sleep(0.5)
    if not u:
        return None, None
    base = f"http://127.0.0.1:{s['dsh_port']}"
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.open(re.sub(r"^https?://[^/]+", base, u), timeout=15).read()
    return op, base


def dsh_call(op, base, endpoint, args):
    """dsh の API を 1 回（画面の api.js の call と同じ形）．result.value を返す．断られたら RuntimeError(code: message)"""
    import uuid
    body = json.dumps({"type": "client-request", "rpcId": str(uuid.uuid4()), "method": endpoint, "payload": {"args": args}}).encode()
    req = urllib.request.Request(f"{base}/api/{endpoint}", data=body, method="POST",
                                 headers={"content-type": "application/json", "Origin": base, "Sec-Fetch-Site": "same-origin"})
    env = json.loads(op.open(req, timeout=30).read())
    r = (env or {}).get("result") or {}
    if not r.get("ok"):
        e = r.get("error") or {}
        raise RuntimeError(f"{e.get('code', 'unknown')}: {e.get('message', '')}")
    return r.get("value")


def ensure_workspace(s, say=print):
    """初回にそのまま話せるように，既定の作業フォルダー SYNC_HOME\\workspace を自分で起こした dsh に登録する（無ければ作る）．
    登録したら dsh_home の .sync-workspace.json に残し，次からは何もしない．会話の画面は作業フォルダーが 1 つならそれを選ぶ"""
    ws = os.path.join(home(), "workspace")
    os.makedirs(ws, exist_ok=True)
    mark = os.path.join(s["dsh_home"], ".sync-workspace.json")
    try:
        m = json.load(open(mark, encoding="utf-8"))
        if os.path.normcase(m.get("path", "")) == os.path.normcase(ws) and m.get("workspaceId"):
            return True
    except (OSError, ValueError):
        pass
    try:
        op, base = dsh_login(s)
        if not op:
            say("  作業フォルダーを登録できませんでした。会話の画面の「フォルダーを追加」から追加できます。")
            gui_quiet(say, "  （dsh のログイン用の URL がまだ無い）")
            return False
        try:
            v = dsh_call(op, base, "workspace/create", {"request": {"path": ws}})
        except RuntimeError as e:
            if not re.search(r"exist|already|duplicate", str(e), re.I):
                raise
            v = None
        # 返り値は {workspace: {workspaceId, …}, created}（もう登録済みなら created: false で同じ物が返る）
        wid = ((v or {}).get("workspace") or {}).get("workspaceId") if isinstance(v, dict) else None
        json.dump({"path": ws, "workspaceId": wid, "at": time.time()}, open(mark, "w", encoding="utf-8"))
        return True
    except Exception as e:
        say("  作業フォルダーを登録できませんでした。会話の画面の「フォルダーを追加」から追加できます。")
        gui_quiet(say, f"  （{str(e)[:120]}）")
        return False


def stop_dsh(s, say=print):
    """自分で起こした中継・dsh・会話の中継だけを止める．常駐の物は止めない"""
    did = []
    for name in ("relay", "dsh", "proxy"):
        if name == "dsh" and alive("dsh"):
            # 見張りを止める前に，その子の dsh（node）を止める（見張りが記録した番号．生まれた時刻も確かめる）
            child = procs().get("dsh-node")
            if child:
                stop("dsh-node")
        if stop(name):
            did.append(name)
    for name, port in (("relay", s["relay_port"]), ("dsh", s["dsh_port"]), ("proxy", s["proxy_port"])):
        if name not in did and listening(port):
            say(f"  {port} は自分で起こした物ではないので止めません（この PC の常駐の dsh など）")
    if "proxy" in did:
        try:
            prune_sessions(s, say)                # 11/16: 止めた後に古い控えを消す
        except Exception:
            pass
    url = os.path.join(home(), "run", "dsh-url.json")
    if "dsh" in did and os.path.exists(url):
        os.remove(url)
    return did


def gui_url(s):
    """窓の最初の行き先．自分で起こした dsh ならログイン用の URL を中継の login.html に渡す形（トークンは # の後ろ＝中継の記録に残らない）"""
    base = f"http://127.0.0.1:{s['relay_port']}"
    try:
        u = json.load(open(os.path.join(home(), "run", "dsh-url.json"), encoding="utf-8")).get("url", "")
    except (OSError, ValueError):
        u = ""
    m = re.search(r"[?&]token=([^&#\s]+)", u)
    if m and alive("dsh"):
        return f"{base}/m/login.html#token={m.group(1)}"
    return f"{base}/m/"
