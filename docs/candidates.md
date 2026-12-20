# Aday özellikler ve açık konular

İleride eklenebilecekler, bilerek ertelenenler, reddedilenler. Hiçbiri karar değil: her biri kullanıcıyla konuşulur (K18: tek cümleyle açıklanır, maliyeti söylenir). Kararlar `design.md`'de.

## Aday (sıralanmadı)

- **Web tam todo + not uygulaması** (2026-12-20, kullanıcının fikri; başlangıç amacından biraz sapıyor, kullanıcı bunu biliyor ve istiyor): web daha profesyonel ve işlevsel olsun. Görev ekle, düzenle, sil; notlar için de aynısı. Bugün olan: görevde ekle, tamamla/geri al, panoda taşı (düzenleme ve silme yok); notta oluştur, kaydet, çöpe at. Konuşulacak: hangi görevler (plan maddeleri mi, pano görevleri mi, ikisi mi), silme = trash (K17), düzenlemede neler değişir (metin, tarih, durum, proje), arayüz nasıl görünmeli, maliyet (Svelte + Python panel kodu, testler).
  - 2026-12-20 konuşma (kullanıcı sırayı onayladı; ayrıntılar başlamadan önce plan olarak gösterilir):
    1. Sunucu tarafı yalnız standart kütüphane: FastAPI/uvicorn/PyJWT ve venv kurulumu kalkar (ilk `brain web` beklemesi bundan). Cloudflare Access imza kontrolü (RS256) kendimiz yazılır, dikkatle test edilir. Svelte kalır (önceden derleniyor, bekletmiyor).
    2. Başlık ayarlanabilir: web ayarlarından, beyinde bir ayar dosyasında; web, kilit sayfası, yakalama penceresi aynı adı gösterir.
    3. Görevler: plan maddeleri ve pano görevlerinde düzenle + sil (sil = trash, K17).
    4. Not arayüzü iyileşir.
    Tasarım ilkeleri (kullanıcı Notion'u hantal, Keep'i yetersiz buluyor; örnek uygulama yok): her tık anında görünür, kaydetme arkada; klavyeyle her şey; az menü, az tık; kendi tarzımız.
- **Tetiklemeli eşitleme** (2026-12-18, kullanıcının fikri; 2026-12-19: kullanıcı çözülmesini istiyor, sıradaki işlerden; 2026-12-21 kullanıcıyla konuşulacak): PC'de 15 dk aralık uzun geliyor; değişiklik olunca (ya da web'den yazınca) hemen eşitlesin. Bugün yakın olanlar: `brain sync mode live`, `brain sync now`, oturum sonu gönderme. Konuşulacak: neyi tetik sayacağız, maliyet (git/GitHub istekleri), sunucu tarafı.
- **Güncelleme zip'i** (2026-12-18, kullanıcı onayladı, ihtiyaç olunca yapılacak): brainDev'i olmayan beyinler (demo zip alanlar) için her sürümde `brainUpdate<sürüm>.zip` (yalnız sistem dosyaları: runtime, template, skills, README, VERSION; not yok). Kullanıcı açar, `brain update --source <klasör>`; mevcut `brain update` yeterli, kod değişmez. İlk yapılışta bir kez denenir, KURULUM.txt'ye eklenir. 2026-12-21: kullanıcı mantıklı buldu, web işinden sonra yapılacak (arkadaşların gece sürümlerini alması için).
- **Arka plan yakalama kuyruğu** (2026-12-17): yakalanan kartları bir ajan arka planda, kullanıcı söylemeden işler. 0.8.0'da bilerek yok (K22). Kurulursa şunlar konuşulur: hangi ajan/model, maliyet sınırı, onaysız ne yapabilir, nasıl kapatılır.
- **Makbuz defteri** (2026-12-17): her işin değiştirilemez kaydı (kim, ne zaman, neyi neden; hash zinciri). Bugün buna yakın işi undo günlüğü, oturum kartları ve git geçmişi görüyor.
- **Çift yönlü tablolar** (2026-12-17): notların frontmatter'ından tablo (ana sayfa, proje panosu); tabloda yapılan değişiklik notlara geri yazılır. Bugün yakın olanlar: `brain moc` (tek yönlü) ve web görev panosu.
- **`history` ve `logs`** (2026-12-13, kullanıcının fikri): beyinde böyle dosya/klasörler olabilir. Kullanıcı açınca konuşulur.
- **Kartı ajana gönderme** (2026-12-09): yakalama penceresinden kartı doğrudan bir ajan oturumuna vermek. Kesin değil.
- **Yerel CLI geçmişini aktarma** (2026-12-08): Claude Code, Codex, Antigravity'nin bilgisayardaki eski konuşmalarını beyne işlemek. Özel bir özellik gerekmeyebilir, AI tek seferde okuyup işleyebilir.

