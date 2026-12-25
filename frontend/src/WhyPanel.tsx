import type { Action, Call, TurnRecord } from './tutor'

const ACTIONS: Record<Action, string> = {
  ask: 'Ask a question',
  explain: 'Explain an idea',
  unlock_hint: 'Unlock the next Hint',
  suggest_retry: 'Suggest another try',
  offer_fresh_problem: 'Offer a Fresh Problem',
}

/** How the tutor made one reply. */
export function WhyPanel({ record }: { record?: TurnRecord }) {
  return (
    <section aria-label="Why this reply" className="why">
      <h2>Why this reply</h2>
      {record ? <Record record={record} /> : <p className="about">Send a message to see what the tutor decides, and why.</p>}
    </section>
  )
}

function Record({ record }: { record: TurnRecord }) {
  const { choice, calls } = record
  const deciding = calls.filter((call) => call.job === 'tutor_decide')
  const writing = calls.filter((call) => call.job === 'tutor')
  const suspected = choice?.mistake ?? choice?.unlisted_mistake
  return (
    <>
      <h3>1. Decide</h3>
      {choice ? <p className="decision">{ACTIONS[choice.action]}</p> : <p role="alert">It never got as far as choosing.</p>}
      {record.fell_back && (
        <p className="note">The AI gave no choice that is allowed, so code fell back to asking a question.</p>
      )}
      <dl>
        <div>
          <dt>Suspected mistake</dt>
          <dd>
            {suspected ?? 'None'}
            {choice?.unlisted_mistake && ' (not on the list)'}
          </dd>
        </div>
        {choice?.problem && (
          <div>
            <dt>Problem offered</dt>
            <dd>{choice.problem}</dd>
          </div>
        )}
        <div>
          <dt>Allowed choices</dt>
          <dd>{record.allowed.map((action) => ACTIONS[action]).join(', ')}</dd>
        </div>
      </dl>
      {deciding.map((call, index) => (
        <CallView key={index} call={call} name={deciding.length > 1 ? `Try ${index + 1}` : 'The request'} />
      ))}

      <h3>2. Write and check</h3>
      {record.stopped && (
        <p className="note">
          The answer check stopped this reply, because the next sentence could give the answer away. "What the AI answered"
          below has the sentence.
        </p>
      )}
      {writing.length === 0 && <p className="about">The tutor never got as far as writing.</p>}
      {writing.map((call, index) => (
        <CallView key={index} call={call} name="The request" />
      ))}
      {record.failed && <p role="alert">This reply failed.</p>}
      {writing.length > 0 && !record.stopped && !record.failed && (
        <p className="about">The answer check let every sentence through.</p>
      )}
    </>
  )
}

function CallView({ call, name }: { call: Call; name: string }) {
  const facts = [
    call.provider === 'stand-in' ? 'stand-in, no real AI' : call.model,
    `${(call.duration_ms / 1000).toFixed(1)} s`,
    call.input_tokens !== null && `${call.input_tokens} tokens in, ${call.output_tokens} out`,
    call.cost_inr !== null && call.cost_inr > 0 && `₹${call.cost_inr.toFixed(4)}`,
  ].filter(Boolean)
  return (
    <div className="call">
      <p>
        <strong>{name}</strong> <span className="about">{facts.join(' · ')}</span>
      </p>
      {call.error && <p role="alert">The AI gave no usable answer: {call.error}</p>}
      <details>
        <summary>What the AI answered</summary>
        <pre>{call.answer || '(nothing)'}</pre>
      </details>
      <details>
        <summary>What the AI was told</summary>
        <pre>{call.instructions}</pre>
        {call.messages.map((message, index) => (
          <pre key={index}>
            {message.role === 'user' ? 'Student' : 'Tutor'}: {message.text}
          </pre>
        ))}
      </details>
    </div>
  )
}
