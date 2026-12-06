# brainDev

**brain** sisteminin geliştirme projesi: AI ajanları (Claude Code, Codex, Antigravity) için sade, token dostu, İngilizce isimlendirmeli kişisel ikinci beyin.

- Bu klasör (`C:\LyeusV\code\brainDev`): kaynak kod, şablonlar, belgeler, testler.
- `C:\LyeusV\brain`: beynin kendisi (notlar + hafıza). Doğrudan içinde geliştirme yapılmaz; çalışma kodunu `brain deploy` ile alır.
- `C:\LyeusV\trialBrain`: reference denemesi; sadece referans, iz bırakmadan silinecek.

> **Durum (2026-12-06):** Beyin iskeleti hazır (`template/`). Henüz Python kodu yok.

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
- `tools/snapshotBeforeTrialBrain.txt`: reference kurulumundan önceki temiz durum.
