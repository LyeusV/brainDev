# Aday özellikler ve açık konular

İleride eklenebilecekler, bilerek ertelenenler, reddedilenler. Hiçbiri karar değil: her biri kullanıcıyla konuşulur (K18: tek cümleyle açıklanır, maliyeti söylenir). Kararlar `design.md`'de.

## Aday (sıralanmadı)

- **Arka plan yakalama kuyruğu** (2026-12-17): yakalanan kartları bir ajan arka planda, kullanıcı söylemeden işler. 0.8.0'da bilerek yok (K22). Kurulursa şunlar konuşulur: hangi ajan/model, maliyet sınırı, onaysız ne yapabilir, nasıl kapatılır.
- **Makbuz defteri** (2026-12-17): her işin değiştirilemez kaydı (kim, ne zaman, neyi neden; hash zinciri). Bugün buna yakın işi undo günlüğü, oturum kartları ve git geçmişi görüyor.
- **Çift yönlü tablolar** (2026-12-17): notların frontmatter'ından tablo (ana sayfa, proje panosu); tabloda yapılan değişiklik notlara geri yazılır. Bugün yakın olanlar: `brain moc` (tek yönlü) ve web görev panosu.
- **`history` ve `logs`** (2026-12-13, kullanıcının fikri): beyinde böyle dosya/klasörler olabilir. Kullanıcı açınca konuşulur.
- **Mobil uygulama** (2026-12-21, kullanıcının fikri; muhtemelen kullanıcının kız arkadaşı yapacak): web'in yanında telefon uygulaması. Konuşulacak: eşitleme yapısına uyumu (önerim: uygulama git kullanmaz, web gibi sunucunun API'sine yazar ve sunucudan bildirim alır), sunucusu olmayan kullanım.
- **Her yerde Obsidian** (2026-12-21, kullanıcının fikri; köşede dursun, belki denenir): web/uygulama yazmak yerine sunucu ve telefonda da Obsidian. Bilinenler: Obsidian açık kaynak değil (ücretsiz ama kapalı); telefonda uygulaması var ama kasaya erişim için eşitleme lazım (Obsidian Sync ücretli; git eklentisi telefonda kendi wiki'sine göre kararsız); sunucuda arayüz yok, yalnız Obsidian Headless (2026-02, Sync aboneliğiyle, yalnız eşitleme). Aynı klasörde iki eşitleme (git + Obsidian Sync) çakışma riski.
- **Drive yedek seçenekleri** (2026-12-21, kullanıcının fikri, 1.0'dan sonra): iki seçenek: 1) anlık: Drive'da beynin son hali (bugünkü; değişen/silinen dosyanın eski hali `<yol>Old/<zaman>/` altında); 2) günlük: her gün (değiştiyse) ayrı, tarihli tam yedek.
- **push modu** (2026-12-21, kullanıcı onayladı, live modundan sonra): sunucusu olanlar için; sunucu "değişti" deyince çekme (WebSocket ya da long-poll, Cloudflare üzerinden). Bağlantı koparsa kendiliğinden live gibi dakikada bir bakmaya düşer ve uyarı verir (oturum açılışı, web, doctor).
- **Kartı ajana gönderme** (2026-12-09; 2026-12-21: kullanıcı yapmak istiyor): yakalama penceresinden kartı doğrudan bir ajan oturumuna vermek. Ayrıntılar başlamadan önce konuşulur.
- **YouTube altyazısı** (2026-12-22, kullanıcı: sonra düşünülür): yakalanan videonun altyazısı karta. Ucuz: yt-dlp + deno (Windows'ta `winget install yt-dlp.yt-dlp` deno ve ffmpeg'i de getirir, pip getirmez), whisper gerekmez. Geri gelirse önce bu. Eski kod: `runtime/capture/extract.py`, commit `e1ef7a7` (0.23.3); gerçek yt-dlp ile hiç denenmedi.
- **Ses ve video konuşması** (2026-12-22, kullanıcı: sonra düşünülür): konuşmayı metne çevirmek. Pahalı: whisper (torch), ffmpeg ve model indirir, CPU'da yavaş; eski koddaki `base` modeli Türkçede zayıf kalabilir. Eski kod aynı commit'te, denenmedi. Bilinen tuzak: Windows'ta çıktısı yakalanan Python UTF-8 yazmıyor, whisper `ş ğ ı` basarken hata alıp yine 0 ile çıkar; alt sürece `PYTHONUTF8=1` verilmeli.

## Denenmemiş / eksik kalanlar

- Codex ve Antigravity: gerçek beyinde uzun kullanım testi; Codex SessionEnd'in sunucuda gönderdiği doğrulanmadı.
- Codex/Antigravity'de yazma öncesi gizli bilgi engeli yok (yalnız Claude'da). Antigravity'de düzeltme ipucu doğrulanmadı.
- `Ctrl+Alt+B` gerçek tuşla ile pencerenin Edge'den sürüklenmesi ve Web Clipper içe aktarma elle denenmedi.

## 1.0'dan sonra (unutulmasın)

- Bağlam doluluk hatırlatıcısı, PreCompact kart hatırlatıcısı.
- Video motoru (kullanıcının video çekme/yayımlama fikirleri), telefon yakalama sunucusu.
- Gece derleyici (günün kaydını kalıcı notlara çeviren otomatik iş): zamanlanmış görev ve her gece token ister. İhtiyaç olursa önce elle çalışan hâli (`brain-daily-review` içinde).

## Reddedildi

- **Beyin skill önerir** (2026-12-19; 2026-12-21 çıkarıldı): ek maliyet; kullanıcı "skill öner" deyince ajan zaten yapar.
- **Yerel CLI geçmişini aktarma** (2026-12-08; 2026-12-21 çıkarıldı): özellik gerekmez; beyinde çalışan ajan eski konuşmaları okuyup işler, web AI'lardan hafıza çıktısı da aynı yolla verilir.
- **Jev** (2026-12-09): notları puanlatmak için dışarıdaki ücretli bir modele gönderen danışman. Gizlilik, maliyet ve sadelik nedeniyle alınmadı; bu işi ajanın kendisi yapıyor.
- **Mesaj başı tam arama** (2026-12-08): her mesajda notlardan parça eklemek. Yerine 0.8.0'da kısa Recall geldi (yalnız yol + tek satır).
- **Global hook** ve beyni doğrudan Drive/OneDrive klasöründe tutmak (kilit ve atomik yazma sorunları; rclone kopyası kullanılır).

## Açık sorular

- 1.0 kapsamı: kullanıcı karar verecek (Obsidian ayarları zaten var).
- **Public repo öncesi** (2026-12-22): (1) lisans: dosyası yoksa başkası yasal olarak kullanamaz, MIT gibi biri seçilir; (2) K14 döneminde başka projelerden birebir alınan kod var mı: varsa kaynağının lisansı atıf ister ya da o parça yeniden yazılır; (3) git geçmişi ve belgelerde kişisel bilgi taraması.
