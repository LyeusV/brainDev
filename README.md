# brainDev

**brain** sisteminin geliştirme projesi: AI ajanları (Claude Code, Codex, Antigravity) için sade, token dostu, İngilizce isimlendirmeli kişisel ikinci beyin.

- Bu klasör (`C:\LyeusV\code\brainDev`): kaynak kod, şablonlar, belgeler, testler.
- `C:\LyeusV\brain`: beynin kendisi (notlar + hafıza). Doğrudan içinde geliştirme yapılmaz; çalışma kodunu `brain deploy` ile alır.
- `C:\LyeusV\trialBrain`: reference denemesi; sadece referans, iz bırakmadan silinecek.

> **Durum (2026-12-06):** Gerçek beyin `C:\LyeusV\brain`'de kurulu. Claude Code o klasörde açılınca hafızayı otomatik okuyor. Sıradaki: oturum kartı akışı.

## Komutlar

Hepsi brainDev klasöründen çalıştırılır. Sadece Python 3 gerekir, ek paket yok.

| Komut | Ne yapar |
|---|---|
| `python src/brain.py init <klasör>` | Boş (veya olmayan) klasöre yeni beyin kurar: `template/` kopyalanır, ardından `deploy` çalışır. Klasör boş değilse hiçbir şey yapmaz. |
| `python src/brain.py deploy <klasör>` | Var olan beyni günceller: `.brain/` (çalışma kodu) baştan yazılır, `AGENTS.md` / `CLAUDE.md` şablondan farklıysa üzerine yazılır. **Notlara ve `memory/`'ye asla dokunmaz.** |
| `python .brain/context.py` | (Beyin klasöründe) AI'a oturum başında verilen bağlamı ekrana basar: `memory/` dosyaları + bugünün daily notu. Ne gördüğünü kontrol etmek için. |
| `python -m unittest discover tests` | Testleri çalıştırır (geçici klasörde, gerçek beyne dokunmaz). |

Örnek: `python src/brain.py deploy C:\LyeusV\brain`

## Nasıl çalışır

- Claude Code beyin klasöründe açılınca `.claude/settings.json`'daki `SessionStart` hook'u `python .brain/context.py` çalıştırır; çıktısı AI'ın bağlamına girer.
- Bağlam: `memory/profile.md`, `rules.md`, `threads.md`, `lastSession.md` ve `daily/<bugün>.md`. Dosya başına en fazla 2500, toplam 8000 karakter (~2000 token). Sınırlar `src/context.py`'nin başında.
- `private: true` frontmatter'lı dosyalar bağlama girmez.
- **Otomatik kayıt:** AI sormadan kaydeder ve dosyayı kendisi seçer: kişi bilgisi → `profile.md`, düzeltme/tercih → `rules.md`, bitmemiş konu → `threads.md`, gün planı → `daily/`, fikir → `inbox/`, proje → `projects/`. Kurallar beynin `AGENTS.md`'sinde (`template/AGENTS.md`).
- **Oturum kartı:** Anlamlı işten sonra AI `memory/lastSession.md`'nin en üstüne kısa kart yazar (son 5 tutulur). Unutursa `Stop` hook'u (`.brain/cardReminder.py`) oturum başına **bir kez** hatırlatır: sadece dosya değiştirildiyse veya en az 8 mesaj olduysa ve kart bu oturumda yazılmadıysa. Hatırlatma işaretleri `%LOCALAPPDATA%\brain\reminded\` (7 günden eskiler kendiliğinden silinir; klasör tamamen silinebilir).
- **Tanışma:** `profile.md`'de 3'ten az madde (`- ` ile başlayan satır) varsa bağlama tanışma talimatı eklenir; AI ilk cevabında soru sorar. Sonra kendiliğinden kapanır. İstediğin zaman "beni tanı" diyerek tekrar başlatabilirsin.
- Codex ve Antigravity desteği henüz yok.

Bilinmesi gerekenler:
- Beynin `AGENTS.md`'sini elle düzenleme; bir sonraki `deploy` üzerine yazar. Kalıcı kişisel kurallar `memory/rules.md`'ye yazılır. Talimat değişecekse `template/AGENTS.md` değiştirilir ve deploy edilir.
- Beynin `.claude/settings.json`'unu da elle düzenleme (deploy yazar). Kendi Claude ayarların için aynı klasörde `.claude/settings.local.json` kullan.
- `.brain/` sadece deploy edilen koddur, içine elle bir şey koyma; her deploy'da silinip yeniden yazılır.
- `.brain/version.txt`: son deploy zamanı ve brainDev commit'i.
- Hedef klasör brainDev'in içinde olamaz (güvenlik).
- Test notu: `%TEMP%` altındaki (güvenilmemiş) klasörlerde Claude Code `CLAUDE.md`'yi yüklemiyor; hook'lar çalışıyor. Talimat testleri güvenilen bir klasörde yapılmalı.

## Klasörler

| Klasör | İçerik |
|---|---|
| `src/brain.py` | CLI: `init`, `deploy` |
| `src/context.py` | Oturum başı bağlamı (`SessionStart` hook) |
| `src/cardReminder.py` | Oturum kartı hatırlatıcısı (`Stop` hook) |
| `adapters/claude/` | Beyne kopyalanan Claude Code ayarı (hook) |
| `template/` | Yeni beynin iskeleti: klasörler, `memory/` dosyaları, not şablonları, beyin için `AGENTS.md` |
| `tests/` | Testler |
| `docs/` | Belgeler (aşağıda) |
| `tools/` | Yardımcı araçlar (aşağıda) |

## Belgeler

| Dosya | İçerik |
|---|---|
| [docs/design.md](docs/design.md) | Kararlar, mimari, yol haritası, açık sorular |
| [docs/research.md](docs/research.md) | İkinci beyin araştırması: BASB, CODE, PARA, Zettelkasten, AI trendi |
| [docs/referenceAnalysis.md](docs/referenceAnalysis.md) | reference analizi + deneme gözlemleri |
| [docs/trialBrainInstallLog.md](docs/trialBrainInstallLog.md) | trialBrain kurulum kaydı ve tam kaldırma listesi |
| [docs/sessionLog.md](docs/sessionLog.md) | Geliştirme oturumlarının özetleri (en yeni en üstte) |

## Araçlar

- `tools/snapshot.ps1`: bir aracın klasör dışında dokunabileceği her yerin fotoğrafı (kalıntı kontrolü için).
- `tools/snapshotBeforeTrialBrain.txt`: reference kurulumundan önceki temiz durum. Sadece yerelde; git'e girmez (kişisel yollar içerir).
