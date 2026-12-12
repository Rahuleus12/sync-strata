"""API の鍵の置き場（11/27 エンジン 3．0.2.0．確認箱 m1127-use-lanapi．本人 OK の分け方）．

鍵は SYNC_HOME\\run\\private\\api-key（1 行）に置く．設定の一覧（sync settings・画面の設定）と起動の引数・記録には出さない．
環境変数 STRATA_API_KEY があればそれが先（前からの渡し方）．起動の道具は，この鍵をエンジン・会話の画面の中継・会話の中継・dsh に
環境変数で渡し，自分の頼みにも付ける．LAN に開く（設定 lan_api）ときに鍵が無ければ new() で作る．

  sync key status          鍵があるか（中身は出さない）
  sync key new             新しい鍵を作って 1 回だけ出す（ほかの機器に入れる用）
  sync key set             標準入力の 1 行を鍵にする（画面に出さない）
  sync key show            今の鍵を出す（頼まれたときだけ）
  sync key clear           鍵を消す
"""
import os
import secrets
import sys

ENV = "STRATA_API_KEY"


def _path():
    import sync_home as H
    return os.path.join(os.path.dirname(H.path("run", "x")), "private", "api-key")


def _restrict(p):
    try:
        if os.name == "nt":
            import sync_home as H
            H.restrict(os.path.dirname(p))       # Windows: 自分だけが読める置き場（sync_home.restrict と同じ ACL）
        else:
            os.chmod(os.path.dirname(p), 0o700)
            os.chmod(p, 0o600)
    except Exception:
        pass


def load():
    """環境変数 → 置き場の順に鍵（無ければ None）"""
    v = (os.environ.get(ENV) or "").strip()
    if v:
        return v
    try:
        with open(_path(), encoding="utf-8") as f:
            v = f.readline().strip()
        return v or None
    except OSError:
        return None


def stored():
    """置き場に鍵があるか（環境変数は見ない）"""
    try:
        with open(_path(), encoding="utf-8") as f:
            return bool(f.readline().strip())
    except OSError:
        return False


def save(key):
    key = (key or "").strip()
    if len(key) < 16 or any(c.isspace() for c in key):
        raise ValueError("鍵は空白なしの 16 文字以上")
    p = _path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write(key + "\n")
    os.replace(p + ".tmp", p)
    _restrict(p)
    return p


def new():
    key = "sk-sync-" + secrets.token_urlsafe(32)
    save(key)
    return key


def clear():
    try:
        os.remove(_path())
        return True
    except OSError:
        return False


def cli(argv, out=print):
    sub = argv[0] if argv else "status"
    if sub == "status":
        out("鍵: " + ("あり（置き場）" if stored() else "あり（環境変数 STRATA_API_KEY）" if os.environ.get(ENV) else "なし"))
        return 0
    if sub == "new":
        k = new()
        out(k)
        out("（この鍵は，ほかの機器の Authorization: Bearer <鍵> に入れます．次の起動から効きます）")
        return 0
    if sub == "set":
        k = sys.stdin.readline().strip()
        try:
            save(k)
        except ValueError as e:
            out(f"鍵を入れられませんでした: {e}")
            return 2
        out("鍵を入れました（次の起動から効きます）")
        return 0
    if sub == "show":
        k = load()
        out(k if k else "鍵はありません")
        return 0 if k else 1
    if sub == "clear":
        out("鍵を消しました" if clear() else "鍵はありませんでした")
        return 0
    out("使い方: sync key status|new|set|show|clear")
    return 2
