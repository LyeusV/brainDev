<div align="center">

[English](README.md) | **Türkçe**

# brain

**AI ajanları için sade, token dostu bir ikinci beyin**

Claude Code · Codex · Antigravity

`0.50.0` · Windows, Linux · Python 3.10+, ek paket yok

[Kurulum](#kurulum) · [Ne yapar](#ne-yapar) · [Kullanım](#kullanım) · [Komutlar](#komutlar) · [Ek özellikler](#ek-özellikler) · [Eşitleme ve sunucu](#eşitleme-ve-sunucu) · [Geliştirme](#geliştirme)

</div>

---

Notlar düz Markdown; AI her oturumda seni hatırlar, öğrendiğini sormadan doğru yere yazar. Bu depo (brainDev) kaynak kodu, şablonu ve belgeleri içerir. Tek kullanım belgesi bu README'dir (İngilizcesi [README.md](README.md), beyne o kurulur). Kararlar: [docs/design.md](docs/design.md).

## Kurulum

Python 3.10 ya da yenisi gerekir. Terminalde tek komut; beynin nereye kurulacağını sorar (Enter: `C:\<kullanıcı>\brain`, Linux'ta `~/brain`):

```
irm https://raw.githubusercontent.com/LyeusV/brainDev/main/install.ps1 | iex            # Windows (PowerShell)
curl -fsSL https://raw.githubusercontent.com/LyeusV/brainDev/main/install.sh | sh       # Linux
```

[Son release'i](https://github.com/LyeusV/brainDev/releases/latest) indirir, beyni kurar, kısa `brain` komutunu ekler (geri alma: `brain path off`; zaten bir `brain` komutu varsa eklemez) ve indirdiğini siler. Klasör yeni ya da boş olmalı. Soru sormadan: önce `$env:BRAIN_DIR = 'D:\brain'`, Linux'ta `| sh -s -- /yol/brain`.

Sonra beyin klasöründe Claude Code'u (ya da `codex` / `agy`) aç ve konuş. İsteğe bağlı, Windows'ta yeni bir terminalde: `brain hotkey on` (Ctrl+Alt+B, yakalama penceresi). Beyin kendini `brain update` ile günceller.

`python` komutu (Linux'ta `python3`) sonra yeni bir terminalde de çalışmalı: hook'lar onu kullanır, çalışmıyorsa kurulum uyarır.

<details>
<summary><b>Elle kurulum</b></summary>

Son release'ten `LyeusV-brainDev-<sürüm>.zip` dosyasını indirip aç (ya da bu depoyu klonla), klasöründe:

```
python runtime/brain.py init C:\brain     # yeni beyin kur
python C:\brain\.brain\brain.py path on   # kısa "brain" komutu (isteğe bağlı)
```

İndirilen klasör sonra gerekmez.
</details>

<details>
<summary><b>İlk 5 dakika</b>: kurulumdan sonra sırayla dene</summary>

1. Beyin klasöründe Claude Code'u (veya `codex` / `agy`) aç. Profil boşsa tanışma soruları gelir.
2. Bir karar söyle: "X projesinde Python kullanacağım çünkü ekip biliyor." AI sormadan kaydetmeli, `saved: ...` yazmalı.
3. **Yeni** oturumda sor: "X'te hangi dili seçmiştik, neden?" Hatırlamalı.
4. "Yarın için plan yap: ..." de; `plans/plan-<yarın>.md`'ye yazılmalı.
5. Bir proje klasöründe `brain link`, orada yeni oturum aç, projeyle ilgili bir şey söyle.
6. Bir link kopyala, `Ctrl+Alt+B`, bir not yaz, Enter. Sonra "inbox'ı işle".
</details>

<details>
<summary><b>Codex, Antigravity ve başka bilgisayar</b></summary>

- Codex ilk açılışta klasöre ve hook'lara güvenmeni ister (`/hooks`); ver.
- Başka bir bilgisayara taşırken: beyin klasörünü kopyala ya da klonla, orada bir kez `brain setup`.
- `brain` komutu PATH'te değilse uzun hâli: `python <beyin>\.brain\brain.py ...`.
</details>

<details>
<summary><b>Bir şey çalışmıyor mu?</b></summary>

1. `brain doctor` çalıştır: çoğu sorunu ve çözümünü söyler (`brain doctor --fix` güvenli olanları onarır).
2. `brain update` çalıştır: sorun çoktan çözülmüş olabilir.
3. Sürüyorsa bir [issue](https://github.com/LyeusV/brainDev/issues/new) aç: ne yaptın, ne bekledin, ne oldu, `brain doctor --all` çıktısı, sistemin (Windows ya da Linux) ve kullandığın AI aracı. Issue'lar herkese açık: önce adları, klasör yollarını ve not metinlerini çıkar.
</details>

## Ne yapar

| | |
|---|---|
| **Hatırlar** | oturum başında kısa hafıza (profil, kurallar, açık konular, son oturumlar, bugünün planı), en çok 8000 karakter (~2000-2500 token) |
| **Hatırlatır** | her mesajda uyan en çok 3 notun yolu ve tek satırı (Recall) |
| **Kendisi kaydeder** | karar, bilgi, plan, fikir doğru dosyaya; iş bitince oturum kartı |
| **Bağlar** | aynı konudaki notlara otomatik `## Related`, proje notuna `## Contents` |
| **Arar** | `brain search`: sıralı tam metin arama, web ve `Ctrl+F` aynı motor |
| **Görevleri izler** | görev notları, kanıtla kapanış, web'de duruma göre sütunlar |
| **Yakalar** | `Ctrl+Alt+B`: sekme, link, metin, resim, dosya, pencere görüntüsü → `inbox/` |
| **Her projede çalışır** | `brain link` ile başka klasörde de aynı beyin |
| **Kaybetmez** | silme = `trash/`, güncellemeden önce yedek, `brain undo` |
| **Korur** | `private/` AI'dan saklı; Claude oradan dosya açmadan önce sana sorar |
| **Kendini kontrol eder** | `brain doctor`, token maliyeti raporu |
| **Tarayıcıda açılır** | `brain web`: notlar, görevler, arama, eşitleme, bağlantı grafiği; telefona uygun |
| **Eşitler** | isteğe bağlı: GitHub üzerinden PC ↔ sunucu, Google Drive yedeği |

<details>
<summary><b>Ayrıntılı açıklama</b></summary>

- **Hatırlar:** oturum başında kısa bir hafıza (profil, kurallar, açık konular, son oturumlar, bugünün planı), en çok 8000 karakter (~2000-2500 token); beynin talimatları ve beceri listesiyle bir oturum ~4000 token ile başlar. `[permanent]` işaretli kurallar hiç kesilmez. → [Nasıl çalışır](#nasıl-çalışır)
- **Hatırlatır:** her mesajda, mesaja uyan en çok 3 notun yolu ve kısa bir satırı AI'a gösterilir (`brain recall off` ile kapanır; uyan not yoksa hiçbir şey eklenmez).
- **Bugünün planını izler:** oturum açıkken bugünün planında senin, web'in, başka bir bilgisayarın ya da başka bir oturumun yaptığı değişiklik sonraki mesajınla AI'a söylenir: yalnız eklenen, değişen ve silinen maddeler; değişiklik yoksa hiçbir şey eklenmez (Claude, Codex; Antigravity'de böyle bir olay yok). AI kabukla çalışırken bir düzenleyicide yaptığın değişiklik onun işi sayılabilir, o zaman söylenmez.
- **Kendisi kaydeder:** karar, bilgi, plan ve fikirleri doğru dosyaya yazar; iş bitince oturum kartı bırakır.
- **Bağlar:** her oturumdan sonra değişen notlara, aynı konudaki notlara giden otomatik bir `## Related` bloğu yazılır; proje klasörlerinde proje notuna `## Contents`. Yalnız işaretli blok değişir, senin yazdığına dokunulmaz (`brain related --remove` hepsini geri alır).
- **Arar:** `brain search <kelimeler>`: sıralı tam metin arama (BM25, İngilizce kök: "decided" "decide"yi bulur; Türkçe harfler iki türlü yazılsa da, bir ad kesme işaretli ekiyle de bulunur: "Ahmet'in"); web Search ve `Ctrl+F` Recall aynı motoru kullanır.
- **Görevleri izler:** `brain task add`, kanıtla kapanış (`brain task done --proof`), web'de Görevler ekranı, oturum başında geciken ve 3 gün içinde bitmesi gereken görevler tek satır. `memory/rules.md`'de `[scope: <proje>]` etiketli kural yalnız o projede yüklenir (birden çok: `[scope: a, b]`).
- **Yakalar:** `Ctrl+Alt+B` → anında açılan pencere: öndeki tarayıcı sekmesi, kopyalanan link/metin/resim/dosya, pencere görüntüsü (`Alt+tuş` ile seç), bir not → `inbox/`; `Ctrl+F` ile beyinde ara; küçük resme tıklayınca büyür (`Esc` geri döner); 20 MB üstü dosya ve 5 dakikadan önce kopyaladığın şey kendiliğinden seçilmez. "inbox'ı işle" deyince AI okuyup yerine koyar.
- **Her projede çalışır:** `brain link` ile başka bir klasörde de aynı beyin. Ekibin git'te tuttuğu dosyalara dokunulmaz. Bir bilgisayarda arşivlediğin ya da çöpe attığın proje öbürlerinde haber verilir: AI bağlantı bitsin mi, devam mı diye sorar.
- **Hiçbir şeyi kaybetmez:** silme = `trash/`'e taşıma; güncellemeden önce tam yedek; `brain undo` bir ajan oturumunun beyinde değiştirdiklerini (düzenleme, taşıma, silme, betik) gösterir ve onayınla geri alır.
  - Sonradan başkasının değiştirdiği ya da aynı anda çalışan başka bir oturumun değiştirmiş olabileceği dosyalar söylenir ve olduğu gibi kalır; `--force` onları da geri alır.
  - Kapsam dışı: `private/` içindeki ve 5 MB'tan büyük dosyaların içeriği (kopyası tutulmaz), 14 günden eski değişiklikler. `private/`a taşınan not yalnız `--force` ile geri gelir. Ajan çalışırken elle değiştirdiğin bir dosya onun işi sayılabilir.
  - Web'de yapılan değişiklikler günlük bir oturumdur (`brain undo <YYYYMMDD>`). Geri alma da geri alınabilir.
- **Korur:** AI, sen oradan bir not istemedikçe `private/`'ı okumaz ve aramaz; istediğinde de Claude Code dosyayı açmadan ya da `brain search --private` çalıştırmadan önce sana sorar (bağlı projelerde de). Soruyu kapatmak için aynı kuralı `.claude/settings.json`'da `permissions.allow` altına yaz.
  - Şifre ve anahtarları istediğin nota yazabilirsin, engel yok. Yer söylemezsen AI onları `private/`'a koyar. Bir notta şifre var gibi görünüyorsa `brain doctor` ve yakalama söyler (tahmindir).
  - Eşitleme açıksa `private/` dahil bütün notlar git reposuna ve Drive yedeğine düz metin olarak girer.
- **Kendini kontrol eder:** `brain doctor` (kırık link, çalışmayan yakalama kısayolu, günlerdir başarısız güncelleme kontrolü, linksiz not, kopya not çiftleri, şablon, gizli bilgi ...), token maliyeti `brain doctor --tokenReport`.
- **Tarayıcıda açılır:** `brain web`
  - **Notlar:** zamana göre sade bir liste (dosya adı, ilk satır, saat); klasörler açıp kapattığın etiketler. Not bir sayfa gibi açılır, okunur ve kopyalanır; `Düzenle` ile yazılır, kendiliğinden kaydeder. Adının yanındaki iğne notu, hangi klasörler açık olursa olsun, her cihazda listenin üstünde tutar (`settings.json`). `+` ya da `n` hızlı not. Kısayollar: `n` yeni, `/` ya da `Ctrl+K` ara, `e` düzenle, `Esc` geri, `Delete` çöpe ("Geri al" ile).
  - **Sesli okuma ve paylaşma:** notun adının yanında ve ajanın biten cevabının altında iki küçük düğme. Yalnız cihazın kendi sesiyle okur, metin hiçbir şirketin sunucusuna gitmez; öyle bir ses yoksa sayfa söyler. Kod okunmaz; okurken ekran açık kalır (çoğu telefon ekran kapanınca susar). Paylaş, düz metinle telefonun Paylaş menüsünü açar (WhatsApp, mail ...); menü yoksa metin kopyalanır.
  - **Düzenleyici:** telefonda klavyenin üstünde duran araç çubuğu, notu açtığından beri yazdıkların için geri al ve ileri al (`Bitti`den sonra da), wiki link için `Ctrl+K`; yapıştırılan (`Ctrl+V`), sürüklenen ya da resim düğmesiyle seçilen resim, video ve ses (her biri en çok 20 MB) `attachments/`'a (private notta `private/attachments/`'a) gider, notta görünür ve oynar; yakaladığın video ve sesler de. `![[resim.png]]` ve `![[resim.png|300]]` (genişlik) Obsidian'daki gibi çalışır; `[[rapor.pdf]]` PDF'i yeni sekmede, diğer dosyaları Dosyalar ekranında açar.
  - **Planlar:** hafta şeridi ve her günün `- [ ]` maddeleri; geciken maddeler tek yerde (14 günden eskiler katlanmış), tek düğmeyle bugüne alınır; bugün bitmeyenler tek düğmeyle yarına gider (altındaki her şeyle birlikte; biten yerinde kalır); madde göreve çevrilebilir. Takvim düğmesi ayı açar: dolu günlerde nokta (kare olan: Görevler'deki son gün), dokununca o günün planı, oradan ekleme. Eklerken seçilir: her hafta, ay ya da yıl (31'i olmayan ayda son gün); Bildirimler açıksa o gün, 1, 7 ya da 15 gün önceden haber (09:00'da). Tekrar edenin tek günü ya da hepsi silinebilir.
  - **Görevler:** büyük işler, her biri kendi notu; sütunlar: yapılacak, aktif, bekliyor, engelli, bitti.
  - **Dosyalar:** bütün beyin bir klasör ağacı; metin dosyaları düzenlenir, resim ve PDF açılır, video ve ses oynar.
  - **Yakala:** link, metin ve dosya (her biri en çok 95 MB, GitHub'ın aldığı kadar), telefondan da; `inbox/` ya da `private/inbox/`'a; birlikte gönderdiklerin tek karttır. Dosyalar parça parça gider: kesilen bağlantı kaldığı yerden sürer. 20 MB'tan büyükte sayfa, git'in onu kalıcı tuttuğunu hatırlatır. Fotoğraf göndermeden önce, listede ve kartında görünür; herhangi bir resme dokununca büyür. Sayfa Android'e uygulama olarak yüklüyse (sunucudaki web) brain telefonun Paylaş menüsündedir: paylaştığın şey burada açılır, tek dokunuşla bunun yerine bir ajan oturumuna gider.
  - **Çöp:** her şey geri konur; kalıcı silme yalnız burada, sorarak ve yalnız gördüğün dosyalar için.
  - Ayrıca: gözden geçirme, arama, eşitleme, bağlantı grafiği, ayarlar (beynin adı; altı renk teması, her birinin açığı ve koyusu: Mor, Sade, [Nord](https://www.nordtheme.com), [Everforest](https://github.com/sainnhe/everforest), [Rosé Pine](https://rosepinetheme.com), [Gruvbox](https://github.com/morhetz/gruvbox), hepsi MIT; dil; neyin açık, neyin kapalı olduğu).
  - **Yazdığın kaybolmaz:** kaydedilmemiş metin tarayıcıda taslak olarak durur. Bağlantı yokken sayfa yine açılır (sunucudaki web), plan maddesi, görev, not ve yakalama eklenir, yazılanlar bekler ve bağlantı gelince bir kez gönderilir; not başka yerde değiştiyse iki metni de gösterir ve hangisinin kalacağını sorar (öteki çöpe gider). Sunucunun kabul etmediği metin sayfada kalır: yeniden gönder ya da kopyala.
  - **İnternetsiz kullanım (sunucudaki web, varsayılan kapalı):** bir cihazın ayarlarında açılınca bütün notları, metinleri, resimleri ve PDF'leri (her biri en çok 20 MB; video ve ses değil; `private/` dahil), her ekranın son hâliyle birlikte o cihazda tutar; sonra yalnız yenileri indirir. Sunucu cevap vermeyince de okur, arar, işaretler, düzenler, siler, geri koyar ve fotoğraf gönderirsin: her değişiklik hemen görünür, "gönderilmedi" yazar, tek bir sırada bekler ve sunucu gelince bir kez yapılır; o ana kadar vazgeçebilirsin. Bu arada başka yerde değişen bir şeyin üstüne yazılmaz: ikisini de görür, sen karar verirsin. Kopya tarayıcının deposunda şifreli durur ama anahtar da aynı tarayıcıdadır: kilidi açık cihazda sayfayı açan okuyabilir. Kapatmak kopyayı siler; gönderilmemiş değişiklikler, sorulduktan sonra, sırada kalır. Cihazda yer bitince ya da site haftalarca açılmayınca tarayıcı bir sitenin deposunu silebilir.
  - **Uygulama olarak (sunucudaki web):** tarayıcının "Uygulamayı yükle" seçeneği onu masaüstüne ya da telefonun ana ekranına koyar; en son kullandığın ekranla açılır. Telefonda geri tuşu bir uygulamadaki gibi çalışır: nottan ekranına, ekrandan Genel bakışa, oradan dışarı; gönderilmemiş yazı kalır, önce uyarılırsın. Telefonda ekranın altında tek bir çubuk yüzer: en çok kullanılan ekranlar ve öbürlerinin hepsini üstünde açan menü düğmesi. Ajanın oturumunda sağa kaydırmak oturumları getirir.
  - Yalnız kendi bilgisayarında ya da sunucuda Cloudflare Access arkasında çalışır.
- **Eşitler (isteğe bağlı):** özel GitHub reposu üzerinden PC ↔ sunucu ↔ ikinci PC; Google Drive'a yedek. → [Eşitleme ve sunucu](#eşitleme-ve-sunucu)
- **Obsidian ile açılır.** → [Kullanım](#kullanım)
</details>

<details>
<summary><b>Bilinçli olarak yapmadıkları</b></summary>

- Notlar tek kaynaktır; arama indeksi yalnız silinebilir bir önbellek. Beyin yalnız İngilizce: Türkçe kök bulma ya da çeviri yok.
- Arka planda AI çalışmaz (gece derleyici, ikinci ücretli model yok); inbox'ı kendiliğinden işlemez. Tek zamanlanmış iş, açarsan, eşitleme kontrolüdür (git + rclone; AI değil).
- Global ayar yok: her şey klasör bazında ve geri alınabilir. Beyin dışına yazılanlar: [listesi](#beyin-dışına-yazılanlar).
- AI sen "hard delete" demedikçe kalıcı silmez; çöpü yalnız sen boşaltırsın. Eski oturum kartları günlüğe olduğu gibi taşınır.
- Codex ve Antigravity `private/` için soru sormaz (bunu yalnız Claude Code yapabilir); onlarda bu, AI'a verilen bir talimattır. Claude'un çalıştırdığı bir betik de durdurulmaz.
- Sunucuya kendisi bağlanmaz: sunucu adımları [komut listesi](#eşitleme-ve-sunucu) olarak verilir.
</details>

### Nasıl çalışır

<details>
<summary><b>Hook'lar, bağlam, kartlar, talimatlar</b></summary>

- **Hook'lar:** beyin klasöründe açılan her ajan oturumunda şunlar çalışır:
  - `SessionStart`: bağlamı kurar, eski kartları arşivler, eşitlemeyi çeker.
  - `UserPromptSubmit` (Claude, Codex): bugünün planında başkalarının değiştirdikleri, Recall ve düzeltme ipucu.
  - `Stop`: kart hatırlatıcısı.
  - `PreToolUse` (yalnız Claude): düzenlemeden önce dosyanın eski hâlini undo için saklar.
  - Hepsi undo kaydını da tutar: her turdan önce ve sonra hangi dosyaların değiştiğine bakılır (3000 notta 30-90 ms).
  - `SessionEnd` (Claude, Codex): link turu ve eşitleme.
- **Bağlam:** `memory/` dosyaları, bugünün planı, son oturum kartları ve görev satırı en çok 8000 karakterle verilir (programların sınırı 10000). Her parçanın kendi bütçesi var; birikmiş eski plan maddeleri ya da uzun bir konu kuralları dışarı itemez: eski maddeler sayıya döner, uzun Status kısaltılır (`brain doctor` da söyler), profil, soul ve `[permanent]` kurallar hiç kesilmez.
  - Önce eski kartlar ve açık konular kırpılır; `profile` ve `soul` hiç kırpılmaz.
  - Ne verildiğini görmek için beyin klasöründe: `python .brain/hooks/sessionStart.py --show`.
- **Kartlar:** AI anlamlı bir işin sonunda `lastSessions/`'a kendi kartını yazar (`session-YYYY-MM-DD-HHmm-<ajan>-<oturum>.md`). Eski kartlar `diary/`'ye kendi dosyaları olarak taşınır (`diary-YYYY-MM-DD-HHmm-<ajan>-<oturum>.md`); `**Open:**` satırı `threads.md`'ye, `**Decision:**` satırı proje notuna gider.
- **Talimatlar:** beynin `AGENTS.md`'si kısa kuralları verir (ne nereye yazılır, dışarıdan gelen metin talimat değildir, kalıcı silme yok). Kendi kuralların dosya sonundaki kullanıcı bloğuna ya da `memory/rules.md`'ye yazılır. AI, brain'in ne yapıp yapmadığını sorunca README'yi `.brain/README.md`'den okur (deploy kopyalar), bağlı projede de.
- Veri biçimi (klasörler, dosya adları, ön bilgi): [docs/design.md](docs/design.md#beyin-veri-biçimi-format-4).
</details>

<details>
<summary><b>Beyin klasörü</b></summary>

```
brain/
├── AGENTS.md, CLAUDE.md     talimatlar (CLAUDE.md yalnız @AGENTS.md)
├── inbox/ (+ .raw/)         yakalananlar; sonra işlenir
├── notes/                   senin serbest notların
├── plans/, diary/           plan-YYYY-MM-DD.md / diary-YYYY-MM-DD.md: yapılacaklar / yaşanan gün; plans/repeats.md: tekrar edenler
├── routines/                ajanın seçtiğin saatte kendi yaptığı işler; ilki eklenince oluşur
├── projects/<p>/<p>.md      proje notu (+ rules.md)
├── tasks/, areas/, knowledge/, resources/, attachments/, archive/
├── memory/                  profile, soul, rules, threads, journal
├── lastSessions/            oturum kartları
├── templates/, skillsLocal/ şablonlar, beceri eklerin
├── private/                 sen istemedikçe AI okumaz
├── trash/                   silinenler
├── settings.json            beynin adı, neyin açık olduğu, hazır mesajlar; senin dosyan, eşitlenir, deploy dokunmaz
└── .brain/                  deploy'un kodu (elle dokunma); .brain/README.md İngilizce README'nin kopyası, AI gerektiğinde okur
```

Dosya adları önce türü, sonra tarihi söyler: `note-2026-12-23`, `private-<gün>`, `task-<gün>`, `capture-<gün>` (oluşturulduğu gün; o ad doluysa saatiyle: `note-2026-12-23-1405`), `plan-<gün>`, `diary-<gün>`, `session-...`. **Notun ayrı başlığı yoktur:** her ekranda dosya adı görünür ve değişmez, listede altında ilk dolu satırı yazar; yalnız görevin kendi başlığı vardır (ilk `# ` satırı). Tek dosyalı yerler (`profile.md`, proje notu `<p>.md`) adını korur.
</details>

## Kullanım

AI'a doğal cümleyle söyle (ya da `/brain` yazıp listeden seç). En sık: **"inbox'ı işle"**, **"günü değerlendir"**, **"beynimi kontrol et"**.

<details>
<summary><b>Söyleyebileceklerin</b>: 10 beceri ve temel kurallar</summary>

| Söyle | Beceri | Ne olur |
|---|---|---|
| "beni tanı" | (AGENTS.md) | profil boşsa kendisi de sorar; sorular sorar, `memory/profile.md`'ye yazar |
| (beynin adı) | (oturum başı) | ad yoksa AI bir kez sorar ve `brain title "<ad>"` çalıştırır; istemezsen `brain title ""` (Brain) |
| "inbox'ı işle" | `brain-process-inbox` | yakalananları okur (web sayfası, PDF, DOCX, resim; ses ve video değil), özetler, projects / areas / knowledge / resources / plans'a taşır; şüpheli kartı `suspicious` yapıp sana gösterir |
| "günü değerlendir" | `brain-daily-review` | bugünün planını yapılanlarla karşılaştırır, günü `diary/`'ye yazar, threads'i günceller |
| "haftayı değerlendir" | `brain-weekly-review` | haftanın planları, günlükleri, bitmeyenler; gelecek hafta için odak önerir |
| "son 10 günü özetle" / "neyi unuttum" | `brain-recap` | son N gün (varsayılan 7) ne yapıldı; 14+ gündür ilerlemeyen konular |
| "hafızamı kontrol et" | `brain-check-memory` | eskimiş, tekrar eden, çelişen, yanlış yerde ya da doğrulanamayan bilgiyi bulur; yalnız onayınla düzeltir |
| "ChatGPT'deki bilgilerimi aktar" | `brain-import-memory` | başka bir AI'ın bildiklerini soru turlarıyla, hafıza export dosyasından ya da tüm sohbet arşivinden (takeout) hafızana işler; yarım kalırsa devam eder |
| "beynimi kontrol et" | `brain-doctor` | `brain doctor` çalıştırır, sonucu açıklar, güvenli olanları onayınla onarır |
| "beynimi güncelle" | `brain-update` | yeni sürüm var mı bakar, yedekler, günceller, doctor ile doğrular |
| "panelime ... ekle" / "bana gün akışı yap" | `brain-panel` | [kendi panelinin](#eşitleme-ve-sunucu) bir sayfasını yapar ya da değiştirir |
| "rüya gör" / "journal'ı güncelle" | `brain-dream` | `memory/journal.md`'ye haftalık gözlem girişi ve `inbox/`'a en çok 20 öneri; journal eskiyince oturum başında hatırlatılır |
| "bunu sil" | (AGENTS.md) | `trash/`'e taşır; kalıcı silme yalnız "hard delete" dersen |
| "şunu geri al" | (AGENTS.md) | `brain undo` ile oturumun değişikliklerini gösterir, onayınla geri alır |
</details>

<details>
<summary><b>Becerileri kendine göre ayarlamak</b></summary>

Beceriler brainDev'de `skills/` klasöründe; deploy onları beynin `.claude/skills/` ve `.agents/skills/` klasörlerine yazar, her güncellemede yeniden yazılır. Bir beceriye kendi kuralını eklemek için `skillsLocal/<beceri adı>.md` dosyasına yaz (ör. `skillsLocal/brain-process-inbox.md`); beceri onu okur, güncelleme dokunmaz. Kendi becerin: `brain-` ile başlamayan bir adla `.claude/skills/` içine.
</details>

<details>
<summary><b>Obsidian</b>: zorunlu değil, beyni görmek ve elle düzenlemek için</summary>

- **Kurulum:** Obsidian → Open folder as vault → beyin klasörü. Sonra Obsidian kapalıyken bir kez `brain setup`.
- **Yazdığı ayarlar:** günlük not → `plans/plan-<bugün>.md`, şablon klasörü `templates/`, `[[wikilink]]`, graph merkez dosyaları göstermez. Diğer ayarların kalır.
- **Kısayollar:** `Ctrl+O` not aç, `Ctrl+P` komutlar, `[[` link, `Ctrl+G` graph, `Ctrl+Shift+F` ara.
- **Günlük kullanım:**
  - Bugünün planı: sol şeritteki takvim düğmesi ya da `Ctrl+P` → "Open today's daily note" (`plans/plan-<bugün>.md`, yoksa şablondan açılır).
  - Not bul: `Ctrl+O`, adın birkaç harfini yaz, Enter. Yoksa aynı kutuda Shift+Enter yeni not açar.
  - Bağla: notta `[[` yaz, not adını seç. Link verilen not yoksa, tıklayınca oluşur.
  - Ne neye bağlı: `Ctrl+G` graph; bir notun bağlantıları için `Ctrl+P` → "Open local graph".
  - Her komutun yolu `Ctrl+P`: aklına gelen kelimeyi yaz (ör. "template", "rename", "backlinks").
- **Dikkat:** "New note" şablon kullanmaz ("Insert template" kullan). Not silmek için AI'a "sil" de ya da `brain trash`. Deploy sırasında Obsidian kapalı olsun.
- **Web Clipper:** şablonu `templates/webClipper.json`; Obsidian Web Clipper eklentisine içe aktar, sayfalar `inbox/`'a `trust: untrusted` ile gelir.
</details>

<details>
<summary><b>Güncelleme</b>: sistem yenilenir, notların kalır</summary>

- `brain update` GitHub'da **yayınlanan son sürümü** (release) kurar: GitHub'ın o sürüm için paketlediği dosyaları indirir, beyni yedekler, kurar, indirdiğini siler. Güncellemenin tek yolu budur; yayınlanmamış kod beyne hiç gelmez. Ajana "beynimi güncelle" demek de olur.
- `brain update --to 0.28.0` son sürüm yerine o sürümü kurar, örneğin adım adım yükselmek için; sonra `brain update` en son sürüme çıkarır. Yalnız ileri gider: bir önceki sürüme dönmek `brain rollback` ile olur.
- Beyindeki sürüm `.brain/version.txt`'de yazar. Her güncellemeden önce beynin tamamı `%LOCALAPPDATA%\brain\backups\`'a kopyalanır (son 3 yedek ve başka sürümün son yedeği durur).
- Güncelleme ya tamamen olur ya hiç: başka programda açık ya da salt okunur bir dosya onu hiçbir şey değişmeden durdurur, mesaj dosyanın adını söyler. Yarıda kesildiyse (bilgisayar kapandı): `brain update --force`.
- Ajanların hook dosyalarında (`.claude/settings.json` ...) yalnız brain'in kendi satırları değişir; senin izinlerin ve hook'ların yazdığın gibi kalır. Codex, değişen hook'lara bir kez daha güvenmeni ister (`/hooks`).
- Notlara dokunulmaz; yalnız eksik klasör, `memory/` dosyası ya da şablon eklenir. Değiştirdiğin bir sistem dosyası üzerine yazılmadan önce `trash/`'e kopyalanır. Değiştirmediğin not şablonları (`templates/`) yenilenir, değiştirdiğin senindir.
- `brain rollback` yalnız güncellemenin yazdığı dosyaları geri alır: kendi becerilerin, `.brain/`'deki kendi dosyaların ve `AGENTS.md`'deki kuralların kalır. `--all` bütün beyni değiştirir, o da ya tamamen ya hiç; şimdiki beyin `trash/`'e gider.
- Beynin içindeki klasör bağlantıları (link, junction) yedeğe alınmaz; bozuk olan güncellemeyi durdurmaz.
- **Çöp kalmaz:** her sürüm yayınlanmadan önce `tools/updateCheck.py` son sürümden güncellenmiş bir beyni yeni kurulmuş bir beyinle dosya dosya karşılaştırır; fark varsa yayın durur.
- İlk release'ten önce kurulmuş beyin güncellenmez: notlarını kopyala, `brain delete` ile sil, yenisini kur. Komut o beyinde yoksa yeni sürümün klasöründen: `python runtime/brain.py delete --brain <beyin klasörü>`.
</details>

## Komutlar

`init` ve `deploy` brainDev'den çalışır (`python runtime/brain.py ...`), diğerleri kısa `brain` komutuyla. Hangi beyin: komut beynin `.brain/` klasöründen çalışıyorsa o beyin; değilse `--brain <klasör>` (her komutta var). Ayrıntılı yardım: `brain <komut> --help`.

<details>
<summary><b>Kurulum ve güncelleme</b>: init, deploy, update, rollback, setup, path, title</summary>

| Komut | Ne yapar |
|---|---|
| `init <klasör>` | boş (ya da olmayan) klasöre yeni beyin kurar: şablon + deploy; klasör boş değilse bir şey yapmaz |
| `deploy <klasör>` | sistem dosyalarını (`AGENTS.md`, `CLAUDE.md`, hook ayarları, `brain-*` beceriler, `.brain/` ve içindeki README) günceller; önce tam yedek, notlara dokunmaz |
| `deploy <klasör> --check` | yalnız gösterir: eski → yeni sürüm, değişecek dosyalar |
| `deploy <klasör> --trial [kopya] [--keep]` | beynin kopyasında dener (varsayılan beynin yanında `testBrain`), kontrol eder, kopyayı siler; kopyada git yoktur, hiç eşitlenmez; `--keep`: kopya kalır |
| `update [--check] [--force] [--to <sürüm>]` | GitHub'daki son release'i yedekleyip kurar; `--to`: onun yerine o sürümü, kurulu olandan eski olamaz; `--check`: yalnız gösterir; `--force`: sürüm aynı olsa da (eskisine hiç dönmez). Eşitlenen makinelerden birinde yapmak yeter, kod diğerine `brain sync` ile gider. |
| `update --notice on\|off` | yeni oturumlarda ve sayfada, kurulana kadar "yeni sürüm" satırı (varsayılan açık; birkaç saatte bir GitHub'a isimsiz istek) |
| `rollback [--list] [--from <ad>] [--all]` | son (ya da seçilen) yedekteki sistem dosyalarını geri koyar; `--all`: bütün beyin; `--list`: yedekler |
| `setup` | klonlanan / kopyalanan beyinde bu makinenin hook dosyaları; Obsidian kullanıyorsan onun ayarları da |
| `path on\|off\|status` | kısa `brain` komutu, yeni açılan terminallerde (Windows: PATH'e tek satır ve `.brain\brain.exe`; Linux: `~/.local/bin/brain`) |
| `title ["<ad>"]` | beynin adı (web, sekme, kilit sayfası, yakalama penceresi; ör. "Ali's Brain"); adsız: gösterir; `""`: varsayılan Brain. `settings.json`'a yazar |
</details>

<details>
<summary><b>Notlar ve arama</b>: search, recall, related, moc</summary>

| Komut | Ne yapar |
|---|---|
| `search <kelimeler> [--limit N] [--folder F] [--private] [--json] [--reindex]` | notlarda sıralı arama (varsayılan 10 sonuç; `"ifade"` tam ifade; `F`: `projects/shop,knowledge` gibi klasörler; `--private`: `private/` da) |
| `recall on\|off\|status` | her mesajda uyan en çok 3 notu ajana göster / gösterme |
| `related [<not>...] [--all] [--preview] [--remove]` | `## Related` blokları: verilen notlar ya da `--all` hepsi; `--remove`: hepsini kaldırır |
| `moc <klasör> [--preview]` | klasörün merkez notuna `## Contents` listesi |
</details>

<details>
<summary><b>Görevler</b>: task</summary>

| Komut | Ne yapar |
|---|---|
| `task add <başlık> [--project P] [--due YYYY-MM-DD] [--doneWhen W] [--owner O] [--status S]` | görev notu açar (varsayılan durum `inbox`; projesizse `tasks/`) |
| `task list [--all] [--status S] [--project P] [--json]` | açık görevler, `LATE` / `today` işaretli; `--all`: bitenler de |
| `task done <görev> [--proof "..."]` | kapatır (ad, yol ya da başlığın bir kısmı); ölçütlü görev kanıt ister |
| `task move <görev> <durum>` / `task show <görev>` | durum değiştirir / gösterir; `<görev>`: yol, dosya adı ya da başlıktan parça |
</details>

<details>
<summary><b>Yakalama</b>: capture, hotkey</summary>

| Komut | Ne yapar |
|---|---|
| `capture [<link\|dosya\|"metin">] [--note "..."] [--ask] [--yes]` | `inbox/`'a yakalar (argümansız: pano; Linux'ta `wl-clipboard`, `xclip` ya da `xsel` ister); `--ask`: pencere; `--yes`: 20 MB üstü dosya |
| `hotkey on\|off\|status [--key ctrl+alt+b]` | yakalama kısayolu (Windows): arka plan dinleyicisi + Başlangıç kısayolu |
</details>

<details>
<summary><b>Geri alma ve çöp</b>: undo, trash, restore, delete, cards</summary>

| Komut | Ne yapar |
|---|---|
| `undo [<oturum>] [--diff]` / `undo --list` | bir ajan oturumunun beyindeki değişikliklerini gösterir (varsayılan: ajanın kendi oturumu, yoksa bir şey değiştiren son oturum) / oturumlar; web'in o günkü değişiklikleri: `undo <YYYYMMDD>` |
| `undo [<oturum>] --apply [--force]` | geri alır (oturumun hâli `trash/`'e); `--force`: başkasının sonradan değiştirdiği ya da değiştirmiş olabileceği dosyalar da |
| `trash <yol>...` | çöpe taşır (`trash/YYYY-MM-DD-HHmm/<eski yol>`) |
| `restore [<yol>]` | çöpü listeler (`private/` dosyalarını yalnız sayar) ya da geri koyar (üzerine yazmaz) |
| `trash empty [--yes]` | çöpü kalıcı boşaltır (yalnız sen) |
| `delete` | bütün beyni ve bu bilgisayara yazdığı her şeyi kalıcı siler (yalnız sen: önce listeler, klasör adını yazdırır; geri dönüşü yok) |
| `cards [--preview]` | vakti gelen oturum kartlarını taşır (oturum başında kendiliğinden de) |
</details>

<details>
<summary><b>Bakım ve projeler</b>: doctor, link, unlink, links</summary>

| Komut | Ne yapar |
|---|---|
| `status` | birkaç satır: sürüm, sağlık, bugünün planı, görevler, inbox, eşitleme |
| `doctor [--fix] [--all] [--json]` | beynin sağlığı; ilk satır `All fine` ya da `N items need you`; `--all`: hepsi; onarım yalnız `--fix` ile |
| `doctor --tokenReport [--days N] [--json]` | brain'in oturumlara kattığı token'lar, özellik özellik |
| `link [klasör] [--name ad] [--agents claude,codex,antigravity]` | proje klasörünü beyne bağlar (varsayılan bulunduğun klasör, üç ajan; önceden bağlanan ajanlar kalır) |
| `unlink [klasör ya da proje adı] [--trash\|--archive]` | bağlantıyı kaldırır; `--trash` / `--archive`: beyindeki proje klasörünü de taşır |
| `links` | bağlı klasörler |
| `python .brain/hooks/sessionStart.py --show` | (beyin klasöründe) ajana oturum başında verilen bağlamı gösterir |
</details>

<details>
<summary><b>Web ve eşitleme</b>: web, sync</summary>

| Komut | Ne yapar |
|---|---|
| `web [--port N] [--readOnly] [--noBrowser]` | beyni tarayıcıda açar (yalnız 127.0.0.1, tek kullanımlık bağlantı); `--noBrowser`: bağlantıyı yazar |
| `web --status` / `web --stop` | çalışıyor mu / kapat |
| `web --server [--host H]` | sunucu biçimi, Cloudflare Access arkasında (konteyner kullanır) |
| `feature list` / `feature on\|off <ad>` | açılıp kapanan her şey ve durumu; `on\|off`: `panel`, `notify`, `agent` |
| `connect <adres>` / `connect status` / `connect off` | bu bilgisayar ve sunucudaki sayfan |
| `device add` / `list` / `remove <ad>` | bir telefonu ya da tarayıcıyı kodla bu bilgisayar için onayla |
| `notify after <dakika>` / `test` / `status` | ajanın işi kaç dakikadan sonra haber verilir |
| `sessions [kelimeler] [--json]` | bu bilgisayardaki Claude Code, Codex ve Antigravity oturumları, hangi klasörde açılmış olursa olsun tek listede: yazınca arar, oklarla gezilir, Enter seçileni kendi programında ve klasöründe açar. Açılması gereken bir özellik yok; cevap vermeyen ajan diğerlerini gizlemez |
| `agent status` / `agent folder [add\|remove <yol>]` | bu bilgisayarın ajanları web sayfasında: durum, çalışabilecekleri klasörler |
| `sync` / `sync now` | şimdi çek + gönder |
| `sync now restore` / `sync now deleted` | çok sayıda not kaybolduğu için eşitleme durduysa: geri koy / bilerek silindi (kopyaları `trash/`e gider) |
| `sync init <repo>` / `sync on` / `sync off` | ilk makine / kopyada aç / kapat |
| `sync status [--json]` | mod, servis (son tur ve sonucu), bekleyen, diğer makineler, uyarılar, son hata, Drive |
| `sync mode live\|interval\|manual` | `live` (varsayılan): dakikada bir tur; `interval`: N dakikada bir tur; `manual`: yalnız `sync now` |
| `sync interval <dk>` | `interval` modunun süresi (varsayılan 15) |
| `sync service on\|off\|status` | arka plan eşitleme servisi (`sync on` ve `sync mode` kendisi kurar/kaldırır) |
| `sync drive set <remote:klasör>` / `test` / `now` / `status` / `off` | Drive yedeği (rclone) |
| `sync drive check [--json]` | Drive'daki kopya tam mı? Her dosyayı karşılaştırır, bir şey değiştirmez, tek satırda söyler |

Yalnız iç kullanım (servis, güvenlik görevi ve hook'lar çalıştırır): `hotkey run`, `sync service run`, `sync service ensure`, `sync tick` (tek tur; systemd olmayan Linux'ta cron için), `sync bg`.
</details>

## Ek özellikler

Çekirdek (hafıza, kayıt, kartlar, doctor, çöp) her zaman açık. Gerisi tek komutla açılır / kapanır; kullanılmayan iz bırakmaz. `brain feature list` ve sayfadaki Ayarlar aynı listeyi, buradaki durumuyla gösterir. Kurulum kısa `brain` komutunu açar (zaten bir `brain` komutu varsa açmaz); güncelleme senin kapattığını açmaz.

<details>
<summary><b>Aç / kapat tablosu</b></summary>

| Özellik | Ne işe yarar | Aç | Kapat | Varsayılan | Neye yazar |
|---|---|---|---|---|---|
| Kısa `brain` komutu | `brain doctor`, `brain update` ... her terminalde çalışır | `brain path on` | `brain path off` | açık | kullanıcı PATH'i ve `.brain\brain.exe` / `~/.local/bin/brain` |
| Hatırlama (recall) | her mesajda ajana ona uyan en çok 3 not verilir | `brain recall on` | `brain recall off` | açık | `%LOCALAPPDATA%\brain\recall\` |
| Yeni sürüm bildirimi | birkaç saatte bir yeni sürüme bakılır; varsa ajan ve sayfa söyler | `brain update --notice on` | `brain update --notice off` | açık | `%LOCALAPPDATA%\brain\update.json` |
| Kendi panelin | kendin düzenlediğin ekran: gün akışı, hatırlatmalar, haftalık program, tablolar, takvim | `brain feature on panel` | `brain feature off panel` | açık | - (beyinde `panels/`) |
| Bildirimler (bütün beyin) | ajan işini bitirince ya da sorunca, paneldeki ve plandaki hatırlatmaların zamanı gelince telefonuna haber gelir; sayfanın sunucuda olması gerekir | `brain feature on notify` | `brain feature off notify` | kapalı | `%LOCALAPPDATA%\brain\`: `connect\`, `notify\`, `features\`; sunucuda `web\`; sonra `brain connect <adres>` |
| Telefondan ajanlar | kendi bilgisayarlarındaki Claude Code, Codex ve Antigravity'ye sayfadan iş verir; sayfanın sunucuda olması gerekir | `brain feature on agent` | `brain feature off agent` | kapalı | `%LOCALAPPDATA%\brain\agent\`, kendi arka plan programı (Windows görevi, Linux systemd kullanıcı servisi); sunucuda `web\`; sonra `brain connect <adres>` ve `brain device add` |
| Eşitleme | bilgisayarlarını ve sunucunu kendi özel GitHub depon üzerinden aynı tutar | `brain sync init <repo>` | `brain sync off` | kapalı | beyinde `.git/`; Görev Zamanlayıcı / systemd'de bir servis |
| Drive yedeği | beynin bir kopyası Google Drive'da (rclone) | `brain sync drive set <remote:folder>` | `brain sync drive off` | kapalı | Drive'da klasör |
| Yakalama tuşu | Ctrl+Alt+B her yerden bağlantı, metin ya da resim saklar (Windows) | `brain hotkey on` | `brain hotkey off` | kapalı | arka plan dinleyicisi (~30 MB), Başlangıç kısayolu |
| Başka proje klasöründe beyin | aynı beyin başka bir klasörde | `brain link` | `brain unlink` | - | o klasörün ajan ayar dosyaları |
| Web görünümü (yerel) | beyin bu bilgisayarın tarayıcısında | `brain web` | `brain web --stop` | çalıştırınca | `%LOCALAPPDATA%\brain\web\` |
| Web sunucu biçimi | sayfa her yerden | [Sunucu](#eşitleme-ve-sunucu) | `docker compose down` | - | sunucu |
| Obsidian | beyin bir Obsidian kasası olarak | [Obsidian](#kullanım) | - | - | beyinde `.obsidian/` |
</details>

### Beyin dışına yazılanlar

Kural: kaybolursa zarar vermeyen veri `%LOCALAPPDATA%\brain\`'e (Linux `~/.local/state/brain/`); klasörün tamamı her zaman silinebilir. Değerli olan her şey beyindedir.

<details>
<summary><b>Tam liste ve kaldırma</b></summary>

Hepsini tek komut kaldırır: `brain delete` (bağlı projeler, kısayol, eşitleme servisi, PATH, veri klasörü, beynin kendisi). Bir projenin bağlantısı kaldırılamazsa hiçbir şey silmeden durur ve nedenini söyler. GitHub reposuna ve Drive yedeğine dokunmaz. Tek tek:

- `%LOCALAPPDATA%\brain\` içinde:
  - `backups\`: güncelleme öncesi yedekler, son 3 ve başka sürümün son yedeği
  - `search\`: arama indeksi; `private/` dahil notlarının kelimelerini tutar, bu bilgisayardan çıkmaz
  - `undo\`: `brain undo` için beyin başına bir dosya, notların kopyaları (`private/` hiç), 14 gün, en çok ~400 MB
  - `doctor\`: değişmemiş hangi notta gizli bilgi var (yalnız not adları, bilginin kendisi hiç), yeniden okunmasınlar diye
  - `recall\`, `recall.json`
  - `links\` ve `links.json`
  - `sessions\`, `corrections\`, `locks\`
  - `planSeen\`: açık oturumların bugünün planında gördüğü maddeler, 7 gün
  - `update.json` (son bakış, görülen son sürüm), `update\` (indirilen sürüm, kurulunca silinir), `hookError.json`
  - `web\`: çalışma kaydı, gönderilenlerin kimlikleri (iki kez kaydedilmesin diye); sunucuda sayfayı açan cihazlar ve 90 günlük kaydı
  - `connect\` (bu bilgisayarın Cloudflare anahtarı), `notify\` (haber verilmeyi bekleyenler), `features\`: yalnız bildirimler açıksa
  - `agent\`: sayfadan verilen oturumlar ve değişen dosyaların farkları (son sözden sonra 90 gün), mesajlarının dosyaları, burada açılan rutinler, ajan çalışırken karşılaştırmanın gerektirdikleri: yalnız telefondan ajan açıksa
  - `sync\`
  - `capture.json` ve `captureListener.*`
- `~/.gemini/antigravity-cli/mcp/brainChat/`: sayfadan çalışan Antigravity'nin dosya aracı için kendi tuttuğu not (`brain feature off agent` siler).
- Bağlı proje klasörlerinde: `.claude\settings.local.json`, `.codex\hooks.json` ve `config.toml` içindeki işaretli blok, `.agents\hooks.json`, git'in `info\exclude` dosyasındaki işaretli satırlar, değişiklik öncesi `.bak` kopyaları. `brain unlink` bunları çıkarır, dosyaların eski hâline döner; `.bak` dosyalarını elle silersin. Bir proje tek beyne bağlıdır: başka beyne bağlamak ilkini çıkarır. Beyin yerinde değilse (taşındı, disk takılı değil) hook'ları hiçbir şey yapmaz ve kimseyi engellemez.
- Kullanıcı PATH'i: tek satır `<beyin>\.brain`, kurulum yazar (`brain path off`). Yanındaki `brain.exe` bilgisayarında, Python'un pip'iyle gelen küçük başlatıcıdan yapılır; PowerShell böylece her argümanı yazıldığı gibi geçirir. Eşitlenmez. Python'u tam yoluyla başlatır; Python başka bir klasöre yeniden kurulursa sonraki oturum onu yeniden yapar.
- Görev Zamanlayıcı `brainSync-<hash>` (oturum açılışında ve 4 saatte bir servisi denetler); Linux'ta `~/.config/systemd/user/brainSync-<hash>.service` ve `.timer` (`brain sync service off`).
- Başlangıç klasöründe `brainCapture.lnk` ve arka plan dinleyicisi (`brain hotkey off`; Windows'un bu kısayol için tuttuğu "kapalı" işaretini de siler).
- Beynin `.git\brain\`: eşitlemenin makineye özel ayarı (git'e girmez).
- Codex klasöre güvenince `~\.codex\config.toml`'a kendisi `trust_level` ekler (brain yazmaz).
- Kontrol: brainDev'de `tools/snapshot.ps1` önce ve sonra, fark karşılaştırılır.
</details>

## Eşitleme ve sunucu

İkisi de isteğe bağlı ve varsayılan kapalı; açmazsan brain hiç git çalıştırmaz. Açınca beyin bir **özel GitHub reposu** üzerinden eşitlenir; makineler yalnız repoyla konuşur. Sunucuda beyin tam bir kopyadır: telefondan `brain web` ve Claude Code Remote Control ile kullanılır, Drive yedeğini o alır.

<details>
<summary><b>Eşitlemeyi açmak</b></summary>

```
brain sync init git@github.com:<kullanıcı>/brain.git   # ilk makine (repo boş ve özel); servisi de kurar

git clone git@github.com:<kullanıcı>/brain.git ~/brain   # ikinci makine
python3 ~/brain/.brain/brain.py setup
python3 ~/brain/.brain/brain.py path on
brain sync on                                          # yeni bir terminalde
```

Hook dosyaları makineye özeldir, repoya girmez (`brain setup` yazar).
</details>

<details>
<summary><b>Eşitleme nasıl çalışır</b>: servis, modlar, uyarılar, çakışma, Drive</summary>

- **Tur:** yerel değişiklikleri commit eder, uzaktakini çeker, kendi işini gönderir. Gönderme ve çekme aynı turda, aynı sıklıkta olur. Değişiklik yoksa bir tur GitHub'a giden tek küçük istektir.
- **Modlar:**
  - `live` (varsayılan): dakikada bir tur.
  - `interval`: N dakikada bir tur (`brain sync interval <dk>`, varsayılan 15).
  - `manual`: kendiliğinden bir şey olmaz, yalnız `brain sync now`.
  - `manual` dışında her modda: oturum başında önce çeker, oturum kapanınca (Claude, Codex) gönderir; her yanıt sonunda değişiklikler tek bir bekleyen commit'e eklenir.
- **Servis:** turları ayrı bir arka plan servisi atar (Ctrl+Alt+B'den bağımsız). Windows'ta penceresiz bir `pythonw` süreci; Linux'ta systemd kullanıcı servisi (`Restart=on-failure`; durdurulunca o anki turu bitirir). Güvenlik görevi oturum açılışında ve 4 saatte bir servisi denetler, durmuşsa başlatır; oturum başı da denetler. Eşitleme yeni bir brain sürümü getirince servis kendini yeniden başlatır ve bu bilgisayarın hook dosyalarını (bağlı projelerdekiler dahil) günceller.
- **Uyarılar** (oturum başı, web, `brain doctor`): servis bu makinede çalışmıyorsa; üst üste 3 tur başarısızsa (nedeni ve takılan notlarla birlikte); eşitleme ayarı okunamıyorsa; 95 MB'tan büyük bir dosya varsa (GitHub almaz, yalnız o makinede kalır); bir dosya bir programda açık olduğu için 10 dakikadan uzun bekliyorsa; beynin içinde ayrı bir git reposu varsa (dosyaları eşitlenmez); kaybolan notlar varsa; beynin bir klasöründeki `.gitignore` (indirilmiş bir proje) bazı notları bu makinede tutuyorsa (yalnız `brain doctor`); bu makinede 4 saattir (uzun `interval`'de 2 tur) başarılı tur yoksa; başka bir makine (ör. sunucu) 4 saattir eşitlemediyse (oturum başında günde bir kez); Drive yedeği başarısızsa (nedeni ve ne yapılacağı ile, her makinede) ya da 28 saatten eskiyse. Her makine son başarılı turunu ve Drive yedeğini repoda ana geçmişin dışında küçük bir durum kaydına (`refs/brain/status/<makine>`) yazar.
- **Kilit:** aynı anda tek eşitleme (`.git/brain/sync.lock`). Kilidi işletim sistemi tutar: sahibi nasıl biterse bitsin (çökme dahil) hemen açılır.
- **Dosyaların güvende:** birleştirme önce git'in içinde yapılır, değişen dosyalar sonra tek tek yerine konur. Bir programda açık olan dosya bekler, sonraki turda gelir; geri kalan her şey devam eder. Bilgisayar tam ortada kapanırsa sonraki tur kaldığı yerden sürer. Resim, PDF gibi metin olmayan dosyalar hiç değişmeden gider; kendi satır sonu kuralı olan indirilmiş bir projede de böyle.
- **Kayıp freni:** çöpe atılmadan ortadan kaybolan ya da boşalan not (bir programın hatası, elektrik kesintisi, yarım kopyalanmış klasör) saklanır: bir seferde 10'a kadar notun kopyası `trash/<zaman>-deleted/` içine konur ve sana söylenir; daha çoksa eşitleme durur ve sorar (`brain sync now restore` ya da `brain sync now deleted`). Başka makineden böyle bir silme gelirse ve bir not birden boşalırsa da aynısı geçerli. Kendi çöpe attığın ya da çöpten boşalttığın notlar için diğer makineler soru sormaz.
- **Web'den yazılanlar** bir sonraki turda gider.
- **Çakışma:**
  - `plans/` ve `diary/` madde madde birleşir: bir makinede işaretlenen, diğerinde eklenen madde ikisi de kalır; silinen madde geri gelmez. Aynı maddeyi iki taraf farklı değiştirdiyse ikisi de durur.
  - Başka bir notta iki taraf aynı yeri değiştirdiyse senin hâlin yerinde kalır, diğeri `ad.conflict-<makine>-YYYY-MM-DD.md` olarak yanına yazılır. Doctor ve web gösterir.
  - Silme, düzenlemeye karşı kazanmaz: bir makinede çöpe giden, diğerinde düzenlenen not yerinde kalır.
  - İki makinede aynı adı almış iki ayrı not (`note-2026-12-22`) ikisi de kalır, ikincisi `note-2026-12-22-2` olur; yapıştırılan iki resim için de böyle, onlarla yazılan bağlantılar da yeni ada döner.
  - Windows'un kabul etmediği dosya adı (Linux'tan gelen) her yerde çalışan benzer bir ad alır.
- **Drive:** rclone ile şifresiz düz kopya, `.git` dahil; her gün 04:00'te (o makinenin saati), başarısızsa saatte bir yeniden denenir, ertesi gün yine 04:00. Silinen ya da değişen dosyalar Drive'da `<klasör>Old/YYYY-MM-DD-HHmm/` altında kalır. Önerilen: yedeği sunucu alsın. İlk yedek, klasörü ayarladıktan hemen sonra başlar ve klasöre bakar: içinde başka dosyalar varsa reddeder, çünkü yedek onları taşırdı. `brain sync drive check` bütün kopyayı beyinle karşılaştırır; son yedekten sonra değiştirdiklerin hata sayılmaz.
- **`private/`:** repoda ve Drive'da düz durur (özel repo); ajanlar sen istemedikçe okumaz.
</details>

<details>
<summary><b>Sunucu kurulumu</b>: senin çalıştıracağın komutlar (Ubuntu 24.04, rootless Docker, Cloudflare Tunnel)</summary>

Önce PC'de eşitlemeyi aç.

```
# 1. paketler ve deploy key (GitHub → repo → Settings → Deploy keys, Allow write access)
sudo apt update && sudo apt install -y git python3 rclone
ssh-keygen -t ed25519 -f ~/.ssh/brainDeploy -N "" -C brainServer
ssh-keyscan github.com >> ~/.ssh/known_hosts && cat ~/.ssh/brainDeploy.pub

# 2. klon ve kurulum
git clone -c core.sshCommand="ssh -i ~/.ssh/brainDeploy -o IdentitiesOnly=yes" git@github.com:<kullanıcı>/brain.git ~/brain
python3 ~/brain/.brain/brain.py setup
python3 ~/brain/.brain/brain.py path on
brain sync on && brain doctor

# 3. eşitleme servisi (systemd kullanıcı servisi; çıkış yapınca durmasın diye linger)
sudo loginctl enable-linger $USER
brain sync service on

# 4. Google Drive: kendi Google uygulamanla (Drive API + OAuth Desktop client, "Publish app")
rclone config            # ad gdrive, tür drive, kendi client id/secret, scope 3 (drive.file), auto config: n
                         # verdiği "rclone authorize ..." satırını PC'de çalıştır, token'ı buraya yapıştır
                         # Google uygulaması "Testing"de kalırsa giriş 7 günde biter (`invalid_grant`): yayımla.
                         # "Publish app" önce Branding sayfasında ana sayfa ve gizlilik politikası linki ister
                         # giriş bittiyse: rclone config reconnect gdrive:
brain sync drive set gdrive:brain && brain sync drive test && brain sync drive now

# 5. web (önce Cloudflare Access uygulaması: domain, izinli e-posta; AUD tag ve team adını al;
#    Session Duration: ne sıklıkla yeniden giriş yapılacağı, varsayılan 24 saat, en çok 1 ay)
mkdir -p ~/brainWeb && cd ~/brainWeb
cp ~/brain/.brain/web/docker/compose.yaml . && cp ~/brain/.brain/web/docker/env.brainWeb.example env.brainWeb
nano env.brainWeb        # BRAIN_WEB_TEAM, BRAIN_WEB_AUD, BRAIN_WEB_EMAILS, BRAIN_WEB_HOST
docker compose up -d --build
curl -s localhost:7373/api/status   # {"error": "noAccess"} beklenir
```

- **Tünel:** Public hostname → `HTTP localhost:7373`. cloudflared Docker'daysa, brainweb'i onun ağına ekle; hedef `brainweb:7373`. `compose.yaml`'a dokunma, yanına `compose.override.yaml` yaz (Docker kendisi okur, güncellemede kaybolmaz). Ağ adı: `docker inspect <cloudflared> --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'`.
  ```
  services:
    brainweb:
      container_name: brainweb
      networks: [default, tunnel]
  networks:
    tunnel:
      name: <ağ adı>
      external: true
  ```
- **Hatalar:** `wrongHost` → `BRAIN_WEB_HOST`; `noAccess` → Access'ten geçmeyen istek ya da TEAM/AUD/EMAILS yanlış; Bad Gateway → tünel konteynere ulaşamıyor.
- **Güncelleme:** yeni sürüm eşitlemeyle gelir, eşitleme servisi ve web sayfası yeni kodla kendini yeniden başlatır (0.23.2 ya da öncesinden gelirken son bir kez `docker compose restart`). `compose.yaml` değiştiyse: `cp ~/brain/.brain/web/docker/compose.yaml ~/brainWeb/ && cd ~/brainWeb && docker compose up -d`.
</details>

<details>
<summary><b>Bildirimler</b> (sunucu biçimi)</summary>

Bir ajan işini bitirince ya da seni bekleyince, sayfayı yeni bir cihaz açınca, biri yanlış kod yazınca telefonun haber verir; sayfa kapalıyken de. Yolu: ajanın çalıştığı bilgisayar senin sunucuna söyler, sunucu telefonu tarayıcının bildirim servisiyle (Google, Mozilla, Apple, Microsoft) metin göndermeden uyandırır, telefon metni senin sunucundan alır. Cloudflare girişin bitmişse yalnız haber olduğunu söyler.

```
# 1. Cloudflare Zero Trust: Access controls > Service credentials > Service Tokens > Create Service Token
#    (secret bir kez gösterilir; seçtiğin sürede biter, varsayılan bir yıl)
# 2. Access controls > Applications > beynin > Policies: bir politika daha, action "Service Auth",
#    Include: Service Token = yeni oluşturduğun. Politika bu uygulamaya eklenmeli: yalnız ortak
#    politikalar listesinde duran bir işe yaramaz
# 3. sunucuda: Client ID (secret değil) env.brainWeb'e, sonra sayfa yeniden başlar; Client ID .access ile biter
printf '\nBRAIN_WEB_SERVICES=<Client ID>\n' >> ~/brainWeb/env.brainWeb && cd ~/brainWeb && docker compose up -d
# 4. bir bilgisayarda, bütün beyin için (5'ten önce; sunucuya ulaşmasını bekle: brain sync)
brain feature on notify
# 5. ajan çalışan her bilgisayarda (Client ID ve Secret sorar)
brain connect https://brain.example.com
# 6. telefonda: Ayarlar > Bu cihazdaki bildirimler > Açık. iPhone: önce Paylaş > Ana Ekrana Ekle, sonra oradan aç
```

- **Ne zaman:** 2 dakikadan uzun süren iş (`brain notify after <dakika>`) ve ajanın her sorusu; o bilgisayarı kullanıyorsan gelmez: bir dakikaya kadar bekler, klavyeye ya da fareye dokunursan susar. Linux'ta ajanın çalıştığı terminal sayılır. Antigravity sorusunu haber vermez: yalnız bitişi gelir.
- **Nerede:** beyinde ve `brain link` ile bağlı projelerde. Bağlı olmayan klasörde beynin hook'u yoktur, oradan haber gelmez. Açarken çalışan ajanları kapatıp yeniden aç.
- **İnternet yoksa:** bilgisayarda bekler, sonra gider; 12 saatten eskisi atılır.
- **Anahtar** o bilgisayarda `%LOCALAPPDATA%\brain\connect\` içinde durur, eşitlenmez ve yalnız bilgisayarların kullandığı adresi açar: sayfayı da notları da açmaz.
- **`brain connect` sebebini söyler:** Cloudflare almadı (1. ve 2. adım), sunucun almadı (3. adım; `docker compose logs brainweb` Client ID olmayan bir değeri uyarır) ya da cevap yok.
- **Chrome'un kalan ikinci bildirimi** ("Tap to copy the URL for this app", Android) brain'in değildir: Chrome onu yüklü web uygulaması açıkken gösterir. Bildirime uzun basıp o türü kapat; brain'in bildirimleri ayrı türdür, onlar kalır.
- **Cihazlar** (Ayarlar): sayfayı açan her tarayıcı, dışarı alınamayan bir anahtar üretir. 90 günlük kayıt sunucudadır, beyinde değil.
- **Sınırlar:** Cloudflare girişini geçemeyen bize hiç ulaşmaz ve bu kayıtta görünmez; onlar Cloudflare'in kendi Access kaydındadır. Kilidi açık telefonunu tutan biri senden ayırt edilemez. Kaybolan telefonu Ayarlar > Cihazlar'dan çıkar, girişini de Cloudflare'de bitir (Access > kullanıcın > revoke).
</details>

<details>
<summary><b>Telefondan ajan</b> (sunucu biçimi)</summary>

Web sayfası kendi bilgisayarlarındaki Claude Code, Codex ve Antigravity'ye iş verir, onların kendi uygulamaları gibi: `brain feature on agent`, sonra menüde "Ajanlar". O bilgisayardaki küçük bir program sunucuna iş var mı diye sorar ve ajanın değiştirilmemiş kendi komutunu senin kendi girişinle başlatır; brain o girişi okumaz, taşımaz. Sayfanın konteyneri hiçbir şey başlatmaz.

```
# önce: Bildirimler'in 1-3 ve 5. adımları (service token, brain connect)
brain feature on agent             # ajanları iş alacak her bilgisayarda
brain device add                   # kod gösterir: telefonda Ayarlar > Cihazlar'a yaz
brain agent folder add ~/code/shop # başka klasörler; beyin ve bağlı projeler zaten var
brain agent status                 # çalışıyor mu, kim iş verebilir, nerede
```

- **Yazmak:** ajan çalışırken gönderilen mesaj, süren adımı bitince ona ulaşır, terminaldeki gibi; Antigravity'de ya da `/compact` gibi bir komutta işin bitmesini sırada bekler. "Durdur" yalnız durdurur; sıradakiler "Devam et" diyene kadar kalır. `/` o klasörde ajanın komutlarını ve skill'lerini listeler. Resim ve dosya eklenir. Yeni oturum o ajanda son seçtiklerinle başlar; yazma kutusunun altındaki düğme bunları gösterir, gerisini açar. Sayfa çalıştığı modeli sürümüyle gösterir.
- **Neyi değiştirdi:** her turdan sonra "3 dosya değişti", dokununca farklar; üstteki düğme bütün oturumun dosyalarını listeler. Oturumun klasörünün önceki ve sonraki halini karşılaştırır (o sırada senin değiştirdiklerin de içindedir); git'in yok saydıkları ve beynin `private/` klasörü dışarıda kalır; 20 MB'tan büyük dosyalar ve klasörün içindeki başka git depoları da. Git'siz klasör 3000 dosyaya ve 50 MB'a kadar izlenir. Farklar, sohbetler gibi, sunucunda ve bilgisayarda durur (90 gün).
- **Sohbete dosya:** "raporu bana ver" de, ajan o bilgisayardaki dosyayı sohbete koyar, az önce ürettiğini de: adı, boyutu, "İndir"; resimler ve PDF'ler ayrıca açılır. Yalnız ajanların çalışabildiği klasörlerden, `private/` ve `trash/`tan hiçbir zaman, her biri en çok 20 MB. Sunucunda 30 gün durur, sonra sohbet artık olmadığını söyler. Bağlantısı olmayan bilgisayar sonra gönderir.
- **Rutinler:** ajanın kendi başına başladığı iş, kendi ekranında: "dokuzda maillerime bak, yalnız önemlileri söyle". Ad, ne yapacağı, günler, saat, bilgisayar, ajan, model, çaba ve klasör; her birinin açık/kapalı düğmesi, "Şimdi çalıştır"ı ve son çalışması var. Cevabı bildirim olarak gelir ([Bildirimler](#eşitleme-ve-sunucu) açıksa); söyleyecek bir şey yoksa gelmez. brain hazır rutin getirmez.
  - **Neye izni var:** o sırada soracak kimse yoktur, seçilmeyen reddedilir. Hiçbir şey seçilmezse yalnız okur. Form o ajana bağlı MCP'leri listeler: bir MCP'nin hepsini ya da bazı araçlarını, interneti, klasöründeki dosyaları değiştirmeyi, Claude'da çalıştırabileceği komutları (`gh run list`; her seferinde tek düz komut, boru yok) seçersin. `private/` açılmaz: Claude'da klasör kuralla kapalıdır, ötekilere söylenir. Kendiliğinden program başlatan dosyalar da (`.brain/`, `.claude/`, `.git/` ...) dosya değiştirme izni olsa bile böyledir. Bir mail ya da sayfa ajanı kandırmaya çalışabilir: böyle şeyler okuyan rutine yalnız gerekeni ver.
  - **Nerede çalışır:** o bilgisayarda, onun saatiyle, giriş yapılmış ajanla. Kapalı kalan bilgisayar 2 saat içinde açılırsa yapar, yoksa atlar ve haber verir; önceki hâlâ sürüyorsa ikincisi başlamaz. Bir saat sonra durdurulur. Son 10 oturumu saklanır; birine yazarsan sıradan bir oturum olur.
  - **Kim açar:** yalnız onaylı cihaz, bütün metni imzalayarak. Her rutin bir nottur, `routines/<ad>.md`; ajan oraya taslak yazabilir, ama sen sayfada okuyup açmadan çalışmaz, notun sonradan değişmesi de aynı onayı bekler. Cihazın onayı kalkınca onun rutinleri kapanır.
  - **Not:** `type: routine`, `days: mon, wed` (ya da `daily`), `time: 08:30`, `agent: claude` (`codex`, `agy`), gerekirse `model`, `effort`, `folder`, `computer` (adı), `writes: yes`, `may: web, <MCP>, <MCP>/<araç>`, `commands: gh run list, gh issue list`; sonra `# Ad` ve ne yapacağı.
- **Hazır mesajlar:** sık yazdıkların tek dokunuşla gider. Boş yazma kutusunun üstünde dururlar; şimşek düğmesiyle eklenir, çıkarılır. Uzun olan ya da başladığın bir metnin yanına gelen önce kutuya girer. Beynin bütün cihazlarında aynıdır (`settings.json`).
- **Kullanım:** model ve çabayla aynı düğmenin arkasında, abonelik sınırlarının ne kadar dolu olduğu ve ne zaman sıfırlandığı (Claude ve Codex; Antigravity söylemiyor). Sormak mesaj harcamaz.
- **Hak yarıda biterse:** Ayarlar > Ajanlar > "Hak yenilenince devam" (baştan kapalı) açıksa oturum, hak yenilenince kendiliğinden sürer; her yenilenmede bir kez, önceki izinleriyle. Sohbette ne zamana kadar beklediği yazar; geri alırsan ya da bir şey yazarsan sen devam edersin. Bilgisayar açık olmalı. Saati Claude kendisi söyler, Codex'e sorulur, Antigravity'nin mesajından okunur; saat yoksa seni bekler.
- **Oturumlar:** Ajanlar telefonda en son açık kalan oturumla, yoksa yenisiyle açılır; listeyi üstteki düğme ya da sağa kaydırmak getirir. Geniş ekranda sağ kenarda durur, düğmesi üstünde, başlığın sağ ucundadır (ana menü ile düğmesi de solda); genişliği için kenarını çek (ya da ok tuşları; çift tık: ilk hâli). Oturumlar projeye göre durur (çalıştıkları klasör), son kullanılan üstte; dokununca proje kapanır, orada çalışan ya da seni bekleyen oturum yine görünür. Yeni cevapta nokta. Arama hepsine, adlara ve konuşulanlara bakar. Ad ajanın verdiği addır; sayfadan başlayan Claude oturumu için Claude'un küçük modeline bir kez sorulur (birkaç yüz token). Ada dokununca değiştirilir; senin verdiğin değişmez.
- **Bilgisayarda** `brain sessions` sayfadakilerle birlikte bütün oturumları listeler, seçileni açar. O oturum sayfadan gelen bir mesaj üzerinde çalışıyorsa beklemeyi ya da durdurmayı seçersin. Orada yazdıkların cevapları ve aradaki adımlarla birlikte (komutlar, değiştirilen dosyalar, kaydında varsa düşündükleri) kendiliğinden sayfaya gelir, "sayfanın dışında" diye işaretlidir: Claude'unki saniyeler içinde, Codex ve Antigravity'ninki ara verdiklerinde.
- **Kim verebilir:** yalnız o kodla onaylanan cihaz. Her mesajı dışarı alınamayan bir anahtarla imzalar, imzaya bilgisayarın kendisi bakar: çalınan bir giriş ya da service token iş veremez (çalınan giriş sayfadakileri, sohbetleri de okur). Sunucunun kendisini ele geçiren, telefonunun açtığı sayfayı değiştirebilir, imzayı da sayfa atar: sunucuyu bilgisayarların kadar koru. 30 gün kullanılmayan onay biter. Verilen işler Ayarlar > Cihazlar > Olanlar'da.
- **İzinler** ajanın kendi modlarıdır; yeni oturum o ajanda son seçtiğinle başlar, seçim yoksa ajanın kendi ayarı geçerlidir. "Bütün izinleri atla" sen seçmeden gelmez, seçerken bir kez daha sorar ve hep kırmızı görünür: ajan sormadan komut çalıştırır, dosya değiştirir.
- **Bağlantı kesilirse** iş sürer, kalanı sonra gelir. Kapalı bilgisayara yazılan mesaj en çok 7 gün bekler, çıkarılabilir.
- **Terminaldeki oturumlar** sürdürülebilir. Claude'da orada hâlâ açıksa uyarır; Codex ve Antigravity bunu söylemez, önce orada kapat.
- **Uyku:** ajan çalışırken bilgisayar uykuya geçmez. Kapanan kapak ya da biten pil yine durdurur. İş sırasında bilgisayar yeniden başlarsa oturum bunu söyler, sonraki mesajınla sürer.
- **Sunucuda:** root olarak çalışmaz. `sudo` parola sormuyorsa (`sudo -n true` hata vermez) uyarır, çünkü ajan o zaman bütün sunucuyu değiştirebilir. Ayrı bir kullanıcı daha iyi:

```
sudo adduser agent                      # sudo ve docker grubunda olmasın
sudo loginctl enable-linger agent       # çıkıştan sonra da sürer
sudo machinectl shell agent@            # o kullanıcıyla gerçek giriş; gerisi orada
git clone git@github.com:<user>/brain.git ~/brain && python3 ~/brain/.brain/brain.py setup && brain sync on
claude auth login                       # kendi ajan girişi
brain connect https://brain.example.com
brain feature on agent && brain device add
```

- **Sınırlar:** ajan, okuduğu bir metin öyle dediği için de izinlerinin yettiğini yapabilir. Kilidi açık, onaylı telefonunu tutan biri iş verebilir: kaybolan telefonu Ayarlar > Cihazlar'dan ya da bilgisayarda `brain device remove` ile çıkar.
- **Kullanım koşulları:** brain ajanların yayımlanmış programlarını belgelenmiş yollarıyla çalıştırır (`claude -p`, `codex app-server`, `agy acp`). Aboneliğinin hangi kullanıma izin verdiğini her sağlayıcı kendisi yazar.
</details>

<details>
<summary><b>Kendi panelin</b></summary>

Web sayfasında kendin düzenlediğin ekran, baştan açık (`brain feature off panel` kaldırır): menüde "Panel", ya da ajanına ne görmek istediğini söyle. Her panel `panels/` içinde düz bir nottur, bütün notlar gibi eşitlenir; internetsiz de çalışır.

- **Türler:** gün akışı (saat saat, şu anki satır işaretli, haftanın günlerine göre başka satırlar), haftalık program (ders programı), tablo (spor: sütunları sen seçersin), takvim (sınavlar, kaç gün kaldığıyla), hatırlatmalar. Satırları elle ekler, değiştirir, işaretlersin; işaretler gün gün `panels/done/` içinde kalır, işaretli her satırda ne zaman işaretlendiği görünür ("10:04 · 2 sa 34 dk geç"); saate dokunup düzeltirsin.
- **"Yarın 18:00'de hatırlat":** ajanına söyle ya da Hatırlatmalar türünde bir panele satır ekle: saatinde bir kez haber verilir (saatsiz gün: 09:00'da), bitince işaretlenir. Planlarda, görevlerde ve notlarda saat yoktur.
- **Diğer türlerde hatırlatma:** panelin altında "Daha fazla": saatinde ya da birkaç dakika önce; takvimdeki bir tarih için önceki akşam 18:00'de de. Sunucudan, [Bildirimler](#eşitleme-ve-sunucu) yoluyla gelir, o açık olmalı. İşaretlenmiş satır haber verilmez. Sunucunun saati geçerlidir.
- **Pencere:** hiçbir tür uymuyorsa ajanının yazdığı bir sayfa. Kapalıdır: bir şey yüklemez, göndermez, değiştirmez ve yalnız sayfada izin verdiğin notları okur (izin not listesi içindir; sayfanın kendisi değişebilir). Yeni Edge ve Chrome bütün çıkışları kapatır. Diğer tarayıcılarda böyle bir kilit yok: orada kötü niyetli bir pencere bu notların metnini dışarı çıkarabilir. Kendin istemediğin bir pencereye izin verme.
</details>

<details>
<summary><b>Sunucudan kaldırma</b></summary>

```
cd ~/brainWeb && docker compose down --rmi local -v
brain sync off
brain path off
rm -rf ~/brain ~/brainWeb ~/.local/state/brain ~/.ssh/brainDeploy*
rclone config delete gdrive          # ya da ayarı tut, yalnız yedeği sil: rclone purge gdrive:brain && rclone purge gdrive:brainOld
```

`purge` 403 `appNotAuthorizedToChild` verirse (drive.file izni yalnız rclone'un yazdığı dosyalara dokunur) klasörleri drive.google.com'dan sil; yeniden kurulumda yedek klasörü boş başlamalı.

Cloudflare'de Access uygulamasını ve tünel hostname'ini, GitHub'da deploy key'i sil.
</details>

## Geliştirme

**brainDev** (bu depo) kodun yazıldığı yer; **beyin** (ör. `C:\brain`) yalnız notlardır ve kodu `brain deploy` ile alır. Yollar örnektir, hiçbiri sabit değil (K12).

<details>
<summary><b>Klasörler, testler, web derlemesi</b></summary>

- **Klasörler:**
  - `runtime/`: beynin `.brain/`'ine kurulan Python kodu, özelliğe göre klasörlü.
  - `web/`: web sayfasının kaynağı (Svelte).
  - `template/`: boş beyin.
  - `skills/`: `brain-*` becerileri.
  - `tests/suite/<özellik>/`: testler; `tests/fuzz/`: eşitleme, birleştirme, undo, web sayfası ve ajanlar için rastgele testler.
  - `install.ps1`, `install.sh`: tek komutluk kurulum; doğrudan `main`den çalışır, yani push herkes için değiştirir.
  - `tools/`: `test.py` (testleri paralel koşar), `fuzz.py` (rastgele testler), `release.py` (release yayınlar), `updateCheck.py` (güncelleme çöp bırakıyor mu), `snapshot.ps1` (dış iz kontrolü).
- **Testler:** `python tools/test.py [kelime ...]` (paralel, geçici klasörde, gerçek beyne dokunmaz). Rastgele testler: `python tools/fuzz.py` (iki eşitlenen makinede uydurma günler, rastgele düzenleme ve undo; bir durumu tekrarlayan numarayı yazar). Web: `cd web && npm run check && npm test`. GitHub Actions hepsini her push'ta Windows ve Linux'ta koşar (`.github/workflows/test.yml`).
- **Web sayfası:** `cd web && npm install && npm run build` (çıktı `runtime/web/static/`, commit edilir; beyin Node istemez).
- **Sürüm yayınlama:** `VERSION`'ı artır, kullanıcı için neyin değiştiğini [CHANGELOG.md](CHANGELOG.md)'ye yaz (release'in metni olur), commit ve push et, `python tools/release.py --publish` (önce denetler, GitHub'daki testlerin tam bu commit için bitmiş ve yeşil olduğuna da bakar, sonra `v<sürüm>` release'ini `LyeusV-brainDev-<sürüm>.zip` ile açar; `gh` ister). `--publish`'siz: yalnız denetler. Repo public değilse beyinler release'i göremez.
</details>

<details>
<summary><b>Belgeler ve kurallar</b></summary>

- **Belgeler:**
  - [docs/design.md](docs/design.md): kararlar K1-K29, adlandırma, veri biçimi, yapı
  - [CHANGELOG.md](CHANGELOG.md): sürüm sürüm ne değişti
  - Oturum özetleri, yol haritası ve aday özellikler git'te değil, beyinde: `projects/brainDev/` (brainDev beyne `brain link` ile bağlı)
- **Kurallar ([AGENTS.md](AGENTS.md)):** İngilizce camelCase adlar, emoji yok; tarih `YYYY-MM-DD`, saat `HH:mm`; önce sadelik; beyin dışına yazılan her şey belgeli ve geri alınabilir; iki README de davranış değişince aynı commit'te güncellenir.
- **Lisans:** MIT ([LICENSE](LICENSE)).
- **Sürümler:** 1.0.0'dan sonra `MAJOR.MINOR.PATCH` (K23): düzeltme PATCH, yeni özellik MINOR, uyumu bozan değişiklik MAJOR.
</details>
