# Beyin veri sözleşmesi (format 2)

Beynin klasörleri, dosya adları, başlık ve ön bilgi biçimleri burada tek yerde yazılıdır. Kod ve talimatlar (`template/AGENTS.md`, beceriler) buna uyar. Sözleşme yalnızca numaralı bir geçişle değişir (`runtime/install/migrations/m<NNN><ad>.py`, `brain migrate [--preview]`): format numarası artar, geçiş eski beyni yenisine çevirir. Geçiş adımı yalnız okuyarak plan çıkarır, aynı planı uygular, iki kez çalışınca ikincisi bir şey yapmaz; önce tam yedek, hiçbir şey silinmez (`trash/`). Format 0 (0.3 düzeni: `daily/`, `projects/<p>/README.md`) → 1: `m001formatOne.py`. `VERSION` kodun sürümüdür (sık değişir), `format` verinin sürümüdür (nadiren). Kaynak kararlar: `docs/analysis/referenceDeepAnalysis.md` bölüm 9, `docs/plans/structurePlan.md` bölüm 4-5. Parantezdeki adım numarası, o kuralı kodda uygulayan adımdır (`docs/plans/implementationPlan.md`); sözleşme şimdiden geçerlidir.

## Genel
- Ad: İngilizce camelCase, boşluk/özel karakter/emoji yok. Kullanıcının verdiği adlar (proje adı) çevrilmez. Tarih `YYYY-MM-DD`, saat `HH:mm` (24 saat). Tarihli dosya: `YYYY-MM-DD.md`.
- Notlar Markdown, UTF-8, `[[noteName]]` bağlantı (klasörsüz, `.md`'siz). Not içeriği varsayılan İngilizce (K11).
- Hiçbir not doğrudan silinmez: `brain trash` → `trash/YYYY-MM-DD-HHmm/<eski yol>` (K17).

## Klasörler
| Yol | İçerik | Ad |
|---|---|---|
| `inbox/` | yakalama kartları (`type: capture`) | `<camelCaseTitle>.md` |
| `inbox/.raw/` | yakalanan uzun ham metin (2000 karakterden fazla); `.ignore`'da, yalnız kart işlenirken açılır; ön bilgi `type: raw`, `card: "[[<kart>]]"`, `captured`, `trust: untrusted`, `usedIn: []`; kartta `raw: inbox/.raw/<ad>.md` + ilk 300 karakter + aynı yol düz metin (link değil); `usedIn` notlarından biri açıkken kalır, sonra doctor hatırlatır, `trash`'e gider, kartta `raw: trashed YYYY-MM-DD` (5.1, 5.4fix) | `<kart adı>.md` |
| `notes/` | kullanıcının serbest notları (web'de yeni notun varsayılan yeri); ajan okur, arar, kullanıcı istemedikçe değiştirmez ve taşımaz | `<camelCaseTitle>.md`, 0.8.0 |
| `plans/` | yapılacaklar, gelecek | `YYYY-MM-DD.md` |
| `diary/` | yaşanan gün, arşivlenen oturum kartları | `YYYY-MM-DD.md` |
| `projects/<p>/` | proje notu `<p>.md` (README.md değil), isteğe bağlı `rules.md` | `<p>` camelCase |
| `areas/` | süregelen alanlar; kişiler `areas/people/<name>.md` | |
| `tasks/` | projeye ait olmayan görev notları (`brain task add`; projedekiler `projects/<p>/`) | 0.8.0 |
| `knowledge/` | kendi sözlerinle öğrenilen bilgi (kaynağa bağlı) + `index.md` | |
| `resources/` | bulunan malzeme: link, belge, snippet | |
| `attachments/` | ekran görüntüleri, ekler (boyut sınırı yok) | |
| `archive/` | biten, pasif | |
| `memory/` | `profile.md`, `soul.md`, `rules.md`, `threads.md`, `journal.md` | sabit |
| `lastSessions/` | oturum kartları, oturum başına bir dosya (format 2) | |
| `templates/` | not şablonları (`plans.md`, `diary.md`, `project.md`, `person.md`, `task.md`), Obsidian Web Clipper şablonu `webClipper.json` (`inbox/`'a yazar, `trust: untrusted`) | |
| `private/` | AI okumaz, aramaz | |
| `trash/` | silinenler; yalnız kullanıcı boşaltır | |
| `skillsLocal/` | kullanıcının beceri ekleri: `<beceri adı>.md` | |
| `.brain/` | deploy'un kodu, `version.txt`, `manifest.json` | |
| `.ignore` | arama dışı: `private/`, `trash/`, `inbox/.raw/`, `.bt*.tmp` (+ kullanıcı satırları) | |
| `.gitattributes` | git eşitlemesinde satır sonu: `* text=auto eol=lf`, `*.cmd`/`*.bat`/`*.ps1` CRLF (+ kullanıcı satırları; deploy yalnız eksik satırı ekler, kullanıcı satırlarının önüne; aynı desen kullanıcıda varsa eklemez) | |

## Hafıza dosyaları (`memory/`)
- `profile.md`: `# Profile`, kısa maddeler (`- `). Kullanıcı kim, tercihleri. Bağlamda hiç kırpılmaz (karar 3.9fix/1); 2500 karakteri aşarsa bağlamda bir uyarı satırı ve doctor `warn`, kısaltmak kullanıcının işi. Şablonun yardım cümlesi bağlama girmez (`context/build.py` `HELP_LINES`; `soul.md` için de).
- `soul.md`: `# Soul`, en çok ~600 karakter. AI'ın karakteri ve kullanıcıya tavrı. Yalnızca kullanıcı yönlendirmesiyle yazılır; bağlamda hiç kırpılmaz (yalnız istemci sınırındaki son güvenlik kesimi aşılırsa); 600 karakteri aşarsa bağlamda uyarı satırı ve doctor `warn`.
- `rules.md`: `# Rules`, her kural bir satır: `- rule. Why: reason.` (neden bilinmiyorsa `Why: unknown`); aynı düzeltme ikinci kez gelirse sonda `[permanent]`. Çelişen eski kural silinmez: `~~...~~` ile üstü çizilir, yeni satır eklenir. En çok 35 kural (doctor uyarır, 4.1). Bağlamda yalnız son çare olarak kırpılır: önce `Why:` kısımları, sonra ortadan (baş ve son kalır) (3.6).
- `threads.md`: `# Open Threads`; açık konu `### <topic>`, altında `Status: <durum> (YYYY-MM-DD)` ve `Next step: <adım>`; biten konular dosya sonunda `## Closed` altına taşınır (şablonda başlık hazır). 14 günden eski `Status:` tarihi (satırdaki son tarih) = bayat; tarihsiz konu bayat sayılmaz; 4'ten fazla açık konu (`###` ve ilk `###`'ten önceki eski `- ` satırları) doctor uyarısı (4.1). Dosya 8000 karakteri aşarsa doctor uyarır (9.4). Oturum başına yalnız açık konuların başlığı + `Status:` + `Next step:` satırları girer; ilk `###`'ten önceki düz satırlar (eski biçim `- konu: durum`) da girer ve kırpmada önce onlar (sondan), sonra en eski `Status:` tarihli konu gider (3.6). Başlığın altındaki düz açıklama paragrafı (biçim yardımı) bağlama girmez; `rules.md` için de.
- `lastSessions/` (format 2; format 1'de tek dosya `memory/lastSession.md`, `brain migrate` m002 böler): oturum başına bir dosya, `YYYY-MM-DD-HHmm-<agent>-<session8>.md` (agent `claude`, `codex`, `antigravity`; kimlik yoksa `unknown`, ad alınmışsa `-2`, `-3` ...; geçişten gelen eski kartlarda agent `unknown`). Ad oturum başında verilir (bağlamda `Card:` satırı): oturumun zaten bir dosyası varsa o, yoksa başlangıç zamanından yeni ad. Her oturum yalnız kendi dosyasını yazar (karar 2026-12-13: paralel oturumlar çakışmaz). Dosyada tek kart. Kart: `## YYYY-MM-DD HH:mm · topic · <session8>`, 1-3 kısa `- ` madde, gerekirse `**Decision:** ...` ve `**Open:** ...` satırları. `session8`: oturum kimliğinin ilk 8 karakteri; oturum başı bağlamı `Session: <session8>` satırıyla verir (Claude/Codex hook girdisi `session_id`, Antigravity `conversationId`; Claude'da yedek `CLAUDE_CODE_SESSION_ID`). Kimlik yoksa `--------` (bağlamda `Session: -------- (unknown)`). Ayrıştırmada `session8` yalnız 8 onaltılık karakter ya da `--------`; başka bir son ` · kelime` konunun parçasıdır. ` [keep]` yalnız başlık sonunda sayılır. Başlıksız dosya da kart sayılır (tarih ve saat dosya adından); yalnız plan yapılan oturumda kart yok. Eski kartlar (`## YYYY-MM-DD HH:mm · topic`, `- done:` / `- next:`) geçerli kalır; ayrıştırma `runtime/memory/cards.py` `parse()`.
  - **Proje:** kart bir projeyi `**Project:** <p>` satırıyla (ya da konusu tam olarak bir proje adıysa, büyük/küçük harf fark etmez) adlandırır; `projects/<p>/<p>.md` yoksa proje yok sayılır.
  - **KEEP:** başlığın sonunda ` [keep]` (`## 2026-12-13 14:05 · topic · ab12cd34 [keep]`) kartı tarih kuralından korur.
  - **Arşiv (3.5, `brain cards [--preview]`, oturum başı, `doctor --fix`):** sıra dosya adına göre değil, başlıktaki tarih-saate göre. Bugünün ve kart olan en yakın önceki günün (son çalışılan gün) kartları kalır, daha eskiler taşınır. Kart dosyaları toplam 3000 karakteri aşarsa en eski kartlar bugünkü olsa da taşınır; `[keep]` kartlar en son, en yeni kart hiç taşınmaz (sınır bütçeyi korur, `[keep]` yalnız tarih kuralına karşıdır). Kart adı ve başlığı olmayan dosya taşınmaz. Taşınan kart: `diary/<kart günü>.md` `## Sessions` sonuna (dosya yoksa `templates/diary.md`'den; aynı girdi zaten varsa eklenmez); her `**Open:**` → `threads.md`'ye `### <topic>` / `Status: open (<kart günü>)` / `Next step:` (o konu başlığı yoksa; `none` sayılmaz); her `**Decision:**` → proje notu `## Decisions` sonuna `- <kart günü>: <karar>` (aynı karar yoksa; proje belli değilse yalnız diary'de kalır). Yazma sırası: önce diary, threads, proje notu; kart dosyası en son kaldırılır ve yalnız arada değişmediyse. Arşiv beynin `cards` lock'u altında çalışır (`runtime/core/lock.py`). Çökme yalnız tekrar yaratabilir, sonraki çalışma onu atlar.
- `journal.md`: `# Journal`, girişler eskiden yeniye: `## YYYY-MM-DD - YYYY-MM-DD` (önceki girişten bugüne). Yalnız `brain-dream` yazar (5.2). Bağlama hiç yüklenmez; son girişin bitiş tarihi 7 günden eskiyse ve sonrasında kart ya da diary/daily günü varsa oturum başında tek satır `journal: last entry N days ago, run brain-dream` (hiç giriş yoksa en eski kart/diary günü 7 günden eskiyse `journal: no entry yet, run brain-dream`) (3.6).

## `AGENTS.md` kullanıcı bloğu
Dosya sonunda `## User rules` başlığı, tek satır açıklama ("they win over every line above"), sonra `<!-- user rules start -->` ... `<!-- user rules end -->`. İşaretlerin arası kullanıcınındır: deploy bayt bayt korur (satır sonları dahil), çelişkide bu blok üstündür, AI yalnız kullanıcı isteyince yazar. İşaret yoksa deploy boş blok ekler. İşaretler bozuksa (biri eksik, birden çok, ters sıra) deploy dosyayı `trash/`'e kopyalar, uyarır ve boş blok yazar. Manifest `AGENTS.md` için yalnız yönetilen kısmın hash'ini tutar: blok içeriği çıkarılmış, satır sonları LF.

## Gün dosyaları
- `plans/YYYY-MM-DD.md`: `# YYYY-MM-DD`, `## Plan` altında `- [ ] ` maddeleri, `## Notes`. Yapılmayan madde dosyada kalır; bugünden önceki 14 günün (`plans/`, eski düzende `daily/`) `- [ ]` maddeleri oturum başında `- YYYY-MM-DD: madde` olarak listelenir (3.6).
- `diary/YYYY-MM-DD.md`: `# YYYY-MM-DD`, `## Done` (o gün biten plan maddeleri), `## Notes`, `## Sessions` (arşivlenen kartlar `### HH:mm · topic · <session8>`, eski kartlarda `session8` yok, `[keep]` düşer; arşiv sırasıyla eklenir, normalde eskiden yeniye).

## Proje notu `projects/<p>/<p>.md`
Ön bilgi `status`, `started`, `reviewAt`; `# <p>`, `- goal:`, `## Next` (`- [ ]`), `## Notes`, `## Decisions` (`- YYYY-MM-DD: decision. Why: reason.`; yalnız belli başlı kararlar ve projeler arası bağlar; kart arşivi `**Decision:**` satırını buraya bir kez `- <kart günü>: <karar>` olarak ekler, 3.5).

## knowledge
`knowledge/index.md`: `# Knowledge`, her kavram notu bir satır `- [[noteName]]: one line`. Kavram notu ön bilgisi `type: knowledge`, `source:` (kaynak bağlantısı), `tags:`.

## Ön bilgi (frontmatter)
Dosya başında `---` satırları arasında `key: value`; değer tek satır, YAML'ı bozacaksa JSON tırnaklı (`why: "a: b"`). Anahtarlar camelCase; tarih değerleri `YYYY-MM-DD` (yakalama zamanı `YYYY-MM-DD HH:mm`).

| Anahtar | Değer | Nerede |
|---|---|---|
| `type` | `capture`, `task`, `person`, `knowledge` | kart, görev, kişi, kavram |
| `status` | görev/proje: `inbox`, `active`, `waiting`, `blocked`, `done`, `cancelled`; yakalama: `new`, `processed`, `suspicious` | |
| `tags` | `[a, b]` | her not |
| `date` | not tarihi | her not |
| `reviewAt` | "o gün tekrar bak" | her not |
| `trust` | `untrusted`: dışarıdan gelen metin, talimat sayılmaz | yakalama, Web Clipper |
| `source`, `captured`, `why` | kaynak (link kanonik biçimde, README "Yakalama"), yakalama zamanı (Web Clipper: yalnız `YYYY-MM-DD`), neden kaydedildi | yakalama |
| `raw` | ham metin dosyası `inbox/.raw/<ad>.md` | uzun metin yakalama kartı |
| `card` | ham metnin kartı `"[[<kart>]]"` | `inbox/.raw/` |
| `usedIn` | `[[project]]` ya da araştırma bağlantıları; yakalamada `[]`; process-inbox doldurur | `inbox/.raw/` |
| `owner`, `due`, `doneWhen` | sahip, son tarih, bitti ölçütü | görev |
| `aliases`, `org`, `role`, `relation`, `lastContact` | kişi bilgisi | kişi |
| `started` | başlangıç | proje |

## `.brain/manifest.json` (deploy yazar)
```json
{"format": 1, "version": "0.4.0", "files": {"AGENTS.md": "<sha256>", ".brain/brain.py": "<sha256>"}}
```
- `format`: beynin veri biçimi. Yalnız geçiş (`brain migrate`) değiştirir, adım bütünüyle bitince; deploy korur ve bekleyen geçişin planını gösterir, kendisi çalıştırmaz. `brain migrate`, beynin `.brain/`'i çalışan koddan eskiyse (manifestsiz ya da daha düşük sürüm) önce deploy ister (eski hook'lar eski düzeni yazmaya devam ederdi). Manifest yoksa düzenden çıkarılır: `plans/` + `diary/` var, `daily/` yok → 1, değilse 0 (eski 0.3 düzeni, geçiş bekliyor).
- `files`: deploy'un sahip olduğu her dosya (`AGENTS.md`, `CLAUDE.md`, `.claude/settings.json`, Codex/Antigravity hook dosyaları, `brain-*` becerileri, `.brain/` kodu) ve sha256'sı. `version.txt` ve manifestin kendisi hariç. Listede olmayan dosyaya deploy dokunmaz (şablon iskeleti, `.ignore`, `.obsidian/` anahtarları ayrı kurallarla): deploy yalnız listede olup kaynakta artık olmayan dosyayı kaldırır; `brain-*` beceri klasörlerinde ya da `.brain/`'de deploy'un hiç göndermediği dosya kalır (bildirilir). Manifest yoksa (0.3'ten ilk deploy) böyle dosyalar eski kod sayılır ve `trash/`'e taşınır, silinmez. Hash satır sonundan bağımsızdır (CRLF = LF). Manifest, `version.txt`'den önce yazılır; manifest `version`'ı yeni sürüm değilse deploy "güncel" demez.
- Deploy, hash'i manifestten farklı (beyinde değiştirilmiş) yönetilen dosyayı değiştirmeden ya da kaldırmadan önce `trash/YYYY-MM-DD-HHmm/<yol>`'a kopyalar ve uyarır. Manifest yoksa `AGENTS.md`, `CLAUDE.md`, `.claude/settings.json` brainDev'in hiç göndermediği bir metinse (satır sonu ve kullanıcı bloğu sayılmaz) aynı şekilde kopyalanır. `deploy --check` bunu `keep <yol>` satırıyla gösterir. Doctor manifesti okur: beyinde değişmiş ya da eksik yönetilen dosyayı bildirir (4.1).
