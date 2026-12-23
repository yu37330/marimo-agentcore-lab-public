# Visual exploration (local synthetic prototype)

## 選択的採用の判断

Graphic Walker のフィールド配置、色分け、フィルター、可視化・集計のUXを参考にした独自実装。外部プロジェクトのコードやBI基盤は移植していない。

2026-12-23の隔離作業環境で `@kanaries/graphic-walker@0.6.0` (Apache-2.0、React 19対応) を試験インストールした。既存37パッケージに対して677パッケージが追加され、npm監査は29件（Moderate 19、High 10）を報告した。主な対象にはVega系依存、nanoid、d3-colorなどが含まれる。監査件数は依存関係の報告であり、本アプリでの悪用可能性を実証したものではない。強制アップグレード・ダウングレードで互換性を崩すことは避けた。

試験導入は取り消し、従来のpackage.json/package-lock.jsonをそのまま復元した。npm ciは従来の38パッケージ監査で0件を報告（監査時点の結果で、セキュリティ保証ではない）。Reactと標準ブラウザ機能、SVGのみで必要なUXを実装した。Viteの探索専用lazy chunkは16.60 kB / gzip 6.61 kB（ビルド記録）。通常画面では探索のJSとスナップショットをロードしない。追加サービス、外部API、LLM、任意SQL、DBは使用しない。

参考: https://github.com/Kanaries/graphic-walker および https://docs.kanaries.net/graphic-walker/guides/computation

## 起動・操作

- READMEのローカル起動手順を使用し、BFFに `FACTORY_EXPLORER=1 AGENT_MODE=demo` を設定する。実Studioの生成が必要な場合は従来どおりLinux/WSL環境で実施。
- 保存済みの合成分析Runを選択し、分析画面の「自由探索」タブを明示的に開く。元のmarimo Studioダッシュボード、PDF・スライド、Lens、Data Threads、進捗機能は従来のまま。
- フィールドを横軸・縦軸・系列にドラッグするかセレクトで選択。日付・設備・品番・レーン等で絞り、棒・折れ線・散布図を切り替える。数値表は50件単位。集計区分32、系列8、集計点96を超える場合は表に切り替え、グラフを省略する。
- 生産履歴は保存済み全日を対象とする。最新日だけを表示する従来のダッシュボードとは対象期間が異なるため、日付フィルターを使う。旧日付なしfixtureも対応。
- 品質（日・設備別の検査数、不良数）、サイクル、同期センサーはそれぞれ別テーブルとし、誤った結合・粒度の混在を避ける。計画達成率と不良率は分子合計/分母合計×100（分母ゼロは判定不能）、センサー・サイクルは平均・最小・最大・P95（線形補間）・有効件数。センサーの合計は禁止。欠測は0で埋めない。散布図は同一行にある有効な数値ペアのみ。
- 「探索条件・結果をJSONで保存」はローカルファイルの明示ダウンロード。元Run、スナップショットのSHA-256、フィルター・軸・系列、集計結果（散布図は点）、粒度、合成データ表示を含む。Notebookや共同分析への自動登録・設定復元・本番の監査証跡とは異なる。

## データ境界

- `GET /api/visual-exploration` で可用性確認。
- `GET /api/projects/{project_id}/runs/{analysis_id}/exploration/{table}` だけが指定された合成表を返す。project/runの所属、Runのdemoモード、分析種別、保存データのSHA-256を確認する。
- 実データをsyntheticと表示するだけでは許可しない。既知の信頼済み生産・測定fixtureと内容を照合する。最大512,000 bytes / 2,000行。許可列のみ返す。Notebook、ファイルパス、未許可列は返さない。未知・改変・欠落・過大データは拒否。
- local demoの明示有効化、loopback接続・hostに限定。AWS/S3/Claudeモード、他サイトからの読み出しでは無効。no-storeを付加。認証や本番のテナント分離を実装したものではない。外部公開や機密データの投入は禁止。
- 読取専用のGETとブラウザ内計算で完結。元のデータ・実行履歴を変更しない。大規模データには、承認されたサーバー側集計と工場別アクセス制御が別途必要。

## 検証

WindowsのPython回帰・新規テスト168件（既存164+新規4）、Nodeテスト7件（既存3+新規4）、Reactビルドを検証した。実Chromiumとloopback FastAPI BFF、実保存スナップショット契約を使う独立fixtureテストを実施。通常画面で探索用JS/データ未取得、自由探索時のドラッグ操作・フィルター・グラフ・比率・JSONダウンロード、別Run/表への切り替え、品質Aの12.0455%、生産最終日の実績1291/計画1500・達成率86.0667%、720センサー点を確認。既存Runは不変、POST・外部通信・JSエラーはなし。Data ThreadsとSSEの既存ブラウザsmokeも再成功。

```sh
uv run --no-sync pytest -q
cd frontend
npm ci
node --test tests/*.test.js
npm run build
cd ..
# Playwright/Chromiumが利用可能な環境から
python scripts/smoke_exploration_browser.py --backend-python .venv/Scripts/python.exe
python scripts/smoke_threads_browser.py
python scripts/smoke_progress_browser.py --backend-python .venv/Scripts/python.exe
```

実AWS/実LLM/実Studio成果物との統合や全ブラウザ・全端末の性能は未検証。保存された合成Runと静的成果物fixtureでの結合検証。本番データの権限制御や大規模集計は今後の設計課題。Graphic Walker本体を採用する場合は互換性と脆弱性の再監査を先行する。

## 共同分析との連携（追加）

探索条件を明示的に共同分析へ引き継ぎ、サーバー再計算済み証拠として保存できる。探索条件の復元・追加検証の承認付き計画は [Exploration handoff](exploration-handoff.md) を参照。