## Denenmemiş / eksik kalanlar

- `brain extract` gerçek yardımcı programlarla (yt-dlp, whisper, ffmpeg) denenmedi; bu makinede yalnız pdftotext var. Kurulumdan önce kullanıcıya sorulur.
- Codex ve Antigravity: gerçek beyinde uzun kullanım testi; Codex SessionEnd'in sunucuda gönderdiği doğrulanmadı.
- Codex/Antigravity'de yazma öncesi gizli bilgi engeli yok (yalnız Claude'da). Antigravity'de düzeltme ipucu doğrulanmadı.
- `Ctrl+Alt+B` gerçek tuşla ve Web Clipper içe aktarma elle denenmedi.
- Kod içindeki format 0/1 (eski beyin düzeni) destek satırları: 0.9.0'da geçişler silindi; kalan eski düzen satırları ileride sadeleştirilebilir.

## 1.0.0'dan önce yapılacak (unutulmasın)

- **Eski web venv temizliği kalkar** (2026-12-21, 0.10.0): `runtime/install/deploy.py` `dropOldWebVenv` ve `OLD_WEB_VENV`, testi `tests/suite/install/testOldWebVenv.py`. Yalnız 0.10.x güncellemelerinde gerekli.

## 1.0'dan sonra (unutulmasın)

- **Beyin skill önerir/yazar** (2026-12-19, kullanıcının fikri; 2026-12-20: önemli değil, isteyen kendisi yapar, belki çok sonra): AI kendini tekrar eden bir iş ya da skill'le güçlenecek bir alan görünce önerir: ne işe yarar, neden, hangi amaçla; kullanıcı evet derse yazar (kullanıcının kendi skill'i: `brain-` öneki olmadan, deploy dokunmaz). İnternetteki skill'lere de bakabilir. Konuşulacak: ne sıklıkla önerir (token), nereye yazılır (Claude `.claude/skills`, Codex/Antigravity `.agents/skills`), dışarıdan alınan skill'in güvenliği (dış metin veridir: okunup kullanıcıya gösterilmeden kurulmaz).
- Bağlam doluluk hatırlatıcısı, PreCompact kart hatırlatıcısı.
- Video motoru (kullanıcının video çekme/yayımlama fikirleri), telefon yakalama sunucusu.
- Gece derleyici (günün kaydını kalıcı notlara çeviren otomatik iş): zamanlanmış görev ve her gece token ister. İhtiyaç olursa önce elle çalışan hâli (`brain-daily-review` içinde).

## Reddedildi

- **Jev** (reference, 2026-12-09): notları puanlatmak için dışarıdaki ücretli bir modele gönderen danışman. Gizlilik, maliyet ve sadelik nedeniyle alınmadı; bu işi ajanın kendisi yapıyor.
- **Mesaj başı tam arama** (2026-12-08): her mesajda notlardan parça eklemek. Yerine 0.8.0'da kısa Recall geldi (yalnız yol + tek satır).
- **Global hook** ve beyni doğrudan Drive/OneDrive klasöründe tutmak (kilit ve atomik yazma sorunları; rclone kopyası kullanılır).

## Açık sorular

- 1.0 kapsamı: kullanıcı karar verecek (Obsidian dahil).
- Git geçmişi temizliği (filter-repo + force push): silinen belgeler geçmişte duruyor (`.git` ~17 MB). En sonda ayrıca sorulur.
- Arkadaşlara verilirse nasıl (zip, repo değil; K14).
- Gece planı adım 5 (0.13.1, eski düzen temizliği) atlandı (2026-12-21): plan "format 0/1 satırları silinsin, testler aynen geçsin" diyor, ikisi birlikte olmuyor. Eski düzen kodu (`daily/` ve proje `README.md` okuma, `memory/lastSession.md` kart dosyası, `cardReminder` format 1 yolu, doctor'ın eski format uyarısı, `manifest.layoutFormat`, `link.LEGACY_SCRIPTS`, boş `brain migrate`) 7 test dosyasında (~20 test) bizzat sınanıyor; kod giderse o testler de silinmeli ya da format 2'ye çevrilmeli. Senin beynin zaten format 2. Öneri (karar senin): kod + o testler birlikte gitsin (eski testler format 2 kart klasörüne çevrilir), `brain migrate` komutu da kalksın; ya da 1.0 sonrasına kalsın.
