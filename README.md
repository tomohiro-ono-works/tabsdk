# twbpatch

Tableau の `.twb` / `.twbx` を読み込み、データソース・フィールド・計算式・
ワークシート・ダッシュボードを参照、編集、保存する Python ライブラリです。
設定画面の HTML 出力、定義書の Excel 出力、ダッシュボードの生成にも対応します。

## 配布ファイル（VS Code利用者向け）

[GitHub Releases](https://github.com/tomohiro-ono-works/tabsdk/releases/tag/v0.1.8)で、フロントの[VSIX](https://github.com/tomohiro-ono-works/tabsdk/releases/download/v0.1.8/tabsdk-0.1.4.vsix)と、別導入する[Pythonバックエンドのwheel](https://github.com/tomohiro-ono-works/tabsdk/releases/download/v0.1.8/twbpatch-0.1.8-py3-none-any.whl)を配布します。
利用者にNode.jsは不要です。[導入手順](vscode-extension/README.md)に沿って、それぞれインストールしてください。

## はじめに

1. Windows で使い始める場合は、[初期セットアップ](docs/setup/windows_setup.md)に沿って環境を用意します。
2. ランチャーと設定画面を使う場合は、[GUI 利用ガイド](docs/user/gui/usage.md)を参照してください。
3. Python のコードから使う場合は、[ライブラリ利用ガイド](docs/user/library/usage.md)と[公開 API](docs/user/library/api_reference.md)を参照してください。

Python 3.14.10 以上が必要です。依存関係とインストール方法は
[利用ガイドの動作要件](docs/user/library/usage.md#動作要件)に記載しています。
セットアップ・更新時は、インストール用のpipを `26.3` に指定します。
XML処理には検証済みの `lxml==6.2.1` を指定し、Windowsでは公式wheelを使用します。
入力の暫定上限は定義XML 100MiB・展開データ合計20GiBです。VS Codeでは50MiB・10GiB超で続行確認を出し、設定 `tabsdk.inputLimits` で変更できます。

VS Code内で操作する場合は、[VSIX拡張の導入手順](vscode-extension/README.md)を参照してください。
PythonパッケージはVSIXとは別にインストールします。
ダッシュボードのエリア作成時の初期高さは、フィルタ60・KPI120・グラフ300・帳票420pxです。
設定から生成するダッシュボード本体コンテナの外部・内部パディングはともに0です。

## 最小の利用例

```python
from twbpatch import TwbWorkbook

workbook = TwbWorkbook.open("examples/sample_ec.twb")
for datasource in workbook.get_datasources():
    print(datasource.name, datasource.source_type)
```

## 資料

| 読者・目的 | 資料 |
|---|---|
| 初めて使う | [Windows 初期セットアップ](docs/setup/windows_setup.md) |
| GUI で操作する | [GUI 利用ガイド](docs/user/gui/usage.md) |
| Python のコードで利用する | [ライブラリ利用ガイド](docs/user/library/usage.md)、[計算フィールドと設定画面の往復](docs/user/library/roundtrip.md) |
| Python のクラス・メソッド・引数を調べる | [公開 API リファレンス](docs/user/library/api_reference.md) |
| 本体の開発者が仕様を確認する | [API 設計仕様](docs/developer/model_api_spec.md)、[設定画面の仕様](docs/developer/html_screen_spec.md) |
| 資料の種類と開発記録を探す | [ドキュメント一覧](docs/README.md) |

## テンプレート

編集するテンプレートと AI 用ルールは、ルートの `template/` にまとめています。

| フォルダ | 用途 |
|---|---|
| `template/dashboard_template/` | ダッシュボードの見た目・配置 |
| `template/prompt_rules/` | フィールドの命名・フォルダ・階層の AI 用ルール |
| `template/calc_prompt_rules/` | 計算フィールドの AI 用ルール |

[テンプレートの種類](template/README.md)と
[ダッシュボードテンプレートの配置手順](template/dashboard_template/README.md)を参照してください。
テンプレートやルールを変更したら、設定 HTML を再出力します。
