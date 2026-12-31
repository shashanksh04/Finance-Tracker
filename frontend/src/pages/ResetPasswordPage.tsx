import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { AuthCard, AuthField, AuthProblem, authProblem } from '../components/AuthCard';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { authApi } from '../services/api';
import { useAuthStore } from '../store/authStore';
import { ForgotForm, forgotSchema, PASSWORD_HINT, ResetForm, resetSchema } from '../utils/validation';

/** Opened from a reset link, whose secret comes after the # so it never reaches the server's logs. */
export function ResetPasswordPage() {
  const token = useLocation().hash.slice(1);
  const [done, setDone] = useState(false);
  if (done) return (
    <AuthCard title="Password changed" note="Sign in with your new password. Any device that was signed in needs it too.">
      <Link to="/login" className="btn-primary w-full !min-h-[48px] !text-base">Sign in</Link>
    </AuthCard>
  );
  return token ? <NewPassword token={token} onDone={() => setDone(true)} /> : <ForgotPassword />;
}

function NewPassword({ token, onDone }: { token: string; onDone: () => void }) {
  const [problem, setProblem] = useState('');
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<ResetForm>({ resolver: zodResolver(resetSchema) });
  const submit = async (form: ResetForm) => {
    setProblem('');
    try {
      await authApi.resetPassword(token, form.new_password);
      // Whoever is signed in here, so the new password is the way back in.
      useAuthStore.setState({ user: null, tokens: null, isAuthenticated: false });
      onDone();
    } catch (err) { setProblem(authProblem(err, 'Could not change the password. Try again.')); }
  };
  return (
    <AuthCard title="Choose a new password" note="This also signs you out on every device.">
      <form onSubmit={handleSubmit(submit)} noValidate className="space-y-4">
        <AuthField label="New password" type="password" autoComplete="new-password" field={register('new_password')} error={errors.new_password?.message} hint={PASSWORD_HINT} />
        <AuthField label="New password again" type="password" autoComplete="new-password" field={register('confirm_password')} error={errors.confirm_password?.message} />
        <AuthProblem text={problem} />
        <button type="submit" disabled={isSubmitting} className="btn-primary w-full !min-h-[48px] !text-base">{isSubmitting ? 'Saving…' : 'Change password'}</button>
      </form>
    </AuthCard>
  );
}

/** Emails a link when the site can. Otherwise says who can make one. */
function ForgotPassword() {
  const [canEmail, setCanEmail] = useState<boolean>();
  const [sentTo, setSentTo] = useState('');
  // If the server can't be reached, sending will say so.
  useEffect(() => { authApi.canEmailReset().then(setCanEmail).catch(() => setCanEmail(true)); }, []);
  if (canEmail === undefined) return <AuthCard title="Forgot your password?" note="One moment…"><LoadingSpinner /></AuthCard>;
  if (!canEmail) return <HowToReset />;
  if (sentTo) return (
    <AuthCard title="Check your email" note={`If ${sentTo} has an account, a link is on its way.`}>
      <div className="space-y-4 text-[15px]">
        <p>It works once, for an hour. If it doesn't arrive in a few minutes, look in your spam folder.</p>
        <p>Still nothing? Check the address and try again, or ask the person who runs this site to make you a link.</p>
        <button type="button" onClick={() => setSentTo('')} className="btn-secondary w-full !min-h-[48px] !text-base">Try again</button>
      </div>
      <BackToSignIn />
    </AuthCard>
  );
  return <EmailForm onSent={setSentTo} />;
}

function EmailForm({ onSent }: { onSent: (email: string) => void }) {
  const [problem, setProblem] = useState('');
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<ForgotForm>({ resolver: zodResolver(forgotSchema) });
  const submit = async ({ email }: ForgotForm) => {
    setProblem('');
    try { await authApi.forgotPassword(email); onSent(email); } catch (err) { setProblem(authProblem(err, 'Could not send the email. Try again.')); }
  };
  return (
    <AuthCard title="Forgot your password?" note="We'll email you a link to choose a new one.">
      <form onSubmit={handleSubmit(submit)} noValidate className="space-y-4">
        <AuthField label="Email" type="email" autoComplete="username" field={register('email')} error={errors.email?.message} />
        <AuthProblem text={problem} />
        <button type="submit" disabled={isSubmitting} className="btn-primary w-full !min-h-[48px] !text-base">{isSubmitting ? 'Sending…' : 'Email me a link'}</button>
      </form>
      <BackToSignIn />
    </AuthCard>
  );
}

function BackToSignIn() {
  return <p className="mt-6 text-center text-[15px]"><Link to="/login" className="text-link underline">Back to sign in</Link></p>;
}

function HowToReset() {
  return (
    <AuthCard title="Forgot your password?" note="You need a reset link to choose a new one.">
      <div className="space-y-4 text-[15px]">
        <p>Ask the person who runs this site. They can make you a link in Admin.</p>
        <div>
          <p>If that's you, run this in the app's folder on the server, with your own email:</p>
          <code className="mt-2 block break-words rounded-2xl px-4 py-3 text-sm bg-surface-100 dark:bg-surface-800">docker compose exec app python -m app.reset_password you@example.com</code>
        </div>
      </div>
      <BackToSignIn />
    </AuthCard>
  );
}
