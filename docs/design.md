# brain: Tasarım

*Son güncelleme: 2026-12-24 · Güncel sürüm `VERSION` dosyasında; sürüm sürüm ne değiştiği [CHANGELOG.md](../CHANGELOG.md)'de. Bu dosyada yalnız kararlar, adlandırma, veri biçimi ve yapı durur; yol haritası, aday özellikler ve bilinen hatalar repoda değil, geliştiricinin beyninde (`projects/brainDev/`).*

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
| K9 | Sync: özel GitHub reposu merkez; PC ve sunucu yalnız onunla eşitlenir; sunucuda tam beyin, `brain web` (Cloudflare Tunnel + Access); Drive'a sunucu rclone ile kopyalar. `private/` da eşitlenir. Sunucu işlemlerini kullanıcı yapar, Claude sunucuya bağlanmaz. Eşitleme (0.14.0, kullanıcı 2026-12-21): bir tur = commit, çek, gönder; gönderme ve alma aynı turda, aynı sıklıkta. Modlar `live` (varsayılan, dakikada bir), `interval` (N dk, varsayılan 15), `manual`; ileride `push` (sunucudan "değişti" haberi). Turları ayrı bir arka plan servisi atar; güvenlik görevi 4 saatte bir. Bir makine 4 saattir eşitlemediyse, üst üste 3 tur başarısızsa ya da Drive yedeği eskiyse uyarı. Birleştirme (`sync/merge.py`): plan ve günlük madde madde, diğer notlar satır satır. Git beynin dosyalarına kendisi hiç dokunmaz (0.25.0, `sync/tree.py`): birleştirme git'in nesne deposunda yapılır, dosyalar sonra tek tek yerine konur, konamayan (açık dosya) `.git/brain/applying.json` listesinde bekler; `git rebase` yok. Gönderilmesi denenip cevabı gelmeyen commit, sunucuya yeniden sorulana kadar değiştirilmez, yenisi üstüne konur (0.28.0, `refs/brainTried/main`): sunucu onu almış olabilir. Sonraki tur önce sorar; almamışsa commit yeniden yapılır (hiç geçmeyen büyük dosya geçmişten çıkabilsin). Hiç gönderim yapılmamışsa ilk commit de yeniden yapılır (0.28.1); kullanıcının kendi git geçmişine dokunulmaz. Metin olmayan dosyaların satır sonları değişmez (0.28.1, `tree.BINARY`): kural her makinenin `.git/info/attributes` dosyasında, çünkü o, içteki `.gitattributes`'leri ezer; kullanıcının dosyasına dokunulmaz. Kayıp freni (`sync/guard.py`, kullanıcı 2026-12-22): çöpe atılmadan kaybolan 10'a kadar notun kopyası çöpe, daha çoğu eşitlemeyi durdurur. Git turu başarısız olsa da Drive yedeği alınır. Drive her gün 04:00, başarısızsa saatte bir; neden başarısız olduğu diğer makinelere yalnız bir anahtar kelimeyle gider (`drive.REASONS`), rclone'un metni not adı içerebilir. |
| K10 | Önce en sade çalışan sürüm; yeni özellik yalnız gerçek ihtiyaçta. |
| K11 | Not ve hafıza içeriği yalnız İngilizce (Türkçe arama, çeviri yok; K22). Türkçe kaynaklar orijinal dilinde saklanır. |
| K12 | Bu bilgisayara bağlı hiçbir şey yok: her yol parametre ya da ortamdan, değiştirilebilir varsayılanla. Belgelerdeki `C:\LyeusV\...` yolları örnektir. |
| K14 | 2026-12-22 (kullanıcı): repo public (GitHub `LyeusV/brainDev`, geçmişi temiz yeniden açıldı); beyinler yeni sürümü GitHub release'inden alır, release yayınlanmadan kimseye gitmez. Lisans: MIT (`LICENSE`, kullanıcı 2026-12-22). Önceki karar: proje yayımlanmaz, başka projelerden kod atıfsız alınabilir; public olunca bu geçerli değil. |
| K15 | Test için gerçek ajanlar (`claude -p`, `codex exec`, `agy -p`) test beyinlerinde ya da beyinde çalıştırılır. Çöp kalmaz, her iz kaydedilir; global ayar yazan komut önce sorulur. |
| K16 | Kalite maliyetten önce gelir. |
| K17 | Kalıcı silme yok, yalnız `trash/`. "Sil" denince de trash; kalıcı silme yalnız kullanıcı açıkça "hard delete" derse. Dosya adı önce türü, sonra oluşturulduğu günü söyler (0.15.0, 0.19.0): `note-YYYY-MM-DD`, `private-...`, `task-...`, `capture-...`, `dream-...` (ad doluysa `-HHmm`, sonra `-2`; ad bütün beyinde tek), `plan-YYYY-MM-DD`, `diary-YYYY-MM-DD`, `session-YYYY-MM-DD-HHmm-<ajan>-<oturum>`. Notun ayrı başlığı yok (kullanıcı, 2026-12-22): her ekranda dosya adı görünür, değişmez; yalnız görevin başlığı var (ilk `# ` satırı). Tek dosyalı yerler (`profile.md`, `<p>.md`, `rules.md`) ve eski kullanıcı notları adını korur. Ad kuralı `runtime/core/names.py`. |
| K18 | Anlaşılmayan özellik yok: her özellik tek cümleyle ve maliyetiyle açıklanır; kullanılmayacak özellik eklenmez. |
| K19 | 1.0'da beyin sıfırlanmaz, yalnız güncellenir (kullanıcı, 2026-12-22, şimdilik; 1.0'da duruma göre yeniden bakılır). Yapı ve biçimler sonraki güncellemeleri ucuz tutacak şekilde baştan doğru kurulur. |
| K20 | Çekirdek (hafıza, kayıt, kartlar, doctor, çöp) dışında her özellik tek komutla açılır/kapanır, açılmazsa iz bırakmaz. README'deki "İsteğe bağlı özellikler" tablosunda yazılıdır. |
| K21 | Yakalama penceresi: arka plan dinleyicisi (pythonw, `RegisterHotKey`, Başlangıç kısayolu), pencere görüntüsü WGC, Chromium sekme linki, `Ctrl+F` Recall, İngilizce pencere, başlık beynin adı (`settings.json`, varsayılan "Brain"; 0.11.0), sağ altta "designed by LyeusV", mor tema. |
| K22 | 0.8.0: SQLite FTS5 + BM25 arama, Recall, kodla yazılan `## Related` linkleri (onaysız), `brain undo`, `brain task` + Kanban, `[scope: <proje>]` kurallar. Arka plan ajan kuyruğu yok: inbox yalnız kullanıcı söyleyince işlenir. `extract` 0.24.0'da kalktı (2026-12-22, kullanıcı): sayfa, PDF, DOCX ve resmi ajan kendisi okur; YouTube altyazısı ve ses/video ertelendi. |
| K23 | Sürümler (2026-12-18, kullanıcı): 1.0.0'dan sonra Semantic Versioning, `MAJOR.MINOR.PATCH`. PATCH (1.0.1, 1.0.26): hata düzeltme ve küçük iyileştirme. MINOR (1.1.0): yeni özellik, eski beyinler aynen çalışır; PATCH sıfırlanır. MAJOR (2.0.0): uyumu bozan değişiklik (ör. geçiş gerektiren yeni veri biçimi, kaldırılan komut); MINOR ve PATCH sıfırlanır. Her sürüm commit'i `VERSION`'ı değiştirir. |
| K24 | Güncelleme çöp bırakmaz (2026-12-22, kullanıcı: "release ile değişmiyor, çöp kalıyor ya da çakışıyorsa sistemi bozar"). Güncellenen beyin, aynı sürümden yeni kurulan beyinle dosya dosya aynı olmalı, notlar aynen kalmalı. Denetim `tools/updateCheck.py` (son release etiketinden); `release.py --publish` fark varsa durur. Sistem dosyaları manifest ile silinir; bunun dışında bir şey değişirse (şablon ya da iskelet dosyası, veri biçimi, beyin dışına yazılan iz, ayar adı) aynı sürümde temizlik/geçiş adımı ve testi yazılır. İlk release'ten önceki beyinler desteklenmez (deploy reddeder): `brain delete` + yeni kurulum. |
| K25 | Şifreyi nota yazmak kullanıcının kararıdır (2026-12-23, kullanıcı: "izin verilmeli, burada bilinç kullanıcıda"): Claude'un yazma öncesi şifre engeli kalktı, `?pwd=` içeren toplantı linki şifre sayılmaz. Yer söylenmezse ajan şifreyi `private/`a koyar; doctor (hatırlatma) ve yakalama yalnız haber verir. `private/`: ajan yalnız kullanıcı o notu isterse okur, Claude Code açmadan önce sorar (`permissions.ask`; beyinde Read, Bash, PowerShell; bağlı projede Read). Kullanıcı aynı kuralı `permissions.allow` altına yazarsa sorulmaz. Codex ve Antigravity'de bunun karşılığı yok. |
| K26 | Başlatılan programlar (2026-12-24): brain hiçbir programı bulunduğu klasörden başlatmaz (`core/__init__.py`, `core/programs.py`, `brain.cmd`); `brain.exe` Python'u tam yoluyla başlatır ve Python taşınınca yeniden yapılır. Hook komutlarında tam Python yolu yok (kullanıcı): Python güncellenince ve PowerShell'de boşluklu yolda bozulur. |
| K27 | İnternetsiz okuma (0.30.0, 2026-12-26; 0.32.0'da genişledi, 2026-12-27, kullanıcı): yalnız sunucudaki web'de, cihaz başına, varsayılan kapalı; kapalıyken cihaza hiçbir not ya da dosya yazılmaz. Açıkken bütün dosyalar ve her ekranın son cevabı IndexedDB'de satır satır AES-GCM ile durur (`web/src/lib/box.ts`), anahtar aynı tarayıcıda ve dışarı alınamaz; sınırı: kilidi açık cihazda sayfayı açan okur, ayarlarda yazılı. `GET /api/offline` dosya listesini özetleriyle verir, yalnız değişen satır indirilir. Service worker (`web/src/sw.ts`) kendisi not saklamaz; sunucu cevap vermeyince resimleri bu şifreli kopyadan verir. Kapatmak anahtarı ve kopyayı siler. |
| K28 | Telefonda geri tuşu (0.31.0, 2026-12-27, kullanıcı): 860 px ve altında geçmişte en çok Genel bakış, bir ekran ve açılan notlar durur (`web/src/lib/steps.ts`); ekran değiştirmek adım eklemez. Geniş ekranda her sayfa bir adımdır. Kurulu uygulamada sistem çubuğunun rengi manifestten gelir ve temayla değişmez: iki temada da koyu (`#100E1A`). Panodaki şey 5 dakikadan eskiyse yakalama penceresinde seçili gelmez (`sources.CLIP_FRESH`). |
| K29 | İnternetsiz yazma (0.32.0, 2026-12-27, kullanıcı): bütün değişiklikler tek sırada bekler (`web/src/lib/queue.ts`); her birinin kimliği vardır, sunucu cevapladığı son 20.000 kimliği tutar (`runtime/web/once.py`): cevabı kaybolan bir daha yapılmaz. Her değişiklik üstüne yazıldığı hâlin özetini taşır; o arada değişen şeyin üstüne yazılmaz, sayfada sorulur. Bekleyenin üstüne yapılan değişiklik ona dayanır (`of` ya da yol) ve ondan önce gitmez; reddedilen, kendine dayananları bekletir, ötekileri bekletmez. Ekranlar sunucunun ya da kopyanın verisine bekleyenleri ekleyerek çizilir (`overlay.ts`). Kapalıyken yalnız yeni yazılar bekler (0.31.0'daki gibi). Sınavı: `tests/fuzz/webFuzz.py` (iki telefon, PC, sunucu ve git eşitlemesi aynı anda, kopan bağlantı, kaybolan cevap). |
| K30 | Aç/kapa parçaları (0.33.0, 2026-12-27, kullanıcı): `brain feature on\|off\|list <ad>` (`core/features.py`). Her parça kendi klasöründe (`runtime/<ad>/feature.py`, `web/src/features/<ad>/`); klasörü silinince gerisi derlenir ve çalışır (test). Kapalıyken menüde yok, `/api/...` 404, arka planda iş yok, ajan hook'u yok (cihaz anahtarı tarayıcıda, `brain connect` bağlantısı veri klasöründe kalır: yeniden açınca onaylar geçsin; `brain connect off` ve `brain delete` siler). Seçim ya beynindir (`settings.json`, eşitlenir) ya bu makinenin; ajan hook'ları eşitlemeyle gelen seçimi oturum başında ve eşitleme servisinde izler; okunamayan `settings.json` "kapalı" sayılmaz. `settings.json` anahtar anahtar birleştirilir: bir makinede kapatılan parça, öbür makine başlığı değiştirdi diye geri açılmaz. |
| K31 | Bildirim ve cihazlar (0.33.0, 2026-12-27, kullanıcı): PC sunucuya kendisi bağlanır (`brain connect`), Tailscale yok. Cloudflare service token yalnız `/api/link/`'i açar, not okuyamaz (`web/access.py`, `devices/link.py`); anahtar beynin dışında durur. Web Push boş gider, metni telefon kendi sunucusundan alır (`notify/push.py`, VAPID standart kütüphaneyle: `devices/p256.py`); push yalnız bilinen dört servise gönderilir. Cihazı dışarı alınamayan bir WebCrypto anahtarı tanıtır. Onay sunucunun değil bilgisayarındır: kod terminalde görünür, sayfa yalnız koddan üretilen kanıtı (her denemede yeni bir rastgele sayıyla) yollar, sunucuda duran hiçbir şey onay veremez (sayfanın kendisi yine sunucudan gelir: ele geçirilmiş sunucu kodu çalan bir sayfa gösterebilir); 30 gün kullanılmayan onay biter, 5 yanlış kod 15 dakika kilitler. Ajan hiç beklemez: `notify/sender.py` ayrı süreçte bakar, kullanıcı o bilgisayardaysa susar, internet yoksa sonra yollar. Kayıt 90 gün, sunucunun veri klasöründe. |
| K32 | Panel (0.34.0, 2026-12-27, kullanıcı): her panel `panels/` altında elle de yazılabilen düz bir not; tür notun kendisinden okunur, ayrı veri dosyası yok. Yazımı iki yerde okunur ve değiştirilir (`runtime/panel/text.py`, internetsiz için `web/src/features/panel/text.ts`), ikisi aynı örneklerle sınanır (`web/test/panelCases.json`). Bir değişiklik bütün notu değil tek satırı yollar, aynı başlık altında sayfanın gördüğü kadar aynı satır yoksa reddedilir (başka günün eş satırına dokunulmaz). İşaretler nota değil `panels/done/<ad>-YYYY-MM.md`'ye satır satır yazılır: iki makinede aynı anda atılan işaretler birleşir. Hatırlatmayı sunucu kendi saatiyle verir (`panel/remind.py`). Serbest pencere: CSP `sandbox` ile kökensiz, `default-src 'none'`, `Connection-Allowlist: ()` başlığı (Edge, Chrome) bütün çıkışları kapatır; onu tanımayan tarayıcı için betikler yalnız özetiyle (hash) çalışır, ikinci bir `script-src 'unsafe-inline'` politikası özeti tutan dış betiği de engeller ve her betik WebRTC'yi silerek başlar, çünkü onu CSP kapatmaz; nota erişimi kullanıcı verir, `reads:` değişince yeniden sorulur. Internetsiz pencereyi service worker aynı başlıklarla verir. Eski ya da başka tarayıcıda açık kalanlar: ad sorgusu, `prerender` bağlantısı, Ctrl ile açılan bağlantı; README'de yazılı. |
| K33 | Telefondan ajan (0.35.0, 2026-12-28, kullanıcı): işi web kapsayıcısı değil, ajanın bulunduğu bilgisayardaki bağlayıcı (`agent/connector.py`) başlatır; dışarıdan ona bağlanılmaz, o sunucuya sorar (en çok 25 sn süren istek; Cloudflare 100 sn'de keser). Çalınan giriş ya da service token iş veremesin diye her iş telefondaki dışarı alınamaz anahtarla imzalanır, bilgisayar yalnız orada kodla onaylanmış cihazın işini, yalnız izinli klasörde yapar; dosyanın özeti de imzanın içindedir. Sayfayı sunucu verdiği için ele geçirilmiş bir sunucuya karşı bu yetmez (README söyler). Ajanın değiştirilmemiş kendi komutu çalışır, giriş bilgisine dokunulmaz: Claude `claude -p` (stream-json, izin soruları bizim MCP aracımızla, sorular ve plan PreToolUse hook'uyla; belgesiz `control_request` kullanılmaz), Codex `app-server`, Antigravity `agy acp`. Her tur bir süreç; oturum ajanın kendi kimliğiyle sürer. |
| K34 | Hiçbir şey kaybolmaz, iki kez olmaz (0.35.0): oturumda olanlar bilgisayarda numaralı bir günlüktedir (`agent/journal.py`), asıl odur. Sunucu kopyasını tutar ve son numarasını söyler, telefon kendi numarasından sonrasını ister. Her işin kimliği telefonda üretilir, cevap kaybolursa aynı kimlikle yeniden gider, bilgisayar bir kez yapar; mesaj ajana ancak diske yazıldıktan sonra verilir (yazılamıyorsa 10 saniye beklenir) ve yazılmamış satırın numarası kimseye söylenmez; iş, bilgisayarın "alınanlar" listesinin kimliğini de taşır, liste yok olunca eskiler geçersizdir. Sunucu her şeyini yitirirse bilgisayarlar yeniden doldurur; bilgisayar son satırlarını yitirirse sunucunun numarasından sürer. |
| K35 | Ajan parçası makine kapsamlıdır (hangi bilgisayar iş alır, o bilgisayarda seçilir), sunucunun sayfası `settings.json` içindeki `agentMachines`'ten öğrenir. Root olarak çalışmaz; parolasız sudo'da uyarır, çünkü orada çalışan ajan bütün bilgisayarı değiştirebilir. |
| K36 | Tek özellik listesi (0.37.0, 2026-12-28, kullanıcı): açılıp kapanan her şey `core/parts.py`'de bir kez yazılır (açıklama, durum, düğme ya da komut); Ayarlar, `brain feature list` ve README oradan ya da onunla sınanarak gelir. Baştan açık: `brain` komutu, panel, recall, yeni sürüm haberi. Baştan kapalı: bildirimler, telefondan ajan, eşitleme, yakalama kısayolu. `settings.json` yalnız varsayılandan farklı seçimi tutar; 0.36 ve öncesinden gelen, panelleri olup seçimi yazılmamış beyinde panel kapalı kalır (`deploy.keepOff`). Makineye ait parçalar sayfadan açılmaz. |
| K37 | Temalar (0.36.0-0.37.0, 2026-12-28, kullanıcı): altı renk teması, her birinin açığı ve koyusu, tek yerde (`web/src/lib/colors.ts`); grafik ve editör de oradan boyanır. Okunurluk testle korunur (`colors.test.mts`: metin en az 4,5, vurgu 3 kat karşıtlık); özgün palette yetmeyen renk koyulaştırılır ya da açılır. Tema tarayıcıda durur, eşitlenmez. |
| K38 | Sohbette sıra (0.36.0, 2026-12-28, kullanıcı): mesaj ajan çalışırken sırada bekler ya da "Şimdi gönder" ile süren tura girer (Claude'da girdi akışı, Codex'te `turn/steer`; Antigravity'de yok). Ajan aldığını söyleyene kadar mesaj `handed`'dadır, alınmadan biten turda sıranın başına döner. Durdur yalnız durdurur: bekleyenler tutulur, "Devam et" yalnız adı yazılı mesajları bırakır. 60 saniye ses çıkarmayan ajan söylenir, son mesaj yeniden verilebilir. |
| K39 | Oturum adları ve terminal (0.38.0, 2026-12-28, kullanıcı): ad ajanın kendi verdiğidir; sayfadan başlayan Claude oturumunun adı olmadığı için Claude'un küçük modeline bir kez (en çok iki deneme) sorulur, araçsız ve ayarsız. Elle verilen ad hiç değişmez. `brain sessions` üç ajanın ve sayfanın oturumlarını tek listede gösterir, ajanın kendi komutuyla açar. Kesin model adı ajandan okunur, hiçbir model listesi koda yazılmaz. |
| K40 | Hatırlatmalar ve işaret saati (0.39.0, 2026-12-28, kullanıcı): saat yalnız panelde vardır; plan, görev ve notlara eklenmez. `reminders` türü satırı bir kez, saatinde söyler (saatsiz gün 09:00). İşaret satırı saati taşır: `- 2026-12-27 07:30 Get up (done 07:41)`, başka gün işaretlendiyse tarihiyle; eski saatsiz satırlar okunur. Saat cihazındır, elle düzeltilir; özet, sapma hesabı ya da "sonradan" ayrımı yoktur. Satırın sözü değişince işaret onunla gider, saati değişen hatırlatma yeniden açıktır. |
| K41 | Paylaş menüsü (0.40.0, 2026-12-28, kullanıcı): `share_target` POST'unu service worker karşılar, geleni cihazda tutar (en çok 10 dakika) ve Yakala formunu doldurur; hiçbir şey kendiliğinden gönderilmez, çünkü başka bir site de `/share`'e yollayabilir. Oradan bir ajan oturumunun kutusuna da gider. Yalnız sunucudaki sayfada. |
| K42 | Değişen dosyalar (0.41.0, 2026-12-28, kullanıcı): ajanın söylediğine değil klasöre bakılır: turdan önce ve sonra git ile iki ağaç yazılır, fark oturumun günlüğüne girer (`agent/changes.py`). Kendi geçici deposunda çalışır, projenin `.git/config`'ini okumaz (oraya yazılmış bir filtre komut çalıştırırdı), indeksinin kopyasını alır. İçerideki başka git depoları da aynı sebeple, 20 MB'tan büyük dosyalar ve klasörün altındaki beyinlerin `private/` ve `trash/`'i de dışarıdadır. O sırada başkasının yaptığı değişiklik de görünür, sayfa bunu söyler. |
| K43 | Kullanım ve hazır mesajlar (0.41.0-0.42.0, 2026-12-28, kullanıcı): doluluk ajanın kendisine sorulur (Claude `/usage`, Codex `account/rateLimits/read`), modele sorulmaz, dakikada en çok bir kez. Hazır mesajlar `settings.json` `readyMessages`'tadır; dokununca gider, ekranda bütünü görünmeyen önce kutuya girer: gönderilen, görülmüş olandır. |
| K44 | Sesli okuma ve paylaşma (0.43.0, 2026-12-29, kullanıcı): tarayıcının `speechSynthesis`'i, yalnız `localService` sesle: öbür sesler metni bir şirketin sunucusuna yollar, `private/` notu da okunabilir. Uygun ses yoksa okunmaz, söylenir. Dışarıya Markdown işaretsiz düz metin verilir (`lib/words.ts`). |
| K45 | Not sabitleme (0.44.0, 2026-12-29, kullanıcı): `settings.json` `pinnedNotes`, son sabitlenen başta; notun metnine ve tarihine dokunulmaz (frontmatter olsaydı not "bugün değişti" görünürdü). Taşınan not dosya adından bulunur, ad tekse. Geri al yalnız açık notun o anki yazımıdır; eski sürümler sayfada gösterilmez. |
| K46 | Sohbete dosya (0.45.0, 2026-12-29, kullanıcı): üç ajana da turun MCP sunucusuyla tek araç verilir: `giveFile` (`agent/give.py`, `bridge.py`). Klasöre ajan değil bağlayıcı bakar; dosyanın o anki kopyası alınır, sunucuya parça parça gider, sohbete ancak orada olunca düşer. Sayfada yalnız ilk baytlarından tanınan resim ve PDF açılır, gerisi sadece indirilir. Sunucuda 30 gün, hepsi en çok 2 GB. |
| K47 | Planlarda takvim (0.46.0, 2026-12-29, kullanıcı): tekrarlar tek notta, `plans/repeats.md`; günü gelince günün planına bir kez yazılır (`tasks/repeats.py bring`: sayfanın saati ve oturum başı) ve `checked` ile işaretlenir, yani plandaki madde sıradan bir maddedir, silinince geri gelmez. Eşitleme tekrarı adıyla birleştirir. Bildirim maddenin altındaki `remind: 7 days before` satırıdır, sunucu 09:00'da söyler (`notify/plans.py`). Saat ve çok günlü madde yok. Google Takvim yok. |
| K48 | Rutinler (0.47.0, 2026-12-29, kullanıcı): tanım bir nottur, `routines/<ad>.md`; çalışan ise onaylı cihazın imzaladığı kopyadır (`%LOCALAPPDATA%\brain\agent\<beyin>\routines.json`). Not tek başına hiçbir şey başlatmaz: ajan taslak yazabilir, onay sayfadadır. Saat bağlayıcıda (`connector.py clockwork`), her çalışma kendi oturumudur; kimliği rutin ve saatten türer, yani yeniden başlayınca iki kez olmaz. Soru sorulmaz: seçilmeyen araç reddedilir (`routines.rule`; Claude hook'u, Codex ayarları, Antigravity cevabı). Dosya yazma izni `.brain`, `.claude`, `.codex`, `.agents` ve `.git` içini kapsamaz: oradaki dosyalar kendiliğinden program başlatır (`routines.OWN`; Codex'te yalnız söylenir). Söyleyecek şey yoksa ajan `NOTHING` der, bildirim gitmez. Hazır rutin yok, hak sınırı yok, kapalı bilgisayar uyandırılmaz. |
| K49 | Hak yenilenince devam (0.48.0, 2026-12-29, kullanıcı): `settings.json` `goOnAtReset`, baştan kapalı (`agent/reset.py`). Hakkın bittiği ajanın kendi hatasından anlaşılır (`job.limited`): Claude `rate_limit_event` ya da mesajı, Codex `usageLimitExceeded` (saat `rateLimits/read`), Antigravity "Resets in ...". Sıraya saatli bir mesaj girer; kullanıcı yazarsa düşer. Hiçbir araç kullanmadan yine biten devam tekrarlanmaz. |
| K50 | Telefonda ajan, ikinci tur (0.49.0, 2026-12-29, kullanıcı): çalışırken yazılan mesaj kendiliğinden süren tura girer (K38'deki "sırada bekler" yalnız Antigravity ve `/` komutları için kaldı); sayfa ajan aldığını söyleyene kadar bunu yazar (`handed`). Kaydırma tek yerden (`web/src/lib/swipe.ts`): önce açık ekranın kendi paneli, sonra ana menü. Yeni oturum ajan başına son seçimle başlar, izin modu dahil, hiç sormayan mod da (kullanıcı, 2026-12-29); seçerken bir kez sorulur, kırmızı görünür. Oturum araması konuşulanlara da sunucuda bakar (`agent/panel.py find`), dizin tutulmaz. |
| K51 | Sayfanın dışında sürdürülen oturum (0.49.1, 2026-12-29, kullanıcı): sayfa ajanın kaydını canlı okumaz, kendi günlüğünü tutar (K33); dışarıda söylenen o günlüğe eklenir (`agent/follow.py`). İşaret, ajanın kendi dosyasının değişmesidir. Claude'un her satırı hangi programın yazdığını söyler (`entrypoint`), kalınan bayttan okunur; Codex ve Antigravity söylemez, bütün konuşma istenir ve sayfanın bildiği kısım kullanıcının mesajlarıyla bulunur, bulunamazsa iki kez göstermektense hiç eklenmez. Yalnız mesaj ve cevaplar gelir, adımlar gelmez. Sonradan bulunan eski mesaj (0.49.2) günlüğün sonuna yazılır, ama hangi numaradan sonra geldiğini taşır (`place`), sayfa onu oraya koyar: numaralar sunucuda ve telefonda da durduğu için araya yazılmaz. |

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
- `templates/`, `private/` (kullanıcı istemedikçe AI okumaz, aramaz), `trash/` (yalnız kullanıcı boşaltır), `skillsLocal/` (kullanıcının beceri ekleri).
- `settings.json`: beynin ayarları (`title`, `features`, `agentMachines`, `panelReads`, `readyMessages`, `goOnAtReset`); kullanıcının dosyası, eşitlenir, deploy dokunmaz (0.11.0).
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
- `plans/`: `# YYYY-MM-DD`, `## Plan` (`- [ ]`), `## Notes`. Son 14 günün yapılmamış maddeleri oturum başında listelenir, daha eskilerin (en çok 1 yıl) yalnızca sayısı yazılır; Planlar ekranında "Daha eski" altında durur. `plans/repeats.md`: `- monthly, 2027-01-31: Kira ^r1a2b3c` (weekly, monthly, yearly), altında `remind:`, `not on:`, `checked:`.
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
├── install.ps1, install.sh   tek komutluk kurulum (son release'i indirir, kurar, indirdiğini siler); doğrudan main'den çalışır
├── docs/          design.md (bu dosya); oturum günlüğü, yol haritası, adaylar beyinde: projects/brainDev/
├── runtime/       beynin .brain/'ine kurulan Python kodu: brain.py (CLI), hooks/, core/, context/, memory/,
│                  safety/, capture/, trash/, doctor/, clients/, install/, sync/, host/, search/, links/,
│                  undo/, tasks/, web/; açılıp kapanan parçalar: devices/, notify/, panel/, agent/
├── web/           web arayüzünün kaynağı (Svelte); derlenmiş hâli runtime/web/static/
├── template/      boş beyin iskeleti
├── skills/        brain-* becerileri
├── tests/         suite/<özellik>/ (runtime'ı yansıtır), fuzz/ (rastgele testler: eşitleme, birleştirme, geri alma, web, ajanlar), helpers.py
├── CHANGELOG.md   sürümlerde kullanıcı için ne değişti (release metni)
└── tools/         test.py (paralel test), fuzz.py (rastgele test), release.py (release), updateCheck.py (K24), snapshot.ps1 (dış iz kontrolü)
```
