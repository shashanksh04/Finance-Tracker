import { Link, NavLink, useLocation } from 'react-router-dom';
import { ChevronLeft } from 'lucide-react';
import { useAuthStore } from '../../store/authStore';
import { sectionOf, settingsSection } from './nav';

/** Moves between the pages of one section, such as Bills and Calendar in Upcoming. */
export function SectionTabs() {
  const { pathname } = useLocation();
  const isAdmin = useAuthStore((s) => s.user?.is_admin);
  const section = sectionOf(pathname);
  const tabs = section?.tabs?.filter((t) => !t.adminOnly || isAdmin);
  if (!tabs || pathname === settingsSection.to) return null;
  // These open from cards on Settings, so they lead back there instead of showing tabs.
  if (section === settingsSection) {
    return (
      <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <Link to={section.to} className="text-link !gap-1"><ChevronLeft aria-hidden="true" className="w-4 h-4" /> {section.label}</Link>
      </div>
    );
  }
  return (
    <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-2">
      <nav aria-label={section!.label} className="seg">
        {tabs.map((t) => (
          <NavLink key={t.to} to={t.to} end className={({ isActive }) => (isActive ? 'seg-item-active' : 'seg-item')}>
            {t.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
