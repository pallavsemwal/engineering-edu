import katex from 'katex'

/** The HTML for this LaTeX, or null if KaTeX can't show it. KaTeX escapes everything it is given. */
export function toHtml(latex: string, displayMode = false): string | null {
  try {
    return katex.renderToString(latex, { displayMode })
  } catch {
    return null
  }
}

/** Split text at its $ signs, but not at \$. Every second piece is maths. */
export const split = (text: string) => text.split(/(?<!\\)\$/)

/** Whether any maths in this content can't be shown. A `latex` field is all maths, without $ signs. */
export function hasBrokenMaths(value: unknown, field = ''): boolean {
  if (typeof value === 'string') {
    const maths = field === 'latex' ? [value] : split(value).filter((_, index) => index % 2 === 1)
    return maths.some((each) => toHtml(each) === null)
  }
  if (Array.isArray(value)) return value.some((each) => hasBrokenMaths(each))
  if (value === null || typeof value !== 'object') return false
  return Object.entries(value).some(([name, inner]) => hasBrokenMaths(inner, name))
}
