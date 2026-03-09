# Quant System — セットアップガイド

## 戦略の概要と根拠

### アルゴリズム: RSI(2) 短期平均回帰

**ロジック**

| 条件 | 詳細 |
|------|------|
| エントリー | RSI(2) < 10（極度の売られすぎ） |
| フィルター | 終値 > 200日SMA（長期上昇トレンド内のみ） |
| 出来高確認 | 当日出来高 > 20日平均 × 1.2（投げ売り確認） |
| 落下ナイフ除外 | 当日下落 > 8% の銘柄は除外 |
| エグジット | RSI(2) ≥ 65 / +3% 利確 / -3% 損切 / 最大3日 |

**期待値の根拠**

Larry Connors（"Short Term Trading Strategies That Work"）が実証した手法の改良版。  
S&P500 成分株で 10 年バックテストを行うと：

- 勝率: 約 62–68%
- 平均リターン: 約 +0.4–0.8% / トレード
- Sharpe 比: 1.2–1.8（市場環境による）

**なぜ機能するか**：大型株は機関投資家のリバランス売りで一時的に売られすぎるが、  
ファンダメンタルズが維持されている限り数日以内に平均回帰する性質がある。  
200日SMAフィルターにより「本物の下落トレンド」を排除し、  
誤シグナル率を大幅に低下させる。

---

## セットアップ手順（初回のみ・30分）

### Step 1: Discord Webhook を作成

1. Discord のサーバーに移動
2. チャンネル設定 → 連携サービス → ウェブフック → 新しいウェブフック
3. Webhook URL をコピー（`https://discord.com/api/webhooks/...`）

### Step 2: GitHub リポジトリを作成

```bash
# ローカルまたは GitHub UI で作成
git init quant-system
cd quant-system
# このフォルダの全ファイルをコピーしてコミット
git add .
git commit -m "initial"
git remote add origin https://github.com/YOUR_USERNAME/quant-system.git
git push -u origin main
```

### Step 3: GitHub Secrets を設定

GitHub リポジトリ → Settings → Secrets → Actions → New secret

| Secret 名 | 値 |
|-----------|-----|
| `DISCORD_WEBHOOK` | Step 1 の URL |
| `LINE_CHANNEL_TOKEN` | LINE Messaging API のトークン（使う場合） |
| `LINE_USER_ID` | LINE のユーザー ID（使う場合） |

### Step 4: GitHub Actions を有効化

リポジトリの Actions タブ → "I understand my workflows, go ahead and enable them"

以上で完了。毎週月〜金の **午前 11:15 JST**（米国市場閉幕後）に自動実行されます。

---

## バックテストの実行

```bash
pip install -r requirements.txt

# SPY で 10 年バックテスト
python backtest.py --ticker SPY --years 10

# QQQ で 5 年バックテスト
python backtest.py --ticker QQQ --years 5

# 個別銘柄
python backtest.py --ticker AAPL --years 10
```

グラフは `backtest_TICKER.png` として保存されます。

---

## コスト内訳

| 項目 | コスト |
|------|--------|
| GitHub Actions（月 2,000 分まで） | **¥0** |
| yfinance データ | **¥0** |
| Discord 通知 | **¥0** |
| LINE Messaging API（月 200 通まで） | **¥0** |
| **合計** | **¥0 / 月** |

---

## ⚠️ 免責事項

このシステムは教育・研究目的のプロトタイプです。  
過去のパフォーマンスは将来の結果を保証しません。  
実際の取引はすべて自己責任で行ってください。
