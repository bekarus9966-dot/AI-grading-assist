/** Line diff between two versions of a solution (longest common subsequence). */
export interface DiffLine {
  type: "same" | "add" | "del";
  text: string;
  /** Line number in the old version (same/del) and in the new one (same/add). */
  a?: number;
  b?: number;
}

/** Above this many cells the quadratic table is skipped and the whole file shows as replaced. */
const MAX_CELLS = 400_000;

export function diffLines(oldText: string, newText: string): DiffLine[] {
  const a = oldText.replace(/\r\n/g, "\n").split("\n");
  const b = newText.replace(/\r\n/g, "\n").split("\n");
  if (a.length * b.length > MAX_CELLS) {
    return [
      ...a.map((text, i) => ({ type: "del" as const, text, a: i + 1 })),
      ...b.map((text, i) => ({ type: "add" as const, text, b: i + 1 })),
    ];
  }
  // lcs[i][j] = LCS length of a[i:] and b[j:]
  const lcs = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }
  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      out.push({ type: "same", text: a[i], a: i + 1, b: j + 1 });
      i++;
      j++;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
      out.push({ type: "del", text: a[i], a: i + 1 });
      i++;
    } else {
      out.push({ type: "add", text: b[j], b: j + 1 });
      j++;
    }
  }
  for (; i < a.length; i++) out.push({ type: "del", text: a[i], a: i + 1 });
  for (; j < b.length; j++) out.push({ type: "add", text: b[j], b: j + 1 });
  return out;
}

export function diffStats(lines: DiffLine[]) {
  return { added: lines.filter((l) => l.type === "add").length, removed: lines.filter((l) => l.type === "del").length };
}
