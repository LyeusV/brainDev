import type { Feature } from "../../lib/features";
import Notify from "./Notify.svelte";
import { follow } from "./push";
import { texts } from "./texts";

const feature: Feature = { panel: "notify", order: 2, texts, settings: Notify, start: (on) => follow(on) };
export default feature;
