# PCKK ツールリリースカタログ

Pckk-GIS、Pckk-iRIC、Pckk-DataTools のリポジトリを横断して、バージョンと配布先を確認する静的なカタログです。[カタログを開く](https://pckk-datatools.github.io/release-catalog/)

## 更新方法

- 毎日 06:17 JST に GitHub Actions がカタログを生成し、GitHub Pages に公開します。
- 手動で更新するには、[Update release catalog](https://github.com/Pckk-DataTools/release-catalog/actions/workflows/pages.yml) で `Run workflow` を開き、`main` を選んで実行します。GitHub CLI でも `gh workflow run pages.yml --ref main -R Pckk-DataTools/release-catalog` で実行できます。
- 起動時にリポジトリとリリースを再取得し、公開済みリリースのあるリポジトリを掲載します。GitHub API からの取得に失敗した場合は、その回の公開を中止します。
- GitHub は、60日間活動のない公開リポジトリの定期ワークフローを無効にする場合があります。停止時は Actions でワークフローを再度有効にしてください。 [GitHub Actions のスケジュール仕様](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

## 掲載内容

GitHub Pages は公開サイトです。非公開リポジトリを掲載する設定では、リポジトリ名、公開済みリリースのタグ名、GitHub 上のリンクとリポジトリの状態が誰でも閲覧できます。非公開のソースや配布ファイルは、対応する GitHub のリンク先でリポジトリの閲覧権限を持つ人が取得できます。公開リポジトリの配布ファイルには直接リンクします。

各リポジトリの最新リリースを常に表示し、その他のバージョンは折りたたんでいます。安定版がない場合は最新の先行版を表示します。公開リポジトリは概要と README の全文を確認できます。README は GitHub が生成した HTML を使用し、画像やリンクを表示します。非公開リポジトリの概要と README は GitHub 上で確認でき、認証済みのローカルプレビューではページ内でも閲覧できます。

## GitHub App で全リポジトリを掲載する

1. Pckk-DataTools 所有の GitHub App を登録します。Repository permissions の **Contents** は **Read-only**、Webhook は無効、インストール範囲は **Any account** を選びます。
2. App を Pckk-GIS、Pckk-iRIC、Pckk-DataTools の各 Organization に **All repositories** でインストールします。これにより新規リポジトリも日次更新で取得されます。
3. このリポジトリの Actions で `RELEASE_APP_CLIENT_ID` に App の Client ID を登録し、`RELEASE_APP_PRIVATE_KEY` シークレットに PEM 形式の秘密鍵を保存します。
4. Actions 変数 `RELEASE_INCLUDE_NONPUBLIC` を `true` に設定し、手動更新します。変数が未設定なら公開リポジトリを掲載します。

## ローカルでプレビューする

作業コピーのルートで `python -m pip install -r requirements.txt` を一度実行してから、`python build.py --preview` を実行すると、公開リポジトリの一覧をローカルのブラウザーで開きます。非公開リポジトリも確認するには、GitHub CLI で対象のOrganizationにアクセスできるアカウントを選び、`python build.py --preview --include-nonpublic` を実行します。プレビューはこのPCのブラウザーから閲覧できます。

HTMLやCSSを編集したら、Ctrl+Cでプレビューを終了し、同じコマンドを再実行してページを再生成します。Python 3.12 以上が必要です。`python build.py` でブラウザーを開かずに `_site/` を生成できます。公開データの取得に環境変数 `GH_TOKEN` も利用できます。
