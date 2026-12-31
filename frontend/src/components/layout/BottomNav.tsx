import { Fragment } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Menu, Plus } from 'lucide-react';
import { cn } from '../../utils/format';
import { phoneSections, sectionOf } from './nav';

/** The menu on phones and tablets: three sections, Add, and More for everything else. */
export function BottomNav() {
  const current = sectionOf(useLocation().pathname);
  const onPhoneTab = phoneSections.some((s) => s === current);
  const item = (active: boolean) => cn(
    'flex flex-col items-center justify-center gap-0.5 min-h-[52px] rounded-2xl text-xs',
    active ? 'font-bold text-primary-700 dark:text-primary-300' : 'font-medium text-surface-500 dark:text-surface-400',
  );
  return (
    <div className="lg:hidden px-3 pt-2" style={{ paddingBottom: 'max(0.75rem, env(safe-area-inset-bottom))' }}>
      <nav aria-label="Main" className="max-w-lg mx-auto grid grid-cols-5 items-center px-1.5 py-2 rounded-[30px] bg-white dark:bg-surface-900 shadow-soft dark:shadow-soft-dark">
        {phoneSections.map((s, i) => (
          <Fragment key={s.to}>
            {i === 2 && (
              <Link to="/transactions?new=1" aria-label="Add a transaction"
                className="justify-self-center w-[52px] h-[52px] rounded-full flex items-center justify-center bg-primary-600 text-white dark:bg-primary-400 dark:text-primary-950">
                <Plus aria-hidden="true" className="w-6 h-6" />
              </Link>
            )}
            <Link to={s.to} aria-current={s === current ? 'page' : undefined} className={item(s === current)}>
              <s.icon aria-hidden="true" className="w-[22px] h-[22px]" /> {s.label}
            </Link>
          </Fragment>
        ))}
        <Link to="/more" aria-current={onPhoneTab ? undefined : 'page'} className={item(!onPhoneTab)}>
          <Menu aria-hidden="true" className="w-[22px] h-[22px]" /> More
        </Link>
      </nav>
    </div>
  );
}
