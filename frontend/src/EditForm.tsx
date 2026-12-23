import { type FormEvent, type ReactNode, useState } from 'react'
import { type Content, isProblem, type Key } from './api'
import { applyFields, fieldsOf } from './fields'

type Props = {
  code: string
  content: Content
  busy: boolean
  onSave: (content: Content) => void
  onCancel: () => void
  children: ReactNode // what went wrong with the last save
}

export function EditForm({ code, content, busy, onSave, onCancel, children }: Props) {
  const [fields, setFields] = useState(() => fieldsOf(content))
  const options = isProblem(content) && content.type !== 'numeric' ? content.options : []
  const [rightKeys, setRightKeys] = useState<Key[]>(() =>
    isProblem(content) && content.type !== 'numeric' ? content.answer.keys : [],
  )
  const [mistyped, setMistyped] = useState('')

  const type = (index: number, value: string) =>
    setFields(fields.map((field, each) => (each === index ? { ...field, value } : field)))
  const toggle = (key: Key) =>
    setRightKeys(rightKeys.includes(key) ? rightKeys.filter((each) => each !== key) : [...rightKeys, key])

  const save = (event: FormEvent) => {
    event.preventDefault()
    let changed: Content
    try {
      changed = applyFields(content, fields, rightKeys)
    } catch (error) {
      return setMistyped((error as Error).message)
    }
    setMistyped('')
    onSave(changed)
  }

  return (
    <form className="edit" onSubmit={save}>
      <h2>Edit {code}</h2>
      <p className="about">
        Put $ signs around maths, except in a step's maths box, which is all maths. After you save, someone else
        must approve it.
      </p>
      {fields.map((field, index) => {
        const box = {
          value: field.value,
          onChange: (event: { target: { value: string } }) => type(index, event.target.value),
        }
        return (
          <label key={field.path.join('.')}>
            {field.label}
            {field.type === 'long' ? <textarea {...box} /> : <input {...box} />}
          </label>
        )
      })}
      {options.length > 0 && (
        <fieldset>
          <legend>Right answers</legend>
          {options.map(({ key }) => (
            <label key={key}>
              <input type="checkbox" checked={rightKeys.includes(key)} onChange={() => toggle(key)} />
              {key} is right
            </label>
          ))}
        </fieldset>
      )}
      {mistyped ? <p role="alert">{mistyped}</p> : children}
      <div className="buttons">
        <button type="submit" className="primary" disabled={busy}>
          Save changes
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}
