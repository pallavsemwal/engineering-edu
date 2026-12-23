import { useContext, useState } from 'react'
import type { Image } from './api'
import { Pictures } from './pictures'

export function ImageView({ image }: { image: Image | null }) {
  const { links, reload } = useContext(Pictures)
  const link = image && links[image.file]
  const [broken, setBroken] = useState<string | null>(null) // the link that didn't work

  if (!image) return null
  if (!link) return <mark>{image.file} was never uploaded.</mark>
  if (broken === link) {
    return (
      <p role="alert">
        This image can't be shown.{' '}
        <button type="button" onClick={reload}>
          Load it again
        </button>
      </p>
    )
  }
  return (
    <figure>
      <img src={link} alt={image.alt} onError={() => setBroken(link)} />
      <figcaption>Alt text: {image.alt}</figcaption>
    </figure>
  )
}
