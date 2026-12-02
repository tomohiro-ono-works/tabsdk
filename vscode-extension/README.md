# tabsdk for VS Code

Tableauの設定画面をVS Code標準のWebviewに表示します。
既存の画面・Python APIを使い、設定画面表示、YAML反映、ダッシュボードTWB作成、Excel定義書出力を行います。

## 導入（利用者にNode.jsは不要）

1. Python **3.14.10以上**とVS Codeを用意します。
2. [GitHub Releasesの配布ページ](https://github.com/tomohiro-ono-works/tabsdk/releases/tag/v0.1.8)から、次の2ファイルをダウンロードし、同じ任意のフォルダーへ保存します。

   - [フロント：tabsdk-0.1.4.vsix](https://github.com/tomohiro-ono-works/tabsdk/releases/download/v0.1.8/tabsdk-0.1.4.vsix)
   - [Pythonバックエンド：twbpatch-0.1.8-py3-none-any.whl](https://github.com/tomohiro-ono-works/tabsdk/releases/download/v0.1.8/twbpatch-0.1.8-py3-none-any.whl)

3. 保存先フォルダーでPowerShellを開き、次のコマンドを1行ずつ実行します。

   ```powershell
   python -m venv .venv
   ./.venv/Scripts/python.exe -m pip install --upgrade "pip==26.3"
   ./.venv/Scripts/python.exe -m pip install --only-binary=lxml ".\twbpatch-0.1.8-py3-none-any.whl"
   ```

4. VS Codeの拡張機能メニューから **VSIXからのインストール** を選び、ダウンロードした `tabsdk-0.1.4.vsix` を指定します。
5. コマンドパレットの **tabsdk: Python実行ファイルを選択** で、手順3で作成した `.venv/Scripts/python.exe` を指定します。更新時は編集中のYAMLを保存してVS Codeの **Developer: Reload Window** を実行します。

この導入手順でNode.jsやnpmを利用する必要はありません。Node.jsは拡張を開発・ビルドする場合だけ使用します。

VSIXにはPythonコード、Python本体、依存パッケージを含めません。
拡張とPythonパッケージは別々に更新してください。
画面用テンプレートやAI用ルールもPython側で管理します。
追加のダッシュボードテンプレートは、設定 `tabsdk.templateRoot` に外部の
`template/dashboard_template` フォルダーを絶対パスで指定します。
初版はWindowsのデスクトップ版VS Code用です。

## 使い方

コマンドパレットから以下を実行できます。

| コマンド | 操作 |
|---|---|
| tabsdk: Workbookの設定画面を開く | 元の `.twb` / `.twbx` を選択して表示 |
| tabsdk: YAMLを反映して設定画面を開く | 元のWorkbookと保存済みYAMLを選択して再表示 |
| tabsdk: YAMLからダッシュボードTWBを作成 | 元のWorkbook、YAML、出力先を選択 |
| tabsdk: Excel定義書を作成 | 元のWorkbookと出力先を選択 |

エクスプローラーのWorkbookの右クリックからも設定画面を開けます。
ヘッダー右側の「インポート」から、元のTWB/TWBXまたはYAML定義ファイルを読み込みます。
「ダウンロード」から、定義YAML・TWB・Excel定義書を保存できます。
TWBは画面で編集中の全定義から直接作成するため、保存済みYAMLを選び直す必要はありません。
Excel定義書も画面の編集内容を反映します。内部で一時TWBを生成してからExcel化するため、
TWBを別途ダウンロードする必要はありません。一時ファイルは処理後に削除します。
TWBダウンロードは先に保存先を選び、未設定・重複などの入力エラーがあれば保存前に通知します。
元TWBの相対パスで参照している既存のExcel・CSV・Hyperなどは、出力TWBでは元ファイルへの絶対パスにします。
保存先を変更しても同じPCでデータを参照できます。ライブ接続／抽出の方式は変更しません。
元がTWBXの場合は、参照する同梱データも出力TWBの隣にコピーします。
新規の定義がない場合は、読み込んだWorkbookにデータソース設定を反映して出力します。
ダッシュボードタブでは、種類（ダッシュボード／KPIツリー）を選んで「新規作成」し、
プルダウンで複数の定義を切り替えます。編集内容は切り替えても保持されます。
YAML保存では全定義をまとめて保存し、TWB作成では1つのWorkbookにまとめて生成します。
通常ダッシュボードの「段を追加」の隣には、KPI・グラフ・帳票エリアの作成ボタンがあります。
選択中のデータソースから、KPIカード4枚、棒グラフ2枚、カテゴリ5項目＋指標1項目の帳票を
それぞれ新しい段に仮配置します。棒グラフの区分は日付型を優先し、なければカテゴリを使います。
初期高さは、フィルター60・KPI120・グラフ300・帳票420pxです。作成後に変更できます。
生成するダッシュボード本体コンテナの外部・内部パディングはともに0です。
必要なフィールド数が足りない場合は追加せず、不足内容を表示します。
「④フィルターエリアを作る」は、選択中のデータソースから非表示でない文字列フィールドを4つ選び、新しい段にフィルターを配置します。
計算フィールドを作った場合はYAML保存後に「インポート → YAML定義ファイルをインポート」を使います。
元Workbookを入力に使い、生成したWorkbookへの同じ設定の再適用は避けてください。
出力先に既存ファイルがある場合は停止します。YAMLの更新時も新しい名前で保存してください。

信頼済みのワークスペースで実行します。処理はローカルのPython子プロセスで行い、
HTTPサーバーや外部への送信は行いません。処理通知からキャンセルできます。
120秒を超える処理や32 MiBを超える画面はエラーで停止します。

## ビルド

Node.js 22以上を用意し、このフォルダーで実行します。

```powershell
npm ci
npm test
npm run package
```

`dist/tabsdk-0.1.4.vsix` が生成されます。Marketplaceへの公開は行いません。
Python連携テストも実行する場合は `TABSDK_TEST_PYTHON` に、
最新版のPython側をpip導入した実行ファイルの絶対パスを指定してから `npm test` を実行します。

## 入力容量の設定

暫定の警告値と停止値を、VS Codeのユーザー設定 `tabsdk.inputLimits` で変更できます。単位はMiB／GiBです。

```json
"tabsdk.inputLimits": {
  "xmlWarningMiB": 50,
  "xmlLimitMiB": 100,
  "expandedWarningGiB": 10,
  "expandedLimitGiB": 20
}
```

警告値を超えるとネイティブの続行確認を表示します。停止値を超える入力は続行ボタンでは許可せず、設定変更が必要です。値は正の整数で、警告値は停止値以下にします。
画面表示・Excel定義書ではTWBXのXMLだけを読み、データは展開しません。展開データの制限はTWB出力時に適用します。出力時のデータは分割コピーし、一時領域・出力先の空き容量も確認します。
テンプレートXMLにも同じXML上限を適用します。YAMLファイルは4MiBまで、ZIPの項目数は補助上限10,000件です。不正なパス・予約デバイス名・重複するメンバー・複数TWB・DTDを含むXMLは拒否します。
これらはTableauの公表値ではありません。画面応答32MiBと処理120秒の既存制限は別に残るため、上限変更だけで大容量対応を保証するものではありません。
