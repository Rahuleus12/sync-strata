# Sync-Strata（Linux）の導入・更新・削除

Sync-Strata は、自分の PC の GPU で動くローカルの LLM のアプリです。会話の画面（dsh）とエンジンが一緒に入っています。

## 1. 動作環境

| 項目 | 条件 |
|---|---|
| OS | 64 ビットの Linux（Ubuntu 22.04 以降で確かめる予定） |
| GPU | NVIDIA の RTX 30・40。RTX 50 は、RTX 5090 で動作を確認。RTX 20・GTX 16 は動作の見込み。GTX 10・Tesla P100・V100・Titan V と Radeon RX 6000〜9000 は試験的な対応。NVIDIA はドライバー 580 以降 |
| RAM | 32 GB を推奨 |
| 空き容量 | アプリ約 2 GB（更新の間は前の版を 1 つ残す）＋モデル 1 つにつき約 28〜81 GB（Melc-L 約 28 GB、Sync-XS 約 58 GB、Sync-S 約 62 GB、Sync-M 約 68 GB、Sync-L 約 81 GB。画像の読み取りを入れると約 1 GB 増える）。モデルの保存先は高速な SSD（NVMe）を推奨 |
| 管理者の権限（sudo） | 不要 |
| 道具 | unzip か python3 のどちらか。curl か wget は取得時のみ必要 |
| ネットワーク | 導入時は不要（GTX 10・Radeon 用のエンジンのみ、zip に含まれないため取得）。モデルの取得時と更新時のみ必要 |

## 2. 導入（初回・修復・別の PC への導入は同じ手順）

1. 落とした zip を展開する（例: `~/Downloads/SyncStrata-0.2.1-linux/`）。
2. 端末でそのフォルダーに入り `./setup.sh`（実行できないときは `sh setup.sh`）。`./setup.sh --help` で使い方。
   - すでに入っている物を調べ、**足りない物・古い物・壊れた物だけ**を入れます。何度流しても同じ結果になります。
   - アプリは `~/.local/share/SyncStrata` に、設定と会話は `~/.config/SyncStrata` に入ります。別の場所にするときは `./setup.sh --app-dir ~/apps/SyncStrata`。
   - この PC の GPU に合うエンジンを 1 つだけ入れます。GTX 10・Radeon 用のエンジンは、zip の隣に手で置いた物があればそれを、無ければ更新の置き場から落とします。
3. アプリの一覧（またはデスクトップ）の **Sync-Strata** を開く。モデルがまだ無いときは、最初の画面にモデルを入れる案内が出ます。

### 手元のモデルの利用

`models/` の中に `sync-s-sb/` などがある並びがあれば、setup が探して見つけ、**落とし直さずに**使います（zip の隣、`~/.local/share/SyncStrata/models`、ホームの下、`/mnt`・`/media` の下を探します）。
別の場所は `./setup.sh --models-dir /data/models`。

## 3. 更新・前の版への復元・削除

- 更新: `~/.local/share/SyncStrata/update.sh`（アプリの一覧の「Sync-Strata の更新」）。変わった部品だけを落とし、sha256 を確かめて入れ替えます。
  モデルと設定・会話には触れません。新しい版があるときは、入れ替える前にアプリを止めます（`sync.sh down --all`）。
  新しい版は、更新の置き場（`settings.json` の `update_feed`）→ `gh`（置き場が見えるアカウントでログインしているとき）→
  手で置いた `SyncStrata-<版>-linux.zip`（`update.sh` と同じフォルダーか `~/Downloads`。展開しなくてよい）の順に探します。
  置き場を直接指すときは `update.sh --source ~/Downloads/SyncStrata-0.2.1-linux.zip`。戻した版をもう一度入れるときは `update.sh --force`。
  0.1.0-1115 から上げるときは、リリースのページの `update.sh` を落として `sh update.sh`。
- 前の版への復元: `rollback.sh`。削除: `uninstall.sh`（モデルと設定・会話は聞いてから。既定は残す）。
- 端末からの操作: `~/.local/share/SyncStrata/app/launcher/sync.sh up --gui --open`（起こして画面を開く）、`sync.sh down --all`（止める）、`sync.sh status`。

## 4. 問題への対処

- 「動いているので入れ替えません」: アプリを「全て閉じる」で閉じるか、`sync.sh down --all`。
- 「sha256 が一覧と違う」: 落とした zip が壊れています。落とし直して `./setup.sh` をもう一度。
- スマホからの接続の失敗: ファイアウォール（ufw など）で中継の番号が LAN から許可されているか。
