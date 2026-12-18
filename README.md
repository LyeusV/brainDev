# brain

AI ajanları (Claude Code, Codex, Antigravity) için sade, token dostu bir **ikinci beyin**. Notlar düz Markdown; AI her oturumda seni hatırlar, öğrendiğini sormadan doğru yere yazar.

**Sürüm 0.8.0** · Windows, Linux (macOS sonra) · yalnız Python 3 (ek paket yok; tek istisna `brain web`) · bu depo (brainDev) kaynak kodu, şablonu ve belgeleri içerir.

## Hızlı başlangıç

```
python runtime/brain.py init C:\LyeusV\brain     # yeni beyin kur
python C:\LyeusV\brain\.brain\brain.py path on   # kısa "brain" komutu (isteğe bağlı)
brain hotkey on                                  # Ctrl+Alt+B: yakalama penceresi (isteğe bağlı)
```

Sonra beyin klasöründe Claude Code'u aç ve konuş. İlk denemeler: [İlk 5 dakika](#ilk-5-dakika).

## Ne yapar

- **Hatırlar:** oturum başında kısa bir hafıza (profil, kurallar, açık konular, son oturumlar, bugünün planı) en çok ~2000 token. → [Nasıl çalışır](docs/guide/howItWorks.md)
- **Hatırlatır:** her mesajda, mesaja uyan en çok 3 notun yolu ve kısa bir satırı AI'a gösterilir (`brain recall off` ile kapanır; uyan not yoksa hiçbir şey eklenmez, ~0 token).
- **Kendisi kaydeder:** karar, bilgi, plan ve fikirleri doğru dosyaya yazar; iş bitince oturum kartı bırakır.
- **Bağlar:** her oturumdan sonra değişen notlara, aynı konudaki notlara giden otomatik bir `## Related` bloğu yazılır; proje klasörlerinde proje notuna `## Contents` (içindekiler). Yalnız işaretli blok değişir, senin yazdığına dokunulmaz (`brain related --remove` hepsini geri alır). Günlük not o günün planına bağlanır. Obsidian Graph'ta notlar birbirine bağlı görünür.
- **Arar:** `brain search <kelimeler>`: sıralı tam metin arama (BM25, İngilizce kök: "decided" "decide"yi bulur); web Search ve `Ctrl+F` Recall aynı motoru kullanır. İndeks `%LOCALAPPDATA%`'da, silinirse yeniden kurulur.
- **Görevleri izler:** `brain task add "<başlık>" [--project p] [--due D] [--doneWhen W]` görev notu açar; `brain task done <görev> --proof "..."` ölçütü olan görevi yalnız kanıtla kapatır; web'de Kanban panosu; oturum başında bugün / geciken görevler tek satır. `memory/rules.md`'de `[scope: <proje>]` etiketli kural yalnız o projenin oturumlarında yüklenir.
- **Yakalar:** `Ctrl+Alt+B` → anında açılan pencere: öndeki tarayıcı sekmesi, kopyalanan link/metin/resim/dosya, pencere görüntüsü (`Alt+tuş` ile seç), bir not → `inbox/`; `Ctrl+F` ile beyinde ara. AI sonra okuyup yerine koyar. → [Yakalama](docs/guide/capture.md)
- **İçini çıkarır:** `brain extract <kart>` (ya da `brain capture <x> --extract`): YouTube altyazısı (yt-dlp), ses/video konuşması (whisper), PDF (pdftotext), DOCX, web makalesi metni `inbox/.raw/`'a. Yardımcı program yoksa atlar ve ne kurulacağını söyler (`brain extras`); hiçbir şey kendiliğinden kurulmaz. "inbox'ı işle" deyince AI bunu kendisi çalıştırır.
- **Her projede çalışır:** `brain link` ile başka bir klasörde de aynı beyin. → [Komutlar](docs/guide/commands.md)
- **Hiçbir şeyi kaybetmez:** silme = `trash/`'e taşıma; güncellemeden önce tam yedek; `brain undo` bir ajan oturumunun beyinde değiştirdiği her şeyi gösterir ve tek komutla geri alır (`--apply`; oturumun sürümü `trash/`'e). → [Güncelleme](docs/guide/update.md)
- **Korur:** şifre ve anahtarı beyne yazmadan yakalar; `private/` AI'dan saklıdır (AI okumaz, aramada çıkmaz; ama eşitleme açıksa git yedeğine ve Drive'a diğer notlar gibi girer).
- **Kendini kontrol eder:** `brain doctor` (kırık link, linksiz not, kopya not çiftleri, şablon, gizli bilgi ...), token maliyeti `brain doctor --tokenReport`.
- **Tarayıcıda açılır:** `brain web`: notları oku / düzenle (`notes/` serbest notlar, araç çubuğu ve `/` menüsü, Markdown yardımı, önizlemede tıklanan görev kutuları, başlıktan camelCase dosya adı), yakala, tek kutudan her güne görev (gün okları) ve görev panosu (Kanban), gözden geçirme, arama, eşitleme, Obsidian'daki gibi bağlantı grafiği (Graph); telefona uygun. Yerelde ya da sunucuda Cloudflare Access arkasında. → [Web](docs/guide/web.md)
- **Eşitler (isteğe bağlı):** özel GitHub reposu üzerinden PC ↔ sunucu ↔ ikinci PC; Google Drive'a yedek. → [Eşitleme](docs/guide/sync.md) · [Sunucu](docs/guide/server.md)
- **Obsidian ile açılır.** → [Obsidian](docs/guide/obsidian.md)

