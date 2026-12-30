export const MIN_SELECTION_LENGTH = 50;

/**
 * Reads the trimmed user text selection if it meets the minimum length threshold.
 */
export function readSelection(doc: Document): string | null {
  try {
    const selection = doc.getSelection?.() ?? doc.defaultView?.getSelection?.() ?? null;
    const text = selection?.toString().trim() ?? '';
    return text.length >= MIN_SELECTION_LENGTH ? text : null;
  } catch {
    return null;
  }
}
