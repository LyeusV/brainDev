import type { Feature } from "../../lib/features";
import Panel from "./Panel.svelte";
import { overlay } from "./text";
import { texts } from "./texts";

const feature: Feature = {
  panel: "panel", order: 3, texts, view: Panel, icon: "M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z", list: "panels", overlay,
};
export default feature;