<details>
<summary>Bilinçli olarak yapmadıkları</summary>

- Notlar tek kaynaktır; arama indeksi (SQLite) yalnız silinebilir bir önbellek. Beyin yalnız İngilizce: Türkçe arama ya da çeviri yok (K22).
- Arka planda AI çalışmaz (gece derleyici, ikinci ücretli model yok); inbox'ı da kendiliğinden işlemez, sen söyleyince işler. Tek zamanlanmış iş, açarsan, eşitleme kontrolüdür (git + rclone; AI değil). Oturum sonundaki link bloğu ve ilk arama indeksi de AI değil, kısa birer Python işi.
- Global ayar yok: her şey klasör bazında ve geri alınabilir. Beyin dışına yazılanlar: [listesi](docs/guide/outsideWrites.md).
- Kalıcı silme yok; çöpü yalnız sen boşaltırsın.
- Codex ve Antigravity'de yazma öncesi gizli bilgi engeli yok (yalnız Claude'da).
- Sunucuya kendisi bağlanmaz, sunucu kurmaz: sunucu adımları [komut listesi](docs/guide/server.md) olarak verilir.
</details>

## İsteğe bağlı özellikler

Çekirdek (hafıza, kayıt, kartlar, doctor, çöp) her zaman açık. Gerisi tek komutla açılır / kapanır; açmazsan hiçbir iz bırakmaz. Sunucusu olmayan biri hepsini atlayabilir.

