# eiyomi

英単語の綴りからカタカナの読みを返すライブラリ（Python 3.10 以降、依存ライブラリなし）。

- 綴りを日本語の音の単位に直接変換する。英語の音素は経由しない
- 変換は、graphone の 4-gram モデル（Bisani & Ney 2008 の論文から実装）、定着した表記に合わせる手書きの上書きのルール、例外辞書（`src/eiyomi/exceptions.tsv`）の組み合わせ
- モデルと表は kanalizer-dataset の語に、Claude（Anthropic の LLM）が読みを書き直したデータから作った（[data](data/README.md)・[NOTICE](NOTICE)）。人が全部の読みを確かめたわけではない
- tiny-voca-ja（日本語の TTS）で、Open JTalk の辞書に無い英単語を読むのに使っている

## 使い方

```python
import eiyomi

eiyomi.to_katakana("station")        # 'ステーション'
eiyomi.read_word("OpenAI's")         # 'オープンエーアイズ'（キャメルケースを分け、略語は 1 文字ずつ読む）
eiyomi.read_ordinal("21st")          # 'トゥエンティーファースト'
eiyomi.split_words("HTMLParser")     # ['HTML', 'Parser']
eiyomi.is_acronym("HTML")            # True
eiyomi.spell_letters("HTML")         # 'エイチティーエムエル'
eiyomi.is_title("Mr.")               # True（read_word が敬称・略語として読む）
```

- `to_katakana` は 1 語（A〜Z と語の中の「'」）を読む。`mode` は `hand`・`table`・`hybrid`・`joint`（既定）
- `read_word` は語を分ける・略語を判定する・敬称（Mr.・Dr.・vs. など）を読むところまでまとめて行う
- モデルは最初に読むときに読み込む（約 0.5 秒・約 60 MB）

インストールせずに使うときは、`src` を `sys.path` に入れる。pip では `pip install <このフォルダー>` で入る。

## 試用ページ

```
cd src
python -m eiyomi.ui [--port N] [--no-browser]
```

ブラウザーで、語ごとにモードごとの読みを比べ、行をクリックすると joint のモードの単位ごとの内訳を見られる（標準ライブラリだけで動き、127.0.0.1 で待ち受ける）。

## テスト

リポジトリのフォルダーで実行する（数分かかる）。

```
python -m unittest tests.test_eiyomi
```

## モデルと表の作り直し

`tools/eiyomi` のスクリプトの使い方は、それぞれの先頭の docstring に書いてある。

| スクリプト | 内容 |
|---|---|
| `train_joint.py` | graphone の n-gram モデル（`src/eiyomi/joint.tsv`）の学習 |
| `extract.py` | 綴りの単位から音への表（`src/eiyomi/table.tsv`）の抽出 |
| `split.py` | データセットを train / dev / held-out に分ける |
| `evaluate.py` | データセットの分割と外来語の一覧（`tools/eiyomi/loanwords.tsv`）での一致率の測定 |

学習データ（読みを書き直した kanalizer-dataset）と、読みを測るのに使った語の一覧は `data` にある（[data/README.md](data/README.md)）。

```
python tools/eiyomi/train_joint.py data/dataset_relabeled.jsonl --readings "readings rewritten by Claude"
python tools/eiyomi/extract.py data/dataset_relabeled.jsonl --readings "readings rewritten by Claude"
```

## ライセンス

Apache License 2.0（[LICENSE](LICENSE)）。モデルと表の元にした kanalizer-dataset は MIT License（[NOTICE](NOTICE)）。`data` のデータは MIT License（[data/LICENSE](data/LICENSE)）。
