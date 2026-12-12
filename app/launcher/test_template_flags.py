# 11/28 エンジン 3（本家 v0.2.21 の上への載せ直しの備え）: 配布のひな形（engine-template.json）と起動の道具の AUTO_ENV・ELASTIC の旗の
# 名前が，エンジンの実行ファイル（と同じ所の DLL・.so）の中に文字列として全部あるかを確かめる．エンジンは知らない旗を黙って無視するので，
# 載せ直しで旗の名前が消えたり変わったりしても起動は通ってしまう．それを先に見つける．エンジンは起動しない（ファイルを読むだけ）．
#   py -3 -X utf8 test_template_flags.py <エンジンの exe か，その入ったフォルダー> [ひな形の json（既定 engine-template.json）] [--hip]
# 11/28（strata-desktop・エンジン 2 の確かめ）: ひな形と AUTO_ENV に STRATA_DEFAULTS（026）が無いことも確かめる．026 は本家 0.2.7 からの
# 既定（layer-major の決め・PCIe・chunk の上限・各カードの表・3080 の ADAPT_FETCH）をまとめて切るので，配布には入れない（本人の決め）．
# 終わりの値: 0 全部ある・026 無し／1 無い旗があるか 026 がある／2 エンジンが見つからない
import json
import os
import sys

L_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, L_DIR)


def flag_names(template=None, hip=False):
    """11/29: the launcher whose AUTO_ENV is read is the template's own folder (a launcher copy such as launcher-rb-1128),
    else this file's.  AUTO_ENV_HIP_ONLY (names given to a HIP engine only) count only with --hip."""
    t = json.load(open(template or os.path.join(L_DIR, "engine-template.json"), encoding="utf-8"))
    names = {k: "ひな形" for k in t.get("env", {})}
    ldir = os.path.dirname(os.path.abspath(template)) if template else L_DIR
    if os.path.exists(os.path.join(ldir, "sync_launch.py")):
        sys.path.insert(0, ldir)
    import sync_launch as S  # noqa: E402
    skip = tuple(getattr(S, "AUTO_ENV_CUDA_ONLY" if hip else "AUTO_ENV_HIP_ONLY", ()))   # 12/01: names for the other kind only
    for k in getattr(S, "AUTO_ENV", {}):
        if k not in skip:
            names.setdefault(k, "AUTO_ENV")
    for k in S.elastic_env(32):
        names.setdefault(k, "ELASTIC")
    return names


def engine_blobs(path):
    d = path if os.path.isdir(path) else os.path.dirname(path)
    files = [os.path.join(d, f) for f in os.listdir(d)
             if f.lower().endswith((".exe", ".dll", ".so")) or ".so." in f or f in ("strata", "strata-device")]
    if os.path.isfile(path) and path not in files:
        files.append(path)
    return [f for f in files if os.path.isfile(f)]


def main():
    if len(sys.argv) < 2:
        print(__doc__ or "usage: test_template_flags.py <engine exe or folder>")
        return 2
    files = engine_blobs(sys.argv[1])
    if not files:
        print("エンジンのファイルが見つからない:", sys.argv[1])
        return 2
    data = b"".join(open(f, "rb").read() for f in files)
    rest = [a for a in sys.argv[2:] if a != "--hip"]
    template = rest[0] if rest else None
    names = flag_names(template, hip="--hip" in sys.argv)
    banned = [k for k in names if k == "STRATA_DEFAULTS"]
    missing = [(k, src) for k, src in sorted(names.items()) if k.encode() not in data]
    print(f"エンジンのファイル {len(files)} 個，旗 {len(names)} 個（ひな形・AUTO_ENV・ELASTIC）")
    for k, src in missing:
        print(f"FAIL {k}（{src}）: エンジンの中に名前が無い（黙って無視される）")
    for k in banned:
        print(f"FAIL {k}（{names[k]}）: 配布に入れない旗（026 は本家の既定をまとめて切る）")
    print(f"{len(names) - len(missing)}/{len(names)} ok，026: {'有り（FAIL）' if banned else '無し'}"
          f"（ひな形 {os.path.basename(template) if template else 'engine-template.json'}）")
    return 1 if missing or banned else 0


if __name__ == "__main__":
    sys.exit(main())
