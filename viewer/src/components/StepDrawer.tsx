import { duration, money } from "../format";
import type { Step } from "../types";

const pretty = (value: unknown): string =>
  typeof value === "string" ? value : JSON.stringify(value, null, 2);

interface Message {
  role?: string;
  content?: string | null;
  tool_calls?: { function: { name: string; arguments: string } }[];
}

function Messages({ messages }: { messages: Message[] }) {
  return (
    <div className="messages">
      {messages.map((message, i) => (
        <div key={i} className={`message ${message.role ?? ""}`}>
          <strong>{message.role}</strong>
          <pre>{message.content ?? ""}</pre>
          {message.tool_calls?.map((call, j) => (
            <pre key={j}>
              call {call.function.name}({call.function.arguments})
            </pre>
          ))}
        </div>
      ))}
    </div>
  );
}

export function StepDrawer({ step, onClose }: { step: Step; onClose: () => void }) {
  const input = step.input as { messages?: Message[] } | null;
  return (
    <aside className="drawer">
      <button className="close" onClick={onClose} aria-label="close">
        x
      </button>
      <h3>
        Step {step.idx}: {step.type} {step.name}
      </h3>
      <p className="muted">
        {duration(step.duration_ms)}
        {step.type === "llm" && ` · ${step.tokens_in} in / ${step.tokens_out} out · ${money(step.cost)}`}
      </p>
      {step.error && <p className="error">{step.error}</p>}
      <h4>{step.type === "llm" ? "Messages in" : "Arguments"}</h4>
      {step.type === "llm" && Array.isArray(input?.messages) ? (
        <Messages messages={input.messages} />
      ) : (
        <pre>{pretty(step.input)}</pre>
      )}
      <h4>{step.type === "llm" ? "Response" : "Result"}</h4>
      <pre>{pretty(step.output)}</pre>
    </aside>
  );
}
