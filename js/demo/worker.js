// The readings of the demo page, computed off the main thread so that the page keeps
// responding while a long text is converted. A message {id, type, args} calls
// trial[type](...args) ("convert" with the text, or "explain" with the word and its next
// word); the answer is {id, result} or {id, error}.

import { loadEiyomi } from "../src/eiyomi.js";
import { Trial } from "./trial.js";

const ready = loadEiyomi().then((eiyomi) => new Trial(eiyomi));

self.addEventListener("message", async ({ data: { id, type, args } }) => {
  let trial;
  try {
    trial = await ready;
  } catch (e) {
    self.postMessage({ id, error: String(e?.message ?? e), loading: true });
    return;
  }
  try {
    self.postMessage({ id, result: trial[type](...args) });
  } catch (e) {
    self.postMessage({ id, error: String(e?.message ?? e) });
  }
});
