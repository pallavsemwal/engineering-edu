export function TryAgain({ error, onTryAgain }: { error: string; onTryAgain: () => void }) {
  return (
    <>
      <p role="alert">{error}</p>
      <button type="button" onClick={onTryAgain}>
        Try again
      </button>
    </>
  )
}
