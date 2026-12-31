export function Brand() {
  return (
    <span className="flex items-center gap-3 text-xl font-extrabold tracking-tight text-surface-900 dark:text-surface-100">
      <svg aria-hidden="true" viewBox="0 0 32 32" className="w-8 h-8 flex-shrink-0">
        <rect width="32" height="32" rx="10" className="fill-primary-600 dark:fill-primary-400" />
        <path d="M8 20h5v-6h6v-4h5" fill="none" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"
          className="stroke-white dark:stroke-primary-950" />
      </svg>
      Finance
    </span>
  );
}
