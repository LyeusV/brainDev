// Texts of the web view, Turkish and English. t(key, vars) reads the current language (reactive in templates).
import { settings } from "./settings.svelte";

const en = {
  appName: "brain",
  "panel.overview": "Overview", "panel.tasks": "Tasks", "panel.notes": "Notes", "panel.capture": "Capture",
  "panel.review": "Review", "panel.search": "Search", "panel.sessions": "Sessions", "panel.sync": "Sync",
  "panel.usage": "Usage", "panel.files": "Files", "panel.memory": "Memory",
  "theme.toLight": "Light theme", "theme.toDark": "Dark theme", "lang.switch": "Türkçe",
  stop: "Stop", "stop.confirm": "Stop the web server?", stopped: "The server stopped. To open it again: brain web",
  loading: "Loading...", refresh: "Refresh", readOnly: "read-only", idle: "stops after {n} min without use",
  empty: "Empty.", open: "Open", close: "Close", more: "+{n} more", chars: "{n} chars", tokens: "~{n} tokens",
  save: "Save", saved: "Saved", cancel: "Cancel", edit: "Edit", preview: "Preview", delete: "Move to trash",
  back: "Back", menu: "Menu", yes: "Yes", no: "No", never: "never", minutesAgo: "{n} min ago",
  "overview.version": "Version", "overview.brain": "Brain", "overview.health": "Health",
  "overview.allFine": "All fine", "overview.needYou": "{n} items need you", "overview.today": "Today's plan",
  "overview.cards": "Latest sessions", "overview.inbox": "Inbox", "overview.inboxCount": "{n} notes waiting",
  "overview.doctorHint": "Details: brain doctor --all", "overview.sync": "Sync",
  "tasks.add": "Add", "tasks.placeholder": "New task for today...", "tasks.today": "Today",
  "tasks.open": "{n} open tasks", "tasks.none": "No tasks.",
  "notes.filter": "Filter notes...", "notes.new": "New note", "notes.newName": "Name (letters, digits, - _ .)",
  "notes.folder": "Folder", "notes.root": "(brain root)", "notes.pick": "Pick a note on the left.",
  "notes.unsaved": "Unsaved changes", "notes.private": "private", "notes.trashConfirm": "Move {name} to the trash? (brain restore brings it back)",
  "notes.conflict": "This note changed meanwhile (an agent or the other machine). Reload it, or copy your text first.",
  "notes.reload": "Reload", "notes.count": "{n} notes", "notes.modified": "changed {d}", "notes.missingLink": "No note named {name}.",
  "capture.title": "Capture", "capture.placeholder": "A link, a thought, a task, anything...",
  "capture.note": "Why keep it? (optional)", "capture.toInbox": "For the agent (inbox/)",
  "capture.toPrivate": "Private (private/inbox/, agents never read it)", "capture.send": "Save",
  "capture.saved": "Saved: {path}", "capture.queued": "No connection: kept on this device, sent when online.",
  "capture.pending": "{n} waiting on this device", "capture.sent": "{n} waiting captures sent.",
  "capture.recentInbox": "Recent in inbox/", "capture.recentPrivate": "Recent in private/inbox/",
  "review.inbox": "Inbox", "review.threads": "Open threads", "review.due": "Notes due for review",
  "review.stale": "Projects untouched for long", "review.stale.tag": "stale", "review.next": "Next step",
  "review.captured": "captured", "review.late": "{n} days late", "review.unchanged": "unchanged for {n} days",
  "search.placeholder": "Search notes (2+ letters)", "search.results": "{n} results",
  "search.more": "More results; narrow the search.", "search.none": "No results.",
  "search.truncated": "Long note; showing its start.",
  "sessions.live": "Latest session cards (lastSessions/)", "sessions.diary": "Moved to the diary (last {n} days)",
  "sync.off": "Sync is off on this brain.", "sync.offHint": "Turn it on: brain sync init <repo url> (first machine) or brain sync on (a clone). See docs/guide/sync.md.",
  "sync.mode": "Mode", "sync.machine": "This machine", "sync.remote": "Remote", "sync.pending": "Local work not pushed",
  "sync.behind": "Newer on the remote", "sync.lastFetch": "Last pull", "sync.lastPush": "Last push",
  "sync.lastActivity": "Last activity", "sync.others": "Other machines", "sync.active": "active", "sync.idle": "idle",
  "sync.hasPending": "has unpushed work", "sync.now": "Sync now", "sync.done": "Synced: {pulled} pulled, {pushed}.",
  "sync.pushedYes": "pushed", "sync.pushedNo": "nothing to push", "sync.conflicts": "Conflict copies",
  "sync.conflictsHint": "Compare each with its original and keep one.", "sync.lastError": "Last error",
  "sync.scheduled": "Scheduled tick", "sync.on": "on", "sync.offWord": "off",
  "sync.drive": "Google Drive copy", "sync.driveOff": "No Drive remote set (brain sync drive set gdrive:brain).",
  "sync.driveTest": "Test connection", "sync.driveNow": "Back up now", "sync.driveRunning": "Backup running...",
  "sync.driveTesting": "Testing...", "sync.lastDrive": "Last backup", "sync.failed": "failed",
  "sync.testResult": "Reachable. A backup now would copy {copy} and remove {delete} file(s) there (removed ones go to the Old folder).",
  "sync.copied": "{copied} copied, {deleted} moved to the Old folder",
  "usage.sessionStart": "Added by brain at every session start", "usage.estimate": "Estimate: {n} chars = 1 token",
  "usage.items": "Items", "usage.loads": "When", "usage.item": "Item", "usage.trimmed": "trimmed",
  "usage.largest": "largest", "usage.chars": "chars", "usage.tokens": "tokens",
  "usage.real": "Real use (Claude session logs, last {n} days)", "usage.sessions": "{n} sessions",
  "usage.average": "Average per session", "usage.calls": "API calls", "usage.input": "Input",
  "usage.cacheWrite": "Cache write", "usage.cacheRead": "Cache read", "usage.output": "Output",
  "usage.firstInput": "First call's input", "usage.brainTokens": "brain's share of it", "usage.cost": "Cost ($)",
  "usage.noReal": "No Claude session logs in this period.",
  "loads.start": "every session", "loads.sometimes": "sometimes", "loads.onUse": "on use", "loads.linked": "linked folder",
  "files.folders": "Folders", "files.folder": "Folder", "files.notes": "Notes", "files.files": "Files",
  "files.hidden": "hidden, only counted", "files.broken": "Broken links", "files.noBroken": "No broken links.",
  "memory.limit": "limit {n}", "memory.trimmed": "trimmed at session start", "memory.full": "loaded whole",
  "memory.missing": "no file", "memory.inContext": "{n} chars in context",
  "error.noSession": "No session. To open again: brain web", "error.noAccess": "Not signed in (Cloudflare Access).",
  "error.readOnly": "The server runs read-only; writes are off.", "error.changedMeanwhile": "The note changed meanwhile.",
  "error.emptyText": "The text is empty.", "error.tooLong": "The text is too long.", "error.notAllowed": "This file cannot be shown.",
  "error.notFound": "Not found.", "error.badCsrf": "Security token invalid; reload the page.", "error.serverError": "Server error",
  "error.network": "Cannot reach the server (stopped, or no connection).", "error.badName": "Use letters, digits, space, - _ . for the name.",
  "error.exists": "A note with this name exists.", "error.cannotTrash": "This file cannot go to the trash (memory/ and root files stay).",
  "error.syncOff": "Sync is off.", "error.syncFailed": "Sync failed; see the last error.", "error.driveOff": "No Drive remote set.",
  "error.captureFailed": "Could not capture it.", "error.badInput": "Invalid input.", "error.other": "Error",
  "error.noOrigin": "Request refused (origin check); reload the page.", "error.notJson": "Request refused (not JSON).",
  "error.bodyTooBig": "Too big to save (max ~1 MB).", "error.badBody": "Request refused (bad body).",
};

