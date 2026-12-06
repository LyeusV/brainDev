# brainDev

**brain** sisteminin geliştirme projesi: AI ajanları (Claude Code, Codex, Antigravity) için sade, token dostu, İngilizce isimlendirmeli kişisel ikinci beyin.

- Bu klasör (`C:\LyeusV\code\brainDev`): kaynak kod, şablonlar, belgeler, testler.
- `C:\LyeusV\brain`: beynin kendisi (notlar + hafıza). Doğrudan içinde geliştirme yapılmaz; çalışma kodunu `brain deploy` ile alır.
- `C:\LyeusV\trialBrain`: reference denemesi; sadece referans, iz bırakmadan silinecek.

> **Durum (2026-12-06):** `brain init` ve `brain deploy` çalışıyor. Sıradaki: `SessionStart` bağlam hook'u.

## Komutlar

Hepsi brainDev klasöründen çalıştırılır. Sadece Python 3 gerekir, ek paket yok.

| Komut | Ne yapar |
|---|---|
| `python src/brain.py init <klasör>` | Boş (veya olmayan) klasöre yeni beyin kurar: `template/` kopyalanır, ardından `deploy` çalışır. Klasör boş değilse hiçbir şey yapmaz. |
| `python src/brain.py deploy <klasör>` | Var olan beyni günceller: `.brain/` (çalışma kodu) baştan yazılır, `AGENTS.md` / `CLAUDE.md` şablondan farklıysa üzerine yazılır. **Notlara ve `memory/`'ye asla dokunmaz.** |
| `python -m unittest discover tests` | Testleri çalıştırır (geçici klasörde, gerçek beyne dokunmaz). |

Örnek: `python src/brain.py deploy C:\LyeusV\brain`

Bilinmesi gerekenler:
- Beynin `AGENTS.md`'sini elle düzenleme; bir sonraki `deploy` üzerine yazar. Kalıcı kişisel kurallar `memory/rules.md`'ye yazılır. Talimat değişecekse `template/AGENTS.md` değiştirilir ve deploy edilir.
- `.brain/` sadece deploy edilen koddur, içine elle bir şey koyma; her deploy'da silinip yeniden yazılır.
- `.brain/version.txt`: son deploy zamanı ve brainDev commit'i.
- Hedef klasör brainDev'in içinde olamaz (güvenlik).

## Klasörler

| Klasör | İçerik |
|---|---|
| `src/brain.py` | CLI (tek dosya) |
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