| Özellik | Aç | Kapat | Varsayılan | Neye yazar |
|---|---|---|---|---|
| Kısa `brain` komutu | `brain path on` | `brain path off` | kapalı | kullanıcı PATH'i (Windows) / `~/.local/bin/brain` (Linux) |
| Yakalama kısayolu `Ctrl+Alt+B` (Windows) | `brain hotkey on` | `brain hotkey off` | kapalı | Arka planda küçük bir dinleyici (pythonw, ~30 MB bellek, boşta işlemci kullanmaz) ve Başlangıç klasöründe bir kısayol |
| Başka proje klasöründe beyin | `brain link` | `brain unlink` | - | o klasörün ajan ayar dosyaları |
| Her mesajda ilgili notlar (recall) | `brain recall on` | `brain recall off` | açık | `%LOCALAPPDATA%\brain\recall\` (oturumda gösterilen not yolları), `recall.json` |
| Yeni sürüm bildirimi | `brain update --notice on` | `... off` | açık | `%LOCALAPPDATA%\brain\update.json` |
| Web görünümü (yerel) | `brain web` | `brain web --stop` | çalıştırınca | `%LOCALAPPDATA%\brain\web\` (paketler dahil) |
| Git eşitleme | `brain sync init <repo>` / `brain sync on` | `brain sync off` | kapalı | beyinde `.git/` |
| Eşitleme modu | `brain sync mode auto\|live\|manual` | - | `auto` | `.git/brain/config.json` |
| Boşta gönderme süresi | `brain sync idle <dk>` | - | 60 dk | aynı |
| Zamanlanmış kontrol | `brain sync schedule on` | `brain sync schedule off` | kapalı | Görev Zamanlayıcı / systemd kullanıcı zamanlayıcısı |
| Google Drive yedeği | `brain sync drive set gdrive:brain` | `brain sync drive off` | kapalı | Drive'da klasör (rclone) |
| Web sunucu biçimi (Docker + Cloudflare Access) | [Sunucu](docs/guide/server.md) | `docker compose down` | - | sunucu |
| Obsidian | [Obsidian](docs/guide/obsidian.md) | - | - | beyinde `.obsidian/` |

## Kullanım

AI'a doğal cümleyle söyle (ya da `/brain` yazıp listeden seç):

| Söyle | Ne olur |
|---|---|
| "beni tanı" | sorular sorar, profiline yazar |
| "inbox'ı işle" | yakalananları okur, özetler, yerine taşır |
| "günü değerlendir" / "haftayı değerlendir" | planı işaretler, özet çıkarır |
| "son 10 günü özetle" | ne yapıldı, ne bekliyor, ne unutuldu |
| "hafızamı kontrol et" | eskimiş ve çelişen bilgiyi bulur, onaysız değiştirmez |
| "beynimi kontrol et" / "beynimi güncelle" | doctor / güncelleme, onayınla |

Hepsi ve ayrıntıları: [Neler söyleyebilirsin](docs/guide/skills.md).

### İlk 5 dakika

<details>
<summary>Kurulumdan sonra sırayla dene</summary>

1. Beyin klasöründe Claude Code'u (veya `codex` / `agy`) aç. Profil boşsa tanışma soruları gelir.
2. Bir karar söyle: "X projesinde Python kullanacağım çünkü ekip biliyor." AI sormadan kaydetmeli, `saved: ...` yazmalı.
3. **Yeni** oturumda sor: "X'te hangi dili seçmiştik, neden?" Hatırlamalı.
4. "Yarın için plan yap: ..." de; `plans/<yarın>.md`'ye yazılmalı.
5. Bir proje klasöründe `brain link`, orada yeni oturum aç, projeyle ilgili bir şey söyle.
6. Bir link kopyala, `Ctrl+Alt+B`, "neden?"e bir şey yaz, Enter. Sonra "inbox'ı işle".
</details>

## Komutlar

En sık kullanılanlar:

| Komut | Ne yapar |
|---|---|
| `brain search <kelimeler>` | notlarda sıralı arama (`"ifade"`, `--folder`, `--private`, `--json`; `--reindex`: indeksi yeniden kur) |
| `brain recall on\|off\|status` | her mesajda uyan notları göster / gösterme |
| `brain related [--all] [--preview] [--remove]` / `brain moc <klasör>` | ilgili notlara link bloğu (`--remove`: hepsini kaldır) / klasörün içindekiler listesi |
| `brain task add\|list\|done\|move\|show` | görev notları: ekle, listele, kanıtla kapat, durum değiştir |
| `brain capture [<link\|dosya\|"metin">] [--extract]` | `inbox/`'a yakalar (argümansız: pano) |
| `brain extract <kart>\|--all` / `brain extras` | yakalananın metnini çıkarır / yardımcı programların durumu |
| `brain undo [<oturum>] [--apply] [--diff]` / `--list` | bir ajan oturumunun değişikliklerini gösterir / geri alır |
| `brain doctor [--fix]` | beynin sağlığı; güvenli onarımlar yalnız `--fix` ile |
| `brain link` / `brain unlink` | bulunduğun proje klasörünü beyne bağlar / ayırır |
| `brain update [--check]` | yeni sürüm var mı bakar, yedekleyip günceller |
| `brain trash <yol>` / `brain restore` | çöpe taşır / geri koyar |
| `brain web [--readOnly]` / `--stop` | beyni tarayıcıda açar (127.0.0.1) / kapatır |
| `brain sync [now\|status\|...]` | isteğe bağlı eşitleme: şimdi eşitle, durum, aç/kapat, Drive |
| `brain setup` | klonlanan / kopyalanan beyinde bu makinenin hook dosyaları |

Tümü (deploy, migrate, rollback, cards, hotkey, path, sync ...): [Komutlar](docs/guide/commands.md).

## Belgeler

| Kullanım | |
|---|---|
| [Nasıl çalışır](docs/guide/howItWorks.md) | hook'lar, token maliyeti, bağlam, kartlar, gizli bilgi |
| [Dosya yapısı](docs/guide/structure.md) | beyin ve brainDev klasörleri |
| [Komutlar](docs/guide/commands.md) | her komut ve seçenekleri (arama, recall, linkler, görevler, undo, extract dahil) |
| [Yakalama](docs/guide/capture.md) | kısayol, link kuralları, Web Clipper |
| [Neler söyleyebilirsin](docs/guide/skills.md) | beceriler |
| [Güncelleme](docs/guide/update.md) | deploy, yedek, geri alma, geçiş |
| [Beyin dışına yazılanlar](docs/guide/outsideWrites.md) | bilgisayarda beyin dışında ne var, nasıl silinir |
| [Obsidian](docs/guide/obsidian.md) | kurulum ve günlük kullanım |
| [Web](docs/guide/web.md) | `brain web`: paneller, güvenlik, sayfanın kaynağı |
| [Eşitleme](docs/guide/sync.md) | git sync: ne zaman çalışır, modlar, çakışmalar, Drive yedeği |
| [Sunucu](docs/guide/server.md) | sunucu kurulumu: senin çalıştıracağın komutlar (klon, zamanlayıcı, rclone, Docker, Cloudflare Access) |
| [Beyin veri biçimi](docs/brainFormat.md) | dosya adları, başlıklar, ön bilgi (sözleşme) |

<details>
<summary>Geliştirme belgeleri</summary>

| Dosya | İçerik |
|---|---|
| [docs/design.md](docs/design.md) | **Ana belge:** kararlar (K1-K22), yol haritası, aday ve reddedilen özellikler, açık sorular |
| [docs/sessionLog.md](docs/sessionLog.md) | oturum özetleri (en yeni üstte), açık test izleri |
| [docs/plans/nextSteps.md](docs/plans/nextSteps.md) | **sıradaki işler** (0.8.0 sonrası, kullanıcıyla konuşulacaklar) |
| [docs/plans/v080Plan.md](docs/plans/v080Plan.md) | 0.8.0 planı: arama, recall, linkler, undo, extract, görevler (yol haritası 29) |
| [docs/plans/syncPlan.md](docs/plans/syncPlan.md) | eşitleme + sunucu + web v2 planı (yol haritası 7) |
| [docs/plans/webV2Plan.md](docs/plans/webV2Plan.md) | web v2 renkleri ve token eşlemesi |
| [docs/plans/webPlan.md](docs/plans/webPlan.md) | web arayüzü v1 planı (yol haritası 28, uygulandı) |
| [docs/plans/structurePlan.md](docs/plans/structurePlan.md) | dosya yapısının gerekçesi |
| [docs/plans/implementationPlan.md](docs/plans/implementationPlan.md) · [Questions](docs/plans/implementationQuestions.md) · [Report](docs/plans/implementationReport.md) | 0.4 uygulama planı, kararlar, rapor |
| [docs/plans/runs/](docs/plans/runs/) | adım raporları ve incelemeler |
| [docs/analysis/](docs/analysis/) | reference incelemeleri, referans kıyası, araştırma |
| [docs/references/](docs/references/) | inceleme parça raporları; [brain ve trialBrain kıyası](docs/references/brainVsTrialBrainReport.md) (0.8.0'ın kaynağı) |
| [docs/logs/trialBrainInstallLog.md](docs/logs/trialBrainInstallLog.md) | trialBrain kurulum ve kaldırma listesi (trialBrain 2026-12-18'de kaldırıldı) |
</details>

## Geliştirme

<details>
<summary>Klasörler, araçlar, kurallar</summary>

- **brainDev** (bu depo): kod burada yazılır. **Beyin** (ör. `C:\LyeusV\brain`): yalnız notlar; kodu `brain deploy` ile alır. **trialBrain**: reference denemesiydi; 2026-12-18'de tüm izleriyle kaldırıldı. Yollar örnektir, hiçbiri sabit değil (K12).
- Testler: `python -m unittest discover -s tests -t .` (geçici klasörde, gerçek beyne dokunmaz). Web sunucu testleri web venv'inin Python'uyla tam çalışır; Linux: WSL'de `python3 -m unittest ...`.
- Web sayfası: `cd web && npm install && npm run build` (çıktı `runtime/web/static/`, commit edilir; beyin Node istemez).
- Araçlar: `tools/snapshot.ps1` (dış iz kontrolü), `tools/agentScenario.py` (gerçek `claude -p` senaryoları).
- Kurallar ([AGENTS.md](AGENTS.md)): İngilizce camelCase adlar, emoji yok; tarih `YYYY-MM-DD`, saat `HH:mm`; önce sadelik, standart kütüphane; beyin dışına yazılan her şey belgeli ve geri alınabilir; kararlar `docs/design.md`'de; bu README davranış değişince aynı commit'te güncellenir.
</details>
