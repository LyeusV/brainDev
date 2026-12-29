// What a notification says (runtime/notify/push.py: kind, title, text, machine; without the last three when the user hides them).
export type Notice = { seq: number; kind: string; at: number; title?: string; text?: string; machine?: string; to?: string };
const SAY: Record<string, Record<string, [string, string]>> = {  // [with a name, without]
  en: { done: ["{title} · done", "An agent is done"], asks: ["{title} · waits for you", "An agent waits for you"], failed: ["{title} · failed", "An agent failed"],
    device: ["New device: {title}", "A new device opened the page"], machine: ["New computer: {title}", "A new computer is connected"], code: ["Wrong code: {title}", "Somebody typed a wrong code"],
    approved: ["{title} is approved", "A device was approved"], test: ["Notifications work", "Notifications work"], remind: ["{title}", "A reminder of your panel"], plan: ["{title}", "A reminder of your plan"], routine: ["{title}", "A routine has news"], missed: ["{title} · skipped, the computer was off", "A routine was skipped"], "": ["News from your brain", "News from your brain"] },
  tr: { done: ["{title} · bitti", "Bir ajan işini bitirdi"], asks: ["{title} · seni bekliyor", "Bir ajan seni bekliyor"], failed: ["{title} · olmadı", "Bir ajan işi bitiremedi"],
    device: ["Yeni cihaz: {title}", "Sayfayı yeni bir cihaz açtı"], machine: ["Yeni bilgisayar: {title}", "Yeni bir bilgisayar bağlandı"], code: ["Yanlış kod: {title}", "Biri yanlış kod yazdı"],
    approved: ["{title} onaylandı", "Bir cihaz onaylandı"], test: ["Bildirimler çalışıyor", "Bildirimler çalışıyor"], remind: ["{title}", "Panelinden bir hatırlatma"], plan: ["{title}", "Planından bir hatırlatma"], routine: ["{title}", "Bir rutinden haber var"], missed: ["{title} · atlandı, bilgisayar kapalıydı", "Bir rutin atlandı"], "": ["Beyninden haber var", "Beyninden haber var"] },
};
export function words(n: Notice, lang: string): { title: string; body: string; to: string } {
  const all = SAY[lang] ?? SAY.en, say = all[n.kind] ?? all[""];
  return { title: n.title ? say[0].replace("{title}", n.title) : say[1], body: [n.text, n.machine].filter(Boolean).join("\n"),
    to: n.to ? "/#" + n.to : ["device", "machine", "code", "approved"].includes(n.kind) ? "/#settings" : n.kind === "remind" ? "/#panel" : "/" };
}
