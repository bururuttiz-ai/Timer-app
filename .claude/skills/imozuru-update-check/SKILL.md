---
name: imozuru-update-check
description: imozuru プラグインの導入版と最新版を比べ、差が大きければ更新を案内する。「imozuru のバージョン確認」「imozuru 更新ある？」「/imozuru-update-check」で使用。
---

# imozuru-update-check

imozuru は自動更新をオフにしている（`.claude/settings.json` の `autoUpdate: false`）。
imozuru を使うときはフックが自動でバージョンを比べるが、このスキルは手動で確かめたいとき用。

## 手順

1. 次を実行する:

   ```bash
   python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/imozuru_version_check.py"
   ```

2. 出力の「判定」をそのままユーザーに伝える。
   - 「差が大きい」: 更新コマンドと CHANGELOG の URL を示し、更新するか本人に聞く。**勝手に更新しない。**
   - 「少し古い」「最新です」: その旨を一言で伝えて終わる。
   - 「取得失敗」: ネットワークで最新版を取れなかったと伝える。

## 基準

メジャーが違う、またはマイナーが 2 以上遅れていたら「差が大きい」。
基準は `.claude/hooks/imozuru_version_check.py` の `MINOR_GAP` で変えられる。
