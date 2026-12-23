# brain: Tasarım

*Son güncelleme: 2026-12-22 · Güncel sürüm `VERSION` dosyasında; sürüm sürüm ne değiştiği aşağıda [Durum ve yol haritası](#durum-ve-yol-haritası)'nda. Aday özellikler ve açık konular: [candidates.md](candidates.md).*

## Hedefler

- **Kapsam:** her şey: kod ve projeler (ana), okul, kişisel notlar, todo'lar, gün planlama, iş arama.
- **Token dostu:** kısa talimatlar, bütçeli bağlam.
- **Sade:** küçük, anlaşılır kod.
- **Çoklu ajan:** Claude Code (ana), Codex, Antigravity.
- **Otomatik bağlam ve oturum hafızası:** AI her oturumda kullanıcıyı ve son durumu bilir.
- **Taşınabilir, yedekli, kalıntısız:** beyin klasörü tek başına yeter; her dış yazma belgeli ve geri alınabilir.

## Kararlar

| # | Karar |
|---|---|
| K1 | Geliştirme brainDev'de; beyin ayrı klasörde (ör. `C:\LyeusV\brain`), orada yalnız beyin durur. |
| K2 | Tüm dosya/klasör/komut adları İngilizce camelCase. Özel karakter yok, emoji asla. Bir aracın kendi standardı varsa o uygulanır (skill adları kebab-case, hepsi `brain-` önekli). |
| K3 | AI, kullanıcı o an hangi dilde yazıyorsa o dilde cevap verir. |
| K4 | İstisnalar sabittir ve belgelenir (araçların zorunlu adları, tarihler). |
| K5 | Çalışma kodu beynin içinde (`brain/.brain/`): beyin kendi kendine yeter. |
| K6 | Kaybolursa zarar vermeyen veri (indeks, cache, log, makine yolları) `%LOCALAPPDATA%\brain\`'e; değerli olan her şey beyne. Beyin oraya asla muhtaç değildir. |
| K7 | `CLAUDE.md` yalnız `@AGENTS.md` içerir. |
| K8 | Başka klasörlerde çalışma klasör bazında ve isteğe bağlı: `brain link` / `brain unlink`. Global ayar yok. |
| K9 | Sync: özel GitHub reposu merkez; PC ve sunucu yalnız onunla eşitlenir; sunucuda tam beyin, `brain web` (Cloudflare Tunnel + Access); Drive'a sunucu rclone ile kopyalar. `private/` da eşitlenir. Sunucu işlemlerini kullanıcı yapar, Claude sunucuya bağlanmaz. Eşitleme (0.14.0, kullanıcı 2026-12-21): bir tur = commit, çek, gönder; gönderme ve alma aynı turda, aynı sıklıkta. Modlar `live` (varsayılan, dakikada bir), `interval` (N dk, varsayılan 15), `manual`; ileride `push` (sunucudan "değişti" haberi, bkz. candidates). Turları ayrı bir arka plan servisi atar; güvenlik görevi 4 saatte bir. Bir makine 4 saattir eşitlemediyse, üst üste 3 tur başarısızsa ya da Drive yedeği eskiyse uyarı. Birleştirme (`sync/merge.py`): plan ve günlük madde madde, diğer notlar satır satır. Git beynin dosyalarına kendisi hiç dokunmaz (0.25.0, `sync/tree.py`): birleştirme git'in nesne deposunda yapılır, dosyalar sonra tek tek yerine konur, konamayan (açık dosya) `.git/brain/applying.json` listesinde bekler; `git rebase` yok. Kayıp freni (`sync/guard.py`, kullanıcı 2026-12-22): çöpe atılmadan kaybolan 10'a kadar notun kopyası çöpe, daha çoğu eşitlemeyi durdurur. Git turu başarısız olsa da Drive yedeği alınır. Drive her gün 04:00, başarısızsa saatte bir. |
| K10 | Önce en sade çalışan sürüm; yeni özellik yalnız gerçek ihtiyaçta. |
| K11 | Not ve hafıza içeriği yalnız İngilizce (Türkçe arama, çeviri yok; K22). Türkçe kaynaklar orijinal dilinde saklanır. |
| K12 | Bu bilgisayara bağlı hiçbir şey yok: her yol parametre ya da ortamdan, değiştirilebilir varsayılanla. Belgelerdeki `C:\LyeusV\...` yolları örnektir. |
| K14 | 2026-12-22 (kullanıcı): repo public (GitHub `LyeusV/brainDev`, geçmişi temiz yeniden açıldı); beyinler yeni sürümü GitHub release'inden alır, release yayınlanmadan kimseye gitmez. Lisans: MIT (`LICENSE`, kullanıcı 2026-12-22). Önceki karar: proje yayımlanmaz, başka projelerden kod atıfsız alınabilir; public olunca bu geçerli değil. |
| K15 | Test için gerçek ajanlar (`claude -p`, `codex exec`, `agy -p`) test beyinlerinde ya da beyinde çalıştırılır. Çöp kalmaz, her iz kaydedilir; global ayar yazan komut önce sorulur. |
| K16 | Kalite maliyetten önce gelir. |
| K17 | Kalıcı silme yok, yalnız `trash/`. "Sil" denince de trash; kalıcı silme yalnız kullanıcı açıkça "hard delete" derse. Dosya adı önce türü, sonra oluşturulduğu günü söyler (0.15.0, 0.19.0): `note-YYYY-MM-DD`, `private-...`, `task-...`, `capture-...` (ad doluysa `-HHmm`, sonra `-2`; ad bütün beyinde tek), `plan-YYYY-MM-DD`, `diary-YYYY-MM-DD`, `session-YYYY-MM-DD-HHmm-<ajan>-<oturum>`. Notun ayrı başlığı yok (kullanıcı, 2026-12-22): her ekranda dosya adı görünür, değişmez; yalnız görevin başlığı var (ilk `# ` satırı). Tek dosyalı yerler (`profile.md`, `<p>.md`, `rules.md`) ve eski kullanıcı notları adını korur. Ad kuralı `runtime/core/names.py`. |
| K18 | Anlaşılmayan özellik yok: her özellik tek cümleyle ve maliyetiyle açıklanır; kullanılmayacak özellik eklenmez. |
| K19 | 1.0'da beyin sıfırlanmaz, yalnız güncellenir (kullanıcı, 2026-12-22, şimdilik; 1.0'da duruma göre yeniden bakılır). Yapı ve biçimler sonraki güncellemeleri ucuz tutacak şekilde baştan doğru kurulur. |
| K20 | Çekirdek (hafıza, kayıt, kartlar, doctor, çöp) dışında her özellik tek komutla açılır/kapanır, açılmazsa iz bırakmaz. README'deki "İsteğe bağlı özellikler" tablosunda yazılıdır. |
| K21 | Yakalama penceresi: arka plan dinleyicisi (pythonw, `RegisterHotKey`, Başlangıç kısayolu), pencere görüntüsü WGC, Chromium sekme linki, `Ctrl+F` Recall, İngilizce pencere, başlık beynin adı (`settings.json`, varsayılan "Brain"; 0.11.0), sağ altta "designed by LyeusV", mor tema. |
| K22 | 0.8.0: SQLite FTS5 + BM25 arama, Recall, kodla yazılan `## Related` linkleri (onaysız), `brain undo`, `brain task` + Kanban, `[scope: <proje>]` kurallar. Arka plan ajan kuyruğu yok: inbox yalnız kullanıcı söyleyince işlenir. `extract` 0.24.0'da kalktı (2026-12-22, kullanıcı): sayfa, PDF, DOCX ve resmi ajan kendisi okur; YouTube altyazısı ve ses/video `candidates.md`'de. |
| K23 | Sürümler (2026-12-18, kullanıcı): 1.0.0'dan sonra Semantic Versioning, `MAJOR.MINOR.PATCH`. PATCH (1.0.1, 1.0.26): hata düzeltme ve küçük iyileştirme. MINOR (1.1.0): yeni özellik, eski beyinler aynen çalışır; PATCH sıfırlanır. MAJOR (2.0.0): uyumu bozan değişiklik (ör. geçiş gerektiren yeni veri biçimi, kaldırılan komut); MINOR ve PATCH sıfırlanır. Her sürüm commit'i `VERSION`'ı değiştirir. |
| K24 | Güncelleme çöp bırakmaz (2026-12-22, kullanıcı: "release ile değişmiyor, çöp kalıyor ya da çakışıyorsa sistemi bozar"). Güncellenen beyin, aynı sürümden yeni kurulan beyinle dosya dosya aynı olmalı, notlar aynen kalmalı. Denetim `tools/updateCheck.py` (son release etiketinden); `release.py --publish` fark varsa durur. Sistem dosyaları manifest ile silinir; bunun dışında bir şey değişirse (şablon ya da iskelet dosyası, veri biçimi, beyin dışına yazılan iz, ayar adı) aynı sürümde temizlik/geçiş adımı ve testi yazılır. İlk release'ten önceki beyinler desteklenmez (deploy reddeder): `brain delete` + yeni kurulum. |

