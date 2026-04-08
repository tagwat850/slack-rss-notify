# slack-rss-notify

RSS フィードの新着を Slack に通知。複数の設定ファイルでチャンネル別に投稿可能。

## セットアップ

依存管理は [uv](https://docs.astral.sh/uv/) と `pyproject.toml` を使用します。

```sh
uv sync
cp configs/tech.yaml.example configs/tech.yaml   # チャンネルごとに作成
export SLACK_WEBHOOK_TECH=https://hooks.slack.com/services/XXX/YYY/ZZZ
uv run main.py
```

## 設定ファイル

`configs/*.yaml` に投稿先(=チャンネル)ごとに 1 ファイルを作成します。

```yaml
name: Tech News              # 表示用ラベル(任意)
webhook_env: SLACK_WEBHOOK_TECH   # webhook URL を保持する環境変数名
rich: true                   # true: Block Kit + サムネイル / false: プレーンテキスト
keywords:                    # タイトル一致時に [RSS NOTIFY] プレフィクスを付与
  - Rust
  - LLM
feeds:
  - name: Hacker News
    url: https://hnrss.org/frontpage
```

### 表示形式 (`rich`)

- `false` (デフォルト): `*フィード名*` + リンク化したタイトルのみのテキスト投稿
- `true`: Block Kit の section block で投稿。`media:thumbnail` / `media:content` / 画像 enclosure からサムネイルを抽出できた場合は右側に画像アクセサリを表示。抽出できなければテキストのみの section にフォールバック

### キーワードマッチ (`keywords`)

- 各エントリのタイトルに `keywords` のいずれかが含まれていた場合 (大文字小文字を無視)、投稿の先頭行に `[RSS NOTIFY] {最初に一致した文字列}` を付与
- どれにも一致しなかったエントリは通常通り投稿(フィルタではなく強調表示用)
- Slack の highlight word と組み合わせるとモバイル通知も飛ばせます

- Slack Incoming Webhook はチャンネルごとに発行 → 別チャンネルに送るには別 webhook を作成し、別の環境変数名を割り当てます
- webhook URL 自体は YAML に書かず環境変数で渡すため、`configs/*.yaml` はリポジトリにコミットして問題ありません
- state は config ごとに `state/<config-stem>.json` に分離保存

## 仕組み

- `configs/*.yaml` を順に処理し、各フィードの新着のみを対応する webhook に投稿
- 初回実行時は通知せず現状を記録(過去ログの大量投稿を防止)
- 投稿失敗時は state を更新せず次回再試行

## GitHub Actions

`.github/workflows/notify.yml` が 15 分ごとに実行します。

1. リポジトリ Settings → Secrets and variables → Actions に各 `webhook_env` と同名の Secret を追加 (例: `SLACK_WEBHOOK_TECH`)
2. Settings → Actions → General → Workflow permissions を **Read and write** に
3. 新しい config を追加したら `notify.yml` の `env:` ブロックにも対応する Secret 参照を追記
4. `state/` 以下は workflow が自動的に commit して履歴を保持
