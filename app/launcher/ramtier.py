"""RAM の段の境界（11/27 エンジン 3．0.2.0．確認箱 m1127-use-ramtier．本人の案）．

段の境界＝下の段＋1 GiB．例: 24 GB と 32 GB の境界は 25（25 以上は 32 GB の段）．
見える量は積んでいる量より 1〜4 GiB 少なく出る（OS の取り分・内蔵 GPU の UMA．Linux の 32 GB が 30.9）が，
28 GB のような変わった量の PC は少ないので，下の段を 1 超えれば上の段として扱う．量は，積んでいる量が読めればそれ，読めなければ見える量．

使う所は 3 か所で，どれもこの式（前はそれぞれ別の余裕を持っていた）:
  - 起動の注意 ram_low（sync_env.check．推奨の 32 GB の段に入らなければ注意）
  - モデルの自動の選び（sync_launch.choose．一覧の fits_ram_gib・vram_waived_ram_gib の段）
  - 会話の画面の勧め（chat-pack の server-pack1115.mjs の ramTierMin．同じ表と式．試し test_ramtier_1127.py が突き合わせる）
"""
TIERS = (4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512)


def tier_min(need_gib):
    """need_gib（例 32）の段に入る RAM の最小 GiB（下の段＋1．例 25）．0 以下は 0"""
    need = float(need_gib or 0)
    if need <= 0:
        return 0.0
    lower = [t for t in TIERS if t < need]
    return float(lower[-1] + 1) if lower else need / 2 + 1


def fits(ram_gib, need_gib):
    """ram_gib（積んでいる量か見える量）が need_gib の段に入るか"""
    return float(ram_gib or 0) >= tier_min(need_gib)