K13 (gerçek beyin 1.0'da) K19 ile birleşti.

## Adlandırma

- Klasör ve dosya: camelCase (`jobSearch/`); tek kelime küçük harf (`inbox/`).
- Tarih her yerde `YYYY-MM-DD`, saat 24 saat `HH:mm`, zaman damgası `YYYY-MM-DD HH:mm`.
- Sabit istisnalar: `AGENTS.md`, `CLAUDE.md`, `README.md`, `.claude/`, `.codex/`, `.agents/`, `.gitignore`, `.gitkeep`.

## Beyin veri biçimi (format 4)

Kod ve talimatlar (`template/AGENTS.md`, beceriler) buna uyar. Desteklenen tek biçim format 4'tür, ilk release'in biçimi; eski biçimlerin geçiş kodu 0.20.0'da kaldırıldı ve deploy eski biçimli beyni reddeder (K24). Biçim bir gün değişirse geçiş o zaman yeniden yazılır (önce salt okunur plan, sonra aynı planı uygulama, önce tam yedek, hiçbir şey silinmez). `manifest.json` `format` alanı kalır: beyin bu koddan yeni bir biçimdeyse deploy uyarır. `VERSION` kodun sürümüdür, `format` verinin.

**Klasörler:**
- `inbox/`: yakalama kartları (`type: capture`). Uzun ham metin (2000+ karakter) `inbox/.raw/`'a gider (`.ignore`'da, `trust: untrusted`).
- `notes/`: kullanıcının serbest notları. Ajan okur ve arar, kullanıcı istemedikçe değiştirmez.
- `plans/plan-YYYY-MM-DD.md`: yapılacaklar (madde altındaki girintili satırlar maddenin notudur). `diary/diary-YYYY-MM-DD.md`: yaşanan gün ve arşivlenen kartlar.
- `projects/<p>/<p>.md`: proje notu, isteğe bağlı `rules.md`. `tasks/`: projesiz görev notları.
- `areas/` (kişiler `areas/people/<ad>.md`), `knowledge/` (+ `index.md`), `resources/`, `attachments/`, `archive/`.
- `memory/`: `profile.md`, `soul.md`, `rules.md`, `threads.md`, `journal.md`. `lastSessions/`: oturum kartları.
- `templates/`, `private/` (AI okumaz, aramaz), `trash/` (yalnız kullanıcı boşaltır), `skillsLocal/` (kullanıcının beceri ekleri).
- `settings.json`: beynin ayarları (bugün yalnız `title`); kullanıcının dosyası, eşitlenir, deploy dokunmaz (0.11.0).
- `.brain/` (deploy'un kodu, `version.txt`, `manifest.json`), `.ignore` (`private/`, `trash/`, `inbox/.raw/`), `.gitattributes` (LF; `.cmd`/`.bat`/`.ps1` CRLF).

**Hafıza dosyaları:**
- `profile.md`: kısa maddeler. Bağlamda hiç kırpılmaz; 2500 karakteri aşınca uyarı.
- `soul.md`: AI'ın karakteri, en çok ~600 karakter. Yalnız kullanıcı yönlendirmesiyle yazılır, kırpılmaz.
- `rules.md`: `- rule. Why: reason.`; tekrar eden düzeltme `[permanent]`. Eski kural silinmez, `~~...~~` ile çizilir. En çok 35 kural. Kırpma son çare: önce `Why:`, sonra ortadan.
- `threads.md`: açık konu `### <topic>`, altında `Status: <durum> (YYYY-MM-DD)` ve `Next step:`. Biten konular `## Closed`'a taşınır. 14 günden eski Status bayattır; 4'ten fazla açık konu uyarı verir.
- `journal.md`: `## YYYY-MM-DD - YYYY-MM-DD` girişleri, yalnız `brain-dream` yazar. Bağlama yüklenmez; son giriş 7 günden eskiyse tek satır hatırlatma.

**Oturum kartları (`lastSessions/`):**
- Her oturumun kendi dosyası olur: `session-YYYY-MM-DD-HHmm-<agent>-<session8>.md`. Paralel oturumlar çakışmaz.
- Kart: `## YYYY-MM-DD HH:mm · topic · <session8>`, 1-3 madde, gerekirse `**Decision:**`, `**Open:**`, `**Project:**`. ` [keep]` kartı tarih kuralından korur.
- Arşiv (oturum başı, `brain cards`, `doctor --fix`): bugünün ve son çalışılan günün kartları kalır, gerisi `diary/diary-<gün>.md` `## Sessions`'a taşınır.
  - `**Open:**` satırı `threads.md`'ye, `**Decision:**` satırı proje notunun `## Decisions` bölümüne eklenir.
  - Kartlar toplam 3000 karakteri aşınca en eskiler taşınır, en yeni kart hep kalır.
  - Yazma sırası: önce hedefler, kart dosyası en son. Ayrıştırma: `runtime/memory/cards.py`.

**Diğer biçimler:**
- `plans/`: `# YYYY-MM-DD`, `## Plan` (`- [ ]`), `## Notes`. Son 14 günün yapılmamış maddeleri oturum başında listelenir, daha eskilerin (en çok 1 yıl) yalnızca sayısı yazılır; Planlar ekranında "Daha eski" altında durur.
- `diary/`: `## Done`, `## Notes`, `## Sessions`.
- Proje notu: ön bilgi `status`, `started`, `reviewAt`; `- goal:`, `## Next`, `## Notes`, `## Decisions` (`- YYYY-MM-DD: decision. Why: reason.`).
- `knowledge/index.md`: her kavram notu bir satır `- [[noteName]]: one line`. Kavram notunda `type: knowledge`, `source:`, `tags:` bulunur.
- `AGENTS.md` kullanıcı bloğu (`<!-- user rules start/end -->`): deploy bayt bayt korur, çelişkide bu blok üstündür.

**Ön bilgi (frontmatter):**
- Biçim: `---` arasında `key: value`, anahtarlar camelCase.
- Anahtarlar:
  - `type`: `capture`, `task`, `person`, `knowledge`
  - `status`: görev ve proje için `inbox`, `active`, `waiting`, `blocked`, `done`, `cancelled`; yakalama için `new`, `processed`, `suspicious`
  - her notta kullanılabilenler: `tags`, `date`, `reviewAt`
  - dışarıdan gelen metin: `trust: untrusted`
  - yakalama: `source`, `captured`, `why`, `raw`, `card`, `usedIn`
  - görev: `owner`, `due`, `doneWhen`
  - kişi: `aliases`, `org`, `role`, `relation`, `lastContact`
  - proje: `started`

**`.brain/manifest.json`** (deploy yazar):
- İçerik: `format`, `version` ve deploy'un sahip olduğu her dosyanın sha256'sı.
- Deploy, beyinde değiştirilmiş bir yönetilen dosyayı değiştirmeden önce `trash/`'e kopyalar ve uyarır.
- Listede olmayan dosyaya deploy dokunmaz.
- Doctor manifesti okur, değişmiş ya da eksik dosyayı bildirir.

## Yapı

```
brainDev/
├── README.md, AGENTS.md, CLAUDE.md, VERSION
├── docs/          design.md (bu dosya), candidates.md (oturum günlüğü beyinde: projects/brainDev/sessionLog.md)
├── runtime/       beynin .brain/'ine kurulan Python kodu: brain.py (CLI), hooks/, core/, context/, memory/,
│                  safety/, capture/, trash/, doctor/, clients/, install/, sync/, host/, search/, links/,
│                  undo/, tasks/, web/
├── web/           web arayüzünün kaynağı (Svelte); derlenmiş hâli runtime/web/static/
├── template/      boş beyin iskeleti
├── skills/        brain-* becerileri
├── tests/         suite/<özellik>/ (runtime'ı yansıtır), helpers.py
├── CHANGELOG.md   sürümlerde kullanıcı için ne değişti (release metni)
└── tools/         test.py (paralel test), release.py (release), updateCheck.py (K24), snapshot.ps1 (dış iz kontrolü)
```

## Durum ve yol haritası

**Bitenler (0.1-0.9):**
- Temel: iskelet, `init`/`deploy`, SessionStart bağlamı (3 ajan), oturum kartları ve hatırlatıcı, `link`.
- Bakım: doctor, Obsidian ayarları, skill'ler, yakalama (v2), hafıza kontrolü, recap, hafıza aktarımı, gizli bilgi taraması, çöp, güvenli güncelleme (yedek, `--trial`, rollback, update).
- Talimatlar ve biçimler: talimat güvenliği, kişi ve görev notları, `reviewAt`, `private/`, eski kararlar (soul, journal, knowledge, `inbox/.raw`).
- Sync, sunucu, web: sync + sunucu + web v2 (0.7.0), arama/recall/linkler/undo/extract/görevler (0.8.0).
- 0.9.0: tam silme ve sadeleştirme. Ayrıntı git geçmişinde.
- 0.9.1: Notes boş klasörleri de gösterir; README her beyne `.brain/README.md` olarak kurulur, AGENTS.md tek satırla gösterir (kullanıcı, 2026-12-18).
- 0.10.0 (2026-12-21): web sunucusu yalnız standart kütüphane (`ThreadingHTTPServer` + tek kilit; Cloudflare Access RS256 imza kontrolü kendi kodumuz, `web/access.py`). FastAPI, uvicorn, PyJWT, venv ve `requirements.txt` kalktı; ilk `brain web` beklemesi yok. Deploy eski `web\venv`'i bir kez siler (1.0.0'dan önce bu kod kalkar).
- 0.11.0 (2026-12-21): beynin adı `settings.json` `title` (`brain title`, web Ayarlar ekranı); web başlığı, sekme, kilit sayfası, manifest, açılış dosyası ve yakalama penceresi okur. Ad yoksa oturum başı bağlamına tek satır girer, AI bir kez sorar (AGENTS.md'ye satır eklenmedi: ad varken hiç token harcamaz). Web'de ve yakalama penceresinde sağ altta "designed by LyeusV" (lyeusv.com).
- 0.12.0 (2026-12-21): web'de görevler düzenlenir ve silinir. Plan maddesi: metin, yapıldı, başka güne taşı, sil (satır kalkar; sayfa hemen "Geri al" sunar). Pano görevi: başlık, tarih, durum, proje (dosya `projects/<p>/`'e taşınır, ad aynı), doneWhen; sil = not `trash/`'e (K17). Her yazma sayfanın gördüğü sürümle kontrol edilir (değişmişse 409, üstüne yazılmaz); ekran anında değişir, hata olursa eski hâline döner. Yeni Çöp ekranı: liste, geri yükle (var olan dosyanın üstüne yazmaz), kalıcı silme yalnız orada, tek dosya ya da hepsi, her biri onayla. Web'in her yazması `brain undo` için günlük bir oturum (`web-<YYYYMMDD>`). Aynı dakikada aynı yol ikinci kez çöpe giderse `trash/<stamp>-2/` (üstüne yazılmaz).
- 0.13.0 (2026-12-21): Notlar ekranı. Solda "Son" (en son değişen üstte, başlık + ilk satır + klasör, tarih) ya da "Klasörler" (seçim tarayıcıda kalır). Arama kutusu ad ve başlıkta anında süzer, 2 harften sonra metinde de arar (arama dizini, "Metinde" bölümü); Enter ilkini açar. Metne tıklayınca düzenleyici açılır; yazmayı bırakınca 1,2 sn sonra kendiliğinden kaydeder (sekme gizlenince ve başka nota geçince de), durum "kaydediliyor / kaydedildi". Çakışmada kaydetmez; Yeniden yükle senin metnini önce panoya kopyalar. Sil: onay sormaz, not çöpe, "Geri al" ile döner. Yeni not: yalnız başlık + klasör, açılınca düzenleyicide. Kısayollar: n, / ya da Ctrl+K, Enter, e, Esc, Delete. Liste için notun ilk 2 KB'ı okunur (başlık: frontmatter title, yoksa `# ` satırı, yoksa dosya adı).
- 0.13.1 (2026-12-21): `brain update` kaynağı (brainDev yolu) artık `.brain/version.txt`'te değil, makinenin `update.json`'unda (K12). Sebep: version.txt eşitlenir, sunucuya PC'nin Windows yolu gidip `brain update` hata veriyordu. (0.23.0'da tamamen kalktı.)
- 0.14.1 (2026-12-21): PC tur ortasında yeniden başladı, `sync.lock` kaldı; yeni servis kilidi 15 dk (`LOCK_STALE`) "meşgul" saydı, web notları PC'ye gelmedi, status yine "running" dedi. Şimdi kilit dosyasında pid, zaman ve host var; kilit bu host'unsa ve son açılıştan önce yazılmışsa ya da pid artık çalışmıyorsa hemen kırılır (`core/lock.py`). Başka host'un (web container) ya da host'suz eski kilit yine yalnız yaşından kırılır. `brain sync status` son turun zamanını ve sonucunu da yazar. Ctrl+Alt+B penceresi: Tk'nın `geometry` çağrısı kaldırılan çerçeveyi (16 px) ekliyordu; yeniden çizimden sonra (Edge'de sekme ve resim gelince) pencere 616 px oldu, sağda fazlalık kaldı ve sürüklerken uzadı. Şimdi Windows'ta boyut ve yer yalnız `SetWindowPos` ile; sürükleme Windows'un kendi taşımasıyla (`WM_NCLBUTTONDOWN`), takılmadan.
- 0.14.0 (2026-12-21): Yeni eşitleme. Sebep: 15 dk'lık zamanlanmış kontrol hem yavaştı hem dağınıktı (PC 15, sunucu 5, boşta 60, mesajda 2 dk), sunucunun systemd timer'ı yeniden başlatılınca hiç çalışmadı (yalnız `OnBootSec` + `OnUnitActiveSec`; 2026-12-18'den beri ne eşitleme ne Drive yedeği) ve kimse fark etmedi. Şimdi: modlar `live` (varsayılan, dakikada bir tur) / `interval` (`brain sync interval <dk>`, varsayılan 15; eski `auto` buna dönüşür) / `manual`. Tur = yerel commit, çek, gönder. Ayrı arka plan servisi (`sync/service.py`; Windows pythonw + Görev Zamanlayıcı güvenlik görevi oturum açılışında ve 4 saatte bir; Linux systemd servisi `Restart=on-failure` + `OnCalendar` timer); tek kopya (pid + heartbeat), yeni kodda kendini yeniden başlatır, deploy da yeniden başlatır. Presence ("aktif" makine, her cevaptan sonra gönderme, mesajda 2 dk çekme, `idleMinutes`, web yazısında `pushSoon`) kalktı; yerine `refs/brain/status/<makine>`: son başarılı tur ve Drive yedeği (değişince ya da saatte bir yazılır). Uyarılar (oturum başı, web, doctor): servis burada çalışmıyor, bu makine 4 saattir (uzun interval'de 2 tur) eşitlemedi, başka makine 4 saattir eşitlemedi (oturum başında günde bir), Drive yedeği başarısız ya da 28 saatten eski. Drive her gün 04:00'te, başarısızsa saatte bir, ertesi gün yine 04:00 (kayma yok); yedek arka planda çalışır, turları bekletmez. Sağlamlık (bağımsız inceleme sonrası): servisin pid ve kalp atışı ayrı dosyada (`.git/brain/service.json`) ve ayrı iş parçacığında (uzun turda da), başarısız tur servisi öldürmez, okunamayan state dosyasının üstüne yazılmaz, yarım kalan rebase ve 10 dk'dan eski `index.lock` tur başında temizlenir, Drive'ın başlamadan hatası da kaydedilir, 0.13'ten gelen beyin (config'de `service` yok) ilk oturum başında, deploy'da ya da eski görevin `sync tick`'inde servisi kendisi kurar. Komutlar: `sync idle` ve `sync schedule` kalktı, `sync interval` ve `sync service on|off|status` geldi.
- 0.13.2 (2026-12-21): Eski düzen kodu silindi: `daily/` ve proje `README.md` geri dönüşleri, `memory/lastSession.md` kart yolu (context, kart hatırlatıcı, doctor), doctor'ın eski biçim uyarısı, `manifest.layoutFormat`, `link.LEGACY_SCRIPTS`, `brain migrate` ve `install/migrations/`. Manifest'siz beyin güncel biçim sayılır. Bu yolları sınayan testler format 2 ile yeniden yazıldı (kendi kartı / başka oturumun kartı, kimliksiz oturum, kart klasörü budaması, proje notu adı, `format` alanı).

- 0.15.0 (2026-12-21/22): dosya adı kuralı (K17) ve web'in Notlar, Görevler, Dosyalar ekranları ile düzenleyici baştan. Notlar: tek kart listesi + klasör süzgeci (varsayılan notes + private, tarayıcıda kalır), hızlı not penceresi (`+`/`n`; başlık isteğe bağlı, yazarken kaydeder, yer seçimi hatırlanır; boşaltılan not çöpe), PC'de sağ panel, telefonda tam ekran; başlık ve önizleme Markdown işaretlerinden arınmış. Düzenleyici: araç başına imleç kuralı (`web/src/lib/editTools.ts`, birim testli), araç çubuğu odağı çalmaz, telefonda klavyenin üstünde; editör içinde `Ctrl+K` wiki link. Görevler: üstte hep hızlı ekleme; madde ya da görev tıklanınca PC'de geniş panel, telefonda tam sayfa (başlık, çok satırlı not, tarih, durum, proje, doneWhen); plan maddesinin notu altındaki girintili satırlar; projeye ya da pano durumuna alınan madde `task-<id>.md` görev notu olur (`promote`), görevin notu `## Notes` bölümü. Dosyalar: bütün görünür beyin (gizli ve sistem klasörleri hariç), ağaç, klasör içeriği, metin dosyası (md, txt, json, csv, yml, log, ini, toml; 1 MB'a kadar; yalnız UTF-8, başka kodlama yalnız listelenir) oku/düzenle, sürüm kontrolü, CRLF ve BOM korunur, JSON geçerli olmalı, sil = çöp; gizli klasör kontrolü Windows'ta büyük/küçük harf ve sondaki nokta/boşluğu da yakalar, bağlantının gerçek yeri de denetlenir. Bir nottan ya da dosyadan ayrılınca (başka not, Geri, başka ekran) yazılan son metin hemen kaydedilir. Graph ve telefon alt menüsü değişmedi. `manifest` format 3.

