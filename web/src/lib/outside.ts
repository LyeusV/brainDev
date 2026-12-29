// What an agent or another device wrote, in an editor that is open. It is no step of the user's: Undo goes back over what was typed
// here and leaves it (the page saves by itself: undone, it would be gone from the note too).
import { Transaction } from "@codemirror/state";

export const OUTSIDE = Transaction.addToHistory.of(false);
