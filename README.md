# eiyomi

英単語からカタカナの読みを返すライブラリです。

- 英単語を日本語の音の単位に直接変換します
- 変換は、graphone の 4-gram モデル（Bisani & Ney 2008 の論文から実装）、定着した表記に合わせる手書きの上書きのルール、例外辞書（`src/eiyomi/exceptions.tsv`）の組み合わせです
- モデルは英語の発音に基づく読みを学習していて、定着した外来語の表記（ラジオ・エネルギー など）は例外辞書で置き換えます
- モデルは kanalizer-dataset の語に、Claude が読みを書き直したデータから作りました（[data](data/README.md)・[NOTICE](NOTICE)）

## 使い方

```python
import eiyomi

eiyomi.to_katakana("station")        # 'ステーション'
eiyomi.read_word("OpenAI's")         # 'オープンエーアイズ'（キャメルケースを分け、略語は 1 文字ずつ読む）
eiyomi.read_word("the", "apple")     # 'ジ'（the は次の語で読み分ける）
eiyomi.read_ordinal("21st")          # 'トゥエンティーファースト'
eiyomi.split_words("HTMLParser")     # ['HTML', 'Parser']
eiyomi.is_acronym("HTML")            # True
eiyomi.spell_letters("HTML")         # 'エイチティーエムエル'
eiyomi.is_title("Mr.")               # True（read_word が敬称・略語として読む）
```

- `to_katakana` は 1 語（A〜Z と語の中の「'」）を読みます
- `read_word` は語を分ける・略語を判定する・敬称（Mr.・Dr.・vs. など）を読むところまでまとめて行います
- `read_word` の 2 番目の引数 `next_word` には、文の中で次に来る語を渡します。the（The）は、次の語の読みが母音（ア・イ・ウ・エ・オ）で始まるとジ（the apple・the hour・the FBI）、それ以外はザ（the one・the user）と読みます。w・y で始まる語（year イヤー・wool ウール）はザです。`next_word` を渡さないときと、次の語が読めない語（数字など）のときはザです。the 以外の語と、すべて大文字の THE（略語として 1 文字ずつ読みます）は、`next_word` を渡しても読みが変わりません
  - 英語の発音ではなく、次の語のカタカナの読みと綴りで判定するので、英語の the の読み分けと合わない語があります。uranium・ukulele・Uganda は英語では /j/ で始まりますが、読みがウで始まるのでジになります。Ypres・Yvonne は英語では母音で始まりますが、y で始まるのでザになります。数字で始まる語は、序数（the 8th はエイスなのでジ、the 1st はファーストなのでザ）のほかは読めない語なので、ザになります（the 8GB）

インストールせずに使うときは、`src` を `sys.path` に入れてください。pip では `pip install <このフォルダー>` でインストールできます。

## C# 版

`csharp/Eiyomi` は読みの部分（学習は含みません）を C# に移したライブラリ（.NET 11、依存ライブラリなし）で、Python 版と同じ読みを返します。モデル・例外辞書・手書きのルール・語の表（文字の読み・敬称・数の読みなど）は、Python 版と同じ `src/eiyomi` の `joint.tsv`・`exceptions.tsv`・`hand_rules.tsv`・`words.tsv` を DLL に埋め込みます。

```csharp
using Eiyomi;

EiyomiReader.ToKatakana("station");        // "ステーション"
EiyomiReader.ToKatakana("station", exceptions: false);  // 例外辞書を使わない
EiyomiReader.ReadWord("OpenAI's");         // "オープンエーアイズ"
EiyomiReader.ReadWord("the", "apple");     // "ジ"（nextWord: 次の語）
EiyomiReader.ReadOrdinal("21st");          // "トゥエンティーファースト"（序数でなければ null）
EiyomiReader.SplitWords("HTMLParser");     // ["HTML", "Parser"]
EiyomiReader.IsAcronym("HTML");            // true
EiyomiReader.SpellLetters("HTML");         // "エイチティーエムエル"
EiyomiReader.IsTitle("Mr.");               // true
```

- Python 版で `ValueError` になる入力は `ArgumentException`、null は `ArgumentNullException` になります
- モデルは最初に読むときに読み込みます（約 0.3 秒）。`EiyomiReader.Preload()` で先に読み込めます
- どのメソッドも複数のスレッドから呼べます
- ビルドすると、出力フォルダーの `licenses/eiyomi` に `LICENSE` と `NOTICE` が入ります（DLL に埋め込んだモデルは kanalizer-dataset から作ったもので、MIT License の表示が要るためです）

テストは、Python 版（`csharp/Eiyomi.Tests/golden.py`）が出した読みと、データセットの全語・評価用の一覧・その大文字やキャメルケースやアポストロフィの付いた形・ランダムな語などの約 22 万語で突き合わせます。Python を起動するので、`python` で Python 3.10 以降が動く必要があります（別の Python は環境変数 `EIYOMI_PYTHON` で指定します）。全件で 6 分ほどかかります。`EIYOMI_GOLDEN_QUICK=1` で一部の語だけにできます。

```
dotnet test csharp/Eiyomi.slnx
```

ルールや語の表を変えるときは、`src/eiyomi` の TSV（`hand_rules.tsv`・`words.tsv`・`exceptions.tsv`）を直します。Python 版・C# 版・JavaScript 版は同じファイルを読むので、C# 側・JavaScript 側で作り直すものはありません（C# 版はビルドし直すと新しいファイルを埋め込みます）。それぞれのファイルの形式は、ファイルの先頭のコメントに書いてあります。