- 0.16.0 (2026-12-22): güncelleme kaynağı GitHub release'i. Sebep: her deploy (test beynine yapılan bile) makinenin tek "kaynak" kaydını eziyordu; kayıt silinmiş bir geçici klasörü gösterdi, `brain update` hata verdi, günlük kontrol sustu. Artık kaynak hatırlanmaz (0.23.0: tek kaynak release).

- 0.17.0 (2026-12-22): başlık bütünlüğü (kullanıcı: "başlıklar dosya adlarıyla aynı olmalı"): Notlar, Görevler, Dosyalar, Arama, Graph, Yakala, Gözden geçir, Hafıza aynı `names.title()` kuralını kullanır (K17). Yeni yakalamalar `capture-<id>` (ham metni aynı adla), özel yakalama `private-<id>`; eskiler adını korur. Web: tarayıcının geri tuşu açık pencereyi (hızlı not, görev paneli, menü, süzgeç) kapatır (`web/src/lib/layers.ts`: her pencere geçmişte bir adım, reddedilen kapanış açık kalır); `private` klasör adı çevrilmez; satır sonu satır sonudur (editör ve Obsidian gibi).
- 0.17.1 (2026-12-22): telefon: alt menü çok büyük yazıda taşmaz (etiketler eşit pay alır), uyarılardaki uzun dosya yolu sayfayı genişletmez.
- 0.18.0 (2026-12-22): Notlar ve Görevler yeni tasarım, tek commit (beğenilmezse `git revert` ile geri alınır). Notlar: kutusuz liste, zamana göre gruplu, klasörler görünür etiket; not bir sayfa gibi (tek büyük başlık, frontmatter altında küçük bilgi satırı, editör çerçevesiz); id'li notun başlığı sayfada tıklanıp yazılır (`# ` satırı, `mdTasks.ts` `pageOf`/`withTitle`). Görevler: ekleme satırı + 7 günlük şerit, geçmiş günlerin açık maddeleri "Geciken"de ("Bugüne al"), bugünün ilerleme çizgisi; pano PC'de yanda, dar ekranda ayrı sekme. Yeni renk adı `primaryText` (koyu temada okunur mor yazı).
- 0.19.0 (2026-12-22): başlık kalktı (K17): notun adı dosya adı, `note-<gün>`; hızlı notta ve not sayfasında başlık alanı yok, `# ` satırları metnin parçası. Eski rastgele adlar deploy'da bir kez güne çevrilir (tarih git'teki ilk commit'ten). Listede tek satır: ilk dolu satır (plan ve günlükte başlıklar atlanır). Fazla boş satırlar notta yazıldığı gibi görünür (`mdTasks.ts` `keepGaps`). Görev panelinde başlık etiketli giriş alanı. Telefonda araç çubuğu ile klavye arasındaki boşluk kapandı.

