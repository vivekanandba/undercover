import type { Step } from "./api";
import { label } from "./format";

export function Steps({ steps }: Readonly<{ steps: Step[] }>) {
  if (steps.length === 0) return <p className="note">No steps yet.</p>;
  return (
    <ol className="steps">
      {steps.map((step) => (
        <li key={step.step_id} className={step.kind}>
          <span className="kind">{label(step.kind)}</span>
          {step.kind === "tool_result" ? (
            <details>
              <summary className="mono">{step.content.split(":")[0]}</summary>
              <pre>{step.content}</pre>
            </details>
          ) : (
            <span className={step.kind === "tool_call" ? "mono" : ""}>
              {step.content}
            </span>
          )}
        </li>
      ))}
    </ol>
  );
}
