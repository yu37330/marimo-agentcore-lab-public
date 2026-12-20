# HITL iterative analysis — local prototype

## 目的

共同分析の調査タイムライン上で、分析条件の提案・確認・修正・承認・実行・利用者による評価を反復する。元のダッシュボードとデータは変えず、検証した Notebook を版として残す。

## 操作

1. 保存済み分析から共同分析を開始する。必要に応じて仮説を登録する。
2. HITL 反復分析欄で質問・対象仮説を指定し、分析計画の提案を依頼する。現段階は決定論的なモックであり、自由文を任意 Python に変換しない。利用可能な固定分析メニューに限る。手直しや納期など未取得項目を要求した場合はデータ確認を提案する。
3. 提案の手法、設備・集計軸・仮定回復率、データ版、前 Notebook 版、提案理由を確認。修正または却下できる。修正は新しい提案イベントとなり、古い承認を引き継がない。
4. 利用者の確認理由と承認を保存した後、別の「承認済みNotebookを実行」操作を行う。承認のみでは計算しない。
5. 元データを再照合し、固定テンプレートから実際の marimo Notebook を実行、公式 Studio React Starter を Prepared (zero-python) で出力する。計算値を独立した固定 Python エンジンの結果と照合する。
6. 成功した場合に限って Notebook 版・計算証拠・画面への参照をタイムラインへ追加する。Notebook 画面は表示ボタンで iframe に開く。仮説の支持・反証・判定保留は利用者が証拠を選んで記録する。
7. 次の質問から次の提案を作成する。直前に成功した Notebook の ID を親版として保持し、条件・データ・計算・承認を追跡できる。過去の Notebook と根拠は上書きしない。

Manual の既存分析メニューはそのまま利用できる。Auto Research は既存の固定分析手法であり、実 LLM による自律分析ではない。

## Notebook の版と出力

- 元データ・計画版・計算レシピの SHA-256 を照合する。承認対象は分析条件だけでなく、使用するコードと依存ロックの指紋も含む。レシピ変更時は新しい版を提案し、再承認する。
- 各実行は専用の一時 workspace で、固定の `examples/iteration_notebook.py` とコピーした helper、`snapshot.bin`、`iteration.json` から Notebook を構成する。入力署名と実際に import した helper の所在を検証する。公式 Studio 0.4.2、marimo 0.25.2、marimo-export 0.2.2、Lens 0.2.6 の互換版を使用する。
- Prepared dashboard の report 値を独立計算と完全比較し、単一状態の出力と index を検証する。現在は各ステップにつき dashboard のみ。PDF・スライドの毎回生成は行わない。
- `projects/{project_id}/investigation-notebooks/{investigation_id}/{notebook_id}/` に実際の `analysis.py`、固定 helper、データ、計算条件、metrics、Studio ソース、依存ロック、receipt を非公開保存する。既存分析の RunRecord と承認済み Template Library は変更しない。
- `/artifacts/{notebook_id}/dashboard/index.html` は検証済み Prepared 出力への参照。既存 artifact route を利用する。source code / snapshot はこの経路では配信しない。Prepared には投影された計算値が含まれるため、実データへの適用時には別途権限と投影範囲の設計が必要。
- Notebook の source/report SHA-256、親版 ID、入力署名を記録する。この版管理は、同じ live kernel の任意セル編集ではない。各承認に対応する独立した再現可能な Notebook 版を新規生成する。

## イベント・実行の境界

- 公開 events API は propose / revise_proposal / review_proposal を受ける。iteration_start / iteration_finish はサーバー内部のみ。実行は別の iterations API で proposal_id と approval_id を指定する。
- 単一の未解決提案を管理する。修正で旧版承認は無効。却下後・完了後・失敗後は次の提案を作成できる。承認前、旧版、異なるデータ、異なるレシピでは実行しない。
- expected_revision と command_id により競合・重複を防ぐ。開始 claim を原子的に保存してから実行。完了の記録を保存するまでは他の追記を拒否する。失敗は失敗イベントとして残し、成功の証拠や Notebook 版を付けない。
- プロセス中断で開始 claim だけ残った場合は未完了として扱い、自動再実行・自動成功扱いしない。現在の PoC に中断後の安全な再開/管理者解除はない。別調査を作成する必要がある。
- `FACTORY_ITERATION_EXPORT=1` を指定した Linux/WSL のローカル BFF の loopback 同一 origin リクエストのみ実行を許可する。未有効化/Windows/AWS 構成では実行しない。計画提案・承認の保存は従来のローカル調査で可能。既存の互換パッケージ・CLI・uv キャッシュを必要とする。
- CLI 子プロセスは環境変数を allowlist に制限し、親の AWS/モデル環境変数、PYTHONPATH を渡さない。uv は offline、CLI は timeout 付き。OS ユーザー/ファイル権限やネットワークを隔離するサンドボックスではない。
- 固定合成データ、固定コード、明示的な人間の承認に限る。実 Claude/AgentCore、任意セル生成・live Pair 編集、自由 SQL、実データ取得、本番認証・認可、実機操作、運用更新は対象外。改善施策の実施承認とも異なる。

## 次の段階

同じ調査に関連する Lens 選択を安全に引き継いで、実際の Claude SDK が証拠に基づく検証方法を提案できるようにする。ユーザーが確認した型付き変更を、隔離済み live Notebook に Pair で反映し、検証後の版を正式な記録へ保存する。改善実験と実施後の効果検証を別の承認・評価経路で管理する。