- 0.20.0 (2026-12-22): Planlar ve Görevler ayrı ekran (`panels/plans.py`, `panels/tasks.py`); plan maddesi "Göreve çevir" ile taşınır. Silinen plan maddesi artık çöpe gider (`plan-<gün>.item<satır>.md`, `tasks/planItems.py`), geri yükleyince satırına döner. Not metnine tıklamak düzenlemeyi açmaz (Dosyalar gibi), metin alanı çerçeveli. Yakala'dan dosya yükleme (`/api/capture/upload`, ham gövde, 20 MB). `brain delete`. Eski geçiş kodları kalktı, güncelleme denetimi geldi (K24). Sunucu konteyneri host'un saatini kullanır (UTC günü yanlış yazıyordu).
- 0.21.0 (2026-12-22): Dosyalar'da fotoğraf ve PDF açılır (`GET /api/files/raw`; svg ve html hiç, script çalıştırabilirler).
- 0.22.0 (2026-12-22): sistem incelemesinin düzeltmeleri. Eşitleme: iki makinede değişen aynı not madde madde birleşir (`sync/merge.py`, `merge=union` kalktı), üst üste başarısız olunca uyarı. Undo kaydı kilitli; private içeriği kaydedilmez. Arama ve bağlantılar bozuk ya da UTF-8 olmayan notta durmaz. Web: taslaklar, bağlantısız yazma ve tek sefer gönderme (`web/once.py`, `web/src/lib/drafts.ts`, `queue.ts`, `sw.js`), uzun süren işler diğer istekleri bekletmez. Kilit dosyası Windows'ta takılı kalmaz (`core/lock.py` `release`).
- 0.23.0 (2026-12-22, kullanıcı: "güncellemeler release'lerle"): `brain update`in tek kaynağı son release, dosyaları GitHub'ın o etiket için yaptığı kaynak arşivi; `--source` ve kendi zip'imiz kalktı. Manifest not şablonlarının da hash'ini tutar (`templates`), değişmemiş şablon git geçmişi olmadan da yenilenir ya da kalkar. `updateCheck` eski beynin kendi `brain update`ini GitHub gibi cevap veren yerel bir sunucuyla koşar. Yedek yarımken adını almaz, link'leri izlemez, uzun yolları kopyalar. `rollback` yalnız manifest'tekileri geri alır. `--trial` kopyasında `.git` yok. `brain delete` çözülemeyen projede silmeden durur. Eski git (2.50 öncesi, sunucular) `merge.renames=false` dinlemiyor: rebase `-s recursive -Xno-renames` ile. `brain link` worktree ve alt klasörde de ekip dosyasını tanır. README İngilizce (beyne o kurulur), Türkçesi `README.tr.md`; testler her push'ta GitHub Actions'ta Windows ve Linux'ta.
- 0.23.1 (2026-12-22): bağımsız incelemenin bulguları. Plan birleştirme maddeyi üstündeki maddeyle birlikte tanır (iki maddenin altındaki aynı metin karışmaz); kod bloğu, tablo ve alt satırlı madde bölünmez. Repodayken 95 MB'ı aşan dosya gönderilmez. "Taşındı" sayılmak için notun satırlarının en az yarısı aynı olmalı; `private/`dan dışarı taşınma sayılmaz. Tek bozuk byte notun kalanını bozmaz. `brain update` eski sürüme dönmez (`--force` ile de). Obsidian ayarlarını `brain setup` da yazar. Web: kaydederken yazılan silinmez; başka sekmede açık metni gönderen sekme olmaz (`navigator.locks`).
- 0.23.2 (2026-12-22): kurulum, `brain setup` ve doctor hook'ların `python` komutunu gerçekten çalıştırıp bakar (`core/pythonCheck.py`; Windows'ta PATH'teki Microsoft Store yer tutucusu Python sayılmaz); 3.10'dan eski Python'da açık hata. Release metni `CHANGELOG.md`'den gelir; indirilecek dosya `LyeusV-brainDev-<sürüm>.zip` (kullanıcı; `brain update` yine GitHub'ın kaynak arşivini okur). README'de hata bildirme.
- 0.23.3 (2026-12-22): dışarıdan gelen bir incelemenin doğrulanan bulguları. Undo (Codex/Antigravity) `private/`a dokunmaz, `--diff` gösterir; web'den yakalama ve yükleme undo'ya girer. Görev açıklaması brain'in `## Related` bloğunu içermez ve bozmaz. `extract --all --force`, `trash empty` (uzun yol), Linux panosu (`wl-paste`, `xclip`, `xsel`) düzeldi. Eşitleme uyarıları bağlamın başında, kesilmez. Arama: `ı` = `i` (indekste `plain` sütunu, şema 5). `brain status`. Web: sunucu yeni `version.txt`i görünce süreci yeniden başlatır (`serve.py` `newCode`, `restart`); notta resim (`/api/files/raw?name=`) ve yapıştırma (`/api/files/attach`); Planlar'da kalanları yarına aktarma.
- 0.24.0 (2026-12-22, kullanıcı): `brain extract`, `brain extras`, `capture --extract` kalktı (K22): gerçek beyinde hiç kullanılmadı, 5 ek program istiyordu. "Inbox'ı işle" becerisi sayfayı ve dosyayı ajana okutur, okunamayan (giriş isteyen, ses, video) kalır ve söylenir. `inbox/.raw/` durur: 2000 karakterden uzun yakalanan metin oraya gider.
- 0.25.0 (2026-12-23): eşitleme yeniden yazıldı. Sebep: bir programda açık dosya, öldürülen süreç ya da tur sırasında kaydedilen not `git rebase`i yarıda bırakıyor, sonraki tur yarım klasörü "kullanıcının değişikliği" diye her makineye gönderiyordu (notlar siliniyordu; yalnız `git reflog`da kalıyordu). Şimdi: `tree.stage` (değişiklikler index'e; okunamayan, 95 MB üstü ve iç içe git reposu dışarıda ve söylenir), `tree.merge` (üç ağaç, dosyaya dokunmadan), `tree.switch`/`finish` (önce liste, sonra HEAD, sonra dosyalar tek tek; aradaki düzenleme birleşir). Kilitler işletim sisteminin (`core/lock.py`: msvcrt/flock; dosya kalır, sahibi ölünce açılır; eşitlenen beyinde `.git/brain/locks/`, container ile host paylaşır). Kullanıcının git ayarları (imza, hook, satır sonu) eşitlemeyi etkilemez. Ağ süresi: ölü hat 20 sn, yavaş hat 30 dk. İki makinede aynı adla doğan notların ikisi de kalır; Windows'un tutamadığı adlar uyarlanır; iki makine de güncellendiyse yeni sürümün dosyaları kazanır. 0.24'ten kalan yarım rebase `sync/oldRebase.py` ile bir kez toparlanır. Rastgele gün testi: `tests/suite/sync/testFuzz.py` (`BRAIN_FUZZ=1:200`).
- 0.26.0 (2026-12-23): üç büyük parça.
  - `brain undo` yeniden yazıldı (`undo/journal.py`, `undo/store.py`). Eskisi yalnız yazma aracından geçeni görüyordu; kabukla taşınan, silinen not kayıtsızdı. Şimdi hook'lar her turun başında ve sonunda beynin dosyalarına bakar (boyut, zaman, gerekirse özet), farkı kopyalarıyla beyin başına tek SQLite dosyasında tutar (`undo/<anahtar>/undo.db`, 14 gün, ~400 MB). Eşitleme, link geçişi, güncelleme ve kullanıcının kendi komutları `journal.others` ile ajanın işi sayılmaz. Bilinen sınırlar: Antigravity'de mesaj olayı yok (iki cevap arasında kullanıcının yaptığı da onun işi sayılır); 100.000 dosyadan büyük beyin için uygun değil.
  - Kurulum: `install/swap.py` önce bütün hedefleri dener, sonra yazar, hata olursa geri alır; `rollback --all` yedeği önce beynin içine (`.btRollback.tmp`) kopyalar, klasörleri iki yeniden adlandırmayla değiştirir, yarım kalanı bir sonraki komut bitirir. `brain.py` güncellemede ilk yazılır (eskisi yeni dosyalarla açılmaz), `version.txt` son. Dosyalar yazılırken eşitleme turu atılmaz.
  - Hook'lar: komut `python -I -c "..."` ile dosya var mı diye bakar, yoksa sessizce çıkar (çıkış kodu 2 Claude'un yazmasını engelliyordu). `.claude/settings.json`, `.codex/hooks.json`, `.agents/hooks.json` kullanıcının da dosyasıdır: yalnız brain'in satırları yerinde değişir (`core/jsonEdit.py`), manifest'te değiller. Bir proje tek beyne bağlıdır.
  - `brain.exe`: `brain.cmd` PowerShell'den gelen `&`, `%` gibi işaretleri bozuyordu. pip'in başlatıcısından kullanıcının bilgisayarında yapılır, repoda yok, eşitlenmez, `path off` siler.
  - Web: reddedilen ekleme sayfada bekler, sekme başına taslak, çakışmada iki metin sorulur; yazmalar `fsUtil.rewrite` ile (araya giren değişikliğin üzerine yazılmaz).
  - Yayın kilidi: `tools/release.py --publish` o commit'in GitHub testleri bitmiş ve yeşil değilse yayımlamaz.
- 0.26.1 (2026-12-23): hata arama turunun bulguları (iki bağımsız inceleme, her bulgu önce tekrarlandı).
  - Eşitleme: bekleyen (açık) dosyaya bu arada yazılan metin, sunucu ilerleyince de kaybolmaz (`tree.switch` `onTop`/`late`). brain'in blokları birleştirmeden önce çıkarılır, sonra tek blok konur (`merge.cutBlocks`). Aynı adı alan iki yeni notun ve resmin ikincisi başka ad alır, bizim yeni metinlerimizdeki bağlantılar yeni ada döner (`tree.sameNames`). Çöp boşaltma commit mesajında gider (`trash emptied: [...]`), diğer makinenin kayıp freni sormaz. Bilinen sınır: görev adı değişince ajanın eski adla `task done` demesi diğer makinenin görevine gidebilir.
  - Undo: `journal.others(brain, ad, rels)` yalnız brain'in gerçekten yazdığı dosyaları brain'e yazar; aynı anda ajanın değiştirdiği ajanın kalır. `undo --apply` her dosyaya yazmadan hemen önce bakar.
  - İkinci bilgisayar: eşitleme yeni sürüm getirince `sync bg code` hook dosyalarını yeniler (`link.afterNewCode`; container'daki yol farklıysa dokunmaz). `rollback` hook satırlarını yedekteki sürümün yazdığı biçime döndürür (`agents.asIn`).
- 0.26.2 (2026-12-23): aynı turun öbür iki incelemesi (web + yakalama; bağlam, görev, kart). Yeni karar: doktorun gizli bilgi taraması değişmemiş notu yeniden okumaz (`%LOCALAPPDATA%\brain\doctor\`), web sağlık kontrolünü ayrı süreçte çalıştırır.
- 0.26.3 (2026-12-23): ikinci hata arama turu (iki inceleme, 12 bulgu). Yeni kararlar: kullanıcının genel git ayarındaki ignore ve attributes dosyaları brain'in sync'inde sayılmaz; plan ve günlük birleştirmede aynı adlı iki başlık üst başlığıyla ayrılır; günlüğe geçen kartın kendi başlıkları iki seviye iner (`####`).
- 0.26.4 (2026-12-23): üçüncü tur (iki inceleme, 7 bulgu). Yeni kararlar: liste maddesinin içindeki kapanmamış kod bloğu Markdown'daki gibi maddeyle biter; birleştirmede notun `# ` başlığı üst başlık sayılmaz; `brain unlink` proje adıyla da çalışır.
- 0.26.5 (2026-12-23): dördüncü tur (iki inceleme, 13 bulgu). Yeni kararlar: plan birleştirmede maddenin altındaki her liste satırı kendi başına bir parçadır; `brain undo` için bağlantı geçişinin (links) yazdığı blok çakışma sayılmaz; arşivlenen projede brain'in kendi blokları yeni yolu gösterir.
- 0.26.6 (2026-12-23): beşinci tur (iki inceleme, 6 bulgu). Bu turdan sonra "gerçek hata" sıradan bir kullanıcının yılda en az bir kez karşılaşacağı hatadır; veri kaybı, sızıntı ve güvenlik açığı ne kadar nadir olursa olsun sayılır (kullanıcı, 2026-12-23). Yeni kararlar: 14 günden eski açık plan maddeleri sessizce kaybolmaz (sayısı oturum başında, kendileri Planlar ekranında; kullanıcı onayladı); yalnızca brain'in kendi bloğu değişen not düzenlenmiş sayılmaz, karşı makinenin silmesi geçerlidir; çakışma kopyaları bağlantı bloklarına ve görev listesine girmez; aramada kesme işaretinden sonraki ek atılır, kendi satırındaki HTML yorumları indekslenmez; "pin" yalnızca 4-12 rakamla şifre sayılır.
- 0.26.7 (2026-12-23): altıncı tur (eşitleme, web ve güvenlik incelemesi). Yeni kararlar: kayıp koruması notları yalnız kullanıcının yazdığı satırlarla karşılaştırır (ön bilgi, brain blokları, şablon başlıkları ve yorumları sayılmaz); yeni bir dosya adı beynin tamamında ve git'in son bildiği listede boş olmalıdır (silinen notun adı hemen yeniden kullanılmaz, yakalanan ikinci `image.jpg` birincinin yerine geçmez); Git LFS filtresi beyinde kapalıdır, dosyanın kendisi gider; `brain undo` sonradan `private/`a taşınan notu geri getirmez ve göstermez; `private/` içindeki dosya adları uyarılarda geçmez; `inbox/` içindeki her şey "dışarıdan gelen metin" sayılır ve `brain search` bunu işaretler. Şifre kontrolünde "pin"den sonra yalnızca rakam ya da küçük-büyük harf, rakam ve simge karışımı şifredir; gerisi çip bacağıdır (ad listesi tutulmaz).
- 0.26.8 (2026-12-23): yedinci tur (eşitleme/undo ve web). Yeni kararlar: kayıp koruması üçüncü kez delindiği için ölçüsü değişti: silinen not, brain'in verdiği adı (tarihli, beyinde tek) ya da yalnız onda bulunan satırların en az yarısı yeni bir notta varsa taşınmıştır; başka notlarda da geçen satır kanıt sayılmaz. Planlar ekranında her kayıt bir kimlik taşır; cevabı kaybolan kayıt aynı kimlikle yeniden gelir ve sunucu ilk isteğin yaptığını günceller (`plans.asMade`). `private/`a giden not `brain undo` ile yalnız `--force` ile döner, metni gösterilmez. Antigravity'nin mesaj olayı olmadığı için son 2 saatte çalışmış oturumu brain komutlarının sahibi sayılabilir.
- 0.26.9 (2026-12-23): sekizinci tur (dört avcı: ikisi Claude, biri Antigravity, biri Codex) ve üç ajanla canlı deneme. Yeni kararlar: kilit dosyası yoksa ve program onu yaratamıyorsa (Codex'in sandbox'ı yalnız projeye yazar) kilitsiz devam edilir; dosya bir kez yaratılınca kaldığı için olmayan kilidi kimse tutmuyordur. Codex'in sandbox'ı beynin veri klasörüne açılmaz (undo kaydı orada; ajan onu bozamasın), bu yüzden `brain undo` sandbox dışında çalışır. Kayıp koruması beynin en üst klasöründeki notları da kapsar (brain'in kendi dosyaları hariç); `-undo` damgalı çöp notun kendisi sayılmaz. Özel nota gidip gitmediği yalnız ad ve boyutla değil, metnin yarısıyla da anlaşılır (karşılaştırılır, yazdırılmaz). Şifre taraması tek tek kalıp yerine biçimle bakar: şifre kelimesi, en çok altı kelime, ayraç, değer.
- 0.26.10 (2026-12-23): dokuzuncu tur (iki Antigravity, bir Codex) ve üç ajanla canlı inbox + undo denemesi. Yeni kararlar: `brain undo` çöpe iki ayrı adla koyar: `<zaman>-undo/` = undo'nun kaldırdığı dosya (gerçekten çöpe gitti), `<zaman>-replaced/` = yerine eskisi konan sürüm (notun kendisi yaşıyor); kayıp koruması ikisini böyle ayırır, tahmin etmez. Çöpteki dosya yalnız kendi yolundaki notun yerine sayılır. 10'dan fazla notun bir anda boşalması da eşitlemeyi durdurur. Karşı tarafta çöpe atılmış not "taşınmış" sayılmaz (aynı şablondan benzer dosyaya düzenleme karışmasın). Birleştirme sonucu yazılınca dosya sayısı denetlenir: git, adı klasörle çakışan dosyayı sessizce düşürüyor. Undo'da bir metnin `private/`ye gittiği, nottan eksilen tek bir satırın orada bulunmasıyla anlaşılır. Kod bloğu kuralı tek yerde: `core/sections.py withoutCode`.
- 0.26.11 (2026-12-23): onuncu tur (iki Antigravity, bir Codex) ve yakalama penceresinin canlı denemesi. Yeni kararlar: web'in okuduğu her metin LF'e çevrilir (`Store.text`, `base.head`); CRLF ve BOM'lu bir beynin bütün çıktıları LF olanla aynı olmalı. Undo, geri getireceği metni `private/`deki bütün metin dosyalarıyla karşılaştırır (yalnız o oturumda değişenlerle değil): satırların yarısı, o oturumda değişen dosyada tek satır yeter. Başka makineden boş gelen notlar da kayıp frenine girer. `--json` çıktısı da `private/` adı vermez.
- 0.26.12 (2026-12-23): on birinci tur (iki Antigravity: biri izin, biri kota yüzünden yarım; bir Codex: gerçek hata yok). `private/` dosya adlarının ajana ulaştığı bütün yollar tek tek tarandı (hook'lar, komutlar, web ekranları). Yeni kararlar: git'in ve sistemin hata metni `fsUtil.hidePrivate()`'ten geçer (`GitError`, `SyncError`, `recordError`); `brain restore` listesi `private/` dosyalarını yalnız sayar; konu karşılaştırmasında ı ile i aynıdır.

**Sıradaki:**
1. İlk release çıktı: v0.23.1 (2026-12-22, demo). Arkadaşlar eski beyni silip bunu kurar; kullanıcı ve arkadaşlar dener, bulunan hatalar yeni sürümlerle düzelir.
2. 1.0.0: her şey istendiği gibi çalışınca. Sonra aktif geliştirme ihtiyaç olana kadar durur.

## Vizyon (uzun vade, 2026-12-09)

brain ileride bir "süper uygulama" olabilir: sunucuda da duran, telefondan, sunucudan ve bilgisayardan sekreter gibi kullanılan bir sistem.
- Bir arayüzle takvim, günler, projeler planlanır.
- Parçalar ayrı servisler gibi düşünülür: beyin veri ve hafızadır; arayüz, takvim ve yakalama ayrı servislerdir.
- Bugünkü kararlar bunu engellememeli: notlar düz Markdown, durum frontmatter'da, araçlar küçük ve ayrı.
