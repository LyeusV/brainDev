// A file goes to the server in pieces (runtime/web/parts.py): what has arrived stays there, a cut connection goes on after it. No
// Svelte and no storage here: test/pieces.test.mts runs it.
export const PIECE = 2 * 1024 * 1024;
/** A file of a capture. id: the server keeps its pieces under it, also when it is sent again. */
export type FileOf = { id: string; name: string; size: number; type?: string };
export type Put = (id: string, at: number, size: number, data: Blob) => Promise<{ have: number }>;

/** Before a piece whose connection was cut is sent again. */
export const pause = { ms: 1500 };

export const piecesOf = (size: number): number => Math.max(1, Math.ceil(size / PIECE));

/** Sends what the server does not have yet. read: piece n; null: this device has lost it. onPart: how much is there. False: lost. */
export async function sendPieces(f: FileOf, read: (n: number) => Promise<Blob | null>, put: Put, onPart: (have: number) => void = () => {}): Promise<boolean> {
  for (let have = 0, tries = 0, cuts = 0; have < f.size;) {
    const n = Math.floor(have / PIECE), piece = await read(n);
    if (!piece) return false;
    let now: number;
    try { now = (await put(f.id, have, f.size, piece.slice(have - n * PIECE))).have; cuts = 0; }  // it may have stopped in the middle of one
    catch (e) {  // a phone between two networks: on after a moment
      if (!have || (e as { code?: string }).code !== "network" || ++cuts > 2) throw e;
      await new Promise((r) => setTimeout(r, pause.ms * cuts));
      continue;
    }
    if (now === have + piece.size - (have - n * PIECE)) tries = 0;
    else if (++tries > 5) throw new Error("pieces");  // it had another part of it: on from there; never for ever
    have = now;
    onPart(have);
  }
  return true;
}
