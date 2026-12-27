# 最初に読む AWS の一次情報

Amazon FSx for NetApp ONTAP（以下、FSx for ONTAP）の仕様、上限、性能について書く前、または「条件が分からない」「記載がない」と報告する前に、次の 2 ページを全文で読む。Playbook や過去の記録を根拠にして、一次情報を開かないまま未確認と書かない。

| ページ | 読む理由 |
|---|---|
| [Quotas](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limits.html) | ファイルシステム、ボリューム、スナップショット、SVM、S3 Access Points の数の上限。S3 Access Points を使うときだけ変わる上限は、表の「Maximum number of volumes」の行の下位項目にある |
| [Performance](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/performance.html) | スループット容量ごとのネットワークとディスクの基準値とバースト、世代とリージョンごとの違い。測定結果を読むときの上限の目安 |

## 手順

1. 2 ページとも全文で読む。検索の抜粋を根拠にしない。
2. `.html` の取得で本文が空に近いときは、同じ URL の末尾を `.md` にして取り直す。2026-12-25 に performance.html は 108 バイト、`.md` は約 28 KB だった。
3. 読んだ日を、書く文書の環境欄か本文に残す。
4. 条件を問われた項目は、ページの該当行の文言を確かめてから答える。表の行に「When using ...」の形の下位項目があるので、行の途中で読み止めない。
5. ページに書かれていない条件は、「ページには書かれていない」と読んだ日付つきで書く。
6. 仕様の主張と測定結果は、AWS の User Guide、API Reference、AWS Blog、What's New と突き合わせる。

## 見落としの実例

2026-12-25 に、S3 Access Points を使うとボリューム数の上限が下がる条件を、Playbook の制約ノートだけを根拠に「未確認」と報告した。[Quotas ページ](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limits.html)の「Maximum number of volumes」の行には、S3 Access Points を使う場合の値が書かれていた。1 HA ペアは 491、2 HA ペアは 975、12 HA ペアは 903 である。原因は、Quotas ページを開いていなかったことにある。
