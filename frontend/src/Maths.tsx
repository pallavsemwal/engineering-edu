import { split, toHtml } from './latex'

export function Maths({ latex, block = false }: { latex: string; block?: boolean }) {
  const html = toHtml(latex, block)
  if (html === null) return <mark>Broken maths: {latex}</mark>
  // Safe: this is KaTeX's own output.
  return <span dangerouslySetInnerHTML={{ __html: html }} />
}

/** Text with maths between $ signs. */
export function Prose({ text }: { text: string }) {
  return (
    <span className="prose">
      {split(text).map((piece, index) =>
        index % 2 === 1 ? <Maths key={index} latex={piece} /> : piece.replaceAll('\\$', '$'),
      )}
    </span>
  )
}
