/** Shown when a page could not get its data. */
export function LoadFailed({ onRetry }: { onRetry: () => void }) {
  return (
    <div role="alert" className="card p-8 text-center">
      <p className="font-semibold">This page couldn't load.</p>
      <p className="mt-1 mb-4 text-[15px] text-surface-500 dark:text-surface-400">Check your connection and try again.</p>
      <button type="button" onClick={onRetry} className="btn-secondary">Try again</button>
    </div>
  );
}
