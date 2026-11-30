# eiyomi のデータ

eiyomi のモデルを作ったデータと、読みを測るのに使った語の一覧。ライセンスは MIT License（[LICENSE](LICENSE)）。

読みはどれも Claude（Anthropic の LLM）が書いた。人が全部の読みを確かめたわけではないので、正解のデータではなく、方針に沿った読みの一例として使うこと。

## dataset_relabeled.jsonl

[kanalizer-dataset](https://huggingface.co/datasets/VOICEVOX/kanalizer-dataset)（MIT License）の語のすべて（117,659 語）に、カタカナの読みを付け直したもの。kanalizer-dataset のリポジトリは README で「license: mit」と宣言しているだけなので、著作権の表示（Copyright (c) 2025 VOICEVOX）は、データセットを作った [kanalizer](https://github.com/VOICEVOX/kanalizer) の MIT License のものを使った。

- 1 行に 1 語で、`{"word": "orchid", "kata": ["オーキッド"]}` の形。`word` は小文字で、`kata` の読みはいつも 1 つ（カタカナと長音符「ー」だけ）
- 読みは、Claude が [guide.md](guide.md) の方針で付けた（大半は Claude Sonnet。先に試した 5,190 語（試行の 3,190 語と、UniDic に載っている外来語から選んだ 2,000 語。UniDic の読みはモデルに渡していない）は Claude Opus）。kanalizer-dataset の元の読みは、比べるときにだけ使った
- その後、方針を英語の発音に基づく読みに改め（定着した外来語の表記・日本語での地名や人名の呼び名・原語での人名の読みを使わない）、読みを次のように直した
  - CMU 発音辞書（NLTK の cmudict）の発音と読みが大きく離れている語・CMU 発音辞書に無い語・UniDic に載っている外来語など 33,547 語を、Claude Opus が新しい guide.md と CMU 発音辞書の発音を見て読み直した（18,100 語の読みが変わった）。UniDic は語を選ぶのにだけ使い、その読みはモデルに渡していない
  - 7 文字以上で -ate・-ates・-ated・-ating で終わる語の、語尾の エイ を エー にそろえた（hate ヘイト のような短い語は対象外）
  - CMU 発音辞書で原形に -s・-ed・-ing の音を足した発音になる活用形（21,768 語）は、原形の読みに `src/eiyomi/suffixes.py` の `attach` で語尾を付けた読みにした
  - 仮名が崩れていた語・原形と読みが揃っていなかった語・直した後に抜き出して判定した語や検査で見つかった誤りの 39 語は、手で直した
  - 全体で 23,202 語の読みが変わった
  - その後、CMU 発音辞書で語末が IY の音なのに読みの語末に ー が無かった語のうち 1,575 語に、guide.md の「語末の長音は付ける」に合わせて ー を付けた（キャシディ → キャシディー、モランディ → モランディー）。語を選ぶのは機械的に行い、日本語の名前・地名・語（suzuki・hitachi・sushi など 192 語）と、読みが ー を付けるだけで済まない語（henri ヘンリー・peay ピー など 20 語。直した読みを Claude Opus が書いた）は Claude Opus が判定した。読みの語末が ー 以外の仮名 + イ の語（hawaii ハワイ・bowie ボウイ など）は対象にしていない（joey ジョーイ のような ーイ には ー を付けた）。ー を付けた語の活用形で、読みが元の読みに語尾を付けたものだった 26 語（pakistanis など）は、新しい読みに語尾を付けた読みにした（姓の zemeckis・haris は原形 + 語尾ではないので、ゼメキス・ハリス に直した）。ー を付けた語のうち、定着した外来語の表記がある 13 語（martini マティーニ・pastrami パストラミ など）は、`src/eiyomi/exceptions.tsv` に足した（学習し直しでモデルの読みがスパゲッティーになった spaghetti スパゲッティ も足した）
  - guide.md は、読み直した後に、読み直しの指示に足した決まり（o の綴りの AA の音はオ段）と、データに合わせた例・決まりの書き方（-ate）を書き足した
  - 直す前の読みのうち、定着した外来語の表記と Claude が判断したもの（1,232 語）は、`src/eiyomi/exceptions.tsv` に移した。すでにあった語・ほかの行に語尾を付けると同じ読みになる語・新しい読みと同じ語・外来語の表記でない語（cm・v など）・固有名詞や地名（orion・cologne）・別の意味の語の読みまで変わる語（動詞の tire、形容詞の agape）を除いた 1,141 語で、表記は大半が直す前の読みのまま、一部は一般的な表記に直した（weight ウェイト など）。後で、同じ綴りの別の意味・人名・地名・ブランド名のほうが同じくらい多く出る語（curry・puma・organ・musk など 14 語）の行を除き、語尾を付けた形が別の語になる語（boy・cairn・morale）を語尾なし（no endings）にして、nazis ナチス を足した
- 同梱のモデル（`src/eiyomi/joint.tsv`）は、このファイルの全体から作った

  ```
  python tools/eiyomi/train_joint.py data/dataset_relabeled.jsonl --readings "readings rewritten by Claude"
  ```

- SHA-256: `5d2b5bc0445ce7f31104299bcd33b79cdd361848a87b6386aeb8b12e9670a149`

## eval

読みを測るのに使った語の一覧。どれもタブ区切りで、1 行目は列名。読みは Claude が書いた。

| ファイル | 語数 | 内容 |
|---|---|---|
| `unseen.tsv` | 346 | 作った時点で kanalizer-dataset にも例外辞書にも無かった語（blockchain・emoji など） |
| `tech.tsv` | 468 | IT 用語（access・account など、小文字） |
| `it.tsv` | 281 | IT の固有名詞と略語（Python・JavaScript・GPUs など、書かれるとおりの大文字小文字）。`kind` 列は分類 |

- `unseen.tsv` と `tech.tsv` の `kana` には、「/」で区切って複数の読みを書いた語がある（adapter の アダプター/アダプタ）。どれかに一致すれば正しいとみなす
- 一覧の読みには ヴ を使った語がある（vlog・Vim）。guide.md と dataset_relabeled.jsonl は ヴ を使わないので、比べるときは ヴ とバ行を同じとみなす
- `unseen.tsv` は一致率を測るだけに使い、誤った語の中身は見ていない（例外辞書の調整に使っていない）。ただし、後でほかの一覧から例外辞書に足した語（refactor・kubernetes・decryption）が入っているので、今の eiyomi にとって全部が未見の語ではない
- `tech.tsv` と `it.tsv` は、誤って読んだ語を例外辞書（`src/eiyomi/exceptions.tsv`）に足すのに使った。今の eiyomi にとっては未見の語ではない
