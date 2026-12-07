# WORLD MONEY FLOW

「世界のお金は、今どこへ向かっているのか？」— 世界の資産クラス・地域・通貨の価格パフォーマンスを5つの期間（1週間／1ヶ月／3ヶ月／6ヶ月／1年）で俯瞰する静的ダッシュボードです。

公開方法: GitHub Pages（リポジトリ Settings → Pages → Branch: main / root）。ビルド不要の素の HTML/CSS/JS + `data.json`。

## 構成
- `index.html` — ダッシュボード本体（フレームワーク・CDN不使用、Canvas/SVG自前描画、ダークテーマ、日本語、スマホ対応）
- `data.json` — `scripts/fetch_data.py` が生成するデータ（生成物）
- `scripts/fetch_data.py` — Yahoo Finance から1年日次終値を取得し期間騰落率等を計算
- `.github/workflows/update-data.yml` — 毎日07:00 JSTに data.json を自動更新（後述の注意参照）

## データソースと注意
- Yahoo Finance chart API（`https://query1.finance.yahoo.com/v8/finance/chart/<SYMBOL>`）— **非公式API**です。仕様変更・制限・停止があり得ます。商用利用の可否は Yahoo の利用規約をご確認ください。本プロジェクトは個人の情報可視化用途を想定しています。
- 取得対象: 資産クラス代理ETF（VT, SPY, EWJ, VGK, EEM, IEF, LQD, SHY, GLD, VNQ, USO, BTC-USD）、地域指数（^GSPC, ^N225, 000001.SS→失敗時FXI, ^STOXX50E, ^NSEI, ^KS11, ^TWII, ASEA→失敗時EWM, ILF, EEM）、通貨（EURUSD=X, GBPUSD=X, AUDUSD=X, CHF=X, JPY=X, CNY=X, DX-Y.NYB）、リスク指標（^VIX, ^TNX, HYG）。
- 東南アジアは ASEA（Global X FTSE Southeast Asia ETF）による近似です。
- 更新頻度: GitHub Actions で1日1回（JST朝）。手動更新は `python3 scripts/fetch_data.py`。
- 環境変数: 不要（APIキーなし）。

## 重要な方針：実測フローと価格の区別
- **実測ETF資金フローは未接続です。** 無料で信頼できる実測フローの安定した取得手段がないため、画面上でも「未表示」と明記しています。
- 表示しているのはすべて**価格パフォーマンス**です。価格上昇を「資金流入」と断定せず、総括文では「価格面で資金の向かう先として観測される（推定）」と表現します。
- マネーフロー・マップも実フローではなく、相対パフォーマンスから推測される方向性（推定）です。
- 欠損値はゼロで埋めず `null` とし、画面では「—」と表示します。生成日時 `generated_at`（JST）を保持し、3日以上古いデータには警告を表示します。

## 計算式
- 期間騰落率: 終値比較。1週間=5営業日前、1ヶ月=21営業日前、3ヶ月=63営業日前、6ヶ月=126営業日前、1年=取得期間の先頭。
- 相対強さ: 対象期間の全資産クラス騰落率の中央値との差（%pt）。
- 対円換算: 通貨Xの対円騰落率 = `(1 + Xの対ドル騰落率) / (1 + 円の対ドル騰落率) - 1`。円の対ドル騰落率は USDJPY 騰落率から逆算します。
- リスクオン/オフスコア（0–100、再現可能）: 加重平均 = VIX水準（反転: VIX10→100, 40→0）×30% + SPY1ヶ月騰落（−10%→0, +10%→100）×25% + (HYG−LQD)1ヶ月差（−5pt→0, +5pt→100）×20% + (SPY−ゴールド)1ヶ月差（−10pt→0, +10pt→100）×15% + ドル指数1ヶ月変化（反転: +5%→0, −5%→100）×10%。欠損成分は残りの重みで再正規化。内訳は data.json の `risk_score.components` と画面に表示。
- 異変検知: ①1週間騰落率が過去1年の日次リターン標準偏差×√5 の2倍超、②VIXの1週間上昇率+30%超、③ゴールドが米国株式を1ヶ月で5%pt超上回る（逃避示唆）。

## テスト
- `python3 scripts/fetch_data.py` を実行し data.json が生成されること
- JS構文: index.html の script を抽出して `node --check`
- `python3 -m http.server` で index.html / data.json が 200 を返すこと

## 未実装・制約
- 実測ETF資金流入出（データソース未接続）
- 世界地図上の資金動向表示（フェーズ3）
- メール/Slack通知、英語対応、利用者カスタマイズ
- 過去データの長期蓄積（data.json は最新スナップショットのみ）
- Yahoo Finance 非公式API依存のため、取得失敗ティッカーが出る場合があります（data.json の `errors` に記録）

## GitHub Actions ワークフローに関する注意
`.github/workflows/update-data.yml` はローカルに用意していますが、GitHub App 経由のプッシュでは workflows ファイルが 403 で拒否される場合があります。その場合は GitHub の Web UI からこのファイルを直接追加してください。

## 免責
本サイトは情報提供のみを目的とし、投資助言ではありません。
