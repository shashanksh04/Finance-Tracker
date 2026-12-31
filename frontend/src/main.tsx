import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import App from './App';
import './index.css';
import { startTheme } from './store/themeStore';

startTheme();

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <App />
      <Toaster position="top-right" containerStyle={{ top: 'calc(16px + env(safe-area-inset-top))' }} toastOptions={{
        duration: 4000,
        style: { borderRadius: '18px' },
        success: { style: { background: '#0A5039', color: '#E3F6EE' } },
        error: { style: { background: '#991b1b', color: '#fee2e2' } },
      }} />
    </BrowserRouter>
  </React.StrictMode>,
);