const tr: Record<keyof typeof en, string> = {
  appName: "brain",
  "panel.overview": "Genel bakış", "panel.tasks": "Görevler", "panel.notes": "Notlar", "panel.capture": "Yakala",
  "panel.review": "Gözden geçir", "panel.search": "Arama", "panel.sessions": "Oturumlar", "panel.sync": "Eşitleme",
  "panel.usage": "Kullanım", "panel.files": "Dosyalar", "panel.memory": "Hafıza",
  "theme.toLight": "Açık tema", "theme.toDark": "Koyu tema", "lang.switch": "English",
  stop: "Durdur", "stop.confirm": "Web sunucusu kapatılsın mı?", stopped: "Sunucu kapandı. Yeniden açmak için: brain web",
  loading: "Yükleniyor...", refresh: "Yenile", readOnly: "salt okunur", idle: "{n} dakika kullanılmazsa kapanır",
  empty: "Boş.", open: "Aç", close: "Kapat", more: "+{n} daha", chars: "{n} karakter", tokens: "~{n} token",
  save: "Kaydet", saved: "Kaydedildi", cancel: "Vazgeç", edit: "Düzenle", preview: "Önizleme", delete: "Çöpe taşı",
  back: "Geri", menu: "Menü", yes: "Evet", no: "Hayır", never: "hiç", minutesAgo: "{n} dk önce",
  "overview.version": "Sürüm", "overview.brain": "Beyin", "overview.health": "Sağlık",
  "overview.allFine": "Her şey yolunda", "overview.needYou": "{n} madde seni bekliyor", "overview.today": "Bugünün planı",
  "overview.cards": "Son oturumlar", "overview.inbox": "Gelen kutusu", "overview.inboxCount": "{n} not bekliyor",
  "overview.doctorHint": "Ayrıntı: brain doctor --all", "overview.sync": "Eşitleme",
  "tasks.add": "Ekle", "tasks.placeholder": "Bugüne yeni görev...", "tasks.today": "Bugün",
  "tasks.open": "{n} açık görev", "tasks.none": "Görev yok.",
  "notes.filter": "Notlarda süz...", "notes.new": "Yeni not", "notes.newName": "Ad (harf, rakam, - _ .)",
  "notes.folder": "Klasör", "notes.root": "(beyin kökü)", "notes.pick": "Soldan bir not seç.",
  "notes.unsaved": "Kaydedilmemiş değişiklik", "notes.private": "özel", "notes.trashConfirm": "{name} çöpe taşınsın mı? (brain restore geri getirir)",
  "notes.conflict": "Not bu arada değişti (bir ajan ya da diğer makine). Yeniden yükle; önce metnini kopyalayabilirsin.",
  "notes.reload": "Yeniden yükle", "notes.count": "{n} not", "notes.modified": "{d} değişti", "notes.missingLink": "{name} adında not yok.",
  "capture.title": "Yakala", "capture.placeholder": "Bir link, bir düşünce, bir görev, ne olursa...",
  "capture.note": "Neden saklıyorsun? (isteğe bağlı)", "capture.toInbox": "Ajan için (inbox/)",
  "capture.toPrivate": "Özel (private/inbox/, ajanlar okumaz)", "capture.send": "Kaydet",
  "capture.saved": "Kaydedildi: {path}", "capture.queued": "Bağlantı yok: bu cihazda tutuldu, bağlanınca gönderilecek.",
  "capture.pending": "Bu cihazda {n} bekleyen", "capture.sent": "Bekleyen {n} kayıt gönderildi.",
  "capture.recentInbox": "inbox/ son eklenenler", "capture.recentPrivate": "private/inbox/ son eklenenler",
  "review.inbox": "Gelen kutusu", "review.threads": "Açık konular", "review.due": "Gözden geçirme zamanı gelen notlar",
  "review.stale": "Uzun süredir dokunulmayan projeler", "review.stale.tag": "eski", "review.next": "Sonraki adım",
  "review.captured": "yakalandı", "review.late": "{n} gün gecikti", "review.unchanged": "{n} gündür değişmedi",
  "search.placeholder": "Notlarda ara (en az 2 harf)", "search.results": "{n} sonuç",
  "search.more": "Daha fazla sonuç var; aramayı daralt.", "search.none": "Sonuç yok.",
  "search.truncated": "Not uzun; ilk kısmı gösteriliyor.",
  "sessions.live": "Son oturum kartları (lastSessions/)", "sessions.diary": "Günlüğe taşınanlar (son {n} gün)",
  "sync.off": "Bu beyinde eşitleme kapalı.", "sync.offHint": "Açmak için: brain sync init <repo adresi> (ilk makine) ya da brain sync on (kopya). Bkz. docs/guide/sync.md.",
  "sync.mode": "Mod", "sync.machine": "Bu makine", "sync.remote": "Uzak repo", "sync.pending": "Gönderilmemiş yerel iş",
  "sync.behind": "Uzakta daha yeni", "sync.lastFetch": "Son çekme", "sync.lastPush": "Son gönderme",
  "sync.lastActivity": "Son etkinlik", "sync.others": "Diğer makineler", "sync.active": "aktif", "sync.idle": "boşta",
  "sync.hasPending": "gönderilmemiş işi var", "sync.now": "Şimdi eşitle", "sync.done": "Eşitlendi: {pulled} çekildi, {pushed}.",
  "sync.pushedYes": "gönderildi", "sync.pushedNo": "gönderilecek bir şey yok", "sync.conflicts": "Çakışma kopyaları",
  "sync.conflictsHint": "Her birini aslıyla karşılaştır, birini tut.", "sync.lastError": "Son hata",
  "sync.scheduled": "Zamanlanmış kontrol", "sync.on": "açık", "sync.offWord": "kapalı",
  "sync.drive": "Google Drive kopyası", "sync.driveOff": "Drive hedefi yok (brain sync drive set gdrive:brain).",
  "sync.driveTest": "Bağlantıyı test et", "sync.driveNow": "Şimdi yedekle", "sync.driveRunning": "Yedekleniyor...",
  "sync.driveTesting": "Test ediliyor...", "sync.lastDrive": "Son yedek", "sync.failed": "başarısız",
  "sync.testResult": "Erişilebiliyor. Şimdi yedeklense {copy} dosya kopyalanır, {delete} dosya oradan kaldırılır (kaldırılanlar Old klasörüne gider).",
  "sync.copied": "{copied} kopyalandı, {deleted} Old klasörüne taşındı",
  "usage.sessionStart": "Her oturum başında brain'in eklediği", "usage.estimate": "Tahmin: {n} karakter = 1 token",
  "usage.items": "Kalemler", "usage.loads": "Ne zaman", "usage.item": "Kalem", "usage.trimmed": "kırpıldı",
  "usage.largest": "en büyük", "usage.chars": "karakter", "usage.tokens": "token",
  "usage.real": "Gerçek kullanım (Claude oturum kayıtları, son {n} gün)", "usage.sessions": "{n} oturum",
  "usage.average": "Oturum başına ortalama", "usage.calls": "API çağrısı", "usage.input": "Girdi",
  "usage.cacheWrite": "Önbelleğe yazma", "usage.cacheRead": "Önbellekten okuma", "usage.output": "Çıktı",
  "usage.firstInput": "İlk çağrının girdisi", "usage.brainTokens": "Bunun brain payı", "usage.cost": "Maliyet ($)",
  "usage.noReal": "Bu sürede Claude oturum kaydı yok.",
  "loads.start": "her oturum", "loads.sometimes": "bazen", "loads.onUse": "kullanılınca", "loads.linked": "bağlı klasör",
  "files.folders": "Klasörler", "files.folder": "Klasör", "files.notes": "Not", "files.files": "Dosya",
  "files.hidden": "gizli, sadece sayılır", "files.broken": "Kırık bağlantılar", "files.noBroken": "Kırık bağlantı yok.",
  "memory.limit": "sınır {n}", "memory.trimmed": "oturum başında kırpılıyor", "memory.full": "tamamı yükleniyor",
  "memory.missing": "dosya yok", "memory.inContext": "bağlamda {n} karakter",
  "error.noSession": "Oturum yok. Yeniden açmak için: brain web", "error.noAccess": "Giriş yapılmamış (Cloudflare Access).",
  "error.readOnly": "Sunucu salt okunur açıldı; yazma kapalı.", "error.changedMeanwhile": "Not bu arada değişti.",
  "error.emptyText": "Metin boş.", "error.tooLong": "Metin çok uzun.", "error.notAllowed": "Bu dosya gösterilemez.",
  "error.notFound": "Bulunamadı.", "error.badCsrf": "Güvenlik belirteci geçersiz; sayfayı yenile.", "error.serverError": "Sunucu hatası",
  "error.network": "Sunucuya ulaşılamadı (kapanmış ya da bağlantı yok).", "error.badName": "Ad için harf, rakam, boşluk, - _ . kullan.",
  "error.exists": "Bu adla bir not var.", "error.cannotTrash": "Bu dosya çöpe taşınamaz (memory/ ve kökteki dosyalar kalır).",
  "error.syncOff": "Eşitleme kapalı.", "error.syncFailed": "Eşitleme başarısız; son hataya bak.", "error.driveOff": "Drive hedefi yok.",
  "error.captureFailed": "Kaydedilemedi.", "error.badInput": "Geçersiz giriş.", "error.other": "Hata",
  "error.noOrigin": "İstek reddedildi (kaynak kontrolü); sayfayı yenile.", "error.notJson": "İstek reddedildi (JSON değil).",
  "error.bodyTooBig": "Kaydetmek için çok büyük (en fazla ~1 MB).", "error.badBody": "İstek reddedildi (gövde bozuk).",
};

export type Key = keyof typeof en;
const all = { en, tr };

export function t(key: Key | string, vars: Record<string, string | number> = {}): string {
  let s: string = (all[settings.lang] as Record<string, string>)[key] ?? (en as Record<string, string>)[key] ?? key;
  for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

export function errorText(e: any): string {
  const key = "error." + (e?.code ?? "other");
  const text = t(key) === key ? `${t("error.other")}: ${e?.code ?? "?"}` : t(key);
  return e?.detail ? `${text} (${e.detail})` : text;
}

export function fmt(n: unknown): string {
  return typeof n === "number" ? n.toLocaleString(settings.lang === "tr" ? "tr-TR" : "en-US") : String(n ?? "");
}

export function when(stamp: number | null | undefined): string {
  if (!stamp) return t("never");
  const d = new Date(stamp * 1000);
  const pad = (x: number) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const PANEL_KEYS = Object.keys(en).filter((k) => k.startsWith("panel.")).map((k) => k.slice(6));
