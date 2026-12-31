import { useId, useState } from 'react';
import { UseFormRegisterReturn } from 'react-hook-form';
import { Brand } from './layout/Brand';

/** The frame around sign-in, sign-up and first-time setup. */
export function AuthCard({ title, note, children, wide }: { title: string; note: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <main className="app-height app-wash px-safe overflow-y-auto">
      <div className={`min-h-full flex flex-col justify-center mx-auto w-full px-4 py-10 ${wide ? 'max-w-xl' : 'max-w-md'}`}>
        <div className="flex justify-center mb-6"><Brand /></div>
        <div className="card p-6 sm:p-8">
          <h1 className="text-2xl font-extrabold tracking-tight">{title}</h1>
          <p className="mt-1 mb-6 text-[15px] text-surface-500 dark:text-surface-400">{note}</p>
          {children}
        </div>
        {window.location.hostname === 'neha.shashankakumar.com' && <p className="mt-6 text-center text-sm text-surface-500 dark:text-surface-400">Made with love specially for Neha Balachandran</p>}
      </div>
    </main>
  );
}

interface AuthFieldProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label: string;
  field: UseFormRegisterReturn;
  error?: string;
  hint?: string;
}

/** A labelled input with its hint or problem below. Passwords can be shown. */
export function AuthField({ label, field, error, hint, type, ...props }: AuthFieldProps) {
  const id = useId();
  const [shown, setShown] = useState(false);
  const secret = type === 'password';
  return (
    <div>
      <label htmlFor={id} className="input-label">{label}</label>
      <div className="relative">
        <input id={id} type={secret && shown ? 'text' : type} aria-invalid={!!error} aria-describedby={error || hint ? `${id}-note` : undefined} {...props} {...field} className={`input-field ${secret ? '!pr-20' : ''}`} />
        {secret && (
          <button type="button" onClick={() => setShown(!shown)} aria-label={shown ? 'Hide password' : 'Show password'} className="absolute right-1 inset-y-0 my-auto h-11 px-3 rounded-full text-sm font-semibold text-primary-700 dark:text-primary-300">
            {shown ? 'Hide' : 'Show'}
          </button>
        )}
      </div>
      {(error || hint) && <p id={`${id}-note`} className={`mt-1 text-sm ${error ? 'text-red-600 dark:text-red-400' : 'text-surface-500 dark:text-surface-400'}`}>{error || hint}</p>}
    </div>
  );
}

export function AuthProblem({ text }: { text: string }) {
  return <p role="alert" className={text ? 'rounded-2xl px-4 py-3 text-[15px] bg-red-50 text-red-700 dark:bg-red-900/30 dark:text-red-300' : 'sr-only'}>{text}</p>;
}

export function authProblem(err: any, fallback: string): string {
  if (!err?.response) return "Can't reach the server. Check your connection and try again.";
  if (err.response.status === 401) return fallback;
  if (err.response.status === 429) return 'Too many tries. Wait a minute, then try again.';
  const detail = err.response.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
}
