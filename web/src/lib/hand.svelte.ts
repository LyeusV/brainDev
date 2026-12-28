// A text and files on their way from one form to another: from the phone's Share menu to Capture, from there to a session of an agent.
import type { Shared } from "./share";
export const hand = $state<{ capture: Shared | null; agent: (Shared & { to: string }) | null }>({ capture: null, agent: null });
