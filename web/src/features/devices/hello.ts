import { api } from "../../lib/api";
import { greeting } from "./device";

/** Tells the server who this device is. The server was started again: what was signed for its old token is signed again. */
export async function hello(csrf: string, lang: string): Promise<any> {
  try { return await api.act("devices", "hello", await greeting(csrf, lang)); }
  catch (e) {
    const now = (await api.get("/api/status")).csrf;
    if (now === csrf) throw e;
    return api.act("devices", "hello", await greeting(now, lang));
  }
}
