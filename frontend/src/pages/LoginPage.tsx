import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { AuthCard, AuthField, AuthProblem, authProblem } from '../components/AuthCard';
import { useSignUpsOpen } from '../hooks/useSignUpsOpen';
import { useAuthStore } from '../store/authStore';
import { loginSchema, LoginForm } from '../utils/validation';

export function LoginPage() {
  const { login } = useAuthStore();
  const signUpsOpen = useSignUpsOpen();
  const [problem, setProblem] = useState('');
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<LoginForm>({ resolver: zodResolver(loginSchema) });
  const submit = async (form: LoginForm) => {
    setProblem('');
    try { await login(form.email, form.password); } catch (err) { setProblem(authProblem(err, "That email and password don't match.")); }
  };
  return (
    <AuthCard title="Welcome back" note="Sign in to see your money.">
      <form onSubmit={handleSubmit(submit)} noValidate className="space-y-4">
        <AuthField label="Email" type="email" autoComplete="username" field={register('email')} error={errors.email?.message} />
        <AuthField label="Password" type="password" autoComplete="current-password" field={register('password')} error={errors.password?.message} />
        <AuthProblem text={problem} />
        <button type="submit" disabled={isSubmitting} className="btn-primary w-full !min-h-[48px] !text-base">{isSubmitting ? 'Signing in…' : 'Sign in'}</button>
      </form>
      <p className="mt-4 text-center text-[15px]"><Link to="/reset-password" className="text-link underline">Forgot your password?</Link></p>
      {signUpsOpen && <p className="mt-4 text-center text-[15px] text-surface-500 dark:text-surface-400">New here? <Link to="/register" className="text-link underline">Create an account</Link></p>}
    </AuthCard>
  );
}
