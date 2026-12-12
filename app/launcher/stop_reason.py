"""11/27 エンジン 3（P5 の起動の道具の側．m1127-radeon-pin）: エンジンが自分で止まる直前に書く 1 行
    strata stop: <code> | <detail>
（include/strata/core/stop_reason.hpp．エンジン 2）を，エンジンの記録（strata-auto.log）から読み，画面の短い文にする．

- code はエンジンとの取り決め（足すことはあっても名前は変えない）．画面の文は起動の道具が持つ（エンジンの英語の detail は記録・
  端末だけに出す）．知らない code（後の版で足された物）は「エンジンが停止しました。」にする．
- 記録はエンジンの stderr そのまま（serve が開いたファイルへ追記）なので，行の頭に何も付かない．念のため行の途中でも拾う．
- 読むのは指定の位置から後ろだけ，大きすぎる記録は最後の MAX_READ バイトだけ（起動の窓・sync status を遅くしない）．
"""
import json
import os
import re

STOP_RE = re.compile(r"strata stop: ([A-Za-z0-9_-]+) \| ?([^\r\n]*)")
MAX_READ = 4 * 1024 * 1024

# 画面の文（「、。」．英語は sync_i18n の RULES）．確認箱で本人に見せてから使う（11/27）
SAY = {
    "no-progress": "処理が進まなくなったため、エンジンが停止しました。",
    "vram-full-stall": "VRAM がいっぱいで処理が進まなくなったため、エンジンが停止しました。VRAM を使うほかのアプリを閉じてください。",
    "gpu-copy-failed": "GPU へのデータの転送ができなかったため、エンジンが停止しました。",
    # 11/29（エンジン 1 の載せ直し．ql/rebase-0223-prune 0d2b56451）: 混合なのに R1Q2 でない層の pack，自前の符号表を持つ pack
    "pack-unsupported": "このモデルは、このエンジンでは読めない古い形式です。モデルを更新してください。",
}
SAY_OTHER = "エンジンが停止しました。"


def parse(text):
    """text の中の止まった理由の行をすべて [{code, detail, say}] で（出た順）"""
    out = []
    for m in STOP_RE.finditer(text or ""):
        code, detail = m.group(1), m.group(2).strip()
        out.append({"code": code, "detail": detail, "say": SAY.get(code, SAY_OTHER)})
    return out


def last(text):
    """最後の止まった理由（無ければ None）"""
    r = parse(text)
    return r[-1] if r else None


def read_from(log, start=0):
    """記録の start バイト目から後ろ（最後の MAX_READ バイトまで）．読めなければ ""．"""
    try:
        size = os.path.getsize(log)
        if start > size:            # 記録が作り直された（小さくなった）: 頭から
            start = 0
        start = max(start, size - MAX_READ)
        with open(log, "rb") as f:
            f.seek(start)
            return f.read().decode("utf-8", "replace")
    except (OSError, TypeError, ValueError):
        return ""


def from_log(log, start=0):
    """記録の start から後ろで最後の止まった理由＋その回数（無ければ None）"""
    r = parse(read_from(log, start))
    if not r:
        return None
    return dict(r[-1], count=len(r))


def since_last_start(root):
    """起動の道具の最後の起動（root/cfg/started.json の記録と位置．sync_ctx.note_start）から後ろで最後の止まった理由．
    serve が途中で起こし直した分も同じ記録に続くので数に入る．started.json が無い・読めなければ None"""
    try:
        st = json.load(open(os.path.join(root, "cfg", "started.json"), encoding="utf-8"))
        log = st.get("log")
        if not log:
            return None
        return from_log(log, int(st.get("log_offset") or 0))
    except (OSError, ValueError, TypeError):
        return None
