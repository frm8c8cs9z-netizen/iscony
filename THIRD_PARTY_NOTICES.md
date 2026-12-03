# サードパーティ資産のライセンス表示

この文書は、ブラウザや印刷物（PDF）に配布しているサードパーティ資産の一覧です。新しくブラウザに配るライブラリやフォントを取り込んだ場合は、この一覧に追加してください。

| 名前 | 版 | 置き場所と使っている画面・用途 | ライセンス | 本文の置き場所 |
| --- | --- | --- | --- | --- |
| jsQR | 1.4.0 | `iscony/core/static/core/js/jsQR.min.js`。「QR/キー検索」画面（`reception_match_search.html`）のQR読み取り。 | Apache License 2.0 | [jsQR-LICENSE.txt](iscony/core/static/core/licenses/jsQR-LICENSE.txt) |
| Noto Sans JP | 2.004 | `iscony/core/static/core/fonts/NotoSansJP-Regular.ttf`。`iscony/core/views/pdf.py` で、スコアシートPDFの日本語表示と、一般公開URLのQR印刷PDFの大会名・コメント表示に使用。 | SIL Open Font License 1.1 | [NotoSansJP-OFL.txt](iscony/core/static/core/licenses/NotoSansJP-OFL.txt) |

サーバー内だけで使うPythonライブラリ（Django、reportlabなど）は配布していないため、この一覧には載せていません。
