# Selective integration — analysis threads, progress, visual exploration

既存の Factory AI Studio を維持し、外部OSSのプラットフォーム全体を移植しない。

## Data Threads (implemented, local UI)

- Data Formulator の分析系譜UXを参考に、既存の ProjectDetail.runs の親IDから読み取り専用グラフを描画する。新しい系譜DB、AI、外部APIは不要。
- MIT の React Flow (@xyflow/react 12.12.1) は表示を開いた場合のみロード。ノード選択は既存の履歴選択と同じ操作。分岐実行は既存の明示ボタンとサーバー側の同一データ検証を使用する。元の履歴・ブックマーク一覧は保持する。
- 欠落親、自己参照、データハッシュ不一致、循環は推測で接続せず警告。300件を超える場合は既存一覧にフォールバック。
- 対象は成功した保存済みRun。共同分析の個別HITL Notebookの系譜表示、未完了/失敗仮説のグラフ統合は別段階。グラフから削除・親の書き換え・新しいデータの取得は行わない。
- Windows ローカル環境: 既存 pytest 159件、新規 node:test 3件、Vite build、ChromiumによるUIの選択・分岐リクエスト（合成API fixture）を検証。React Flowの選択通知と制御状態の競合を初回ブラウザ検証で検出し、ノードクリックを単一の選択経路にした後に再検証。API fixtureのブラウザ検証は実AWS/LLM/Studio生成検証ではない。

```sh
cd frontend
npm ci
node --test tests/threadGraph.test.js
npm run build
cd ..
# playwright と Chromium を導入済みの環境のみ
python scripts/smoke_threads_browser.py
```

## Analysis progress (implemented, local demo)

Sparkyのイベント表示・再接続の設計だけを採用。既存のRun APIとmarimo実行経路を維持し、観測専用SSEと不変ジョブ記録を追加した。ローカル単一worker・合成データ専用のオプトイン機能。実AWS・実LLM・Studio出力の新経路は未検証。詳細と検証条件は [Analysis progress](analysis-progress.md)。

## Visual exploration (implemented, local demo)

Graphic Walkerのフィールド配置・色分け・フィルター・即時可視化のUXを参考にした独自実装。実際に0.6.0を試験導入したが、依存規模と監査結果を理由に取り消した。既存React/標準ブラウザ/SVGのみで実装し、新規依存・サービスはゼロ。保存済みの既知合成スナップショットだけを読み取り、元Runを変更せずJSONに明示保存できる。詳細は [Visual exploration](visual-exploration.md)。AWS/機密データ、大規模集計、自動Notebook化は未対応。明示的な探索→共同分析の連携を追加した。詳細は [Exploration handoff](exploration-handoff.md)。

## Workspace usability

機能を削らず、履歴・成果物・分析操作を分離し、共同分析は次の操作を優先するUIへ整理した。詳細は [Workspace UI](workspace-ui.md)。

## Unified workspace (phases 1–5, local synthetic prototype)

The four-region workspace connects the selected OSS capabilities, historical checkpoints, bounded visual commands, new synthetic data replay and monitoring handoff. See [Unified Workspace](unified-workspace.md).

## Upstream references

- https://github.com/microsoft/data-formulator — Data Threads concept
- https://reactflow.dev/learn — React Flow component API
- https://github.com/aws-samples/sample-ai-assistant-on-agentcore — streaming reference
- https://github.com/Kanaries/graphic-walker — React visualization component

本プロジェクトは独自実装。参照リポジトリを丸ごとコピーしない。既存の合成データ・ローカル限定のセキュリティ制約を変更しない。
