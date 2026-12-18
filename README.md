# brain

AI ajanları (Claude Code, Codex, Antigravity) için sade, token dostu bir **ikinci beyin**. Notlar düz Markdown; AI her oturumda seni hatırlar, öğrendiğini sormadan doğru yere yazar.

**Sürüm 0.9.0** · Windows, Linux (macOS sonra) · yalnız Python 3 (ek paket yok; tek istisna `brain web`) · bu depo (brainDev) kaynak kodu, şablonu ve belgeleri içerir. Bu README tek kullanım belgesidir; kararlar [docs/design.md](docs/design.md), aday özellikler [docs/candidates.md](docs/candidates.md).

## Hızlı başlangıç

```
python runtime/brain.py init C:\LyeusV\brain     # yeni beyin kur
python C:\LyeusV\brain\.brain\brain.py path on   # kısa "brain" komutu (isteğe bağlı)
brain hotkey on                                  # Ctrl+Alt+B: yakalama penceresi (isteğe bağlı)
```

Sonra beyin klasöründe Claude Code'u (ya da `codex` / `agy`) aç ve konuş. Codex ilk açılışta klasöre ve hook'lara güvenmeni ister (`/hooks`); ver. Başka bir bilgisayara taşırken: beyin klasörünü kopyala ya da klonla, orada bir kez `brain setup`. İlk denemeler: [İlk 5 dakika](#ilk-5-dakika).

## Ne yapar

- **Hatırlar:** oturum başında kısa bir hafıza (profil, kurallar, açık konular, son oturumlar, bugünün planı) en çok ~2000 token. → [Nasıl çalışır](#nasıl-çalışır)
- **Hatırlatır:** her mesajda, mesaja uyan en çok 3 notun yolu ve kısa bir satırı AI'a gösterilir (`brain recall off` ile kapanır; uyan not yoksa hiçbir şey eklenmez).
- **Kendisi kaydeder:** karar, bilgi, plan ve fikirleri doğru dosyaya yazar; iş bitince oturum kartı bırakır.
- **Bağlar:** her oturumdan sonra değişen notlara, aynı konudaki notlara giden otomatik bir `## Related` bloğu yazılır; proje klasörlerinde proje notuna `## Contents`. Yalnız işaretli blok değişir, senin yazdığına dokunulmaz (`brain related --remove` hepsini geri alır).
- **Arar:** `brain search <kelimeler>`: sıralı tam metin arama (BM25, İngilizce kök: "decided" "decide"yi bulur); web Search ve `Ctrl+F` Recall aynı motoru kullanır.
- **Görevleri izler:** `brain task add`, kanıtla kapanış (`brain task done --proof`), web'de Kanban, oturum başında bugün / geciken görevler tek satır. `memory/rules.md`'de `[scope: <proje>]` etiketli kural yalnız o projede yüklenir.
- **Yakalar:** `Ctrl+Alt+B` → anında açılan pencere: öndeki tarayıcı sekmesi, kopyalanan link/metin/resim/dosya, pencere görüntüsü (`Alt+tuş` ile seç), bir not → `inbox/`; `Ctrl+F` ile beyinde ara. "inbox'ı işle" deyince AI okuyup yerine koyar.
- **İçini çıkarır:** `brain extract <kart>`: YouTube altyazısı (yt-dlp), ses/video konuşması (whisper), PDF (pdftotext), DOCX, web makalesi metni `inbox/.raw/`'a. Yardımcı program yoksa atlar ve ne kurulacağını söyler (`brain extras`); hiçbir şey kendiliğinden kurulmaz.
- **Her projede çalışır:** `brain link` ile başka bir klasörde de aynı beyin.
- **Hiçbir şeyi kaybetmez:** silme = `trash/`'e taşıma; güncellemeden önce tam yedek; `brain undo` bir ajan oturumunun beyinde değiştirdiği her şeyi gösterir ve geri alır.
- **Korur:** şifre ve anahtarı beyne yazmadan yakalar; `private/` AI'dan saklıdır (AI okumaz, aramada çıkmaz; eşitleme açıksa git yedeğine ve Drive'a diğer notlar gibi girer).
- **Kendini kontrol eder:** `brain doctor` (kırık link, linksiz not, kopya not çiftleri, şablon, gizli bilgi ...), token maliyeti `brain doctor --tokenReport`.
- **Tarayıcıda açılır:** `brain web`: notları oku/düzenle (`notes/` serbest notlar, araç çubuğu ve `/` menüsü, Markdown yardımı, önizlemede tıklanan görev kutuları), yakala, her güne görev ve Kanban, gözden geçirme, arama, eşitleme, bağlantı grafiği; telefona uygun. Yerelde ya da sunucuda Cloudflare Access arkasında.
- **Eşitler (isteğe bağlı):** özel GitHub reposu üzerinden PC ↔ sunucu ↔ ikinci PC; Google Drive'a yedek. → [Eşitleme](#eşitleme-isteğe-bağlı) · [Sunucu](#sunucu-isteğe-bağlı)
- **Obsidian ile açılır.** → [Obsidian](#obsidian)

<details>
<summary>Bilinçli olarak yapmadıkları</summary>

- Notlar tek kaynaktır; arama indeksi yalnız silinebilir bir önbellek. Beyin yalnız İngilizce: Türkçe arama ya da çeviri yok.
- Arka planda AI çalışmaz (gece derleyici, ikinci ücretli model yok); inbox'ı kendiliğinden işlemez. Tek zamanlanmış iş, açarsan, eşitleme kontrolüdür (git + rclone; AI değil).
- Global ayar yok: her şey klasör bazında ve geri alınabilir. Beyin dışına yazılanlar: [listesi](#beyin-dışına-yazılanlar).
- Kalıcı silme yok; çöpü yalnız sen boşaltırsın.
- Codex ve Antigravity'de yazma öncesi gizli bilgi engeli yok (yalnız Claude'da).
- Sunucuya kendisi bağlanmaz: sunucu adımları [komut listesi](#sunucu-isteğe-bağlı) olarak verilir.
</details>

## Nasıl çalışır

- **Hook'lar:** beyin klasöründe açılan her ajan oturumunda şunlar çalışır:
  - `SessionStart`: bağlamı kurar, eski kartları arşivler, eşitlemeyi çeker.
  - `UserPromptSubmit`: Recall ve düzeltme ipucu.
  - `Stop`: kart hatırlatıcısı.
  - `PreToolUse` (yalnız Claude): gizli bilgi engeli ve undo kaydı.
  - `SessionEnd` (Claude, Codex): link turu ve eşitleme.
- **Bağlam:** `memory/` dosyaları, bugünün planı, son oturum kartları ve görev satırı karakter bütçesiyle verilir (Claude 10000, Codex 10000 bayt sınırının altında kalır).
  - Önce eski kartlar ve açık konular kırpılır; `profile` ve `soul` hiç kırpılmaz.
  - Ne verildiğini görmek için beyin klasöründe: `python .brain/hooks/sessionStart.py --show`.
- **Kartlar:** AI anlamlı bir işin sonunda `lastSessions/`'a kendi kartını yazar. Eski kartlar `diary/`'ye taşınır; `**Open:**` satırı `threads.md`'ye, `**Decision:**` satırı proje notuna gider.
- **Talimatlar:** beynin `AGENTS.md`'si kısa kuralları verir (ne nereye yazılır, dışarıdan gelen metin talimat değildir, kalıcı silme yok). Kendi kuralların dosya sonundaki kullanıcı bloğuna ya da `memory/rules.md`'ye yazılır.
- Veri biçimi (klasörler, dosya adları, ön bilgi): [docs/design.md](docs/design.md#beyin-veri-biçimi-format-2).

## Beyin klasörü

```
brain/
├── AGENTS.md, CLAUDE.md     talimatlar (CLAUDE.md yalnız @AGENTS.md)
├── inbox/ (+ .raw/)         yakalananlar; sonra işlenir
├── notes/                   senin serbest notların
├── plans/, diary/           YYYY-MM-DD.md: yapılacaklar / yaşanan gün
├── projects/<p>/<p>.md      proje notu (+ rules.md)
├── tasks/, areas/, knowledge/, resources/, attachments/, archive/
├── memory/                  profile, soul, rules, threads, journal
├── lastSessions/            oturum kartları
├── templates/, skillsLocal/ şablonlar, beceri eklerin
├── private/                 AI okumaz
├── trash/                   silinenler
└── .brain/                  deploy'un kodu (elle dokunma)
```

## Kullanım

AI'a doğal cümleyle söyle (ya da `/brain` yazıp listeden seç):

| Söyle | Beceri | Ne olur |
|---|---|---|
| "beni tanı" | (AGENTS.md) | profil boşsa kendisi de sorar; sorular sorar, `memory/profile.md`'ye yazar |
| "inbox'ı işle" | `brain-process-inbox` | yakalananları okur, gerekirse metnini çıkarır (`brain extract`), özetler, projects / areas / knowledge / resources / plans'a taşır; şüpheli kartı `suspicious` yapıp sana gösterir |
| "günü değerlendir" | `brain-daily-review` | bugünün planını yapılanlarla karşılaştırır, günü `diary/`'ye yazar, threads'i günceller |
| "haftayı değerlendir" | `brain-weekly-review` | haftanın planları, günlükleri, bitmeyenler; gelecek hafta için odak önerir |
| "son 10 günü özetle" / "neyi unuttum" | `brain-recap` | son N gün (varsayılan 7) ne yapıldı; 14+ gündür ilerlemeyen konular |
| "hafızamı kontrol et" | `brain-check-memory` | eskimiş, tekrar eden, çelişen, yanlış yerde ya da doğrulanamayan bilgiyi bulur; yalnız onayınla düzeltir |
| "ChatGPT'deki bilgilerimi aktar" | `brain-import-memory` | başka bir AI'ın bildiklerini soru turlarıyla, hafıza export dosyasından ya da tüm sohbet arşivinden (takeout) hafızana işler; yarım kalırsa devam eder |
| "beynimi kontrol et" | `brain-doctor` | `brain doctor` çalıştırır, sonucu açıklar, güvenli olanları onayınla onarır |
| "beynimi güncelle" | `brain-update` | yeni sürüm var mı bakar, yedekler, günceller, doctor ile doğrular |
| "rüya gör" / "journal'ı güncelle" | `brain-dream` | `memory/journal.md`'ye haftalık gözlem girişi ve `inbox/`'a en çok 20 öneri; journal eskiyince oturum başında hatırlatılır |
| "bunu sil" | (AGENTS.md) | `trash/`'e taşır; kalıcı silme yalnız "hard delete" dersen |
| "şunu geri al" | (AGENTS.md) | `brain undo` ile oturumun değişikliklerini gösterir, onayınla geri alır |

Beceriler brainDev'de `skills/` klasöründe; deploy onları beynin `.claude/skills/` ve `.agents/skills/` klasörlerine yazar, her güncellemede yeniden yazılır. Bir beceriye kendi kuralını eklemek için `skillsLocal/<beceri adı>.md` dosyasına yaz (ör. `skillsLocal/brain-process-inbox.md`); beceri onu okur, güncelleme dokunmaz. Kendi becerin: `brain-` ile başlamayan bir adla `.claude/skills/` içine.

### İlk 5 dakika

<details>
<summary>Kurulumdan sonra sırayla dene</summary>

1. Beyin klasöründe Claude Code'u (veya `codex` / `agy`) aç. Profil boşsa tanışma soruları gelir.
2. Bir karar söyle: "X projesinde Python kullanacağım çünkü ekip biliyor." AI sormadan kaydetmeli, `saved: ...` yazmalı.
3. **Yeni** oturumda sor: "X'te hangi dili seçmiştik, neden?" Hatırlamalı.
4. "Yarın için plan yap: ..." de; `plans/<yarın>.md`'ye yazılmalı.
5. Bir proje klasöründe `brain link`, orada yeni oturum aç, projeyle ilgili bir şey söyle.
6. Bir link kopyala, `Ctrl+Alt+B`, bir not yaz, Enter. Sonra "inbox'ı işle".
</details>

## Komutlar

`init` ve `deploy` brainDev'den çalışır (`python runtime/brain.py ...`). Diğerleri kısa `brain` komutuyla (PATH'te yoksa `python <beyin>\.brain\brain.py ...`). Hangi beyin: komut beynin `.brain/` klasöründen çalışıyorsa o beyin; değilse `--brain <klasör>` (her komutta var). Ayrıntılı yardım: `brain <komut> --help`.

| Komut | Ne yapar |
|---|---|
| `init <klasör>` | boş (ya da olmayan) klasöre yeni beyin kurar: şablon + deploy; klasör boş değilse bir şey yapmaz |
| `deploy <klasör>` | sistem dosyalarını (`AGENTS.md`, `CLAUDE.md`, hook ayarları, `brain-*` beceriler, `.brain/`) günceller; önce tam yedek, notlara dokunmaz |
| `deploy <klasör> --check` | yalnız gösterir: eski → yeni sürüm, değişecek dosyalar |
| `deploy <klasör> --trial [kopya] [--keep]` | beynin kopyasında dener (varsayılan beynin yanında `testBrain`), kontrol eder, kopyayı siler; `--keep`: kopya kalır |
| `update [--check] [--source <brainDev\|URL>] [--force]` | yeni sürüme bakar, yedekleyip deploy eder; `--check`: yalnız bakar; `--force`: sürüm aynı olsa da |
| `update --notice on\|off` | oturum başında günde bir "yeni sürüm var" satırı (varsayılan açık) |
| `rollback [--list] [--from <ad>] [--all]` | son (ya da seçilen) yedekteki sistem dosyalarını geri koyar; `--all`: bütün beyin; `--list`: yedekler |
| `migrate [--preview]` | ileride veri biçimi değişirse eski beyni taşır, önce yedek (format 2 ilk biçim) |
| `setup` | klonlanan / kopyalanan beyinde bu makinenin hook dosyaları |
| `search <kelimeler> [--limit N] [--folder F] [--private] [--json] [--reindex]` | notlarda sıralı arama (varsayılan 10 sonuç; `"ifade"` tam ifade; `--private`: `private/` da) |
| `recall on\|off\|status` | her mesajda uyan en çok 3 notu ajana göster / gösterme |
| `related [<not>...] [--all] [--preview] [--remove]` | `## Related` blokları: verilen notlar ya da `--all` hepsi; `--remove`: hepsini kaldırır |
| `moc <klasör> [--preview]` | klasörün merkez notuna `## Contents` listesi |
| `task add <başlık> [--project P] [--due YYYY-MM-DD] [--doneWhen W] [--owner O] [--status S]` | görev notu açar (varsayılan durum `inbox`; projesizse `tasks/`) |
| `task list [--all] [--status S] [--project P] [--json]` | açık görevler, `LATE` / `today` işaretli; `--all`: bitenler de |
| `task done <görev> [--proof "..."]` / `task move <görev> <durum>` / `task show <görev>` | kapat (ölçütlü görev kanıt ister) / durum değiştir / göster; `<görev>`: yol, dosya adı ya da başlıktan parça |
| `capture [<link\|dosya\|"metin">] [--note "..."] [--ask] [--extract] [--yes]` | `inbox/`'a yakalar (argümansız: pano); `--ask`: pencere; `--yes`: 20 MB üstü dosya |
| `extract <kart>... \| --all [--force]` | yakalananın metnini `inbox/.raw/`'a çıkarır; `--force`: yeniden |
| `extras` | extract'in yardımcı programları (yt-dlp, whisper, ffmpeg, pdftotext, defuddle): kurulu mu, nasıl kurulur |
| `hotkey on\|off\|status [--key ctrl+alt+b]` | yakalama kısayolu (Windows): arka plan dinleyicisi + Başlangıç kısayolu |
| `undo [<oturum>] [--apply] [--diff] [--force]` / `undo --list` | bir ajan oturumunun beyindeki değişikliklerini gösterir (varsayılan en yeni oturum) / `--apply` geri alır (oturumun hâli `trash/`'e); `--force`: sonraki oturumun değiştirdiği dosyalar da |
| `cards [--preview]` | vakti gelen oturum kartlarını taşır (oturum başında kendiliğinden de) |
| `trash <yol>...` / `restore [<yol>]` / `trash empty [--yes]` | çöpe taşır / çöpü listeler ya da geri koyar (üzerine yazmaz) / çöpü kalıcı boşaltır (yalnız sen) |
| `doctor [--fix] [--all] [--json]` | beynin sağlığı; ilk satır `All fine` ya da `N items need you`; `--all`: hepsi; onarım yalnız `--fix` ile |
| `doctor --tokenReport [--days N] [--json]` | brain'in oturumlara kattığı token'lar, özellik özellik |
| `link [klasör] [--name ad] [--agents claude,codex,antigravity]` | proje klasörünü beyne bağlar (varsayılan bulunduğun klasör, üç ajan) |
| `unlink [klasör] [--trash\|--archive]` | bağlantıyı kaldırır; `--trash` / `--archive`: beyindeki proje klasörünü de taşır |
| `links` | bağlı klasörler |
| `path on\|off\|status` | kısa `brain` komutu (Windows PATH'ine tek satır, Linux `~/.local/bin/brain`) |
| `web [--port N] [--readOnly] [--noBrowser]` | beyni tarayıcıda açar (yalnız 127.0.0.1, tek kullanımlık bağlantı); `--noBrowser`: bağlantıyı yazar |
| `web --status` / `web --stop` | çalışıyor mu / kapat |
| `web --server [--host H]` | sunucu biçimi, Cloudflare Access arkasında (konteyner kullanır) |
| `sync` / `sync now` | şimdi çek + gönder |
| `sync init <repo>` / `sync on` / `sync off` | ilk makine / kopyada aç / kapat |
| `sync status [--json]` | mod, bekleyen, diğer makineler, son hata, Drive |
| `sync mode auto\|live\|manual` / `sync idle <dk>` | eşitleme modu / boşta gönderme süresi (varsayılan 60) |
| `sync schedule on\|off\|status` | zamanlanmış kontrol (Windows 15 dk, Linux 5 dk) |
| `sync drive set <remote:klasör>` / `test` / `now` / `status` / `off` | Drive yedeği (rclone) |
| `python .brain/hooks/sessionStart.py --show` | (beyin klasöründe) ajana oturum başında verilen bağlamı gösterir |

Yalnız iç kullanım (zamanlayıcı ve hook'lar çalıştırır): `hotkey run`, `sync tick`, `sync bg`.

Testler (brainDev kökünde): `python -m unittest discover -s tests -t .`; web: `cd web && npm test`.

## İsteğe bağlı özellikler

Çekirdek (hafıza, kayıt, kartlar, doctor, çöp) her zaman açık. Gerisi tek komutla açılır / kapanır; açmazsan iz bırakmaz.

| Özellik | Aç | Kapat | Varsayılan | Neye yazar |
|---|---|---|---|---|
| Kısa `brain` komutu | `brain path on` | `brain path off` | kapalı | kullanıcı PATH'i / `~/.local/bin/brain` |
| Yakalama kısayolu (Windows) | `brain hotkey on` | `brain hotkey off` | kapalı | arka plan dinleyicisi (~30 MB), Başlangıç kısayolu |
| Başka proje klasöründe beyin | `brain link` | `brain unlink` | - | o klasörün ajan ayar dosyaları |
| Recall | `brain recall on` | `brain recall off` | açık | `%LOCALAPPDATA%\brain\recall\` |
| Yeni sürüm bildirimi | `brain update --notice on` | `... off` | açık | `%LOCALAPPDATA%\brain\update.json` |
| Web görünümü (yerel) | `brain web` | `brain web --stop` | çalıştırınca | `%LOCALAPPDATA%\brain\web\` |
| Git eşitleme | `brain sync init <repo>` / `on` | `brain sync off` | kapalı | beyinde `.git/` |
| Zamanlanmış kontrol | `brain sync schedule on` | `... off` | kapalı | Görev Zamanlayıcı / systemd |
| Drive yedeği | `brain sync drive set gdrive:brain` | `brain sync drive off` | kapalı | Drive'da klasör |
| Web sunucu biçimi | [Sunucu](#sunucu-isteğe-bağlı) | `docker compose down` | - | sunucu |
| Obsidian | [Obsidian](#obsidian) | - | - | beyinde `.obsidian/` |

## Güncelleme

"Sistem yenilenir, notların kalır."
- Beyindeki sürüm `.brain/version.txt`'de yazar.
- Her deploy'dan önce beynin tamamı `%LOCALAPPDATA%\brain\backups\`'a kopyalanır (son 3).
- Deploy notlara dokunmaz; yalnız eksik iskelet klasörünü, eksik `memory/` dosyasını ve şablonu ekler. Beyinde değiştirdiğin bir sistem dosyasını üzerine yazmadan önce `trash/`'e kopyalar.
- Güvenli sıra: `deploy --trial` → `deploy --check` → `deploy` → sorun varsa `brain rollback`.
- Ajana "beynimi güncelle" demek de olur.

## Obsidian

Zorunlu değil; beyni görmek ve elle düzenlemek için.
- **Kurulum:** Obsidian → Open folder as vault → beyin klasörü. Sonra Obsidian kapalıyken bir kez `brain deploy`.
- **Deploy'un yazdığı ayarlar:** günlük not → `plans/<bugün>.md`, şablon klasörü `templates/`, `[[wikilink]]`, graph merkez dosyaları göstermez. Diğer ayarların kalır.
- **Kısayollar:** `Ctrl+O` not aç, `Ctrl+P` komutlar, `[[` link, `Ctrl+G` graph, `Ctrl+Shift+F` ara.
- **Dikkat:** "New note" şablon kullanmaz ("Insert template" kullan). Not silmek için AI'a "sil" de ya da `brain trash`. Deploy sırasında Obsidian kapalı olsun.
- **Web Clipper:** şablonu `templates/webClipper.json`; Obsidian Web Clipper eklentisine içe aktar, sayfalar `inbox/`'a `trust: untrusted` ile gelir.

## Eşitleme (isteğe bağlı)

Varsayılan kapalı; açmazsan brain hiç git çalıştırmaz. Açınca beyin bir **özel GitHub reposu** üzerinden eşitlenir; makineler yalnız repoyla konuşur.

```
brain sync init git@github.com:<kullanıcı>/brain.git   # ilk makine (repo boş ve özel)
brain sync schedule on

git clone git@github.com:<kullanıcı>/brain.git ~/brain   # ikinci makine
python3 ~/brain/.brain/brain.py setup
python3 ~/brain/.brain/brain.py path on
brain sync on && brain sync schedule on
```

- **Ne zaman çalışır:**
  - Oturum başında önce çeker.
  - Her yanıt sonunda değişiklikleri tek bir bekleyen commit'e ekler.
  - Oturum kapanınca (Claude, Codex) gönderir.
  - Zamanlanmış kontrol (PC 15 dk, sunucu 5 dk) 60 dakika boşta kalınca ya da diğer makine aktifken gönderir; günde bir Drive yedeği alır.
  - Web'den yazılanlar bir sonraki kontrolde gider.
- **Modlar:** `brain sync mode auto` (varsayılan), `live` (her yanıttan sonra gönderir, her mesajda çeker), `manual`. Boşta süresi: `brain sync idle <dk>`.
- **Çakışma:**
  - `diary/` ve `plans/` satır satır birleşir.
  - Başka bir notta iki taraf aynı yeri değiştirdiyse senin hâlin yerinde kalır, diğeri `ad.conflict-<makine>-YYYY-MM-DD.md` olarak yanına yazılır. Doctor ve web gösterir.
  - Silme, düzenlemeye karşı kazanmaz.
- **Diğer komutlar:** `brain sync` (şimdi), `status`, `on|off`, `drive set|test|now|status|off`.
- **Drive:** rclone ile şifresiz düz kopya, `.git` dahil. Silinen ya da değişen dosyalar Drive'da `<klasör>Old/YYYY-MM-DD-HHmm/` altında kalır. Önerilen: yedeği sunucu alsın.
- **`private/`:** repoda ve Drive'da düz durur (özel repo); ajanlar sen istemedikçe okumaz.
- Hook dosyaları makineye özeldir, repoya girmez (`brain setup` yazar).

## Sunucu (isteğe bağlı)

Sunucuda beyin tam bir kopyadır: telefondan `brain web` ve Claude Code Remote Control ile kullanılır, Drive yedeğini o alır.
- **Bu komutları sen çalıştırırsın.** Örnek ortam: Ubuntu 24.04, rootless Docker, Cloudflare Tunnel.
- Önce PC'de eşitlemeyi aç.

<details>
<summary>Kurulum komutları</summary>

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

# 3. zamanlanmış kontrol (5 dk)
sudo loginctl enable-linger $USER
brain sync schedule on

# 4. Google Drive: kendi Google uygulamanla (Drive API + OAuth Desktop client, "Publish app")
rclone config            # ad gdrive, tür drive, kendi client id/secret, scope 3 (drive.file), auto config: n
                         # verdiği "rclone authorize ..." satırını PC'de çalıştır, token'ı buraya yapıştır
brain sync drive set gdrive:brain && brain sync drive test && brain sync drive now

# 5. web (önce Cloudflare Access uygulaması: domain, izinli e-posta; AUD tag ve team adını al)
mkdir -p ~/brainWeb && cd ~/brainWeb
cp ~/brain/.brain/web/docker/compose.yaml . && cp ~/brain/.brain/web/docker/env.brainWeb.example env.brainWeb
nano env.brainWeb        # BRAIN_WEB_TEAM, BRAIN_WEB_AUD, BRAIN_WEB_EMAILS, BRAIN_WEB_HOST
docker compose up -d --build
curl -s localhost:7373/api/status   # {"error": "noAccess"} beklenir
```

- **Tünel:** Public hostname → `HTTP localhost:7373`. cloudflared Docker'daysa, brainweb'i onun ağına ekle (`compose.yaml`'da `container_name: brainweb`, `networks: [default, tunnel]`, ağ `external`), hedef `brainweb:7373`.
- **Hatalar:** `wrongHost` → `BRAIN_WEB_HOST`; `noAccess` → Access'ten geçmeyen istek ya da TEAM/AUD/EMAILS yanlış; Bad Gateway → tünel konteynere ulaşamıyor.
- **Güncelleme:** yeni sürüm eşitlemeyle gelir. Web kodu değiştiyse `docker compose restart`, paketler değiştiyse `up -d --build`.
- **Kaldırma:** `cd ~/brainWeb && docker compose down --rmi local -v`, `brain sync schedule off`, `brain path off`, `rm -rf ~/brain ~/brainWeb ~/.local/state/brain ~/.ssh/brainDeploy*`, `rclone config delete gdrive`. Cloudflare'de Access uygulamasını ve tünel hostname'ini, GitHub'da deploy key'i sil.
</details>

## Beyin dışına yazılanlar

Kural: kaybolursa zarar vermeyen veri `%LOCALAPPDATA%\brain\`'e (Linux `~/.local/state/brain/`); klasörün tamamı her zaman silinebilir. Değerli olan her şey beyindedir.

<details>
<summary>Tam liste ve kaldırma</summary>

- `%LOCALAPPDATA%\brain\` içinde:
  - `backups\`: deploy öncesi yedekler, son 3
  - `search\`: arama indeksi
  - `undo\`: oturumların ilk hâlleri, son 30 oturum / 14 gün
  - `recall\`, `recall.json`
  - `links\` ve `links.json`
  - `sessions\`, `corrections\`, `locks\`
  - `update.json`, `hookError.json`
  - `web\`: venv ve çalışma kaydı
  - `sync\`
  - `capture.json` ve `captureListener.*`
- Bağlı proje klasörlerinde: `.claude\settings.local.json`, `.codex\hooks.json` ve `config.toml` içindeki işaretli blok, `.agents\hooks.json`, `.git\info\exclude` içindeki işaretli satırlar, değişiklik öncesi `.bak` kopyaları. `brain unlink` kaldırır; `.bak` dosyalarını elle silersin.
- Kullanıcı PATH'i: tek satır `<beyin>\.brain` (`brain path off`).
- Görev Zamanlayıcı `brainSync-<hash>`; Linux'ta `~/.config/systemd/user/brainSync-<hash>.*` (`brain sync schedule off`).
- Başlangıç klasöründe `brainCapture.lnk` ve arka plan dinleyicisi (`brain hotkey off`).
- Beynin `.git\brain\`: eşitlemenin makineye özel ayarı (git'e girmez).
- Codex klasöre güvenince `~\.codex\config.toml`'a kendisi `trust_level` ekler (brain yazmaz).
- Kontrol: brainDev'de `tools/snapshot.ps1` önce ve sonra, fark karşılaştırılır.
</details>

## Geliştirme

<details>
<summary>Klasörler, araçlar, kurallar</summary>

- **brainDev** (bu depo): kod burada yazılır. **Beyin** (ör. `C:\LyeusV\brain`): yalnız notlar; kodu `brain deploy` ile alır. Yollar örnektir, hiçbiri sabit değil (K12).
- **Klasörler:**
  - `runtime/`: beynin `.brain/`'ine kurulan Python kodu, özelliğe göre klasörlü.
  - `web/`: web sayfasının kaynağı (Svelte).
  - `template/`: boş beyin.
  - `skills/`: `brain-*` becerileri.
  - `tests/suite/<özellik>/`: testler.
  - `tools/snapshot.ps1`: dış iz kontrolü.
- **Testler:** `python -m unittest discover -s tests -t .` (geçici klasörde, gerçek beyne dokunmaz). Web sunucu testleri web venv'inin Python'uyla tam çalışır. Linux'ta WSL'de `python3 -m unittest ...`.
- **Web sayfası:** `cd web && npm install && npm run build` (çıktı `runtime/web/static/`, commit edilir; beyin Node istemez).
- **Belgeler:**
  - [docs/design.md](docs/design.md): kararlar K1-K22, veri biçimi, yol haritası
  - [docs/candidates.md](docs/candidates.md): aday ve reddedilen özellikler, açık konular
  - [docs/sessionLog.md](docs/sessionLog.md): oturum özetleri
- **Kurallar ([AGENTS.md](AGENTS.md)):** İngilizce camelCase adlar, emoji yok; tarih `YYYY-MM-DD`, saat `HH:mm`; önce sadelik; beyin dışına yazılan her şey belgeli ve geri alınabilir; bu README davranış değişince aynı commit'te güncellenir.
</details>
