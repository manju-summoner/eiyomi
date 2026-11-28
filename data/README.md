# eiyomi のデータ

eiyomi のモデルと表を作ったデータと、読みを測るのに使った語の一覧。ライセンスは MIT License（[LICENSE](LICENSE)）。

読みはどれも Claude（Anthropic の LLM）が書いた。人が全部の読みを確かめたわけではないので、正解のデータではなく、方針に沿った読みの一例として使うこと。

## dataset_relabeled.jsonl

[kanalizer-dataset](https://huggingface.co/datasets/VOICEVOX/kanalizer-dataset)（MIT License）の語のすべて（117,659 語）に、カタカナの読みを付け直したもの。kanalizer-dataset のリポジトリは README で「license: mit」と宣言しているだけなので、著作権の表示（Copyright (c) 2025 VOICEVOX）は、データセットを作った [kanalizer](https://github.com/VOICEVOX/kanalizer) の MIT License のものを使った。

- 1 行に 1 語で、`{"word": "orchid", "kata": ["オーキッド"]}` の形。`word` は小文字で、`kata` の読みはいつも 1 つ（カタカナと長音符「ー」だけ）
- 読みは、Claude が [guide.md](guide.md) の方針で付けた（大半は Claude Sonnet。先に試した 5,190 語（試行の 3,190 語と、UniDic に載っている外来語から選んだ 2,000 語。UniDic の読みはモデルに渡していない）は Claude Opus）。kanalizer-dataset の元の読みは、比べるときにだけ使った
- 同梱のモデル（`src/eiyomi/joint.tsv`）と表（`src/eiyomi/table.tsv`）は、このファイルの全体から作った

  ```
  python tools/eiyomi/train_joint.py data/dataset_relabeled.jsonl --readings "readings rewritten by Claude"
  python tools/eiyomi/extract.py data/dataset_relabeled.jsonl --readings "readings rewritten by Claude"
  ```

- SHA-256: `4a3db0c75ec8743961ade1e0087a2ef4612d092714a2f274aec23c612b41abe8`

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
