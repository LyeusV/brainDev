# Aday özellikler ve açık konular

İleride eklenebilecekler, bilerek ertelenenler, reddedilenler. Hiçbiri karar değil: her biri kullanıcıyla konuşulur (K18: tek cümleyle açıklanır, maliyeti söylenir). Kararlar `design.md`'de.

## 1.0'dan önce (kullanıcı onayladı, 2026-12-23; önce 0.26.13 denenir)

- **`[[dosya.pdf]]` web'de dosyayı açar.** Bugün yalnız notlar açılır.
- **Arşivlenen proje bağlı olduğu öbür PC'de haber verir.** Bugün öbür PC `projects/<ad>/` altına yazmaya devam eder, klasör yeniden doğar.
- **Planlar internetsiz açılınca da madde eklenir.** Bugün ekleme formu, günler yüklenmeden açılmıyor.

## Aday (sıralanmadı)

- **Arka plan yakalama kuyruğu** (2026-12-17): yakalanan kartları bir ajan arka planda, kullanıcı söylemeden işler. 0.8.0'da bilerek yok (K22). Kurulursa şunlar konuşulur: hangi ajan/model, maliyet sınırı, onaysız ne yapabilir, nasıl kapatılır.
- **Makbuz defteri** (2026-12-17): her işin değiştirilemez kaydı (kim, ne zaman, neyi neden; hash zinciri). Bugün buna yakın işi undo günlüğü, oturum kartları ve git geçmişi görüyor.
- **Çift yönlü tablolar** (2026-12-17): notların frontmatter'ından tablo (ana sayfa, proje panosu); tabloda yapılan değişiklik notlara geri yazılır. Bugün yakın olanlar: `brain moc` (tek yönlü) ve web görev panosu.
- **`history` ve `logs`** (2026-12-13, kullanıcının fikri): beyinde böyle dosya/klasörler olabilir. Kullanıcı açınca konuşulur.
- **Mobil uygulama** (2026-12-21, kullanıcının fikri; muhtemelen kullanıcının kız arkadaşı yapacak): web'in yanında telefon uygulaması. Konuşulacak: eşitleme yapısına uyumu (önerim: uygulama git kullanmaz, web gibi sunucunun API'sine yazar ve sunucudan bildirim alır), sunucusu olmayan kullanım.
- **Her yerde Obsidian** (2026-12-21, kullanıcının fikri; köşede dursun, belki denenir): web/uygulama yazmak yerine sunucu ve telefonda da Obsidian. Bilinenler: Obsidian açık kaynak değil (ücretsiz ama kapalı); telefonda uygulaması var ama kasaya erişim için eşitleme lazım (Obsidian Sync ücretli; git eklentisi telefonda kendi wiki'sine göre kararsız); sunucuda arayüz yok, yalnız Obsidian Headless (2026-02, Sync aboneliğiyle, yalnız eşitleme). Aynı klasörde iki eşitleme (git + Obsidian Sync) çakışma riski.
- **Drive yedek seçenekleri** (2026-12-21, kullanıcının fikri, 1.0'dan sonra): iki seçenek: 1) anlık: Drive'da beynin son hali (bugünkü; değişen/silinen dosyanın eski hali `<yol>Old/<zaman>/` altında); 2) günlük: her gün (değiştiyse) ayrı, tarihli tam yedek.
- **push modu** (2026-12-21, kullanıcı onayladı, live modundan sonra): sunucusu olanlar için; sunucu "değişti" deyince çekme (WebSocket ya da long-poll, Cloudflare üzerinden). Bağlantı koparsa kendiliğinden live gibi dakikada bir bakmaya düşer ve uyarı verir (oturum açılışı, web, doctor).
- **Kartı ajana gönderme** (2026-12-09; 2026-12-21: kullanıcı yapmak istiyor; 2026-12-23: 1.0'dan sonraki ilk büyük iş): yakalama penceresinden kartı doğrudan bir ajan oturumuna vermek. Ayrıntılar başlamadan önce konuşulur.
- **YouTube altyazısı** (2026-12-22, kullanıcı: sonra düşünülür): yakalanan videonun altyazısı karta. Ucuz: yt-dlp + deno (Windows'ta `winget install yt-dlp.yt-dlp` deno ve ffmpeg'i de getirir, pip getirmez), whisper gerekmez. Geri gelirse önce bu. Eski kod: `runtime/capture/extract.py`, commit `e1ef7a7` (0.23.3); gerçek yt-dlp ile hiç denenmedi.
- **Ses ve video konuşması** (2026-12-22, kullanıcı: sonra düşünülür): konuşmayı metne çevirmek. Pahalı: whisper (torch), ffmpeg ve model indirir, CPU'da yavaş; eski koddaki `base` modeli Türkçede zayıf kalabilir. Eski kod aynı commit'te, denenmedi. Bilinen tuzak: Windows'ta çıktısı yakalanan Python UTF-8 yazmıyor, whisper `ş ğ ı` basarken hata alıp yine 0 ile çıkar; alt sürece `PYTHONUTF8=1` verilmeli.

## Denenmemiş / eksik kalanlar

- Codex ve Antigravity: gerçek beyinde uzun kullanım testi; Codex SessionEnd'in sunucuda gönderdiği doğrulanmadı.
- Antigravity'de düzeltme ipucu doğrulanmadı.
- `Ctrl+Alt+B` gerçek tuşla ile pencerenin Edge'den sürüklenmesi ve Web Clipper içe aktarma elle denenmedi.

## Bilinen, nadir, düzeltilmedi (2026-12-23)

Not metni kaybettiren yok; biri sık karşılaşılırsa düzeltilir.

- Eşitleme: yalnız büyük/küçük harfi değişen dosya adı Windows'ta gitmez. Bir PC'de adı değişen proje klasöründe öbür PC düzenleme yaparsa eski dosya da kalır. Proje kuralı `* text eol=lf` olan bir iç klasörde ikili dosyalar bozulabilir. Aynı turda 12'den fazla not, kendi satırı olmadan (yalnız ön bilgi) taşınırsa eşitleme sorar. Bir makinede silinen üst maddenin alt maddesi öbüründe işaretlenirse alt madde iki kez döner.
- Eşitleme: `brain trash` tam bir turun git bakışına denk gelirse (binde birkaç saniye) sahte "çöpe atılmadan silindi" uyarısı. Aynı anda hem taşınan hem başlığı değişen görev öbür makinede bitirilirse iki görev kalır (eskisi bitmiş).
- Uzunluk: beynin yolu ~200, notun yolu ~260 karakteri geçerse Windows'ta sorun çıkar.
- Undo ve geri alma: `private/`de binlerce yeni not varken ilk `brain undo` birkaç saniye sürer, o sırada çalışan başka oturumun bir adımı kayda girmeyebilir. 5 MB'tan büyük dosyanın yerine aynı adlı klasör gelirse undo ikisini de çöpe koyar. 0.24.1'in kendi koduyla yapılan rollback birkaç kullanılmayan dosya bırakır; 0.23.3'e dönünce eski doctor hook'lar için uyarır.
- Kayıp koruması: çöpe atılmadan silinen notun metninin aynısı başka bir notta duruyorsa kopyası tutulmaz (metin beyindedir).
- Kartlar: `Işık` ile `isik` ayrı konu sayılır (ş/s; ı/i aynıdır).
- `brain link`: beyin taşındıktan sonra yeniden bağlanan proje `--name` ile verilen adını kaybeder (adı yeniden ver).
- Görev ve plan: `- - [ ]` işaretlenemez; `task done <eski yol>` aynı adla yeniden adlandırılan görevi bulmaz.
- Linkler: 3000 notta tam tur ~20 sn; karışık satır sonları tek türe çevrilir; hiç kapanmayan alıntı içi kod bloğu.
- Web: işaretli bir plan maddesinde "Göreve çevir" açılıp vazgeçilir ve kaydedilirse madde işaretsiz kalır.
- Yakalama: başlıkta Edge profil adı kalabilir; düzenleyicide yazdıktan 0,1 sn içinde basılan Esc bir kez daha ister.
- PowerShell 5.1 iç tırnakları bozar. Doctor `id_ed25519` gibi bir anahtar dosyası adını şifre sanabilir (yalnız hatırlatma).

## 1.0'dan sonra (unutulmasın)

- Bağlam doluluk hatırlatıcısı, PreCompact kart hatırlatıcısı.
- Video motoru (kullanıcının video çekme/yayımlama fikirleri), telefon yakalama sunucusu.
- Gece derleyici (günün kaydını kalıcı notlara çeviren otomatik iş): zamanlanmış görev ve her gece token ister. İhtiyaç olursa önce elle çalışan hâli (`brain-daily-review` içinde).

## Reddedildi

- **Tek dosyayı undo, herkese açık repo uyarısı, inbox şifre uyarısı, kendini yenileyen web sayfası, ajanla aynı satırda kendiliğinden birleşme** (2026-12-23): önerildi, kullanıcı istemedi.
- **Beyin skill önerir** (2026-12-19; 2026-12-21 çıkarıldı): ek maliyet; kullanıcı "skill öner" deyince ajan zaten yapar.
- **Yerel CLI geçmişini aktarma** (2026-12-08; 2026-12-21 çıkarıldı): özellik gerekmez; beyinde çalışan ajan eski konuşmaları okuyup işler, web AI'lardan hafıza çıktısı da aynı yolla verilir.
- **Jev** (2026-12-09): notları puanlatmak için dışarıdaki ücretli bir modele gönderen danışman. Gizlilik, maliyet ve sadelik nedeniyle alınmadı; bu işi ajanın kendisi yapıyor.
- **Mesaj başı tam arama** (2026-12-08): her mesajda notlardan parça eklemek. Yerine 0.8.0'da kısa Recall geldi (yalnız yol + tek satır).
- **Global hook** ve beyni doğrudan Drive/OneDrive klasöründe tutmak (kilit ve atomik yazma sorunları; rclone kopyası kullanılır).

## Açık sorular

- 1.0 kapsamı: kullanıcı karar verecek (Obsidian ayarları zaten var).
