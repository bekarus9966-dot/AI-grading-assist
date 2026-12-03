import { DIFFICULTY } from "../api";

/** Three bars, filled up to the task's difficulty (1 базовый … 3 продвинутый). */
export default function Difficulty({ level }: { level: number }) {
  const n = Math.min(3, Math.max(1, level || 1));
  return (
    <span className={`difficulty d${n}`} title={`Сложность: ${DIFFICULTY[n]}`} aria-label={`Сложность: ${DIFFICULTY[n]}`}>
      {[1, 2, 3].map((i) => <i key={i} className={i <= n ? "on" : ""} />)}
    </span>
  );
}
