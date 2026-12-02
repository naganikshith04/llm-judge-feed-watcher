export interface Segment {
  text: string;
  hit: boolean;
}

/** Tokens the judge quoted in its reason, between double quotes, curly quotes or backticks. */
export function quotedTokens(reason: string): string[] {
  const out: string[] = [];
  const re = /["“`]([^"”`\n]{2,60})["”`]/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(reason)) !== null) {
    if (!out.includes(m[1])) out.push(m[1]);
  }
  return out;
}

/**
 * Split text into plain-text segments, marking only exact (case-sensitive) occurrences of the quoted
 * tokens. The result is rendered as React text nodes, so it can never inject markup.
 */
export function highlightSegments(text: string, tokens: string[]): Segment[] {
  const live = tokens.filter((t) => t.length > 0 && text.includes(t));
  if (live.length === 0) return [{ text, hit: false }];
  const segments: Segment[] = [];
  let pos = 0;
  while (pos < text.length) {
    let bestIdx = -1;
    let bestTok = "";
    for (const tok of live) {
      const idx = text.indexOf(tok, pos);
      if (idx === -1) continue;
      if (bestIdx === -1 || idx < bestIdx || (idx === bestIdx && tok.length > bestTok.length)) {
        bestIdx = idx;
        bestTok = tok;
      }
    }
    if (bestIdx === -1) {
      segments.push({ text: text.slice(pos), hit: false });
      break;
    }
    if (bestIdx > pos) segments.push({ text: text.slice(pos, bestIdx), hit: false });
    segments.push({ text: bestTok, hit: true });
    pos = bestIdx + bestTok.length;
  }
  return segments;
}
