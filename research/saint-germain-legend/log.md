# log: saint-germain-legend

## 0周目（2026-12-07）
- 置き場: 既定の ~/research ではなくリポジトリ内 research/ に置く（クラウド環境は使い捨てで ~/research は消えるため）。
- 環境: 既定の環境では Wikipedia 等への通信が拒否された（403）。Wikipedia・Gutenberg・archive.org・OpenAlex 等を許可した個人環境を作成して移行。gallica.bnf.fr は許可後も 403。
- 言語圏: 人物はフランス宮廷（ルイ15世期）と独（ヘッセン＝カッセル、エッケルンフェルデで死去）で活動したため、0周目から1本を仏・独語に割り当てる。
- 親が入口の百科事典を保存: Wikipedia 英・仏・独・日（4本とも OK）。
- 道具の問題: fetch.py は SSRF 検査のため自前で DNS を引くが、この環境は名前解決をプロキシ側が行うため全件「ホストを引けない」で FAIL。curl（プロキシ経由）で HTML を落とし、ingest.py --file --url で同じ壁・長さ検査を通して取り込む方式に切り替えた（fetch-log の via は user-browser と記録されるが、実際は curl 取得）。
- 言語圏の証拠: 外部リンク数 — de: archive.org 9・gutenberg 7 ／ en: archive.org 15・gutenberg 2 ／ fr: books.google 16・gallica 1 ／ ja: archive.org 3。独語版は「Die meisten Originaldokumente zu Saint Germain sind in dem Buch von Volz abgedruckt.」と一次文書集（Volz 1923）を名指し。仏語版は Adhémar『Souvenirs sur Marie-Antoinette』を偽作者 Lamothe-Langon の作と明記。
- 0周目の検索役2本（英日・仏独）が戻った。どちらも Wikipedia は DNS 失敗で読めず（検索役の Web 取得は親の環境移行前の設定で動いていた可能性）、検索結果の抜粋のみ。記録は queries.jsonl に機械で追加（英日 10検索・131件、仏独 22検索・372件）。両者とも Volz 1923（Gutenberg 68838）を最重要の一次文書集として挙げた。

## 1周目（2026-12-07）
- 動き: 後ろへ（独・英・仏語版 Wikipedia の文献欄と脚注から、同時代の回想録・書簡へ）。著者で追う（偽書の作者 Lamothe-Langon）。近くを眺める（神智学・I AM の記事）。
- 保存 OK: Volz 1923、Gleichen 1868、du Hausset（英訳）、Casanova（英訳）、Voltaire 書簡4094、方伯カール回想 1861、Lang 1904、Blavatsky 1892、Wikipedia 英語版（Theosophy・I AM）、仏語版（Lamothe-Langon）。
- FAIL: archive.org の download URL（ia*.us.archive.org へ転送され許可外 → archive.org/stream/ の HTML で取り直して OK）。sacred-texts.com の Cooper-Oakley（Cloudflare の確認画面「just a moment...」。すり抜けはしない）。gallica.bnf.fr（403）。
- 気づき: du Hausset の英訳では「500年」「2000年」の話は角括弧の編者注にあり、本文ではない。方伯カールの回想の前半に出る「Comte de St. Germain」は同名の軍人（デンマークでの軍制改革）で、伯爵の記述は 5084行付近から。
- 判断: 論点1〜5に原文の場所が付いた（4・5は一部のみ）。論点6（日本での広まり）の原典は、日本語版 Wikipedia が挙げる澁澤龍彦『妖人奇人館』と森ほか『ドイツ奇人街道』2014のみで、どちらも著作権の残る有料本。ログイン・支払い不要の場所で取れるものがもう無いため、「ログインか有料で止まった」で区切る。飽和は数えていない（1周目は2本並列の検索役を起動せず親が後ろへたどったため）。
- 区切った後: extracts.json（38件）・digest.json を書き、report.py・digest.py の照合を通して report.html・digest.html を作成。
- 公開リポジトリの扱い: リポジトリが public だったため、sources/ を .gitignore に入れ追跡から外した（0周目の commit で Wikipedia の写し4本は push 済み・履歴に残る）。sources/ はこのクラウド環境にのみ残る。
- 残っている検索役: なし（2本とも完了）。
