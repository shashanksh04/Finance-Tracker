import { useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { AuthCard, AuthField, AuthProblem, authProblem } from '../components/AuthCard';
import { useSignUpsOpen } from '../hooks/useSignUpsOpen';
import { useAuthStore } from '../store/authStore';
import { PASSWORD_HINT, registerSchema, RegisterForm } from '../utils/validation';

export function RegisterPage() {
  const { register: signUp } = useAuthStore();
  const signUpsOpen = useSignUpsOpen();
  const [problem, setProblem] = useState('');
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<RegisterForm>({ resolver: zodResolver(registerSchema) });
  const submit = async (form: RegisterForm) => {
    setProblem('');
    try { await signUp(form.email, form.password, form.full_name); } catch (err) { setProblem(authProblem(err, 'Could not create the account. Check the details and try again.')); }
  };
  if (signUpsOpen === false) return <Navigate to="/login" replace />;
  return (
    <AuthCard title="Create your account" note="Next, you'll add where you keep your money.">
      <form onSubmit={handleSubmit(submit)} noValidate className="space-y-4">
        <AuthField label="Name" type="text" autoComplete="name" field={register('full_name')} error={errors.full_name?.message} />
        <AuthField label="Email" type="email" autoComplete="username" field={register('email')} error={errors.email?.message} />
        <AuthField label="Password" type="password" autoComplete="new-password" field={register('password')} error={errors.password?.message} hint={PASSWORD_HINT} />
        <AuthProblem text={problem} />
        <button type="submit" disabled={isSubmitting} className="btn-primary w-full !min-h-[48px] !text-base">{isSubmitting ? 'Creating your account…' : 'Create account'}</button>
      </form>
      <p className="mt-4 text-center text-[15px] text-surface-500 dark:text-surface-400">Already have an account? <Link to="/login" className="text-link underline">Sign in</Link></p>
    </AuthCard>
  );
}
