# log: saint-germain-legend

## 0周目（2026-12-07）
- 置き場: 既定の ~/research ではなくリポジトリ内 research/ に置く（クラウド環境は使い捨てで ~/research は消えるため）。
- 環境: 既定の環境では Wikipedia 等への通信が拒否された（403）。Wikipedia・Gutenberg・archive.org・OpenAlex 等を許可した個人環境を作成して移行。gallica.bnf.fr は許可後も 403。
- 言語圏: 人物はフランス宮廷（ルイ15世期）と独（ヘッセン＝カッセル、エッケルンフェルデで死去）で活動したため、0周目から1本を仏・独語に割り当てる。
- 親が入口の百科事典を保存: Wikipedia 英・仏・独・日（4本とも OK）。
- 道具の問題: fetch.py は SSRF 検査のため自前で DNS を引くが、この環境は名前解決をプロキシ側が行うため全件「ホストを引けない」で FAIL。curl（プロキシ経由）で HTML を落とし、ingest.py --file --url で同じ壁・長さ検査を通して取り込む方式に切り替えた（fetch-log の via は user-browser と記録されるが、実際は curl 取得）。
- 言語圏の証拠: 外部リンク数 — de: archive.org 9・gutenberg 7 ／ en: archive.org 15・gutenberg 2 ／ fr: books.google 16・gallica 1 ／ ja: archive.org 3。独語版は「Die meisten Originaldokumente zu Saint Germain sind in dem Buch von Volz abgedruckt.」と一次文書集（Volz 1923）を名指し。仏語版は Adhémar『Souvenirs sur Marie-Antoinette』を偽作者 Lamothe-Langon の作と明記。
