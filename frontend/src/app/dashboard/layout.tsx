'use client';

import { useEffect } from 'react';
import { useRouter, usePathname } from 'next/navigation';
import Link from 'next/link';
import { isAuthenticated, logout } from '@/lib/auth';
import { useTheme } from 'next-themes';
import { LiveIndicator } from '@/components/dashboard/live-indicator';

const NAV = [
  { href: '/dashboard',            label: 'Overview',     icon: '▦' },
  { href: '/dashboard/violations', label: 'Violations',   icon: '🚨' },
  { href: '/dashboard/analytics',  label: 'Analytics',    icon: '📊' },
  { href: '/dashboard/heatmap',    label: 'Heatmap',      icon: '🗺️' },
  { href: '/dashboard/cameras',    label: 'Cameras',      icon: '📷' },
  { href: '/dashboard/upload',     label: 'Batch Upload', icon: '📁' },
  { href: '/dashboard/config',     label: 'Config',       icon: '⚙️' },
];

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();

  useEffect(() => {
    if (!isAuthenticated()) router.replace('/login');
  }, [router]);

  return (
    <div className="flex h-screen bg-slate-950 text-white overflow-hidden">
      {/* Sidebar */}
      <aside className="w-60 flex-shrink-0 bg-slate-900 border-r border-slate-800 flex flex-col">
        <div className="p-5 border-b border-slate-800">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-blue-500 to-blue-700 flex items-center justify-center text-sm font-bold shadow-lg shadow-blue-900/40">
              A
            </div>
            <div>
              <p className="font-semibold text-sm">ATVDS</p>
              <p className="text-xs text-slate-400">Traffic Monitor</p>
            </div>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-0.5 overflow-y-auto">
          {NAV.map(({ href, label, icon }) => {
            const active = pathname === href || (href !== '/dashboard' && pathname.startsWith(href));
            return (
              <Link
                key={href}
                href={href}
                className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-all duration-150
                  ${active
                    ? 'bg-blue-600 text-white shadow-md shadow-blue-900/40'
                    : 'text-slate-400 hover:text-white hover:bg-slate-800'
                  }`}
              >
                <span className="text-base w-5 text-center">{icon}</span>
                {label}
              </Link>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-800 space-y-1.5">
          <div className="px-3 py-1.5">
            <LiveIndicator />
          </div>
          <button
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            className="w-full text-left px-3 py-2 rounded-lg text-xs text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
          >
            {theme === 'dark' ? '☀️  Light mode' : '🌙  Dark mode'}
          </button>
          <button
            onClick={logout}
            className="w-full text-left px-3 py-2 rounded-lg text-xs text-slate-400 hover:text-red-400 hover:bg-red-900/20 transition-colors"
          >
            🚪  Sign out
          </button>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 overflow-y-auto">{children}</main>
    </div>
  );
}
