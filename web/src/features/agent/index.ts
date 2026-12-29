import type { Feature } from "../../lib/features";
import Agent from "./Agent.svelte";
import Share from "./Share.svelte";
import AtReset from "./AtReset.svelte";
import { forgetAll } from "./live.svelte";
import { texts } from "./texts";

const feature: Feature = {
  panel: "agent", order: 4, texts, view: Agent, share: Share, settings: AtReset, icon: "M9 4h6M12 4v4M5 8h14v11H5zM9 12v2M15 12v2M2 12v4M22 12v4",
  async start(on) { if (!on) forgetAll(); },
};
export default feature;
