# brain

AI ajanları (Claude Code, Codex, Antigravity) için sade, token dostu bir **ikinci beyin**. Notlar düz Markdown; AI her oturumda seni hatırlar, öğrendiğini sormadan doğru yere yazar.

**Sürüm 0.6.0** · Windows · yalnız Python 3 (ek paket yok) · bu depo (brainDev) kaynak kodu, şablonu ve belgeleri içerir.

## Hızlı başlangıç

```
python runtime/brain.py init C:\LyeusV\brain     # yeni beyin kur
python C:\LyeusV\brain\.brain\brain.py path on   # kısa "brain" komutu (isteğe bağlı)
brain hotkey on                                  # Ctrl+Alt+B ile yakalama (isteğe bağlı)
```

Sonra beyin klasöründe Claude Code'u aç ve konuş. İlk denemeler: [İlk 5 dakika](#ilk-5-dakika).

## Ne yapar

- **Hatırlar:** oturum başında kısa bir hafıza (profil, kurallar, açık konular, son oturumlar, bugünün planı) en çok ~2000 token. → [Nasıl çalışır](docs/guide/howItWorks.md)
- **Kendisi kaydeder:** karar, bilgi, plan ve fikirleri doğru dosyaya yazar; iş bitince oturum kartı bırakır.
- **Yakalar:** link, metin, dosya → `Ctrl+Alt+B` → `inbox/`; AI sonra okuyup yerine koyar. → [Yakalama](docs/guide/capture.md)
- **Her projede çalışır:** `brain link` ile başka bir klasörde de aynı beyin. → [Komutlar](docs/guide/commands.md)
- **Hiçbir şeyi kaybetmez:** silme = `trash/`'e taşıma; güncellemeden önce tam yedek. → [Güncelleme](docs/guide/update.md)
- **Korur:** şifre ve anahtarı beyne yazmadan yakalar; `private/` AI'dan saklıdır.
- **Kendini kontrol eder:** `brain doctor`, token maliyeti `brain doctor --tokenReport`.
- **Tarayıcıda gösterir:** `brain web`: görevler, gözden geçirme, arama, oturumlar, hafıza; yalnız bu bilgisayarda. → [Web](docs/guide/web.md)
- **Obsidian ile açılır.** → [Obsidian](docs/guide/obsidian.md)

<details>
<summary>Bilinçli olarak yapmadıkları</summary>

- Arama motoru, veritabanı, her mesajda otomatik bağlam yok; AI gerekince dosyalarda kendisi arar.
- Arka plan işi yok (gece derleyici, zamanlanmış görev, ikinci ücretli model).
- Global ayar yok: her şey klasör bazında ve geri alınabilir. Beyin dışına yazılanlar: [listesi](docs/guide/outsideWrites.md).
- Kalıcı silme yok; çöpü yalnız sen boşaltırsın.
- Codex ve Antigravity'de yazma öncesi gizli bilgi engeli yok (yalnız Claude'da).
- Henüz yok: senkron (git + rclone).
</details>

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
| `brain doctor [--fix]` | beynin sağlığı; güvenli onarımlar yalnız `--fix` ile |
| `brain capture [<link\|dosya\|"metin">]` | `inbox/`'a yakalar (argümansız: pano) |
| `brain link` / `brain unlink` | bulunduğun proje klasörünü beyne bağlar / ayırır |
| `brain update [--check]` | yeni sürüm var mı bakar, yedekleyip günceller |
| `brain trash <yol>` / `brain restore` | çöpe taşır / geri koyar |
| `brain web [--readOnly]` / `--stop` | beyni tarayıcıda açar (127.0.0.1) / kapatır |

Tümü (deploy, migrate, rollback, cards, hotkey, path ...): [Komutlar](docs/guide/commands.md).

## Belgeler

| Kullanım | |
|---|---|
| [Nasıl çalışır](docs/guide/howItWorks.md) | hook'lar, token maliyeti, bağlam, kartlar, gizli bilgi |
| [Dosya yapısı](docs/guide/structure.md) | beyin ve brainDev klasörleri |
| [Komutlar](docs/guide/commands.md) | her komut ve seçenekleri |
| [Yakalama](docs/guide/capture.md) | kısayol, link kuralları, Web Clipper |
| [Neler söyleyebilirsin](docs/guide/skills.md) | beceriler |
| [Güncelleme](docs/guide/update.md) | deploy, yedek, geri alma, geçiş |
| [Beyin dışına yazılanlar](docs/guide/outsideWrites.md) | bilgisayarda beyin dışında ne var, nasıl silinir |
| [Obsidian](docs/guide/obsidian.md) | kurulum ve günlük kullanım |
| [Web](docs/guide/web.md) | `brain web`: paneller, güvenlik |
| [Beyin veri biçimi](docs/brainFormat.md) | dosya adları, başlıklar, ön bilgi (sözleşme) |

<details>
<summary>Geliştirme belgeleri</summary>

| Dosya | İçerik |
|---|---|
| [docs/design.md](docs/design.md) | **Ana belge:** kararlar (K1-K19), yol haritası, aday ve reddedilen özellikler, açık sorular |
| [docs/sessionLog.md](docs/sessionLog.md) | oturum özetleri (en yeni üstte), açık test izleri |
| [docs/plans/webPlan.md](docs/plans/webPlan.md) | web arayüzü planı (yol haritası 28, uygulandı) |
| [docs/plans/structurePlan.md](docs/plans/structurePlan.md) | dosya yapısının gerekçesi |
| [docs/plans/implementationPlan.md](docs/plans/implementationPlan.md) · [Questions](docs/plans/implementationQuestions.md) · [Report](docs/plans/implementationReport.md) | 0.4 uygulama planı, kararlar, rapor |
| [docs/plans/runs/](docs/plans/runs/) | adım raporları ve incelemeler |
| [docs/analysis/](docs/analysis/) | reference incelemeleri, referans kıyası, araştırma |
| [docs/references/](docs/references/) | inceleme parça raporları |
| [docs/logs/trialBrainInstallLog.md](docs/logs/trialBrainInstallLog.md) | trialBrain kurulum ve kaldırma listesi |
</details>

## Geliştirme

<details>
<summary>Klasörler, araçlar, kurallar</summary>

- **brainDev** (bu depo): kod burada yazılır. **Beyin** (ör. `C:\LyeusV\brain`): yalnız notlar; kodu `brain deploy` ile alır. **trialBrain**: reference denemesi, referans için; 1.0'dan önce kaldırılacak. Yollar örnektir, hiçbiri sabit değil (K12).
- Testler: `python -m unittest discover tests` (geçici klasörde, gerçek beyne dokunmaz).
- Araçlar: `tools/snapshot.ps1` (dış iz kontrolü), `tools/agentScenario.py` (gerçek `claude -p` senaryoları).
- Kurallar ([AGENTS.md](AGENTS.md)): İngilizce camelCase adlar, emoji yok; tarih `YYYY-MM-DD`, saat `HH:mm`; önce sadelik, standart kütüphane; beyin dışına yazılan her şey belgeli ve geri alınabilir; kararlar `docs/design.md`'de; bu README davranış değişince aynı commit'te güncellenir.
</details>
