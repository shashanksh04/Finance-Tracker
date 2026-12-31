import { useEffect, useId, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import toast from 'react-hot-toast';
import { authApi } from '../services/api';
import { useAuthStore } from '../store/authStore';
import { getErrorMessage } from '../utils/format';
import { PASSWORD_HINT, PasswordForm, passwordSchema } from '../utils/validation';
import { Modal } from './ui/Modal';

const BLANK = { current_password: '', new_password: '', confirm_password: '' };
const FIELDS = [
  ['current_password', 'Current password', 'current-password'], ['new_password', 'New password', 'new-password'], ['confirm_password', 'New password again', 'new-password'],
] as const;

export function PasswordModal({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
  const id = useId();
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, formState: { errors } } = useForm<PasswordForm>({ resolver: zodResolver(passwordSchema), defaultValues: BLANK });
  useEffect(() => { reset(BLANK); }, [isOpen]);

  const save = async (form: PasswordForm) => {
    setBusy(true);
    try {
      // Everyone signed in with the old password is signed out, so this device needs the new sign-in.
      const { data } = await authApi.changePassword(form.current_password, form.new_password);
      useAuthStore.setState({ tokens: data });
      toast.success('Password changed. Your other devices are signed out.');
      onClose();
    } catch (err) { toast.error(getErrorMessage(err, 'Could not change the password')); } finally { setBusy(false); }
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Change password">
      <form onSubmit={handleSubmit(save)} noValidate className="space-y-4">
        {FIELDS.map(([name, label, complete]) => (
          <div key={name}>
            <label htmlFor={`${id}-${name}`} className="input-label">{label}</label>
            <input type="password" autoComplete={complete} id={`${id}-${name}`} aria-invalid={!!errors[name]} aria-describedby={`${id}-${name}-note`} {...register(name)} className="input-field" />
            <p id={`${id}-${name}-note`} className={`text-sm mt-1 ${errors[name] ? 'text-red-600 dark:text-red-400' : 'text-surface-500 dark:text-surface-400'}`}>
              {errors[name]?.message || (name === 'new_password' && PASSWORD_HINT)}
            </p>
          </div>
        ))}
        <div className="flex justify-end gap-3 pt-2">
          <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
          <button type="submit" disabled={busy} className="btn-primary">Change password</button>
        </div>
      </form>
    </Modal>
  );
}
