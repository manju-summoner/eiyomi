# eiyomi のデータ

eiyomi のモデルと表を作ったデータと、読みを測るのに使った語の一覧。ライセンスは MIT License（[LICENSE](LICENSE)）。

読みはどれも Claude（Anthropic の LLM）が書いた。人が全部の読みを確かめたわけではないので、正解のデータではなく、方針に沿った読みの一例として使うこと。

## dataset_relabeled.jsonl

[kanalizer-dataset](https://huggingface.co/datasets/VOICEVOX/kanalizer-dataset)（MIT License、Copyright (c) 2025 VOICEVOX）の語のすべて（117,659 語）に、カタカナの読みを付け直したもの。

- 1 行に 1 語で、`{"word": "orchid", "kata": ["オーキッド"]}` の形。`word` は小文字で、`kata` の読みはいつも 1 つ（カタカナと長音符「ー」だけ）
- 読みは、Claude が [guide.md](guide.md) の方針で付けた（大半は Claude Sonnet、最初に試した 5,190 語は Claude Opus）。kanalizer-dataset の元の読みは、比べるときにだけ使った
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
| `unseen.tsv` | 346 | 作った時点で kanalizer-dataset にも例外辞書にも無かった語（blockchain・emoji など）。`kana` は「/」で区切って複数の読みを書いた語がある |
| `tech.tsv` | 468 | IT 用語（access・account など、小文字） |
| `it.tsv` | 281 | IT の固有名詞と略語（Python・JavaScript・GPUs など、書かれるとおりの大文字小文字）。`kind` 列は分類 |

- `unseen.tsv` は一致率を測るだけに使い、誤った語の中身は見ていない（例外辞書の調整に使っていない）
- `tech.tsv` と `it.tsv` は、誤って読んだ語を例外辞書（`src/eiyomi/exceptions.tsv`）に足すのに使った。今の eiyomi にとっては未見の語ではない