## JavaScript 版

`js` は読みの部分（学習は含みません）を JavaScript に移したライブラリ（ES Module、依存ライブラリなし）で、Python 版と同じ読みを返します。Node.js（18 以降を想定。確かめたのは 22）とブラウザーで動きます。モデル・例外辞書・手書きのルール・語の表は、Python 版と同じ `src/eiyomi` の `joint.tsv`・`exceptions.tsv`・`hand_rules.tsv`・`words.tsv` を読み込みます。

```js
import { loadEiyomi } from "./js/src/eiyomi.js";

const eiyomi = await loadEiyomi();       // モデル・例外辞書・ルール・語の表を読み込む
eiyomi.toKatakana("station");            // "ステーション"
eiyomi.toKatakana("station", { exceptions: false });  // 例外辞書を使わない
eiyomi.readWord("OpenAI's");             // "オープンエーアイズ"
eiyomi.readWord("the", { nextWord: "apple" });  // "ジ"（nextWord: 次の語）
eiyomi.readOrdinal("21st");              // "トゥエンティーファースト"（序数でなければ null）
eiyomi.splitWords("HTMLParser");         // ["HTML", "Parser"]
eiyomi.isAcronym("HTML");                // true
eiyomi.spellLetters("HTML");             // "エイチティーエムエル"
eiyomi.isTitle("Mr.");                   // true
eiyomi.titles.mr;                        // "ミスター"（敬称・略語の表）
```

- `loadEiyomi()` は、モジュールの場所から見た `../../src/eiyomi/` のファイルを、Node.js ではファイルから、ブラウザーでは `fetch` で読み込みます（1 秒弱。ブラウザーではダウンロードの時間が加わります）。別の場所に置くときは `loadEiyomi({ jointUrl, exceptionsUrl, handRulesUrl, wordsUrl })` で場所を指定するか（URL。Node.js ではファイルのパスも指定でき、相対パスはカレントディレクトリから見たものになります）、ファイルの中身を `createEiyomi({ joint, exceptions, handRules, words })` に渡します
- Python 版で `ValueError` になる入力は `RangeError`、文字列でない値は `TypeError` になります

テストは C# 版と同じく、Python 版（`csharp/Eiyomi.Tests/golden.py`）が出した約 22 万語の読みと突き合わせます。デモページ（`js/demo`）の表示も、Python 版の試用ページ（`src/eiyomi/ui.py`）の結果と突き合わせます。環境変数（`EIYOMI_PYTHON`・`EIYOMI_GOLDEN_QUICK`・`EIYOMI_GOLDEN_FILE`）は C# 版と同じです。全件で 11 分ほどかかります（Python 版の読みの書き出しを含みます）。

```
cd js
npm test
```

### デモページ

`js/demo` は、試用ページ（次の節）と同じ画面で、変換をすべてブラウザーの中で行うページです（変換は Web Worker で行うので、長い文を変換している間も入力できます）。サーバーは静的なファイルを配信するだけでよく、モデルなどを `../../src/eiyomi/` から読み込むので、リポジトリのフォルダーをルートにして配信します（ファイルを直接開くと、ES Module とモデルを読み込めないので動きません）。

```
python -m http.server 8000
```

として、ブラウザーで `http://localhost:8000/js/demo/` を開きます。GitHub Pages でリポジトリのルートを公開しても同じ配置になるので動くはずです（確かめてはいません）。

## 試用ページ

```
cd src
python -m eiyomi.ui [--port N] [--no-browser]
```

ブラウザーで、語ごとに辞書あり・辞書なしの読みを比べられます。行をクリックすると、モデルが grapheme ごとにどう読んだかを見られます。「変換後のテキスト」の欄には、入力した文の語を既定の読みに置き換えたもの（this is a pen → ディス イズ ア ペン）が出ます（標準ライブラリだけで動き、127.0.0.1 で待ち受けます）。the は、空白・引用符・括弧（全角の（）「」『』【】［］も含む）だけを挟んで続く語を次の語として読み分けます（文末のピリオドの後の語や、日本語などを挟んだ語は次の語にしません）。

## テスト

リポジトリのフォルダーで実行します（数分かかります）。

```
python -m unittest tests.test_eiyomi
```

## モデルの作り直し

`tools/eiyomi` のスクリプトの使い方は、それぞれの先頭の docstring に書いてあります（`align.py` は `train_joint.py` が import するモジュールで、単体では実行しません）。

| スクリプト | 内容 |
|---|---|
| `train_joint.py` | graphone の n-gram モデル（`src/eiyomi/joint.tsv`）の学習 |
| `align.py` | grapheme と読みの音の対応付け（`train_joint.py` が使う） |
| `split.py` | データセットを train / dev / held-out に分ける |
| `evaluate.py` | データセットの分割と外来語の一覧（`tools/eiyomi/loanwords.tsv`）での一致率の測定 |
| `benchmark.py` | Python 版の速さの測定（C# 版は `csharp/Eiyomi.Benchmarks`） |

学習データ（読みを書き直した kanalizer-dataset）と、読みを測るのに使った語の一覧は `data` にあります（[data/README.md](data/README.md)）。

```
python tools/eiyomi/train_joint.py data/dataset_relabeled.jsonl --readings "readings rewritten by Claude"
```

## ライセンス

Apache License 2.0（[LICENSE](LICENSE)）です。モデルの元にした kanalizer-dataset は MIT License（[NOTICE](NOTICE)）、`data` のデータは MIT License（[data/LICENSE](data/LICENSE)）です。
