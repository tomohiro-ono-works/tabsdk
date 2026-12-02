# Windowsでの初期設定

Python 3.14.10 以上と pip を使い、GitHub から tabsdk をダウンロードして
`scripts/tabsdk.bat` を起動するまでの手順です。
コマンドは PowerShell に **1行ずつ入力して Enter キーを押し、処理が終わってから次へ進んでください**。

VS Codeで利用する場合は、[VSIXとPython wheelの導入手順](../../vscode-extension/README.md)に進んでください。配布ページからフロントとバックエンドを別々に取得できます。利用者にNode.jsは不要です。
以下は、ソースから導入してbatランチャーを使う場合の手順です。

## 1. Pythonを用意する

[Python公式サイト](https://www.python.org/downloads/windows/)から Python 3.14.10 以上をインストールします。
pip と venv を利用できる構成にしてください。すでに導入済みなら再インストールは不要です。
PowerShell を開き直し、次のコマンドで `Python 3.14.10` 以上と表示されることを確認します。

```powershell
python --version
```

## 2. tabsdkをダウンロードする

[tabsdkのGitHubページ](https://github.com/tomohiro-ono-works/tabsdk)を開き、**Code → Download ZIP** を選びます。

## 3. ZIPを展開する

ダウンロードした ZIP を右クリックして **すべて展開** を選びます。
展開後、`pyproject.toml` と `scripts` フォルダーが入っている `tabsdk-main` フォルダーを開きます。

## 4. PowerShellでtabsdkフォルダーへ移動する

エクスプローラーで手順3のフォルダーを開き、上部のアドレスバーに `powershell` と入力して Enter キーを押します。
そのフォルダーを作業場所とする PowerShell が開きます。
すでに PowerShell を開いている場合は、実際の展開先に合わせて移動します。

```powershell
cd "C:/展開した場所/tabsdk-main"
```

## 5. 仮想環境を作成してインストールする

`pyproject.toml` があるフォルダーで、次のコマンドを順に実行します。

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install --upgrade "pip==26.3"
./.venv/Scripts/python.exe -m pip install --only-binary=lxml .
```

本体と必要な依存パッケージを `.venv` に導入します。
インストール用のpipは、既知脆弱性の修正を含む検証対象版 **26.3** に固定します。
pipは本体の実行時依存ではないため、`pyproject.toml` の `dependencies` には追加しません。
XML処理のlxmlは **6.2.1** に固定し、Windows用wheelを使います。
Windowsのlibxml2は修正をバックポートするため、表示版の2.11.9だけでは修正の有無を判断できません。
仮想環境の有効化や PowerShell の実行ポリシー変更は不要です。
インストール後、次のコマンドで依存関係と読み込みを確認します。

```powershell
./.venv/Scripts/python.exe -m pip check
./.venv/Scripts/python.exe -c "import twbpatch; print('tabsdk ready')"
```

## 6. 利用方法に合わせて進む

GUI で使う場合は、次のコマンドでランチャーを起動します。
`1`、`2`、`3`、`4`、`9` のメニューが表示されたら、使いたい番号を入力して Enter キーを押します。`9` は終了です。
エクスプローラーから `scripts/tabsdk.bat` をダブルクリックしても起動できます。

```powershell
./scripts/tabsdk.bat
```

続きは [GUI 利用ガイド](../user/gui/usage.md)を参照してください。
Python のコードから使う場合は `.venv/Scripts/python.exe` を使って実行します。
[ライブラリ利用ガイド](../user/library/usage.md)と[公開 API リファレンス](../user/library/api_reference.md)を参照してください。

## 更新するとき

プロジェクトのファイルを更新した後、同じフォルダーで次のコマンドを実行します。
`template/` や `scripts/` も使うため、展開したプロジェクトフォルダーは保持してください。

```powershell
./.venv/Scripts/python.exe -m pip install --upgrade "pip==26.3"
./.venv/Scripts/python.exe -m pip install --upgrade --only-binary=lxml .
```

## うまくいかないとき

- **`python` が見つからない、またはバージョンが古い:** Python 3.14.10 以上の実行ファイルを指定して仮想環境を作成します。Python を導入した直後なら PowerShell や VS Code を開き直します。
- **`pyproject.toml` が見つからない:** `scripts` 内ではなく、`pyproject.toml` があるフォルダーへ移動します。
- **`Python environment not found` が出る:** 手順5で `.venv` を作成してください。
- **`No module named pip` が出る:** `./.venv/Scripts/python.exe -m ensurepip --upgrade` を実行してから、手順5のインストールをやり直します。
- **証明書エラーが出る:** 組織のネットワーク管理者に PyPI への接続と証明書設定を確認してください。組織指定の証明書やパッケージ配布先がある場合は、その pip 設定を使います。
