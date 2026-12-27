import { api } from "../../lib/api";
import type { Feature } from "../../lib/features";
import { lang } from "../../lib/i18n";
import Devices from "./Devices.svelte";
import { change, greeting, possible } from "./device";
import { texts } from "./texts";

const feature: Feature = {
  panel: "devices", order: 1, texts, settings: Devices,
  async start(on, csrf) {
    // Off: the key stays, or this device would be a stranger to the computers that approved it when the part is on again.
    if (!on || !possible()) return;
    const { new: stranger } = await api.act("devices", "hello", await greeting(csrf, lang()));
    if (stranger) await change({ push: false, seq: 0 });  // removed on the page (or the server lost its data): no notifications until they are asked for again
  },
};
export default feature;
