import { api } from "../../lib/api";
import type { Feature } from "../../lib/features";
import { lang } from "../../lib/i18n";
import Devices from "./Devices.svelte";
import { forgetMe, greeting, possible } from "./device";
import { texts } from "./texts";

const feature: Feature = {
  panel: "devices", order: 1, texts, settings: Devices,
  async start(on, csrf) {
    if (!possible()) return;
    if (on) await api.act("devices", "hello", await greeting(csrf, lang()));
    else await forgetMe();
  },
};
export default feature;
