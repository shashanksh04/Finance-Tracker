import { useId } from 'react';
import { cn } from '../../utils/format';

/** A setting that is on or off, with its name and what it does. */
export function Switch({ label, note, checked, onChange, disabled }: { label: string; note?: string; checked: boolean; onChange: (on: boolean) => void; disabled?: boolean }) {
  const id = useId();
  return (
    <div className="flex items-center justify-between gap-4 min-h-[56px] py-1.5">
      <div className="min-w-0">
        <span id={id} className="block font-bold">{label}</span>
        {note && <span id={`${id}-note`} className="block text-sm text-surface-500 dark:text-surface-400">{note}</span>}
      </div>
      <button type="button" role="switch" aria-checked={checked} aria-labelledby={id} aria-describedby={note ? `${id}-note` : undefined} disabled={disabled} onClick={() => onChange(!checked)}
        className="inline-flex items-center justify-center w-[52px] h-11 flex-shrink-0 rounded-full disabled:opacity-50">
        <span className={cn('relative w-[50px] h-[30px] rounded-full transition-colors', checked ? 'bg-primary-600 dark:bg-primary-400' : 'bg-surface-500')}>
          <span className={cn('absolute top-[3px] left-[3px] w-6 h-6 rounded-full bg-white transition-transform', checked && 'translate-x-5 dark:bg-primary-950')} />
        </span>
      </button>
    </div>
  );
}
