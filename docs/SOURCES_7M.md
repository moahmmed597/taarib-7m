# المصادر: من أين تتعلم المهارة، وأين تبحث عن تعريب جاهز

## 1. تعريبات جاهزة (ابحث فيها قبل أن تعرّب لعبة من الصفر)
كلها في مرتبة واحدة، وأنت من يختار الفريق. لا تحمّل منها شيئاً دون أن تراجعه بنفسك.

| المصدر | الرابط | ملاحظة |
|---|---|---|
| معرّب | muarrab.com | أكبر فهرس لتعريبات الألعاب، فيه قسم للتعريبات البشرية الرسمية |
| تعريبات هشام | arabichesham.com | مكتبة `#library`، بعضها على Nexus Mods |
| مكتبة أسمر | asmar-ar.com | تعريبات ألعاب الحاسب |
| أهل النجوم | najmstar.com/ar/games | يذكر حالة كل تعريب، وبعضه باشتراك |
| فريق الأصل | elassl-team.com | |
| مدونة تعريب | t3reeb.games | أغلبه للكونسول القديمة |

قبل اعتماد أي تعريب جاهز: قارن عدد نصوصه بالأصل، وابحث عن الحذف والتلطيف (الدستور، الركن الثالث).

## 2. تعريبات تعلّمت منها المهارة (للتعلّم فقط، لا تُنشر نصوصها)
| اللعبة | النوع | كيف تُستخرج |
|---|---|---|
| Control (+ AWE وThe Foundation) | رسمي، Remedy | `tools/northlight_pairs.py` بعد تفكيك `ep100-000-generic-ar/en` بأي أداة RMDP |
| The Witcher 3 (Next-Gen) | رسمي | `tools/w3strings_dump.py` على مجلد `content0` |
| Elden Ring | بشري: الحلم المتجدد (etrdream.com) | `tools/er_msg_dump.py` (يستعمل `oo2core` من مجلد اللعبة نفسه) |
| Celeste | بشري: الحلم المتجدد | `tools/celeste_pairs.py` (العربي فيه بترتيب مرئي معكوس) |
| League of Legends | رسمي، Riot | بيانات Riot العامة: Data Dragon (`ar_AE`) وCommunityDragon |
| Valorant / Fortnite | رسمي | valorant-api.com (`ar-AE`) وfortnite-api.com (`ar`)، للواجهة فقط |
| Minecraft | بشري مجتمعي | `ar_sa.json` من فهرس أصول Mojang مقابل `en_us.json` |

ألعاب يُنتظر أن تضيف لها: Death Stranding وDetroit: Become Human وGhost of Tsushima (سوني)،
وResident Evil (Capcom). كلها فيها عربي رسمي على Steam. **تأكد من وجود العربي في صفحة Steam قبل التحميل:**
Star Wars Jedi (الجزءان) وSpider-Man Remastered بلا عربي.

## 3. مصادر استُبعدت ولماذا
| المصدر | السبب |
|---|---|
| SauDial | مولّد بـ GPT-4o، ليس ترجمة بشرية |
| مجموعات Hugging Face لتعريبات الألعاب | مجهولة المصدر أو آلية |
| تعريبات بلا تدقيق | تعلّم الأخطاء أسوأ من عدم التعلّم |
| Tomb Raider 2013 | فيه عربي للحوار لكن بأخطاء إملائية ظاهرة |

## 4. كيف تضيف لعبة جديدة للتعلّم
1. تأكد أن فيها عربي رسمي أو بشري جيد (صفحة Steam، أو موقع الفريق).
2. استخرج الأزواج `{"id","en","ar"}` (ومعها `speaker` إن أمكن) بأداة من `tools/` أو اكتب أداة مثلها.
   لا تفك تشفيراً ولا حماية، واقرأ ملفات نسختك فقط.
3. `python tools/corpus_profile.py --pairs pairs.jsonl --name <اللعبة> --out profile.json`
4. `gams.py style-ref pairs.jsonl --work <dir>` ثم انسخ `style_ref.json` إلى `data/franchises/<السلسلة>.json`.
5. اختبار أعمى: ترجم 50 سطراً بالمهارة دون النظر للرسمي، ثم `gams.py exam` واكتب ما تعلمته في `references/learned_style.md`.
