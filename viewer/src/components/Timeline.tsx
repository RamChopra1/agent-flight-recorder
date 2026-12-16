import { duration, money } from "../format";
import type { Flag, Step } from "../types";

interface Props {
  steps: Step[];
  flags: Flag[];
  selected: number | null;
  onSelect: (step: Step) => void;
}

/** One row per step; bar position and width show when it ran and how long it took. */
export function Timeline({ steps, flags, selected, onSelect }: Props) {
  if (steps.length === 0) return <p className="muted">This run has no steps.</p>;
  const start = Math.min(...steps.map((s) => s.started_at));
  const end = Math.max(...steps.map((s) => s.started_at + s.duration_ms / 1000));
  const span = Math.max(end - start, 0.001);
  const flagged = new Set(flags.flatMap((flag) => flag.step_ids));

  return (
    <div className="timeline">
      {steps.map((step) => {
        const left = ((step.started_at - start) / span) * 100;
        const width = Math.max((step.duration_ms / 1000 / span) * 100, 1.5);
        return (
          <button
            key={step.id}
            className={`row ${selected === step.id ? "selected" : ""}`}
            onClick={() => onSelect(step)}
          >
            <span className="label">
              {flagged.has(step.id) && <span className="flag-mark" title="flagged">!</span>}
              {step.idx}. {step.name}
            </span>
            <span className="track">
              <span
                className={`bar ${step.type} ${step.error ? "failed" : ""}`}
                style={{ left: `${Math.min(left, 100 - width)}%`, width: `${width}%` }}
              />
            </span>
            <span className="meta">
              {duration(step.duration_ms)}
              {step.type === "llm" && ` · ${step.tokens_in}/${step.tokens_out} tok · ${money(step.cost)}`}
            </span>
          </button>
        );
      })}
    </div>
  );
}
