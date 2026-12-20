---
name: factory-investigation
description: ダッシュボードの元データから利用者と共同で課題・仮説・検証・改善案を整理し、分析の根拠を追記保存する。
---

# Collaborative investigation

1. docs/investigation.md と元の分析履歴を確認。目的・対象 KPI・基準時点・使用可能なデータ粒度を確定する。
2. 現場の観察と確認済み事実を区別する。仮説と検証方法を登録し、利用者と検証対象を選ぶ。
3. 元データの参照 ID、版、ハッシュ、as_of を保持。現在は固定合成データと型付き分析メニューに限定する。
4. 根拠・判定不能・反証・不足データを残す。異なる粒度を無根拠に結合せず、相関・未校正の異常候補・仮定計算を物理原因や実効果と称さない。
5. 利用者が支持・反証・判定保留を選ぶ。証拠と理由を明示し、既存の判断を上書きせず追記する。
6. 改善案には根拠、対象 KPI、評価方法を要求する。提案は承認済み・実施済みではない。効果検証には実際の検証済みモデルとデータが必要。
7. 既存の Project Library、Studio、Reference Catalog を活用する。毎回新規 Notebook を生成する必要はない。任意コード実行、実データ取得、AWS・ERP/MES の変更は禁止。実 LLM による自動利用は未検証。

## HITL iterative Notebook workflow

Follow docs/iteration.md. Propose a typed method and conditions, record the user review/revision, and execute only the current explicitly approved plan. A modified plan needs a new approval. Preserve source snapshot, prior notebook version and actual calculation evidence. Use compatible official Studio Skills and Prepared verification; do not equate this versioned workflow with arbitrary live Pair editing. Failed/interrupted executions are not successful evidence.

## Improvement Studio

Follow docs/improvement.md. Link improvement proposal to existing evidence. Use typed design and exact human approval before hypothetical comparison. Separate hypothetical recovery from a fixed later synthetic observation and preserve both. Record selection/hold, demo trial, review and next-check draft without claiming real implementation, causal benefit or knowledge promotion. Unsupported measurement improvement remains a proposal only.
