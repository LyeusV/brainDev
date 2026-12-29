import type { Feature } from "../../lib/features";
import Routines from "./Routines.svelte";
import { overlay } from "./routine";
import { texts } from "./texts";

// Built on ../agent: its orders, its computers.
const feature: Feature = {
  panel: "routines", order: 5, texts, view: Routines, icon: "M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 9v4l3 2M5 3L2.5 5.5M19 3l2.5 2.5", list: "routines", overlay,
};
export default feature;
