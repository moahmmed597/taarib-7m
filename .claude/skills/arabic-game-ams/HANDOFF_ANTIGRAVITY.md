# تسليم المهارة إلى Antigravity (من Claude Code، 2026-12-02)

هذه مهارة **AMS للألعاب** (`arabic-game-ams`): نفس فكرة مهارة `ams-localization` المثبتة عندك، لكن للألعاب.
ابدأ بـ `SKILL.md`، ثم `python scripts/gams.py doctor`. السكربت بمكتبة بايثون القياسية فقط، بلا تثبيت.

## ما تعلمته المهارة ومن أين
- من 8 تعريبات حقيقية، نحو 615 ألف سطر، أعلاها Control الرسمي (Remedy). التفاصيل والأرقام في `references/learned_style.md`.
- الأساس: **Control الرسمي**، و**الحلم المتجدد** (Elden Ring، Celeste)، و**ويتشر 3 الرسمي**. المساند: Riot (League of Legends) وMinecraft.
- أولوية المستخدم: ألعاب القصة وRPG والاستراتيجية والـ roguelike. القصة أهم شيء.
- المدوّنات نفسها في `<مجلد المدوّنات>\` (للتعلّم فقط، لا تُنشر ولا تُرفع).
  أداة الملف الشخصي للأسلوب وأدوات الاستخراج في `<مجلد Taarib>\work\tools\`.

## الجديد (2026-12-02)
- حزم سلاسل جاهزة: `style-ref --pack control|witcher3|eldenring`.
- `_player` في ملف الشخصيات: جنس بطل اللعبة لمخاطبته.
- الوضع الدقيق: `doubts.txt` ثم `recheck` بترجمة ثانية عمياء في سياق جديد، ثم `recheck --compare`.
- `exam`: اختبار أعمى مقابل تعريب رسمي. جدول الشتائم في `data/common_ui_terms.json` → `profanity`.

## سير العمل باختصار
`style-ref` (اختياري، من تعريب بشري للعبة أو سلسلتها) ← `prepare` ← املأ `characters_dossier.json`
← ترجم كل `batch_NNN.txt` إلى `batch_NNN.ar.txt` ← `check` ← أصلح في `fixes.txt` ← `apply`.
بعد تصحيحات المستخدم: `learn-fixes` ثم `--accept` بما يوافق عليه فقط. للجزء الثاني: `carry-from`.

## قواعد عليا لا تتجاوزها
- **الدستور** `<مجلد Taarib>\CONSTITUTION_7M.md` يغلب كل شيء:
  - الشتائم بنظيرها بلا تلطيف.
  - الأسماء تُنقل صوتياً.
  - الأرقام غربية.
  - Normal (صعوبة) = «متوسط».
  - لا حذف ولا اختصار لكلام الحوار.
- مسرد المشروع `glossary.yaml` يغلب مصطلحات المهارة.
- لا تعدّل ملفات الدفعات بعد ترجمتها، وإذا فشل أمر مرتين توقف واعرضه.

## مثال مجرَّب
```
python scripts/gams.py style-ref "<corpus folder>/eldenring_etrdream/pairs.jsonl" --work <dir> --filter bnd=_dlc02
python scripts/gams.py prepare <units.jsonl> --work <dir> --register epic --glossary "<Taarib folder>/glossary.yaml"
```
